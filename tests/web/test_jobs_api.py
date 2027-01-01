# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the Phase 1 jobs API and SSE events (F-74)."""

from __future__ import annotations

import json
import threading
import time

from automation.batch_handlers import DOC_TYPE_LABELS, HANDLERS
from config import _app_dir, _bundled_dir, _default_download_dir
from core.automation_gate import AUTOMATION_GATE
from core.jobs import JobQueue
from core.years import ay_json_path, load_ay_list
from server.auth import ensure_access_token

REQUEST_HEADERS = {"X-Requested-With": "AayDocCapioWeb"}
TERMINAL = ("completed", "stopped", "failed")


def _add_sample_client(vault):
    return vault.add_update_assessee(
        name="Sample Client",
        pan="AABCP1234F",
        dob="01-01-1990",
        password="testpass",
        enable_income_tax=True,
        enable_gst=False,
        enable_tds=False,
    )


def _attach_queue(ctx, runner):
    queue = JobQueue(runner=runner, persist=False)
    ctx.jobs = queue
    return queue


def _wait_for(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def _wait_terminal(client, job_id, timeout=5.0):
    seen = {}

    def _done():
        res = client.get(f"/api/jobs/{job_id}")
        if res.status_code != 200:
            return False
        seen["job"] = res.json()["job"]
        return seen["job"]["status"] in TERMINAL

    assert _wait_for(_done, timeout=timeout), seen
    return seen["job"]


def _quick_runner(*, delay=0.0, started=None):
    def runner(queue, job_id):
        job = queue.get(job_id)
        rows = job["rows"] if job else []
        if started is not None:
            started.set()
        queue.add_log(job_id, "Runner started.")
        if delay:
            time.sleep(delay)
        for row in rows:
            queue.add_log(
                job_id, f"Working on {row['client_id']} {row['year_label']}")
            queue.set_row_status(
                job_id, row["client_id"], row["year_label"], "Finished",
                terminal=True)
        queue.add_log(job_id, "Runner done.")

    return runner


def _controlled_runner(*, started, release, cancelled=None):
    def runner(queue, job_id):
        job = queue.get(job_id)
        rows = job["rows"] if job else []
        queue.add_log(job_id, "Runner started.")
        started.set()
        while not release.wait(0.02):
            if queue.is_cancelled(job_id):
                if cancelled is not None:
                    cancelled.set()
                queue.add_log(job_id, "Saw cancellation.")
                return
        for row in rows:
            queue.set_row_status(
                job_id, row["client_id"], row["year_label"], "Finished",
                terminal=True)
        queue.add_log(job_id, "Runner done.")

    return runner


def _parse_sse(lines):
    """Parse SSE lines, ignoring comment/keep-alive lines and blank frames."""
    frames = []
    data_lines = []

    def flush():
        if data_lines:
            frames.append(json.loads("\n".join(data_lines)))
            data_lines.clear()

    for line in lines:
        if line.startswith(":"):
            continue  # comment / keep-alive
        if line == "":
            flush()
            continue
        if line.startswith("data:"):
            data_lines.append(line[5:].lstrip())
    flush()
    return frames


def _stream_frames(client, job_id, *, headers=None, params=None):
    url = f"/api/jobs/{job_id}/events"
    with client.stream("GET", url, headers=headers, params=params) as res:
        assert res.status_code == 200
        assert res.headers["content-type"].startswith("text/event-stream")
        lines = list(res.iter_lines())
    return lines, _parse_sse(lines)


def _valid_headers_for_years():
    entries = load_ay_list(ay_json_path(_app_dir(), _bundled_dir()))
    return [e["label"] for e in entries if e.get("enabled", True) and e.get("label")]


def test_jobs_options_shape_and_gate_state(build_client, vault):
    vault.update_setting("download_root_dir", "D:/synthetic-downloads")
    client, ctx = build_client()

    try:
        res = client.get("/api/jobs/options")
        assert res.status_code == 200
        data = res.json()

        expected_years = _valid_headers_for_years()
        assert data["years"] == expected_years
        assert data["years"]
        assert all(isinstance(y, str) and y for y in data["years"])

        doc_ids = [d["id"] for d in data["doc_types"]]
        assert set(doc_ids) == set(HANDLERS)
        assert all(d["label"] == DOC_TYPE_LABELS[d["id"]] for d in data["doc_types"])
        assert data["doc_types"][0]["id"] == "26as"

        assert data["output_dir"] == "D:/synthetic-downloads"
        assert data["gate_busy"] is False
        assert data["gate_message"] == ""

        token = AUTOMATION_GATE.try_acquire("desktop", label="desktop batch")
        assert token is not None
        try:
            busy = client.get("/api/jobs/options").json()
            assert busy["gate_busy"] is True
            assert "already running" in busy["gate_message"]
            assert "desktop batch" in busy["gate_message"]
        finally:
            AUTOMATION_GATE.release(token)

        after = client.get("/api/jobs/options").json()
        assert after["gate_busy"] is False
        assert after["gate_message"] == ""

        # Default output dir when no vault setting is present.
        vault.update_setting("download_root_dir", "")
        default_opts = client.get("/api/jobs/options").json()
        assert default_opts["output_dir"] == _default_download_dir()
    finally:
        jobs = getattr(ctx, "jobs", None)
        if jobs is not None:
            jobs.shutdown()


def test_create_job_validation_and_response(build_client, vault):
    client_id = _add_sample_client(vault)
    client, ctx = build_client()
    queue = _attach_queue(ctx, _quick_runner())
    years = _valid_headers_for_years()
    assert len(years) >= 2
    try:
        # Missing CSRF header.
        missing_csrf = client.post(
            "/api/jobs",
            json={"client_ids": [client_id], "years": [years[0]], "doc_types": ["26as"]},
        )
        assert missing_csrf.status_code == 400
        assert missing_csrf.json()["detail"] == "Missing or invalid request header."

        # Empty lists -> plain detail.
        empty = client.post(
            "/api/jobs",
            json={"client_ids": [], "years": [years[0]], "doc_types": ["26as"]},
            headers=REQUEST_HEADERS,
        )
        assert empty.status_code == 400
        assert empty.json()["detail"] == "Select at least one client."
        assert isinstance(empty.json()["detail"], str)

        no_years = client.post(
            "/api/jobs",
            json={"client_ids": [client_id], "years": [], "doc_types": ["26as"]},
            headers=REQUEST_HEADERS,
        )
        assert no_years.status_code == 400
        assert no_years.json()["detail"] == "Select at least one year."

        no_docs = client.post(
            "/api/jobs",
            json={"client_ids": [client_id], "years": [years[0]], "doc_types": []},
            headers=REQUEST_HEADERS,
        )
        assert no_docs.status_code == 400
        assert no_docs.json()["detail"] == "Select at least one document type."

        # Unknown client / year / doc type.
        bad_client = client.post(
            "/api/jobs",
            json={"client_ids": ["unknown-id"], "years": [years[0]], "doc_types": ["26as"]},
            headers=REQUEST_HEADERS,
        )
        assert bad_client.status_code == 400
        assert "client" in bad_client.json()["detail"].lower()

        bad_year = client.post(
            "/api/jobs",
            json={"client_ids": [client_id], "years": ["AY 1999-00"], "doc_types": ["26as"]},
            headers=REQUEST_HEADERS,
        )
        assert bad_year.status_code == 400
        assert "year" in bad_year.json()["detail"].lower()

        bad_doc = client.post(
            "/api/jobs",
            json={"client_ids": [client_id], "years": [years[0]], "doc_types": ["not_a_doc"]},
            headers=REQUEST_HEADERS,
        )
        assert bad_doc.status_code == 400
        assert "document" in bad_doc.json()["detail"].lower()

        # Valid request.
        two_years = years[:2]
        res = client.post(
            "/api/jobs",
            json={"client_ids": [client_id], "years": two_years, "doc_types": ["26as"]},
            headers=REQUEST_HEADERS,
        )
        assert res.status_code == 201
        job = res.json()["job"]
        assert job["status"] == "queued"
        assert job["kind"] == "download"
        assert job["year_labels"] == two_years
        assert [d["id"] for d in job["doc_types"]] == ["26as"]
        assert len(job["rows"]) == len(two_years)
        row_pairs = {(r["client_id"], r["year_label"]) for r in job["rows"]}
        assert row_pairs == {(client_id, y) for y in two_years}
        assert all(r["status"] == "Waiting" for r in job["rows"])
        assert all(r["terminal"] is False for r in job["rows"])
        assert all(r["name"] == "Sample Client" for r in job["rows"])
        assert all(r["pan_masked"] == "AABXXXXXXX" for r in job["rows"])

        body = res.text
        assert "AABCP1234F" not in body
        assert "testpass" not in body
        assert "01-01-1990" not in body
        assert "password" not in body.lower()

        _wait_terminal(client, job["id"])
    finally:
        queue.shutdown()


def test_create_job_checks_gst_tds_credentials_and_mixing(build_client, vault):
    it_id = _add_sample_client(vault)
    gst_id = vault.add_update_assessee(
        name="Sample GST Client",
        pan="",
        dob="",
        password="",
        gst_username="GSTLOGIN01",
        gst_password="testpass",
        enable_income_tax=False,
        enable_gst=True,
        enable_tds=False,
    )
    tds_id = vault.add_update_assessee(
        name="Sample TDS Client",
        pan="AABCT9012H",
        dob="",
        password="",
        tds_username="ABCD12345E",
        tds_password="testpass",
        enable_income_tax=False,
        enable_gst=False,
        enable_tds=True,
    )
    client, ctx = build_client()
    queue = _attach_queue(ctx, _quick_runner())
    years = _valid_headers_for_years()[:1]
    try:
        mixed = client.post(
            "/api/jobs",
            json={"client_ids": [it_id], "years": years,
                  "doc_types": ["gst_proceedings", "26as"]},
            headers=REQUEST_HEADERS,
        )
        assert mixed.status_code == 400
        assert "separate job" in mixed.json()["detail"]

        gst_bad = client.post(
            "/api/jobs",
            json={"client_ids": [it_id], "years": years,
                  "doc_types": ["gst_proceedings"]},
            headers=REQUEST_HEADERS,
        )
        assert gst_bad.status_code == 400
        assert "GST credentials" in gst_bad.json()["detail"]

        gst_ok = client.post(
            "/api/jobs",
            json={"client_ids": [gst_id], "years": years,
                  "doc_types": ["gst_proceedings"]},
            headers=REQUEST_HEADERS,
        )
        assert gst_ok.status_code == 201
        _wait_terminal(client, gst_ok.json()["job"]["id"])

        tds_bad = client.post(
            "/api/jobs",
            json={"client_ids": [it_id], "years": years,
                  "doc_types": ["tds_challans"]},
            headers=REQUEST_HEADERS,
        )
        assert tds_bad.status_code == 400
        assert "TDS credentials" in tds_bad.json()["detail"]

        tds_ok = client.post(
            "/api/jobs",
            json={"client_ids": [tds_id], "years": years,
                  "doc_types": ["tds_challans"]},
            headers=REQUEST_HEADERS,
        )
        assert tds_ok.status_code == 201
        _wait_terminal(client, tds_ok.json()["job"]["id"])
    finally:
        queue.shutdown()


def test_create_job_rows_per_client_year_with_two_clients(build_client, vault):
    first_id = _add_sample_client(vault)
    second_id = vault.add_update_assessee(
        name="Sample Client Two",
        pan="AABCP5678F",
        dob="01-01-1990",
        password="testpass",
        enable_income_tax=True,
        enable_gst=False,
        enable_tds=False,
    )
    assert second_id != first_id
    client, ctx = build_client()
    queue = _attach_queue(ctx, _quick_runner())
    years = _valid_headers_for_years()[:2]
    try:
        res = client.post(
            "/api/jobs",
            json={
                "client_ids": [first_id, second_id],
                "years": years,
                "doc_types": ["26as", "ais_tis"],
            },
            headers=REQUEST_HEADERS,
        )
        assert res.status_code == 201
        job = res.json()["job"]
        assert len(job["rows"]) == 4
        assert job["client_count"] == 2
        assert job["progress"] == {"done": 0, "total": 4, "percent": 0}
        assert "AABCP1234F" not in res.text
        assert "AABCP5678F" not in res.text
        assert "testpass" not in res.text
        _wait_terminal(client, job["id"])
    finally:
        queue.shutdown()


def test_queue_execution_detail_list_and_overview(build_client, vault):
    client_id = _add_sample_client(vault)
    client, ctx = build_client()
    started = threading.Event()
    release = threading.Event()
    queue = _attach_queue(
        ctx, _controlled_runner(started=started, release=release))
    years = _valid_headers_for_years()[:2]
    try:
        res = client.post(
            "/api/jobs",
            json={"client_ids": [client_id], "years": years, "doc_types": ["26as"]},
            headers=REQUEST_HEADERS,
        )
        assert res.status_code == 201
        job_id = res.json()["job"]["id"]
        assert started.wait(5.0), "fake runner never started"

        running = client.get(f"/api/jobs/{job_id}").json()["job"]
        assert running["status"] == "running"
        assert running["can_stop"] is True
        assert running["started_at"] is not None
        assert running["logs"]
        assert any("Runner started." in entry["line"] for entry in running["logs"])
        assert running["progress"]["percent"] == 0

        # Queue a second job while the first is running.
        second = client.post(
            "/api/jobs",
            json={"client_ids": [client_id], "years": [years[0]], "doc_types": ["26as"]},
            headers=REQUEST_HEADERS,
        )
        assert second.status_code == 201
        second_id = second.json()["job"]["id"]

        def _queued_second():
            return client.get(f"/api/jobs/{second_id}").json()["job"]["status"] == "queued"

        assert _wait_for(_queued_second)

        overview = client.get("/api/overview").json()
        assert overview["active_jobs"] == 1
        assert overview["queued_jobs"] == 1
        assert [j["id"] for j in overview["recent_jobs"]][:1] == [second_id]
        assert "AABCP1234F" not in json.dumps(overview)
        assert "testpass" not in json.dumps(overview)
        assert "01-01-1990" not in json.dumps(overview)

        release.set()
        done = _wait_terminal(client, job_id)
        assert done["status"] == "completed"
        assert done["can_stop"] is False
        assert done["finished_at"] is not None
        assert done["progress"] == {"done": 2, "total": 2, "percent": 100}
        assert all(row["terminal"] for row in done["rows"])
        assert all(row["status"] == "Finished" for row in done["rows"])
        log_lines = [entry["line"] for entry in done["logs"]]
        assert "Runner started." in log_lines
        assert "Runner done." in log_lines
        assert [entry["seq"] for entry in done["logs"]] == sorted(
            entry["seq"] for entry in done["logs"])

        # The second job also completes once the worker is free.
        second_done = _wait_terminal(client, second_id)
        assert second_done["status"] == "completed"

        listed = client.get("/api/jobs?limit=10").json()["jobs"]
        assert [j["id"] for j in listed] == [second_id, job_id]
        assert all(j["status"] == "completed" for j in listed)
        listed_text = json.dumps(listed)
        assert "AABCP1234F" not in listed_text
        assert "testpass" not in listed_text
        assert "01-01-1990" not in listed_text

        limited = client.get("/api/jobs?limit=1").json()["jobs"]
        assert [j["id"] for j in limited] == [second_id]

        overview_after = client.get("/api/overview").json()
        assert overview_after["active_jobs"] == 0
        assert overview_after["queued_jobs"] == 0
        assert overview_after["recent_jobs"][0]["id"] == second_id
    finally:
        release.set()
        queue.shutdown()


def test_stop_queued_job(build_client, vault):
    client_id = _add_sample_client(vault)
    client, ctx = build_client()
    queue = _attach_queue(ctx, _controlled_runner(
        started=threading.Event(), release=threading.Event()))
    years = _valid_headers_for_years()[:1]
    token = AUTOMATION_GATE.try_acquire("desktop", label="desktop batch")
    assert token is not None
    try:
        res = client.post(
            "/api/jobs",
            json={"client_ids": [client_id], "years": years, "doc_types": ["26as"]},
            headers=REQUEST_HEADERS,
        )
        assert res.status_code == 201
        job_id = res.json()["job"]["id"]
        assert res.json()["job"]["queue_position"] == 1

        queued = client.get(f"/api/jobs/{job_id}").json()["job"]
        assert queued["status"] == "queued"

        stopped = client.post(
            f"/api/jobs/{job_id}/stop", headers=REQUEST_HEADERS)
        assert stopped.status_code == 200
        job = stopped.json()["job"]
        assert job["status"] == "stopped"
        assert job["can_stop"] is False
        assert job["message"] == "Stopped before it started."
        assert job["finished_at"] is not None
    finally:
        AUTOMATION_GATE.release(token)
        queue.shutdown()


def test_stop_running_job_and_runner_observes_cancellation(build_client, vault):
    client_id = _add_sample_client(vault)
    client, ctx = build_client()
    started = threading.Event()
    release = threading.Event()
    cancelled = threading.Event()
    queue = _attach_queue(ctx, _controlled_runner(
        started=started, release=release, cancelled=cancelled))
    years = _valid_headers_for_years()[:1]
    try:
        res = client.post(
            "/api/jobs",
            json={"client_ids": [client_id], "years": years, "doc_types": ["26as"]},
            headers=REQUEST_HEADERS,
        )
        assert res.status_code == 201
        job_id = res.json()["job"]["id"]
        assert started.wait(5.0), "fake runner never started"

        running = client.get(f"/api/jobs/{job_id}").json()["job"]
        assert running["status"] == "running"

        stop_res = client.post(
            f"/api/jobs/{job_id}/stop", headers=REQUEST_HEADERS)
        assert stop_res.status_code == 200

        assert cancelled.wait(5.0), "runner never observed cancellation"
        done = _wait_terminal(client, job_id)
        assert done["status"] == "stopped"
        assert done["can_stop"] is False
        assert all(row["status"] == "Stopped" for row in done["rows"])

        # Stopping an already-terminal job is harmless.
        again = client.post(
            f"/api/jobs/{job_id}/stop", headers=REQUEST_HEADERS)
        assert again.status_code == 200
        assert again.json()["job"]["status"] == "stopped"

        # Stop unknown id -> 404.
        missing = client.post(
            "/api/jobs/does-not-exist/stop", headers=REQUEST_HEADERS)
        assert missing.status_code == 404
        assert missing.json()["detail"] == "Job not found."
    finally:
        release.set()
        queue.shutdown()


def test_sse_replay_since_snapshot_and_terminal_end(build_client, vault):
    client_id = _add_sample_client(vault)
    client, ctx = build_client()
    queue = _attach_queue(ctx, _quick_runner())
    years = _valid_headers_for_years()[:1]
    try:
        res = client.post(
            "/api/jobs",
            json={"client_ids": [client_id], "years": years, "doc_types": ["26as"]},
            headers=REQUEST_HEADERS,
        )
        assert res.status_code == 201
        job_id = res.json()["job"]["id"]
        done = _wait_terminal(client, job_id)
        assert done["status"] == "completed"

        # Fresh connection: snapshot with job and its logs, then ends.
        lines, frames = _stream_frames(client, job_id)
        assert frames, "fresh SSE stream produced no frames"
        first = frames[0]
        assert first["type"] == "snapshot"
        assert isinstance(first["seq"], (int, float))
        assert first["job"]["id"] == job_id
        assert first["job"]["status"] == "completed"
        assert isinstance(first["job"]["logs"], list)
        assert first["job"]["logs"]
        assert len(frames) == 1
        # Blank lines only separate frames; any comments start with ':'.
        assert all(line == "" or line.startswith(("data:", "id:", ":")) for line in lines)
        for frame in frames:
            assert frame["type"] in ("snapshot", "job", "log")
            assert isinstance(frame["seq"], int)

        # Replay via Last-Event-ID returns events with seq greater than given.
        _, replayed = _stream_frames(
            client, job_id, headers={"Last-Event-ID": "1"})
        assert replayed
        assert all(frame["seq"] > 1 for frame in replayed)
        assert all(frame["type"] in ("snapshot", "job", "log") for frame in replayed)
        assert [f["seq"] for f in replayed] == sorted(f["seq"] for f in replayed)
        assert all(f["type"] != "snapshot" for f in replayed)

        # ?since= works the same way.
        _, since_frames = _stream_frames(
            client, job_id, params={"since": "0"})
        assert since_frames
        assert all(frame["seq"] > 0 for frame in since_frames)
        assert any(frame["type"] == "log" for frame in since_frames)
        assert any(frame["type"] == "job" for frame in since_frames)

        # Replay from the final seq yields no events and ends.
        final_seq = done["seq"]
        last_lines, last_frames = _stream_frames(
            client, job_id, headers={"Last-Event-ID": str(final_seq)})
        assert last_frames == []
        assert last_lines == [] or all(line == "" for line in last_lines)

        # Sequential frames have strictly increasing seq where events are replayed.
        _, seq_frames = _stream_frames(client, job_id, params={"since": "1"})
        seqs = [frame["seq"] for frame in seq_frames]
        assert seqs == sorted(seqs)
        assert len(seqs) == len(set(seqs))

        # Bad Last-Event-ID falls back to a snapshot.
        _, bad_header_frames = _stream_frames(
            client, job_id, headers={"Last-Event-ID": "not-a-number"})
        assert bad_header_frames
        assert bad_header_frames[0]["type"] == "snapshot"

        # Unknown job -> 404.
        assert client.get("/api/jobs/missing/events").status_code == 404
    finally:
        queue.shutdown()


def test_sse_live_stream_quick_job_and_keepalive_parser():
    # Parser ignores keep-alive comment lines emitted by the stream.
    sample = [
        ": keep-alive",
        "",
        'data: {"type":"snapshot","seq":1,"job":{"id":"x"}}',
        "",
        ": keep-alive",
        "",
        'data: {"type":"log","seq":2,"job_id":"x","ts":"00:00:00","line":"hi"}',
        "",
    ]
    parsed = _parse_sse(sample)
    assert [p["type"] for p in parsed] == ["snapshot", "log"]
    assert all(isinstance(p["seq"], int) for p in parsed)


def test_sse_live_stream_quick_job(build_client, vault):
    client_id = _add_sample_client(vault)
    client, ctx = build_client()
    queue = _attach_queue(ctx, _quick_runner(delay=0.15))
    years = _valid_headers_for_years()[:1]
    try:
        res = client.post(
            "/api/jobs",
            json={"client_ids": [client_id], "years": years, "doc_types": ["26as"]},
            headers=REQUEST_HEADERS,
        )
        assert res.status_code == 201
        job_id = res.json()["job"]["id"]
        lines, frames = _stream_frames(client, job_id)
        assert frames, "live SSE stream produced no frames"
        assert frames[0]["type"] == "snapshot"
        assert all(frame["type"] in ("snapshot", "job", "log") for frame in frames)
        assert all(isinstance(frame["seq"], int) for frame in frames)
        assert all(frame["seq"] > 0 for frame in frames)
        assert any(frame["type"] == "log" for frame in frames)
        assert any(frame["type"] == "job" for frame in frames)
        for frame in frames:
            assert "job" in frame if frame["type"] in ("snapshot", "job") else True
        done = _wait_terminal(client, job_id)
        assert done["status"] == "completed"
    finally:
        queue.shutdown()


def test_jobs_endpoints_require_auth_in_token_mode(build_client, vault):
    client_id = _add_sample_client(vault)
    ensure_access_token(vault)
    client, ctx = build_client(auth_mode="token")
    queue = _attach_queue(ctx, _quick_runner())
    try:
        assert client.get("/api/jobs/options").status_code == 401
        assert client.get("/api/jobs").status_code == 401
        assert client.get("/api/jobs/does-not-exist").status_code == 401
        assert client.get("/api/jobs/does-not-exist/events").status_code == 401

        create = client.post(
            "/api/jobs",
            json={"client_ids": [client_id], "years": [], "doc_types": []},
            headers=REQUEST_HEADERS,
        )
        assert create.status_code == 401

        stop = client.post(
            "/api/jobs/does-not-exist/stop", headers=REQUEST_HEADERS)
        assert stop.status_code == 401
    finally:
        queue.shutdown()
