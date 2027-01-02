# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the F-74 Phase 1 shared core modules (synthetic data only)."""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time

from automation.batch_handlers import ordered_doc_types
from core.automation_gate import AUTOMATION_GATE, AutomationGate
from core.batch_runner import BatchHooks, is_transient_error, mask_pan, run_batch
from core.client_delete import delete_clients
from core.jobs import JobQueue
from core.vault_lock import vault_lock
from core.years import (
    ay_json_path,
    enabled_year_labels,
    load_ay_list,
    resolve_ay_fy,
    resolve_year_specs,
)
from forms import DEFAULT_FORM, form_for
from vault import VaultManager

CLIENT_PAN = "AABCP1234F"
CLIENT_DOB = "01-01-1990"
CLIENT_PASSWORD = "testpass"

PUBLIC_JOB_KEYS = {
    "id",
    "kind",
    "status",
    "created_at",
    "started_at",
    "finished_at",
    "queue_position",
    "client_count",
    "year_labels",
    "doc_types",
    "progress",
    "message",
    "error",
    "rows",
    "logs",
    "output_dir",
    "can_stop",
    "seq",
}


def _wait_for(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


# ---------------------------------------------------------------------------
# core/years.py
# ---------------------------------------------------------------------------


def test_phase1_years_ay_json_path_copies_and_merges_bundled_years(tmp_path):
    app_dir = tmp_path / "app"
    bundled_dir = tmp_path / "bundled"
    app_dir.mkdir()
    bundled_dir.mkdir()
    bundled_file = bundled_dir / "assessment_years.json"
    bundled_file.write_text(
        json.dumps([
            {
                "label": "AY 2025-26 (FY 2024-25)",
                "enabled": True,
                "year": {"AY": "2025-26", "FY": "2024-25"},
            },
            {
                "label": "TY 2026-27 (FY 2026-27)",
                "enabled": True,
                "year": {"TY": "2026-27", "FY": "2026-27"},
            },
        ]),
        encoding="utf-8",
    )

    # Missing writable copy is seeded from the bundled file.
    writable = ay_json_path(str(app_dir), str(bundled_dir))
    assert writable == str(app_dir / "assessment_years.json")
    assert json.loads(open(writable, encoding="utf-8").read()) == json.loads(
        bundled_file.read_text(encoding="utf-8"))

    # User edits and custom years survive; a newly bundled year is appended.
    user_entries = [
        {
            "label": "AY 2025-26 (FY 2024-25)",
            "enabled": False,
            "year": {"AY": "2025-26", "FY": "2024-25"},
        },
        {
            "label": "Custom User Year",
            "enabled": True,
            "year": {"AY": "2018-19", "FY": "2017-18"},
        },
    ]
    with open(writable, "w", encoding="utf-8") as fh:
        json.dump(user_entries, fh)
    bundled_file.write_text(
        json.dumps([
            {
                "label": "AY 2025-26 (FY 2024-25)",
                "enabled": True,
                "year": {"AY": "2025-26", "FY": "2024-25"},
            },
            {
                "label": "AY 2026-27 (FY 2025-26)",
                "enabled": True,
                "year": {"AY": "2026-27", "FY": "2025-26"},
            },
        ]),
        encoding="utf-8",
    )
    assert ay_json_path(str(app_dir), str(bundled_dir)) == writable
    merged = json.loads(open(writable, encoding="utf-8").read())
    by_label = {entry["label"]: entry for entry in merged}
    assert set(by_label) == {
        "AY 2025-26 (FY 2024-25)",
        "Custom User Year",
        "AY 2026-27 (FY 2025-26)",
    }
    assert by_label["AY 2025-26 (FY 2024-25)"]["enabled"] is False
    assert by_label["Custom User Year"]["year"] == {"AY": "2018-19", "FY": "2017-18"}

    # Same path shortcut does not rewrite the file.
    same = ay_json_path(str(bundled_dir), str(bundled_dir))
    assert same == str(bundled_file)

    # Unreadable bundled file never blocks startup.
    broken_dir = tmp_path / "broken"
    broken_dir.mkdir()
    (broken_dir / "assessment_years.json").write_text("{not json", encoding="utf-8")
    other_app = tmp_path / "other_app"
    other_app.mkdir()
    assert ay_json_path(str(other_app), str(broken_dir)) == str(
        other_app / "assessment_years.json")


def test_phase1_years_load_cleans_sorts_and_falls_back(tmp_path):
    years_file = tmp_path / "assessment_years.json"
    years_file.write_text(
        json.dumps([
            "not a dict",
            None,
            {"name": "Dropped no label"},
            {
                "label": "AY 2023-24 (FY 2022-23)",
                "enabled": True,
                "year": {"AY": "2023-24", "FY": "2022-23"},
            },
            {
                "label": "AY 2019-20 (FY 2018-19)",
                "enabled": False,
                "year": {"AY": "2019-20", "FY": "2018-19"},
            },
            {
                "label": "TY 2026-27 (FY 2026-27)",
                "enabled": True,
                "year": {"TY": "2026-27", "FY": "2026-27"},
            },
            {
                "enabled": True,
                "year": {"AY": "2024-25", "FY": "2023-24"},
            },
            {
                "label": "   ",
                "enabled": True,
                "year": {"AY": "2022-23", "FY": "2021-22"},
            },
            {
                "label": "Dropped missing year",
            },
            {
                "label": "No year dict",
                "enabled": True,
                "year": "bad",
            },
            {
                "label": "Bad year text",
                "enabled": True,
                "year": {"AY": "bad"},
            },
        ]),
        encoding="utf-8",
    )
    entries = load_ay_list(str(years_file))
    labels = [e["label"] for e in entries]
    assert "not a dict" not in labels
    assert "Dropped no label" not in labels
    # Disabled first, then enabled descending by year; valid years precede bad.
    assert labels == [
        "AY 2019-20 (FY 2018-19)",
        "TY 2026-27 (FY 2026-27)",
        "AY 2024-25 (FY 2023-24)",
        "AY 2023-24 (FY 2022-23)",
        "AY 2022-23 (FY 2021-22)",
        "Dropped missing year",
        "No year dict",
        "Bad year text",
    ]
    assert entries[-2]["year"] == {}
    assert entries[-1]["year"] == {"AY": "bad"}

    # Missing/corrupt file falls back to the built-in default entries.
    fallback = load_ay_list(str(tmp_path / "does-not-exist.json"))
    assert [e["label"] for e in fallback] == [
        "AY 2025-26 (FY 2024-25)",
        "AY 2024-25 (FY 2023-24)",
    ]
    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text("{broken", encoding="utf-8")
    assert len(load_ay_list(str(corrupt))) == 2


def test_phase1_years_resolve_ay_fy_and_specs():
    entries = [
        {
            "label": "AY 2025-26 (FY 2024-25)",
            "enabled": True,
            "year": {"AY": "2025-26", "FY": "2024-25"},
        },
        {
            "label": "TY 2026-27 (FY 2026-27)",
            "enabled": True,
            "year": {"TY": "2026-27", "FY": "2026-27"},
        },
        {
            "label": "Empty Year",
            "enabled": False,
            "year": {},
        },
    ]
    assert resolve_ay_fy(entries, "AY 2025-26 (FY 2024-25)") == (
        "2025-26", "2024-25", "AY", form_for("AY", "2025-26"))
    assert resolve_ay_fy(entries, "AY 2025-26 (FY 2024-25)")[3] == "26AS"
    assert resolve_ay_fy(entries, "TY 2026-27 (FY 2026-27)") == (
        "2026-27", "2026-27", "TY", "168")
    assert resolve_ay_fy(entries, "Empty Year") == (None, None, "AY", DEFAULT_FORM)
    assert resolve_ay_fy(entries, "Unknown Label") == (None, None, "AY", DEFAULT_FORM)
    assert resolve_ay_fy(None, "Unknown Label") == (None, None, "AY", DEFAULT_FORM)

    specs, skipped = resolve_year_specs(
        entries,
        [
            "AY 2025-26 (FY 2024-25)",
            "Unknown Label",
            "TY 2026-27 (FY 2026-27)",
        ],
    )
    assert skipped == ["Unknown Label"]
    assert specs == [
        {
            "ay_label": "AY 2025-26 (FY 2024-25)",
            "value": "2025-26",
            "fy": "2024-25",
            "year_type": "AY",
            "form_type": "26AS",
        },
        {
            "ay_label": "TY 2026-27 (FY 2026-27)",
            "value": "2026-27",
            "fy": "2026-27",
            "year_type": "TY",
            "form_type": "168",
        },
    ]
    assert enabled_year_labels(entries) == [
        "AY 2025-26 (FY 2024-25)",
        "TY 2026-27 (FY 2026-27)",
    ]


# ---------------------------------------------------------------------------
# core/vault_lock.py + core/client_delete.py lock interaction
# ---------------------------------------------------------------------------


def _add_phase1_client(vault, pan=CLIENT_PAN, name="Sample Client"):
    return vault.add_update_assessee(
        name=name,
        pan=pan,
        dob=CLIENT_DOB,
        password=CLIENT_PASSWORD,
        enable_income_tax=True,
        enable_gst=False,
        enable_tds=False,
    )


def test_phase1_vault_lock_is_shared_reentrant_and_serialises_threads(tmp_path):
    vault_path = tmp_path / "tax_vault.json"
    first = VaultManager(vault_path=str(vault_path))
    second = VaultManager(vault_path=str(vault_path))

    assert first._lock is second._lock
    assert first.locked() is second.locked()
    assert first.locked() is vault_lock(str(vault_path))
    equivalent = str(tmp_path / "sub" / ".." / "tax_vault.json")
    assert vault_lock(equivalent) is vault_lock(str(vault_path))

    # Re-entrant: nested acquisition on the same thread does not deadlock.
    with first.locked():
        with second.locked():
            client_id = _add_phase1_client(first)
            assert any(a["id"] == client_id for a in second.get_all_assessees())

    count = 8
    barrier = threading.Barrier(count)
    errors = []

    def worker(index):
        manager = first if index % 2 == 0 else second
        try:
            barrier.wait(5)
            manager.add_update_assessee(
                name=f"Sample Client {index}",
                pan=f"AABCP{1000 + index:04d}F",
                dob=CLIENT_DOB,
                password=CLIENT_PASSWORD,
                enable_income_tax=True,
                enable_gst=False,
                enable_tds=False,
            )
        except Exception as exc:  # pragma: no cover - failure reporting
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert not errors
    assert all(not thread.is_alive() for thread in threads)

    expected = 1 + count
    for manager in (first, second):
        names = {a["name"] for a in manager.get_all_assessees()}
        assert len(names) == expected
        assert "Sample Client" in names
        assert {f"Sample Client {i}" for i in range(count)} <= names


def test_phase1_delete_clients_is_callable_while_holding_vault_lock(tmp_path, vault):
    client_id = _add_phase1_client(vault)
    root = tmp_path / "downloads"
    folder = root / f"{CLIENT_PAN}-Sample Client"
    folder.mkdir(parents=True)
    (folder / "sample.txt").write_text("sample", encoding="utf-8")

    with vault.locked():
        reports = delete_clients(vault, [client_id], root=str(root), quarantine=True)

    assert len(reports) == 1
    report = reports[0]
    assert report.roster_removed is True
    assert report.keys.pan == CLIENT_PAN
    assert report.removed.get("roster") == 1
    assert report.removed.get("folders") == 1
    assert not folder.exists()
    assert vault.get_all_assessees() == []


# ---------------------------------------------------------------------------
# core/automation_gate.py
# ---------------------------------------------------------------------------


def test_phase1_automation_gate_exclusivity_release_messages_and_properties():
    assert isinstance(AUTOMATION_GATE, AutomationGate)
    gate = AutomationGate()
    assert gate.busy is False
    assert gate.holder == ""
    assert gate.busy_message("desktop") == ""
    assert gate.busy_message("web") == ""

    token = gate.try_acquire("desktop", label="desktop batch")
    assert token
    try:
        assert gate.busy is True
        assert gate.holder == "desktop"
        assert gate.try_acquire("web", label="web job") is None

        desktop_msg = gate.busy_message("desktop")
        web_msg = gate.busy_message("web")
        assert "desktop batch" in desktop_msg
        assert desktop_msg.endswith("Wait for it to finish before starting another.")
        assert "desktop batch" in web_msg
        assert web_msg.endswith("This job will wait until it finishes.")
        assert desktop_msg != web_msg

        # Wrong / missing token must not release the gate.
        assert gate.release("wrong-token") is False
        assert gate.release(None) is False
        assert gate.release("") is False
        assert gate.busy is True
        assert gate.holder == "desktop"
    finally:
        released = gate.release(token)
    assert released is True
    assert gate.busy is False
    assert gate.holder == ""
    assert gate.busy_message("desktop") == ""

    # The gate can be acquired again after release with a fresh token.
    second = gate.try_acquire("web", label="web interface job")
    assert second and second != token
    try:
        assert gate.busy is True
        assert gate.holder == "web"
        assert gate.busy_message("web").endswith(
            "This job will wait until it finishes.")
        assert gate.release(token) is False
        assert gate.busy is True
    finally:
        assert gate.release(second) is True
    assert gate.busy is False


# ---------------------------------------------------------------------------
# core/jobs.py
# ---------------------------------------------------------------------------


def _sample_job_rows():
    return [
        {
            "id": "row-1",
            "client_id": "client-1",
            "name": "Sample Client",
            "pan_masked": "AABXXXXXXX",
            "year_label": "AY 2025-26 (FY 2024-25)",
            "status": "Waiting",
            "terminal": False,
        },
        {
            "id": "row-2",
            "client_id": "client-2",
            "name": "Sample Client Two",
            "pan_masked": "AACXXXXXXX",
            "year_label": "AY 2025-26 (FY 2024-25)",
            "status": "Waiting",
            "terminal": False,
        },
    ]


def _submit_phase1_job(queue, *, params=None, rows=None, **kwargs):
    return queue.submit(
        kind="download",
        params=params or {},
        rows=rows if rows is not None else _sample_job_rows(),
        year_labels=["AY 2025-26 (FY 2024-25)"],
        doc_types=[{"id": "26as", "label": "26AS/Form 168"}],
        output_dir="D:/synthetic-downloads",
        **kwargs,
    )


def test_phase1_jobqueue_fifo_queue_position_and_listing():
    gate = AutomationGate()
    first_started = threading.Event()
    release_first = threading.Event()
    order = []
    order_lock = threading.Lock()

    def runner(queue, job_id):
        index = queue.params(job_id)["index"]
        with order_lock:
            order.append(index)
        if index == 1:
            first_started.set()
            release_first.wait(5)

    queue = JobQueue(runner=runner, gate=gate, persist=False)
    try:
        job1 = _submit_phase1_job(queue, params={"index": 1})
        assert _wait_for(first_started.is_set)
        assert _wait_for(lambda: queue.get(job1["id"])["status"] == "running")
        running = queue.get(job1["id"])
        assert running["queue_position"] is None
        assert running["can_stop"] is True
        assert queue.counts() == (1, 0)

        job2 = _submit_phase1_job(queue, params={"index": 2})
        queued = queue.get(job2["id"])
        assert queued["status"] == "queued"
        assert queued["queue_position"] == 1
        assert queued["can_stop"] is True
        assert queued["logs"] == []
        assert queue.counts() == (1, 1)

        listed = queue.list_jobs()
        assert [j["id"] for j in listed[:2]] == [job2["id"], job1["id"]]
        assert all(j["logs"] == [] for j in listed)
        assert len(queue.list_jobs(limit=1)) == 1

        # The second job must not start while the first is still running.
        time.sleep(0.1)
        assert queue.get(job2["id"])["status"] == "queued"
        assert queue.get(job1["id"])["status"] == "running"

        release_first.set()
        assert _wait_for(lambda: queue.get(job1["id"])["status"] == "completed")
        assert _wait_for(lambda: queue.get(job2["id"])["status"] == "completed")
        assert order == [1, 2]
        assert queue.counts() == (0, 0)
    finally:
        release_first.set()
        queue.shutdown(timeout=5)
    assert gate.busy is False


def test_phase1_jobqueue_logs_status_progress_shapes_and_finish():
    gate = AutomationGate()
    started = threading.Event()
    release = threading.Event()

    def runner(queue, job_id):
        queue.add_log(job_id, "Runner started.", ts="12:00:00")
        started.set()
        release.wait(5)

    queue = JobQueue(runner=runner, gate=gate, persist=False)
    try:
        job = _submit_phase1_job(
            queue,
            params={"password": "testpass", "secret": "hidden-value"},
            message="Waiting to start.",
        )
        job_id = job["id"]
        assert set(job) == PUBLIC_JOB_KEYS
        assert "params" not in job
        assert "hidden-value" not in json.dumps(job)
        assert queue.params(job_id) == {
            "password": "testpass",
            "secret": "hidden-value",
        }
        assert job["client_count"] == 2
        assert job["year_labels"] == ["AY 2025-26 (FY 2024-25)"]
        assert job["doc_types"] == [{"id": "26as", "label": "26AS/Form 168"}]
        assert job["output_dir"] == "D:/synthetic-downloads"
        assert job["progress"] == {"done": 0, "total": 2, "percent": 0}
        assert job["rows"][0]["id"] == "row-1"
        assert job["rows"][1]["id"] == "row-2"
        assert set(job["rows"][0]) == {
            "id", "client_id", "name", "pan_masked",
            "year_label", "status", "terminal",
        }

        assert _wait_for(started.is_set)
        assert _wait_for(lambda: queue.get(job_id)["status"] == "running")
        current = queue.get(job_id)
        assert current["logs"][-1]["line"] == "Runner started."
        assert current["logs"][-1]["ts"] == "12:00:00"
        assert queue.get(job_id, include_logs=False)["logs"] == []
        assert queue.list_jobs()[0]["logs"] == []

        queue.add_log(job_id, "Manual log", ts="12:34:56")
        logs = queue.get(job_id)["logs"]
        assert [entry["line"] for entry in logs] == [
            "Runner started.", "Manual log"]
        assert logs[-1]["ts"] == "12:34:56"
        seqs = [entry["seq"] for entry in logs]
        assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)

        queue.update_message(job_id, "Halfway there")
        assert queue.get(job_id)["message"] == "Halfway there"

        queue.set_row_status(
            job_id, "client-1", "AY 2025-26 (FY 2024-25)", "Downloaded",
            terminal=True)
        updated = queue.get(job_id)
        assert updated["rows"][0]["status"] == "Downloaded"
        assert updated["rows"][0]["terminal"] is True
        assert updated["rows"][1]["terminal"] is False
        assert updated["progress"] == {"done": 1, "total": 2, "percent": 50}
        assert queue.row_status(
            job_id, "client-1", "AY 2025-26 (FY 2024-25)") == "Downloaded"
        assert queue.row_status(
            job_id, "missing", "AY 2025-26 (FY 2024-25)") == ""

        queue.finish_client(job_id, "client-2", "AY 2025-26 (FY 2024-25)")
        finished_rows = queue.get(job_id)
        assert finished_rows["rows"][1]["terminal"] is True
        assert finished_rows["progress"] == {"done": 2, "total": 2, "percent": 100}

        release.set()
        assert _wait_for(lambda: queue.get(job_id)["status"] == "completed")
        done = queue.get(job_id)
        assert done["message"] == "Download job finished."
        assert done["finished_at"] is not None
        assert done["can_stop"] is False
        assert done["progress"] == {"done": 2, "total": 2, "percent": 100}
        assert queue.stats(job_id)["terminal"] is True
        assert done["seq"] > seqs[-1]
    finally:
        release.set()
        queue.shutdown(timeout=5)
    assert gate.busy is False


