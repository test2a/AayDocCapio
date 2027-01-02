# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Background download job queue with progress state, logs and SSE events.

Qt-free: used by the web backend (Phase 1) and testable in isolation.
One worker thread runs one job at a time in FIFO order. Jobs acquire the
process-wide automation gate before touching the browser and release it when
finished, so a web job and a desktop batch never overlap.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import copy
import datetime
import json
import os
import re
import tempfile
import threading
import uuid
from dataclasses import dataclass, field

from core.automation_gate import AUTOMATION_GATE, AutomationGate

TERMINAL_STATUSES = ("completed", "stopped", "failed")


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _safe_error(text: str) -> str:
    """Mask PAN-like identifiers and obvious secret pairs in job errors."""
    value = re.sub(
        r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", "XXXXX0000A", str(text or ""),
        flags=re.IGNORECASE)
    return re.sub(
        r"(?i)\b(password|dob|token|secret)\s*[:=]\s*[^\s,;]+",
        r"\1=[hidden]", value)


@dataclass
class JobRecord:
    id: str
    kind: str
    status: str
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None
    message: str = ""
    error: str = ""
    params: dict = field(default_factory=dict)
    year_labels: list[str] = field(default_factory=list)
    doc_types: list[dict] = field(default_factory=list)
    rows: list[dict] = field(default_factory=list)
    logs: list[dict] = field(default_factory=list)
    output_dir: str = ""
    cancel_event: threading.Event = field(default_factory=threading.Event)

    @property
    def terminal(self) -> bool:
        return self.status in TERMINAL_STATUSES


