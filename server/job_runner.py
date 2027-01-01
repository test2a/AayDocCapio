# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Web job runner for Phase 1 download jobs (F-74)."""

from __future__ import annotations

import asyncio
import os
import re
from typing import Any, Callable

from automation.auth import login_itd, logout_itd
from automation.batch_handlers import DOC_TYPE_LABELS, HANDLERS, ordered_doc_types
from automation.browser import BrowserManager
from automation.errors import _friendly_error
from config import _default_download_dir
from core.batch_runner import BatchHooks, mask_pan, run_batch
from core.log_history import log_store_for
from core.years import load_ay_list, resolve_year_specs
from vault import portal_login


def _redact_pan(value: str) -> str:
    def repl(match: re.Match[str]) -> str:
        token = match.group(0)
        return token[:3] + "XXXXXXX" if len(token) >= 10 else "XXXXXXX"
    return re.sub(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", repl, value or "", flags=re.IGNORECASE)


def _safe_log_line(message: str) -> str:
    text = str(message or "")
    # Drop obvious secret-like key=value pairs if they ever appear.
    text = re.sub(r"(?i)\b(password|dob|token|secret)\s*[:=]\s*[^\s,;]+", r"\1=[hidden]", text)
    return _redact_pan(text)


def _output_dir(vault) -> str:
    configured = str(vault.get_setting("download_root_dir", "") or "").strip()
    if configured:
        return configured
    return _default_download_dir()


def _year_options(vault) -> list[str]:
    from config import _app_dir, _bundled_dir
    from core.years import ay_json_path

    path = ay_json_path(_app_dir(), _bundled_dir())
    entries = load_ay_list(path)
    return [e["label"] for e in entries if e.get("enabled", True) and e.get("label")]


def _doc_type_options() -> list[dict[str, str]]:
    # Stable, user-facing order for the picker.
    order = [
        "26as", "request_ais", "ais_tis", "filed_returns", "filed_forms",
        "challans", "tds_challans", "e_proceedings", "gst_proceedings",
    ]
    items = []
    for key in order:
        label = DOC_TYPE_LABELS.get(key)
        if label:
            items.append({"id": key, "label": label})
    for key, label in DOC_TYPE_LABELS.items():
        if key not in {i["id"] for i in items}:
            items.append({"id": key, "label": label})
    return items


def create_job_runner(vault, log: Callable[[str], None] | None = None):
    async def runner(queue, job_id: str):
        record = queue.get(job_id)
        if not record:
            return
        params = queue.params(job_id)
        client_ids = [str(x) for x in (params.get("client_ids") or []) if str(x)]
        year_labels = [str(x) for x in (params.get("year_labels") or []) if str(x)]
        doc_type_ids = [str(x) for x in (params.get("doc_types") or []) if str(x)]

        # Resolve options fresh.
        from config import _app_dir, _bundled_dir
        from core.years import ay_json_path

        entries = load_ay_list(ay_json_path(_app_dir(), _bundled_dir()))
        year_specs, skipped = resolve_year_specs(entries, year_labels)
        if skipped:
            queue.add_log(job_id, _safe_log_line(
                f"[Warning] Some selected years could not be used: {', '.join(skipped)}"))
        valid_doc_types = [d for d in doc_type_ids if d in HANDLERS]
        if not valid_doc_types:
            raise ValueError("No valid document types were selected.")
        if not year_specs:
            raise ValueError("No valid years were selected.")

        # Fresh targets from vault.
        all_clients = {str(c.get("id")): c for c in vault.get_all_assessees()}
        targets: list[dict[str, Any]] = []
        missing = 0
        for cid in client_ids:
            client = all_clients.get(cid)
            if not client:
                missing += 1
                continue
            targets.append(client)
        if missing:
            queue.add_log(job_id, "[Warning] Some selected clients were not found and were skipped.")
        if not targets:
            raise ValueError("No selected clients were found.")

        output_dir = _output_dir(vault)

        def qlog(message: str) -> None:
            line = _safe_log_line(message)
            queue.add_log(job_id, line)
            if log:
                try:
                    log(f"[WebJob {job_id}] {line}")
                except Exception:
                    pass

        # Stop requests set the queue's cancel flag; the batch runner checks it.
        def is_running() -> bool:
            return not queue.is_cancelled(job_id)

        def row_id(client_id: str, year_label: str) -> str:
            return f"{client_id}::{year_label}"

        def on_target_started(target: dict) -> None:
            cid = str(target.get("id") or "")
            for spec in year_specs:
                queue.set_row_status(job_id, cid, spec["ay_label"], "Starting...", terminal=False)

        def on_target_status(target: dict, pan: str, ay_label: str, text: str, doc_type: str | None = None) -> None:
            cid = str(target.get("id") or "")
            status = _redact_pan(str(text or ""))
            terminal = any(status.startswith(p) for p in ("\u2705", "\u274c", "\U0001f550", "\u23f9", "\u2b1c", "\u26a0"))
            # "Logged in to ITD" and "Queued for retry" are progress states,
            # not final row outcomes.
            if status.startswith("\U0001f550 Queued for retry") or \
                    status.startswith("\u2705 Logged in to ITD"):
                terminal = False
            queue.set_row_status(job_id, cid, ay_label, status, terminal=terminal)
            queue.update_message(job_id, status)

        def on_target_finished(target: dict, pan: str, ay_label: str) -> None:
            cid = str(target.get("id") or "")
            # Keep existing terminal status text when present.
            current = queue.row_status(job_id, cid, ay_label)
            queued_retry = current.startswith("\U0001f550 Queued for retry")
            if not current or current == "Waiting":
                queue.set_row_status(job_id, cid, ay_label, "Finished", terminal=True)
            else:
                queue.set_row_status(
                    job_id, cid, ay_label, current,
                    terminal=not queued_retry)

        def on_target_path(target: dict, pan: str, ay_label: str, out_path: str) -> None:
            # Do not expose local filesystem paths in job rows/events beyond fixed output dir.
            return None

        manager = BrowserManager()
        hooks = BatchHooks(
            vault=vault,
            log=qlog,
            log_store=log_store_for(vault),
            browser_manager=manager,
            login_itd=login_itd,
            logout_itd=logout_itd,
            handlers=HANDLERS,
            ordered_doc_types=ordered_doc_types,
            friendly_error=_friendly_error,
            portal_login=portal_login,
            is_running=is_running,
            skip_current=lambda: False,
            reset_skip=lambda: None,
            interactive=False,
            filing_scope=str(vault.get_setting("filed_returns_scope", "all") or "all"),
            warmup=True,
            client_pause_seconds=1.0,
            retry_pause_seconds=2.0,
            on_target_status=on_target_status,
            on_target_started=on_target_started,
            on_target_finished=on_target_finished,
            on_target_path=on_target_path,
        )

        qlog(f"Starting download for {len(targets)} client(s) and {len(year_specs)} year(s).")
        result = await run_batch(targets, year_specs, output_dir, valid_doc_types, hooks)

        # Best-effort 26AS conversion, same as desktop post-batch.
        if "26as" in valid_doc_types and result.batch_26as_txts:
            try:
                from automation.as26_converter import convert_26as_txt
                converted = 0
                for _pan, txt in result.batch_26as_txts:
                    if not txt or not os.path.exists(txt):
                        continue
                    try:
                        convert_26as_txt(txt, log_callback=qlog)
                        converted += 1
                    except Exception as exc:
                        qlog(f"[Warning] Could not convert a 26AS file: {_friendly_error(str(exc))}")
                if converted:
                    qlog(f"Converted {converted} 26AS file(s) to Excel/HTML.")
            except Exception as exc:
                qlog(f"[Warning] 26AS conversion could not run: {_friendly_error(str(exc))}")

        if queue.is_cancelled(job_id):
            qlog("Download stopped.")
        else:
            qlog("Download finished.")

    return runner