def test_phase1_jobqueue_bounds_logs_and_keeps_seq_monotonic():
    queue = JobQueue(
        runner=lambda q, jid: None,
        gate=AutomationGate(),
        persist=False,
        max_logs=5,
    )
    try:
        job = _submit_phase1_job(queue)
        job_id = job["id"]
        assert _wait_for(lambda: queue.get(job_id)["status"] == "completed")
        for index in range(20):
            queue.add_log(job_id, f"line {index}", ts="00:00:00")
        snapshot = queue.get(job_id)
        assert [entry["line"] for entry in snapshot["logs"]] == [
            f"line {index}" for index in range(15, 20)]
        seqs = [entry["seq"] for entry in snapshot["logs"]]
        assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)
        assert snapshot["seq"] == seqs[-1]
    finally:
        queue.shutdown(timeout=5)


def test_phase1_jobqueue_cancels_queued_and_running_jobs():
    gate = AutomationGate()
    first_started = threading.Event()
    release_first = threading.Event()
    order = []

    def blocking_runner(queue, job_id):
        index = queue.params(job_id)["index"]
        order.append(index)
        if index == 1:
            first_started.set()
            release_first.wait(5)

    queue = JobQueue(runner=blocking_runner, gate=gate, persist=False)
    try:
        job1 = _submit_phase1_job(queue, params={"index": 1})
        assert _wait_for(first_started.is_set)
        job2 = _submit_phase1_job(queue, params={"index": 2})
        stopped = queue.stop(job2["id"])
        assert stopped["status"] == "stopped"
        assert stopped["message"] == "Stopped before it started."
        assert stopped["can_stop"] is False
        assert queue.is_cancelled(job2["id"]) is True

        release_first.set()
        assert _wait_for(lambda: queue.get(job1["id"])["status"] == "completed")
        time.sleep(0.1)
        assert order == [1]
        assert queue.get(job2["id"])["status"] == "stopped"
        assert queue.stop(job2["id"])["status"] == "stopped"
        assert queue.stop("unknown-job") is None
    finally:
        release_first.set()
        queue.shutdown(timeout=5)

    started = threading.Event()
    saw_cancel = threading.Event()

    def cancel_runner(queue, job_id):
        started.set()
        deadline = time.monotonic() + 5
        while not queue.is_cancelled(job_id) and time.monotonic() < deadline:
            time.sleep(0.01)
        if queue.is_cancelled(job_id):
            saw_cancel.set()
            queue.add_log(job_id, "Saw cancellation.")

    queue2 = JobQueue(runner=cancel_runner, gate=AutomationGate(), persist=False)
    try:
        running_job = _submit_phase1_job(queue2)
        job_id = running_job["id"]
        assert _wait_for(started.is_set)
        assert _wait_for(lambda: queue2.get(job_id)["status"] == "running")
        returned = queue2.stop(job_id)
        assert returned["status"] == "running"
        assert _wait_for(lambda: queue2.get(job_id)["status"] == "stopped")
        assert saw_cancel.is_set()
        final = queue2.get(job_id)
        assert final["message"] == "Stopped."
        assert final["finished_at"] is not None
        assert final["can_stop"] is False
        assert all(row["status"] == "Stopped" for row in final["rows"])
        assert all(row["terminal"] is True for row in final["rows"])
    finally:
        queue2.shutdown(timeout=5)