class JobQueue:
    def __init__(
        self,
        *,
        runner,
        loop=None,
        history_path: str | None = None,
        gate: AutomationGate | None = None,
        max_history: int = 50,
        max_events: int = 4000,
        max_logs: int = 400,
        persist: bool = True,
    ) -> None:
        self._runner = runner
        self._loop = loop
        self._history_path = history_path
        self._gate = gate or AUTOMATION_GATE
        self._max_history = max_history
        self._max_events = max_events
        self._max_logs = max_logs
        self._persist = bool(persist and history_path)
        self._lock = threading.RLock()
        self._cond = threading.Condition(self._lock)
        self._jobs: dict[str, JobRecord] = {}
        self._order: list[str] = []
        self._events: dict[str, list[dict]] = {}
        self._seq: dict[str, int] = {}
        self._worker: threading.Thread | None = None
        self._shutdown = threading.Event()
        self._running: dict | None = None
        self._loading = False
        self._load_history()

    # -- history persistence -------------------------------------------------

    def _load_history(self) -> None:
        if not self._persist:
            return
        try:
            with open(self._history_path, "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
        except (OSError, ValueError):
            return
        if not isinstance(loaded, list):
            return
        self._loading = True
        try:
            for item in loaded:
                if not isinstance(item, dict) or not item.get("id"):
                    continue
                status = str(item.get("status") or "stopped")
                message = str(item.get("message") or "")
                if status not in TERMINAL_STATUSES:
                    status = "stopped"
                    message = "The server restarted before this job finished."
                record = JobRecord(
                    id=str(item["id"]),
                    kind=str(item.get("kind") or "download"),
                    status=status,
                    created_at=str(item.get("created_at") or _now()),
                    started_at=item.get("started_at"),
                    finished_at=item.get("finished_at") or _now(),
                    message=message,
                    error=str(item.get("error") or ""),
                    params={},
                    year_labels=list(item.get("year_labels") or []),
                    doc_types=list(item.get("doc_types") or []),
                    rows=list(item.get("rows") or []),
                    logs=list(item.get("logs") or [])[-200:],
                    output_dir=str(item.get("output_dir") or ""),
                )
                record.cancel_event.set()
                self._jobs[record.id] = record
                self._order.append(record.id)
                max_log_seq = max((int(l.get("seq") or 0) for l in record.logs), default=0)
                try:
                    saved_seq = int(item.get("seq") or 0)
                except (TypeError, ValueError):
                    saved_seq = 0
                self._seq[record.id] = max(len(record.logs), max_log_seq, saved_seq)
                self._events[record.id] = []
            self._order = self._order[-self._max_history:]
        finally:
            self._loading = False

    def _save_history(self) -> None:
        if not self._persist:
            return
        try:
            records = [self._jobs[jid] for jid in self._order if jid in self._jobs]
            payload = [self._public(r, include_logs=True, logs_limit=200) for r in records]
            directory = os.path.dirname(os.path.abspath(self._history_path)) or "."
            os.makedirs(directory, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=".web_jobs-", suffix=".tmp", dir=directory)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump(payload, fh, indent=2)
                os.replace(tmp, self._history_path)
            except Exception:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
        except Exception:
            pass

    # -- serialisation -------------------------------------------------------

    def _progress(self, record: JobRecord) -> dict:
        total = len(record.rows)
        done = sum(1 for row in record.rows if row.get("terminal"))
        percent = int(round((done / total) * 100)) if total else 0
        return {"done": done, "total": total, "percent": percent}

    def _queue_position(self, job_id: str) -> int | None:
        if self._jobs.get(job_id) is None or self._jobs[job_id].status != "queued":
            return None
        position = 0
        for jid in self._order:
            rec = self._jobs.get(jid)
            if rec is None:
                continue
            if rec.status == "queued":
                position += 1
            if jid == job_id:
                return position
        return None

    def _public(self, record: JobRecord, include_logs: bool = True,
                logs_limit: int | None = None) -> dict:
        logs = record.logs
        if logs_limit is not None:
            logs = logs[-logs_limit:]
        return {
            "id": record.id,
            "kind": record.kind,
            "status": record.status,
            "created_at": record.created_at,
            "started_at": record.started_at,
            "finished_at": record.finished_at,
            "queue_position": self._queue_position(record.id),
            "client_count": len({row.get("client_id") for row in record.rows}),
            "year_labels": list(record.year_labels),
            "doc_types": copy.deepcopy(record.doc_types),
            "progress": self._progress(record),
            "message": record.message,
            "error": record.error,
            "rows": copy.deepcopy(record.rows),
            "logs": copy.deepcopy(logs) if include_logs else [],
            "output_dir": record.output_dir,
            "can_stop": not record.terminal,
            "seq": self._seq.get(record.id, 0),
        }

    def _emit(self, job_id: str, event: dict) -> None:
        """Append an event with the next seq. Caller holds self._lock."""
        seq = self._seq.get(job_id, 0) + 1
        self._seq[job_id] = seq
        event = {**event, "seq": seq}
        events = self._events.setdefault(job_id, [])
        events.append(event)
        if len(events) > self._max_events:
            del events[: len(events) - self._max_events]
        self._cond.notify_all()

    def _emit_job(self, record: JobRecord) -> None:
        record_pub = self._public(record)
        self._emit(record.id, {"type": "job", "job": record_pub})

    # -- public API ----------------------------------------------------------

    def start(self) -> None:
        with self._lock:
            if self._worker is not None and self._worker.is_alive():
                return
            self._shutdown.clear()
            self._worker = threading.Thread(
                target=self._worker_loop, name="aaydoc-job-worker", daemon=True)
            self._worker.start()

    def submit(
        self,
        *,
        kind: str,
        params: dict,
        rows: list[dict],
        year_labels: list[str],
        doc_types: list[dict],
        output_dir: str = "",
        message: str = "Waiting to start.",
    ) -> dict:
        job_id = uuid.uuid4().hex[:12]
        cleaned_rows = []
        for index, row in enumerate(rows):
            cleaned_rows.append({
                "id": str(row.get("id") or f"row-{index}"),
                "client_id": str(row.get("client_id") or ""),
                "name": str(row.get("name") or ""),
                "pan_masked": str(row.get("pan_masked") or ""),
                "year_label": str(row.get("year_label") or ""),
                "status": str(row.get("status") or "Waiting"),
                "terminal": bool(row.get("terminal", False)),
            })
        record = JobRecord(
            id=job_id,
            kind=kind,
            status="queued",
            created_at=_now(),
            message=message,
            params=params,
            year_labels=list(year_labels),
            doc_types=copy.deepcopy(doc_types),
            rows=cleaned_rows,
            output_dir=output_dir,
        )
        with self._lock:
            self._jobs[job_id] = record
            self._order.append(job_id)
            self._order = self._order[-self._max_history:]
            for old in list(self._jobs):
                if old not in self._order:
                    self._jobs.pop(old, None)
                    self._events.pop(old, None)
                    self._seq.pop(old, None)
            self._emit_job(record)
            self._cond.notify_all()
            result = self._public(record)
            self._save_history()
        self.start()
        return result

    def list_jobs(self, limit: int = 20) -> list[dict]:
        with self._lock:
            records = [self._jobs[jid] for jid in reversed(self._order) if jid in self._jobs]
            records = records[: max(1, min(int(limit or 20), self._max_history))]
            return [self._public(r, include_logs=False) for r in records]

    def get(self, job_id: str, include_logs: bool = True) -> dict | None:
        with self._lock:
            record = self._jobs.get(job_id)
            if record is None:
                return None
            return self._public(record, include_logs=include_logs)

    def counts(self) -> tuple[int, int]:
        with self._lock:
            active = sum(1 for r in self._jobs.values() if r.status == "running")
            queued = sum(1 for r in self._jobs.values() if r.status == "queued")
            return active, queued

    def _get_record(self, job_id: str) -> JobRecord | None:
        with self._lock:
            return self._jobs.get(job_id)

    def params(self, job_id: str) -> dict:
        """Internal copy of the validated submit params (never sent in API)."""
        with self._lock:
            record = self._jobs.get(job_id)
            return copy.deepcopy(record.params) if record is not None else {}

    def is_cancelled(self, job_id: str) -> bool:
        with self._lock:
            record = self._jobs.get(job_id)
            return bool(record is not None and record.cancel_event.is_set())

    def stats(self, job_id: str) -> dict:
        with self._lock:
            record = self._jobs.get(job_id)
            if record is None:
                return {"status": "", "terminal": True, "seq": 0}
            return {
                "status": record.status,
                "terminal": record.terminal,
                "seq": self._seq.get(job_id, 0),
            }

    # -- events used by the runner ------------------------------------------

    def add_log(self, job_id: str, line: str, ts: str | None = None) -> None:
        text = str(line)
        stamp = ts or datetime.datetime.now().strftime("%H:%M:%S")
        with self._lock:
            record = self._jobs.get(job_id)
            if record is None:
                return
            seq = self._seq.get(job_id, 0) + 1
            self._seq[job_id] = seq
            entry = {"seq": seq, "ts": stamp, "line": text}
            record.logs.append(entry)
            if len(record.logs) > self._max_logs:
                del record.logs[: len(record.logs) - self._max_logs]
            event = {"type": "log", "seq": seq, "job_id": job_id,
                     "ts": stamp, "line": text}
            events = self._events.setdefault(job_id, [])
            events.append(event)
            if len(events) > self._max_events:
                del events[: len(events) - self._max_events]
            self._cond.notify_all()

    def update_message(self, job_id: str, message: str) -> None:
        with self._lock:
            record = self._jobs.get(job_id)
            if record is None or record.terminal:
                return
            record.message = str(message)
            self._emit_job(record)

    def set_row_status(self, job_id: str, client_id: str, year_label: str,
                       status: str, *, terminal: bool | None = None) -> None:
        with self._lock:
            record = self._jobs.get(job_id)
            if record is None:
                return
            for row in record.rows:
                if row.get("client_id") == client_id and row.get("year_label") == year_label:
                    row["status"] = str(status)
                    if terminal is not None:
                        row["terminal"] = bool(terminal)
            self._emit_job(record)

    def finish_client(self, job_id: str, client_id: str, year_label: str | None = None) -> None:
        with self._lock:
            record = self._jobs.get(job_id)
            if record is None:
                return
            for row in record.rows:
                if row.get("client_id") != client_id:
                    continue
                if year_label is not None and row.get("year_label") != year_label:
                    continue
                row["terminal"] = True
            self._emit_job(record)

    def row_status(self, job_id: str, client_id: str, year_label: str) -> str:
        record = self._get_record(job_id)
        if record is None:
            return ""
        with self._lock:
            for row in record.rows:
                if row.get("client_id") == client_id and row.get("year_label") == year_label:
                    return str(row.get("status") or "")
        return ""

    # -- SSE support ---------------------------------------------------------

    def replay(self, job_id: str, since: int | None) -> tuple[dict | None, list[dict], bool]:
        """Return (snapshot, events, terminal).

        ``since=None`` requests a fresh snapshot (no replayed events).
        Otherwise replay events with seq > since when still retained; if the
        client fell behind the retained history a fresh snapshot is returned.
        """
        with self._lock:
            record = self._jobs.get(job_id)
            if record is None:
                return None, [], True
            events = self._events.get(job_id, [])
            terminal = record.terminal
            if since is None or since < 0:
                return self._public(record), [], terminal
            if events and since + 1 < events[0]["seq"]:
                return self._public(record), [], terminal
            recent = [copy.deepcopy(e) for e in events if e["seq"] > since]
            if not events and since < self._seq.get(job_id, 0):
                return self._public(record), [], terminal
            return None, recent, terminal

    def wait_events(self, job_id: str, after_seq: int, timeout: float = 10.0) -> tuple[list[dict], dict]:
        with self._cond:
            events = [copy.deepcopy(e) for e in self._events.get(job_id, [])
                      if e["seq"] > after_seq]
            if events:
                return events, self.stats(job_id)
            self._cond.wait(timeout)
            events = [copy.deepcopy(e) for e in self._events.get(job_id, [])
                      if e["seq"] > after_seq]
            return events, self.stats(job_id)

    # -- control -------------------------------------------------------------

    def stop(self, job_id: str) -> dict | None:
        with self._lock:
            record = self._jobs.get(job_id)
            if record is None:
                return None
            if record.terminal:
                return self._public(record)
            record.cancel_event.set()
            running = self._running if self._running and self._running.get("job_id") == job_id else None
            if record.status == "queued":
                record.status = "stopped"
                record.finished_at = _now()
                record.message = "Stopped before it started."
                self._emit_job(record)
                self._cond.notify_all()
                self._save_history()
                return self._public(record)
            record.message = "Stopping..."
            self._emit_job(record)
            loop = self._loop
            task = running.get("task") if running else None
        if running is not None:
            if loop is not None and task is not None:
                try:
                    loop.call_soon_threadsafe(task.cancel)
                except Exception:
                    pass
            fut = running.get("future")
            if fut is not None and loop is None:
                try:
                    fut.cancel()
                except Exception:
                    pass
        return self.get(job_id)

    def shutdown(self, timeout: float = 5.0) -> None:
        self._shutdown.set()
        with self._lock:
            running = self._running
            queued = [r for r in self._jobs.values() if r.status == "queued"]
            for record in queued:
                record.cancel_event.set()
                record.status = "stopped"
                record.finished_at = _now()
                record.message = "Stopped because the web server stopped."
                self._emit_job(record)
            for record in self._jobs.values():
                if record.status == "running":
                    record.cancel_event.set()
            self._cond.notify_all()
        if running is not None:
            job_id = running.get("job_id")
            if job_id:
                self.stop(job_id)
        worker = self._worker
        if worker is not None and worker is not threading.current_thread():
            worker.join(timeout)
        with self._lock:
            self._worker = None
            self._save_history()

    # -- worker --------------------------------------------------------------

    def _next_queued(self) -> JobRecord | None:
        for jid in self._order:
            record = self._jobs.get(jid)
            if record is not None and record.status == "queued":
                return record
        return None

    def _run_job(self, record: JobRecord) -> None:
        runner = self._runner
        loop = self._loop
        job_id = record.id
        holder: dict = {"job_id": job_id, "task": None, "future": None}
        with self._lock:
            self._running = holder
        try:
            result = runner(self, job_id)
            if loop is not None and asyncio.iscoroutine(result):
                async def _wrapper():
                    loop_holder = holder
                    loop_holder["task"] = asyncio.current_task()
                    return await result

                future = asyncio.run_coroutine_threadsafe(_wrapper(), loop)
                with self._lock:
                    holder["future"] = future
                try:
                    future.result()
                except (concurrent.futures.CancelledError, asyncio.CancelledError):
                    pass
            elif asyncio.iscoroutine(result):
                asyncio.run(result)
            else:
                result
        except (asyncio.CancelledError, concurrent.futures.CancelledError):
            pass
        except Exception as exc:  # noqa: BLE001 - job failure must be reported
            if not record.cancel_event.is_set():
                record.error = _safe_error(str(exc) or type(exc).__name__)
        finally:
            with self._lock:
                self._running = None
                if record.cancel_event.is_set():
                    record.status = "stopped"
                    record.message = record.message if record.message.startswith("Stopped") else "Stopped."
                    for row in record.rows:
                        if not row.get("terminal"):
                            row["status"] = "Stopped"
                            row["terminal"] = True
                elif record.error:
                    record.status = "failed"
                    if record.kind == "return_status":
                        record.message = "The return status check failed."
                    elif record.kind == "gst_fetch":
                        record.message = "The GST fetch job failed."
                    elif record.kind == "proceedings_sync":
                        record.message = "The notice sync failed."
                    else:
                        record.message = "The download job failed."
                    for row in record.rows:
                        if not row.get("terminal"):
                            row["status"] = "Failed"
                            row["terminal"] = True
                else:
                    record.status = "completed"
                    if record.kind == "return_status":
                        record.message = "Return status check finished."
                    elif record.kind == "gst_fetch":
                        record.message = "GST fetch finished."
                    elif record.kind == "proceedings_sync":
                        record.message = "Notice sync finished."
                    else:
                        record.message = "Download job finished."
                    for row in record.rows:
                        if not row.get("terminal"):
                            row["terminal"] = True
                            if row.get("status") in ("", "Waiting"):
                                row["status"] = "Finished"
                record.finished_at = _now()
                self._emit_job(record)
                self._cond.notify_all()
                self._save_history()

    def _worker_loop(self) -> None:
        while not self._shutdown.is_set():
            with self._cond:
                record = self._next_queued()
                if record is None:
                    self._cond.wait(0.5)
                    continue
            # Wait for the process-wide gate without blocking shutdown/stop.
            gate_message = self._gate.busy_message("web")
            if gate_message:
                if record.message != gate_message:
                    self.update_message(record.id, gate_message)
                deadline = 0.25
                with self._cond:
                    if not self._shutdown.is_set():
                        self._cond.wait(deadline)
                continue
            token = self._gate.try_acquire("web", label="web interface job")
            if not token:
                continue
            try:
                with self._lock:
                    if record.cancel_event.is_set() or record.status != "queued":
                        continue
                    record.status = "running"
                    record.started_at = _now()
                    record.message = (
                        "Starting return status check..."
                        if record.kind == "return_status"
                        else "Starting GST fetch..."
                        if record.kind == "gst_fetch"
                        else "Starting notice sync..."
                        if record.kind == "proceedings_sync"
                        else "Starting download..."
                    )
                    self._emit_job(record)
                    self._save_history()
                self._run_job(record)
            finally:
                self._gate.release(token)