def test_phase1_jobqueue_sse_replay_snapshot_events_and_fallback():
    def runner(queue, job_id):
        queue.add_log(job_id, "Runner line.", ts="09:00:00")

    queue = JobQueue(
        runner=runner,
        gate=AutomationGate(),
        persist=False,
        max_events=3,
    )
    try:
        job = _submit_phase1_job(queue)
        job_id = job["id"]
        assert _wait_for(lambda: queue.get(job_id)["status"] == "completed")

        snapshot, events, terminal = queue.replay(job_id, None)
        assert snapshot is not None
        assert snapshot["id"] == job_id
        assert snapshot["logs"]
        assert events == []
        assert terminal is True
        assert queue.replay(job_id, -1)[0]["id"] == job_id

        # Events retained: submit (seq 1) was trimmed by max_events=3.
        snapshot, events, terminal = queue.replay(job_id, 2)
        assert snapshot is None
        assert events and all(e["seq"] > 2 for e in events)
        assert [e["seq"] for e in events] == sorted(e["seq"] for e in events)
        assert any(e["type"] == "log" for e in events)
        assert terminal is True

        snapshot, events, terminal = queue.replay(job_id, 3)
        assert snapshot is None
        assert events and all(e["seq"] > 3 for e in events)

        last_seq = queue.get(job_id)["seq"]
        snapshot, events, terminal = queue.replay(job_id, last_seq)
        assert snapshot is None
        assert events == []
        assert terminal is True

        # Fell behind retained history -> fresh snapshot fallback.
        snapshot, events, terminal = queue.replay(job_id, 0)
        assert snapshot is not None
        assert events == []
        assert terminal is True

        assert queue.replay("unknown-job", None) == (None, [], True)
    finally:
        queue.shutdown(timeout=5)


def test_phase1_jobqueue_history_persists_terminal_and_restarts_running(tmp_path):
    history_path = tmp_path / "web_jobs.json"
    blocking_started = threading.Event()
    release_block = threading.Event()

    def runner(queue, job_id):
        params = queue.params(job_id)
        if params.get("mode") == "block":
            blocking_started.set()
            release_block.wait(5)
        else:
            queue.add_log(job_id, "Quick job done.")

    queue1 = JobQueue(runner=runner, history_path=str(history_path),
                      gate=AutomationGate())
    queue2 = None
    try:
        quick = _submit_phase1_job(
            queue1,
            params={
                "mode": "quick",
                "password": CLIENT_PASSWORD,
                "token": "supersecret",
            },
        )
        assert _wait_for(lambda: queue1.get(quick["id"])["status"] == "completed")

        saved = json.loads(history_path.read_text(encoding="utf-8"))
        assert len(saved) == 1
        assert saved[0]["id"] == quick["id"]
        assert saved[0]["status"] == "completed"
        assert set(saved[0]) == PUBLIC_JOB_KEYS
        persisted_text = history_path.read_text(encoding="utf-8")
        assert "supersecret" not in persisted_text
        assert CLIENT_PASSWORD not in persisted_text
        assert "params" not in persisted_text

        blocking = _submit_phase1_job(
            queue1, params={"mode": "block", "password": "supersecret"})
        assert _wait_for(blocking_started.is_set)

        def history_is_running():
            try:
                data = json.loads(history_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return False
            return any(
                item.get("id") == blocking["id"]
                and item.get("status") == "running"
                for item in data
            )

        assert _wait_for(history_is_running)
        snap_path = tmp_path / "history_snapshot.json"
        snap_path.write_text(history_path.read_text(encoding="utf-8"),
                             encoding="utf-8")

        queue2 = JobQueue(
            runner=lambda q, jid: None,
            history_path=str(snap_path),
            gate=AutomationGate(),
        )
        loaded = queue2.get(blocking["id"])
        assert loaded is not None
        assert loaded["status"] == "stopped"
        assert loaded["message"] == "The server restarted before this job finished."
        assert loaded["can_stop"] is False
        assert queue2.stats(blocking["id"])["terminal"] is True
        assert queue2.params(blocking["id"]) == {}
        queue2.shutdown(timeout=5)
        queue2 = None

        release_block.set()
        assert _wait_for(
            lambda: queue1.get(blocking["id"])["status"] == "completed")
        final_saved = json.loads(history_path.read_text(encoding="utf-8"))
        statuses = {item["id"]: item["status"] for item in final_saved}
        assert statuses[quick["id"]] == "completed"
        assert statuses[blocking["id"]] == "completed"
        assert "supersecret" not in history_path.read_text(encoding="utf-8")
    finally:
        release_block.set()
        if queue2 is not None:
            queue2.shutdown(timeout=5)
        queue1.shutdown(timeout=5)


def test_phase1_jobqueue_shutdown_stops_queued_jobs_and_releases_gate():
    gate = AutomationGate()
    started = threading.Event()

    def runner(queue, job_id):
        started.set()
        deadline = time.monotonic() + 5
        while not queue.is_cancelled(job_id) and time.monotonic() < deadline:
            time.sleep(0.01)
        if queue.is_cancelled(job_id):
            queue.add_log(job_id, "Saw shutdown cancellation.")

    queue = JobQueue(runner=runner, gate=gate, persist=False)
    try:
        running = _submit_phase1_job(queue)
        assert _wait_for(started.is_set)
        assert _wait_for(lambda: queue.get(running["id"])["status"] == "running")
        assert gate.busy is True
        assert gate.holder == "web"
        queued = _submit_phase1_job(queue)

        queue.shutdown(timeout=5)

        stopped_queued = queue.get(queued["id"])
        assert stopped_queued["status"] == "stopped"
        assert stopped_queued["message"] == (
            "Stopped because the web server stopped.")
        assert stopped_queued["can_stop"] is False
        stopped_running = queue.get(running["id"])
        assert stopped_running["status"] == "stopped"
        assert stopped_running["can_stop"] is False
        assert gate.busy is False
    finally:
        queue.shutdown(timeout=5)


# ---------------------------------------------------------------------------
# core/batch_runner.py
# ---------------------------------------------------------------------------

SPEC_AY = {
    "ay_label": "AY 2025-26 (FY 2024-25)",
    "value": "2025-26",
    "fy": "2024-25",
    "year_type": "AY",
    "form_type": "26AS",
}
SPEC_TY = {
    "ay_label": "TY 2026-27 (FY 2026-27)",
    "value": "2026-27",
    "fy": "2026-27",
    "year_type": "TY",
    "form_type": "168",
}


class _FakeBrowserManager:
    def __init__(self):
        self.context = object()
        self.context_calls = []
        self.closed = False

    async def get_context(self, log_callback=None, interactive=False):
        self.context_calls.append((log_callback, interactive))
        return self.context

    async def close(self):
        self.closed = True


class _FakeBatchVault:
    def __init__(self):
        self.downloads = []
        self.return_statuses = []

    def record_download(self, pan, ay_label, doc_type, status, path):
        self.downloads.append({
            "pan": pan,
            "ay_label": ay_label,
            "doc_type": doc_type,
            "status": status,
            "path": path,
        })

    def record_return_status(self, pan, ay_label, status, **kwargs):
        self.return_statuses.append({
            "pan": pan,
            "ay_label": ay_label,
            "status": status,
            **kwargs,
        })


class _FakeLogStore:
    def __init__(self):
        self.records = []

    def record(self, pan, ay_label, text):
        self.records.append((pan, ay_label, text))


def _phase1_batch_hooks(
    *,
    vault=None,
    log_store=None,
    browser_manager=None,
    handlers=None,
    portal_login=None,
    login_itd=None,
    logout_itd=None,
    is_running=None,
    skip_current=None,
    ordered=None,
    **overrides,
):
    logs = []
    calls = {
        "portal_login": [],
        "login_itd": [],
        "logout_itd": [],
        "page": object(),
    }
    page = calls["page"]

    if vault is None:
        vault = _FakeBatchVault()
    if log_store is None:
        log_store = _FakeLogStore()
    if browser_manager is None:
        browser_manager = _FakeBrowserManager()

    def default_portal_login(target, *rest):
        calls["portal_login"].append({"target": target, "args": rest})
        return "portal-user", "portal-pass"

    async def default_login(user, password, log_cb, context, is_running=None):
        calls["login_itd"].append({
            "user": user,
            "password": password,
            "log": log_cb,
            "context": context,
            "is_running": is_running,
        })
        return page

    async def default_logout(page_arg, log_cb):
        calls["logout_itd"].append({"page": page_arg, "log": log_cb})

    friendly = overrides.pop("friendly_error", lambda exc: f"Friendly: {exc}")
    hooks = BatchHooks(
        vault=vault,
        log=logs.append,
        log_store=log_store,
        browser_manager=browser_manager,
        login_itd=login_itd or default_login,
        logout_itd=logout_itd or default_logout,
        handlers=handlers or {},
        ordered_doc_types=ordered or ordered_doc_types,
        friendly_error=friendly,
        portal_login=portal_login or default_portal_login,
        is_running=is_running or (lambda: True),
        skip_current=skip_current or (lambda: False),
        reset_skip=overrides.pop("reset_skip", lambda: None),
        warmup=False,
        client_pause_seconds=0.0,
        retry_pause_seconds=0.0,
        **overrides,
    )
    return hooks, logs, calls, page, vault, log_store, browser_manager


def test_phase1_run_batch_dispatches_persists_and_maps_results(tmp_path):
    root = tmp_path / "downloads"
    txt_path = tmp_path / "sample-26as.txt"
    target = {
        "id": "client-1",
        "pan": CLIENT_PAN,
        "name": "Sample Client",
        "dob": CLIENT_DOB,
        "password": CLIENT_PASSWORD,
    }
    order = []
    seen = []

    async def filed_returns(page, pan, dob, year_specs, out_for_year, log,
                            set_status, filing_scope="all", is_running=None):
        order.append("filed_returns")
        seen.append({
            "page": page,
            "pan": pan,
            "dob": dob,
            "year_specs": year_specs,
            "out_for_year": out_for_year,
            "log": log,
            "set_status": set_status,
            "filing_scope": filing_scope,
            "is_running": is_running,
        })
        set_status(pan, SPEC_AY["ay_label"], "\u23f3 Working")
        set_status(pan, SPEC_AY["ay_label"], "\u2705 Filed Returns Downloaded")
        return {
            "return_statuses": {
                "2025-26": {
                    "status": "Processed",
                    "status_date": "01-05-2026",
                    "filing_date": "01-01-2026",
                    "ack_no": "ACK123",
                    "filed": True,
                    "section": "139(1)",
                    "revised": False,
                    "revised_section": "",
                    "rectified": False,
                    "e_verified": True,
                    "processed": True,
                    "refund_status": "",
                    "everify_pending": False,
                }
            }
        }

    async def handle_26as(page, pan, dob, year_specs, out_for_year, log,
                          set_status, filing_scope="all", is_running=None):
        order.append("26as")
        for spec in year_specs:
            set_status(pan, spec["ay_label"], "\u2705 26AS Downloaded")
        return {"txt_paths": {SPEC_AY["ay_label"]: str(txt_path)}}

    async def request_ais(page, pan, dob, year_specs, out_for_year, log,
                          set_status, filing_scope="all", is_running=None):
        order.append("request_ais")
        return {
            "ais_statuses": {
                SPEC_AY["ay_label"]: "downloaded",
                "Queued Label": "requested",
                "Skipped Label": "skipped",
                "Failed Label": "error",
            }
        }

    path_rows = []
    status_rows = []
    started_rows = []
    finished_rows = []
    hooks, logs, calls, page, vault, log_store, browser = _phase1_batch_hooks(
        handlers={
            "filed_returns": filed_returns,
            "26as": handle_26as,
            "request_ais": request_ais,
        },
        on_target_started=lambda t: started_rows.append(t.get("id")),
        on_target_path=lambda t, pan, yl, path: path_rows.append(
            (t.get("id"), pan, yl, path)),
        on_target_status=lambda t, pan, yl, text, dt: status_rows.append(
            (t.get("id"), pan, yl, text, dt)),
        on_target_finished=lambda t, pan, yl: finished_rows.append(
            (t.get("id"), pan, yl)),
    )

    result = asyncio.run(run_batch(
        [target], [SPEC_AY, SPEC_TY], str(root),
        {"request_ais", "filed_returns", "26as"}, hooks))

    assert order == ["filed_returns", "26as", "request_ais"]
    assert seen[0]["page"] is page
    assert seen[0]["pan"] == CLIENT_PAN
    assert seen[0]["dob"] == CLIENT_DOB
    assert seen[0]["year_specs"] == [SPEC_AY, SPEC_TY]
    assert seen[0]["filing_scope"] == "all"
    assert callable(seen[0]["is_running"]) and seen[0]["is_running"]() is True
    assert seen[0]["out_for_year"]("AY", "2025-26") == os.path.join(
        str(root), f"{CLIENT_PAN}-Sample Client", "AY_2025_26")
    assert seen[0]["out_for_year"]("TY", "2026-27") == os.path.join(
        str(root), f"{CLIENT_PAN}-Sample Client", "TY_2026_27")

    assert calls["portal_login"] == [{"target": target, "args": ()}]
    assert len(calls["login_itd"]) == 1
    login = calls["login_itd"][0]
    assert login["user"] == "portal-user"
    assert login["password"] == "portal-pass"
    assert login["context"] is browser.context
    assert callable(login["is_running"])
    assert len(calls["logout_itd"]) == 1
    assert calls["logout_itd"][0]["page"] is page

    expected_paths = [
        ("client-1", CLIENT_PAN, SPEC_AY["ay_label"], os.path.join(
            str(root), f"{CLIENT_PAN}-Sample Client", "AY_2025_26")),
        ("client-1", CLIENT_PAN, SPEC_TY["ay_label"], os.path.join(
            str(root), f"{CLIENT_PAN}-Sample Client", "TY_2026_27")),
    ]
    assert path_rows == expected_paths
    assert started_rows == ["client-1"]
    assert finished_rows == [
        ("client-1", CLIENT_PAN, SPEC_AY["ay_label"]),
        ("client-1", CLIENT_PAN, SPEC_TY["ay_label"]),
    ]

    assert vault.return_statuses == [{
        "pan": CLIENT_PAN,
        "ay_label": "2025-26",
        "status": "Processed",
        "status_date": "01-05-2026",
        "filing_date": "01-01-2026",
        "ack_no": "ACK123",
        "filed": True,
        "section": "139(1)",
        "revised": False,
        "revised_section": "",
        "rectified": False,
        "e_verified": True,
        "processed": True,
        "refund_status": "",
        "everify_pending": False,
    }]
    assert vault.downloads == [
        {
            "pan": CLIENT_PAN,
            "ay_label": SPEC_AY["ay_label"],
            "doc_type": "filed_returns",
            "status": "\u2705 Filed Returns Downloaded",
            "path": os.path.join(str(root), f"{CLIENT_PAN}-Sample Client",
                                 "AY_2025_26"),
        },
        {
            "pan": CLIENT_PAN,
            "ay_label": SPEC_AY["ay_label"],
            "doc_type": "26as",
            "status": "\u2705 26AS Downloaded",
            "path": os.path.join(str(root), f"{CLIENT_PAN}-Sample Client",
                                 "AY_2025_26"),
        },
        {
            "pan": CLIENT_PAN,
            "ay_label": SPEC_TY["ay_label"],
            "doc_type": "26as",
            "status": "\u2705 26AS Downloaded",
            "path": os.path.join(str(root), f"{CLIENT_PAN}-Sample Client",
                                 "TY_2026_27"),
        },
    ]
    assert log_store.records == [
        (CLIENT_PAN, SPEC_AY["ay_label"], "\u2705 26AS Downloaded"),
        (CLIENT_PAN, SPEC_TY["ay_label"], "\u2705 26AS Downloaded"),
    ]
    assert result.batch_26as_txts == [(CLIENT_PAN, str(txt_path))]
    assert result.ais_results == {
        (CLIENT_PAN, SPEC_AY["ay_label"]): "instant",
        (CLIENT_PAN, "Queued Label"): "queued",
        (CLIENT_PAN, "Skipped Label"): "skipped",
        (CLIENT_PAN, "Failed Label"): "failed",
    }
    assert result.last_errors == {}
    assert any(row[3] == "\u2705 26AS Downloaded"
               for row in status_rows)
    assert browser.closed is True
    assert logs[-1] == "[System] Batch finished."


def test_phase1_run_batch_tds_only_login_and_target_aware_callbacks(tmp_path):
    root = tmp_path / "downloads"
    targets = [
        {
            "id": "gst-1",
            "pan": "",
            "name": "Sample Client",
            "gst_username": "gstuser01",
            "password": CLIENT_PASSWORD,
        },
        {
            "id": "gst-2",
            "pan": "",
            "name": "Sample Client Two",
            "gst_username": "gstuser02",
            "password": CLIENT_PASSWORD,
        },
    ]
    handler_pans = []

    async def tds_handler(page, pan, dob, year_specs, out_for_year, log,
                          set_status, filing_scope="all", is_running=None):
        handler_pans.append(pan)
        set_status(pan, SPEC_AY["ay_label"],
                   "\u2705 TDS Challans Downloaded")
        return {}

    started_rows = []
    finished_rows = []
    status_rows = []
    path_rows = []
    pan_status_rows = []
    pan_path_rows = []
    hooks, logs, calls, page, vault, log_store, browser = _phase1_batch_hooks(
        handlers={"tds_challans": tds_handler},
        on_target_started=lambda t: started_rows.append(t["id"]),
        on_target_finished=lambda t, pan, yl: finished_rows.append(
            (t["id"], pan, yl)),
        on_target_status=lambda t, pan, yl, text, dt: status_rows.append(
            (t["id"], pan, yl, text, dt)),
        on_target_path=lambda t, pan, yl, path: path_rows.append(
            (t["id"], path)),
        on_status=lambda *args: pan_status_rows.append(args),
        on_client_path=lambda *args: pan_path_rows.append(args),
    )

    result = asyncio.run(run_batch(
        targets, [SPEC_AY], str(root), {"tds_challans"}, hooks))

    assert calls["portal_login"] == [
        {"target": targets[0], "args": ("tds",)},
        {"target": targets[1], "args": ("tds",)},
    ]
    assert handler_pans == ["", ""]
    assert len(calls["login_itd"]) == 2
    assert started_rows == ["gst-1", "gst-2"]
    assert finished_rows == [
        ("gst-1", "", SPEC_AY["ay_label"]),
        ("gst-2", "", SPEC_AY["ay_label"]),
    ]
    assert {row[0] for row in status_rows} == {"gst-1", "gst-2"}
    terminal_rows = [row for row in status_rows
                     if row[3] == "\u2705 TDS Challans Downloaded"]
    assert terminal_rows == [
        ("gst-1", "", SPEC_AY["ay_label"],
         "\u2705 TDS Challans Downloaded", "tds_challans"),
        ("gst-2", "", SPEC_AY["ay_label"],
         "\u2705 TDS Challans Downloaded", "tds_challans"),
    ]
    assert path_rows == [
        ("gst-1", os.path.join(str(root), "-Sample Client", "AY_2025_26")),
        ("gst-2", os.path.join(str(root), "-Sample Client Two", "AY_2025_26")),
    ]
    assert pan_status_rows == []
    assert pan_path_rows == []
    assert len(vault.downloads) == 2
    assert all(d["pan"] == "" and d["doc_type"] == "tds_challans"
               for d in vault.downloads)
    assert log_store.records == [
        ("", SPEC_AY["ay_label"], "\u2705 TDS Challans Downloaded"),
        ("", SPEC_AY["ay_label"], "\u2705 TDS Challans Downloaded"),
    ]
    assert result.ais_results == {}
    assert browser.closed is True
    assert logs[-1] == "[System] Batch finished."


def test_phase1_tds_run_without_itd_login_reports_clear_error(tmp_path):
    root = tmp_path / "downloads"
    target = {
        "id": "tds-1",
        "pan": "ABCD12345E",
        "name": "Sample Deductor",
        "password": CLIENT_PASSWORD,
        "tds_username": "",
        "tds_password": "",
    }
    handler_called = []

    async def tds_handler(*args, **kwargs):
        handler_called.append(True)
        return {}

    hooks, logs, calls, page, vault, log_store, browser = _phase1_batch_hooks(
        handlers={"tds_challans": tds_handler},
        portal_login=lambda target, *rest: ("", ""),
    )
    result = asyncio.run(run_batch(
        [target], [SPEC_AY], str(root), {"tds_challans"}, hooks))

    assert calls["login_itd"] == []
    assert handler_called == []
    joined = "\n".join(logs)
    assert "No TDS ITD login is saved for this client" in joined
    assert CLIENT_PASSWORD not in joined
    assert any(
        "No TDS ITD login is saved for this client" in err
        for err in result.last_errors.values()
    )


def test_phase1_run_batch_gst_only_uses_gst_login_and_client_folder(tmp_path):
    root = tmp_path / "downloads"
    target = {
        "id": "gst-1",
        "pan": "",
        "name": "Sample Client",
        "gst_username": "gstuser01",
        "gst_password": "testpass",
    }
    login_calls = []
    logout_calls = []
    seen = {}

    async def login_gst(target_arg, context, log_cb, is_running=None):
        login_calls.append(target_arg["id"])
        return object()

    async def logout_gst(page, log_cb):
        logout_calls.append(True)

    async def gst_handler(page, pan, dob, year_specs, out_for_year, log,
                          set_status, filing_scope="all", is_running=None,
                          client_dir=None):
        seen["pan"] = pan
        seen["client_dir"] = client_dir
        seen["out"] = out_for_year("AY", "2025-26")
        set_status(pan, SPEC_AY["ay_label"],
                   "\u2705 GST Proceedings Downloaded")
        return {"saved": []}

    hooks, logs, calls, _page, vault, log_store, _browser = _phase1_batch_hooks(
        handlers={"gst_proceedings": gst_handler},
        login_gst=login_gst,
        logout_gst=logout_gst,
    )

    result = asyncio.run(run_batch(
        [target], [SPEC_AY], str(root), {"gst_proceedings"}, hooks))

    expected_dir = os.path.join(str(root), "GSTUSER01-Sample Client")
    assert login_calls == ["gst-1"]
    assert logout_calls == [True]
    assert calls["login_itd"] == []
    assert calls["portal_login"] == []
    assert seen["pan"] == ""
    assert seen["client_dir"] == expected_dir
    assert seen["out"] == os.path.join(expected_dir, "AY_2025_26")
    assert result.ais_results == {}
    assert result.last_errors == {}
    assert any(
        "GST Proceedings Downloaded" in row["status"]
        for row in vault.downloads
    )
    assert len(vault.downloads) == 1
    assert vault.downloads[0]["doc_type"] == "gst_proceedings"
    assert log_store.records
    assert logs[-1] == "[System] Batch finished."


def test_phase1_run_batch_skip_current_skips_handler_and_logs_out(tmp_path):
    root = tmp_path / "downloads"
    target = {
        "id": "client-1",
        "pan": CLIENT_PAN,
        "name": "Sample Client",
        "dob": CLIENT_DOB,
        "password": CLIENT_PASSWORD,
    }
    handler_called = []

    async def handler(page, pan, dob, year_specs, out_for_year, log,
                      set_status, filing_scope="all", is_running=None):
        handler_called.append(True)
        return {}

    status_rows = []
    finished_rows = []
    hooks, logs, calls, page, vault, log_store, browser = _phase1_batch_hooks(
        handlers={"26as": handler},
        skip_current=lambda: True,
        on_target_status=lambda t, pan, yl, text, dt: status_rows.append(
            (pan, yl, text, dt)),
        on_target_finished=lambda t, pan, yl: finished_rows.append(
            (pan, yl)),
    )

    result = asyncio.run(run_batch(
        [target], [SPEC_AY], str(root), {"26as"}, hooks))

    assert handler_called == []
    assert (CLIENT_PAN, SPEC_AY["ay_label"], "\u2b1c Skipped", None) in status_rows
    assert finished_rows == [(CLIENT_PAN, SPEC_AY["ay_label"])]
    assert vault.downloads == []
    assert log_store.records == []
    assert len(calls["logout_itd"]) == 1
    assert calls["logout_itd"][0]["page"] is page
    assert any("[Skip]" in line for line in logs)
    assert result.ais_results == {}
    assert result.last_errors == {}
    assert browser.closed is True


def test_phase1_run_batch_permanent_error_reports_friendly_status(tmp_path):
    root = tmp_path / "downloads"
    target = {
        "id": "client-1",
        "pan": CLIENT_PAN,
        "name": "Sample Client",
        "dob": CLIENT_DOB,
        "password": CLIENT_PASSWORD,
    }
    handler_calls = []

    async def failing_handler(page, pan, dob, year_specs, out_for_year, log,
                              set_status, filing_scope="all", is_running=None):
        handler_calls.append(True)
        raise RuntimeError("portal page changed")

    status_rows = []
    hooks, logs, calls, page, vault, log_store, browser = _phase1_batch_hooks(
        handlers={"26as": failing_handler},
        friendly_error=lambda exc: "Portal rejected the request",
        on_target_status=lambda t, pan, yl, text, dt: status_rows.append(
            (pan, yl, text, dt)),
    )

    result = asyncio.run(run_batch(
        [target], [SPEC_AY, SPEC_TY], str(root), {"26as"}, hooks))

    assert handler_calls == [True]
    assert not is_transient_error("portal page changed")
    for spec in (SPEC_AY, SPEC_TY):
        key = (CLIENT_PAN, spec["ay_label"])
        assert result.ais_results[key] == "failed"
        assert result.last_errors[key] == "portal page changed"
        assert (CLIENT_PAN, spec["ay_label"],
                "\u274c Failed \u2014 Portal rejected the request",
                None) in status_rows
    assert vault.downloads == []
    assert log_store.records == [
        (CLIENT_PAN, SPEC_AY["ay_label"],
         "\u274c Failed \u2014 Portal rejected the request"),
        (CLIENT_PAN, SPEC_TY["ay_label"],
         "\u274c Failed \u2014 Portal rejected the request"),
    ]
    assert len(calls["logout_itd"]) == 1
    assert calls["logout_itd"][0]["page"] is page
    assert not any("[Retry]" in line for line in logs)
    assert browser.closed is True


def test_phase1_run_batch_transient_error_retries_once_and_succeeds(tmp_path):
    root = tmp_path / "downloads"
    txt_path = tmp_path / "retry-26as.txt"
    target = {
        "id": "client-1",
        "pan": CLIENT_PAN,
        "name": "Sample Client",
        "dob": CLIENT_DOB,
        "password": CLIENT_PASSWORD,
    }
    attempts = []
    status_rows = []

    async def flaky_handler(page, pan, dob, year_specs, out_for_year, log,
                            set_status, filing_scope="all", is_running=None):
        attempts.append(True)
        if len(attempts) == 1:
            raise RuntimeError("Page timeout while loading")
        set_status(pan, SPEC_AY["ay_label"], "\u2705 26AS Downloaded")
        return {"txt_paths": {SPEC_AY["ay_label"]: str(txt_path)}}

    hooks, logs, calls, page, vault, log_store, browser = _phase1_batch_hooks(
        handlers={"26as": flaky_handler},
        on_target_status=lambda t, pan, yl, text, dt: status_rows.append(
            (pan, yl, text, dt)),
    )

    result = asyncio.run(run_batch(
        [target], [SPEC_AY], str(root), {"26as"}, hooks))

    assert is_transient_error("Page timeout while loading")
    assert len(attempts) == 2
    assert len(calls["login_itd"]) == 2
    assert calls["login_itd"][0]["user"] == "portal-user"
    assert calls["login_itd"][0]["password"] == "portal-pass"
    assert calls["login_itd"][1]["user"] == CLIENT_PAN
    assert calls["login_itd"][1]["password"] == CLIENT_PASSWORD
    queued_text = (
        "\U0001f550 Queued for retry \u2014 "
        "Friendly: Page timeout while loading")
    assert (CLIENT_PAN, SPEC_AY["ay_label"], queued_text, None) in status_rows
    assert (CLIENT_PAN, SPEC_AY["ay_label"],
            "\u2705 26AS Downloaded", "26as") in status_rows
    assert result.batch_26as_txts == [(CLIENT_PAN, str(txt_path))]
    assert result.last_errors == {}
    assert result.ais_results == {}
    assert vault.downloads == [{
        "pan": CLIENT_PAN,
        "ay_label": SPEC_AY["ay_label"],
        "doc_type": "26as",
        "status": "\u2705 26AS Downloaded",
        "path": os.path.join(str(root), f"{CLIENT_PAN}-Sample Client",
                             "AY_2025_26"),
    }]
    assert log_store.records == [
        (CLIENT_PAN, SPEC_AY["ay_label"], queued_text),
        (CLIENT_PAN, SPEC_AY["ay_label"], "\u2705 26AS Downloaded"),
    ]
    assert len(calls["logout_itd"]) == 2
    assert any("[Retry] Transient error detected" in line for line in logs)
    assert any("[Retry] Retrying 1 client(s)" in line for line in logs)
    assert browser.closed is True


def test_phase1_run_batch_stop_aborts_remaining_clients_and_closes_browser(tmp_path):
    root = tmp_path / "downloads"
    targets = [
        {
            "id": "client-1",
            "pan": CLIENT_PAN,
            "name": "Sample Client",
            "dob": CLIENT_DOB,
            "password": CLIENT_PASSWORD,
        },
        {
            "id": "client-2",
            "pan": CLIENT_PAN[:-1] + "G",
            "name": "Sample Client Two",
            "dob": CLIENT_DOB,
            "password": CLIENT_PASSWORD,
        },
    ]
    running = {"value": True}
    order = []
    started_rows = []
    finished_rows = []

    async def filed_returns(page, pan, dob, year_specs, out_for_year, log,
                            set_status, filing_scope="all", is_running=None):
        order.append("filed_returns")
        running["value"] = False
        return {}

    async def handle_26as(page, pan, dob, year_specs, out_for_year, log,
                          set_status, filing_scope="all", is_running=None):
        order.append("26as")
        return {}

    hooks, logs, calls, page, vault, log_store, browser = _phase1_batch_hooks(
        handlers={"filed_returns": filed_returns, "26as": handle_26as},
        is_running=lambda: running["value"],
        on_target_started=lambda t: started_rows.append(t["id"]),
        on_target_finished=lambda t, pan, yl: finished_rows.append(
            (t["id"], pan, yl)),
    )

    result = asyncio.run(run_batch(
        targets, [SPEC_AY], str(root), {"filed_returns", "26as"}, hooks))

    assert order == ["filed_returns"]
    assert len(calls["login_itd"]) == 1
    assert started_rows == ["client-1"]
    assert finished_rows == [("client-1", CLIENT_PAN, SPEC_AY["ay_label"])]
    assert calls["logout_itd"] == []
    assert any("[System] Aborted." in line for line in logs)
    assert result.ais_results == {}
    assert result.last_errors == {}
    assert browser.closed is True
    assert logs[-1] == "[System] Batch finished."
    assert mask_pan(CLIENT_PAN) == "AABXXXXXXX"
