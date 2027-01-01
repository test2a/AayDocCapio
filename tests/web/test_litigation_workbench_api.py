# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the litigation workbench API additions (synthetic data only)."""

from __future__ import annotations

import json
from pathlib import Path

from server.auth import ensure_access_token

REQUEST_HEADERS = {"X-Requested-With": "AayDocCapioWeb"}

PAN = "AABCP1234F"
CLIENT = "Sample Client"


def _add_client(vault):
    return vault.add_update_assessee(
        name=CLIENT,
        pan=PAN,
        dob="01-01-1990",
        password="testpass",
        enable_income_tax=True,
        enable_gst=False,
        enable_tds=False,
    )


def _write_eproc(root: Path) -> None:
    proc = (
        root / f"{PAN}-{CLIENT}" / "AY_2025_26" / "e-Proceedings"
        / "01-Notice u s 143(2)"
    )
    notice = proc / "notice-01"
    notice.mkdir(parents=True)
    (notice / "notice_143_2_01012027.pdf").write_bytes(b"%PDF-1.4 sample")
    meta = {
        "proceeding": {
            "name": "Assessment u/s 143(2)",
            "ay": "2025-26",
            "status": "Open",
        },
        "downloaded_at": "01-Jan-2027 10:00:00",
        "notices": [
            {
                "index": 1,
                "ref_id": "SAMPLE-REF-1",
                "description": "Notice u/s 143(2) - production of accounts",
                "issued_on": "01-Jan-2027",
                "response_due": "31-Jan-2027",
                "responded": False,
                "section": "143(2)",
                "is_order": False,
                "files": ["notice-01/notice_143_2_01012027.pdf"],
                "response_files": [],
            }
        ],
    }
    (proc / "_meta.json").write_text(json.dumps(meta), encoding="utf-8")


def test_overview_exposes_unified_cases_events_and_kpis(build_client, vault, tmp_path):
    _add_client(vault)
    _write_eproc(tmp_path)
    vault.update_setting("download_root_dir", str(tmp_path))
    client, _ = build_client()

    res = client.get("/api/litigation")
    assert res.status_code == 200, res.text
    body = res.json()
    assert len(body["cases"]) == 1
    case = body["cases"][0]
    assert case["module"] == "it"
    assert case["uid"].startswith("it:")
    assert case["client_name"] == CLIENT
    assert case["client_pan"] == PAN
    assert case["case_type"] == "notice"
    assert case["issued"]
    assert case["due"]
    assert case["is_open"] is True
    assert case["module_label"] == "Income Tax"
    assert body["kpis"]["total"] == 1
    assert body["kpis"]["open"] == 1
    assert body["breakdown"]["module_counts"]["it"] == 1
    events = body["events"]
    assert any(item["kind"] == "reply_due" for item in events)
    for event in events:
        assert event["eid"]
        assert event["date"]
        assert "visible" in event
    assert str(tmp_path) not in res.text
    assert "testpass" not in res.text
    assert "01-01-1990" not in res.text


def test_case_state_actions_and_linking(build_client, vault, tmp_path):
    _add_client(vault)
    _write_eproc(tmp_path)
    vault.update_setting("download_root_dir", str(tmp_path))
    client, _ = build_client()
    case = client.get("/api/litigation").json()["cases"][0]
    uid = case["uid"]

    # Missing CSRF header rejected.
    assert (
        client.post("/api/litigation/cases/state", json={"case_uid": uid, "closed": True})
        .status_code
        == 400
    )
    # Unknown case rejected.
    assert (
        client.post(
            "/api/litigation/cases/state",
            json={"case_uid": "it:UNKNOWN", "closed": True},
            headers=REQUEST_HEADERS,
        ).status_code
        == 404
    )

    closed = client.post(
        "/api/litigation/cases/state",
        json={"case_uid": uid, "closed": True},
        headers=REQUEST_HEADERS,
    )
    assert closed.status_code == 200, closed.text
    assert closed.json()["closed"] is True
    refreshed = client.get("/api/litigation").json()
    assert refreshed["cases"][0]["closed"] is True
    assert refreshed["cases"][0]["is_open"] is False

    reopened = client.post(
        "/api/litigation/cases/state",
        json={"case_uid": uid, "closed": False},
        headers=REQUEST_HEADERS,
    )
    assert reopened.status_code == 200
    assert reopened.json()["closed"] is False

    # Ignore then unignore the case.
    ignored = client.post(
        "/api/litigation/cases/state",
        json={"case_uid": uid, "ignored": True},
        headers=REQUEST_HEADERS,
    )
    assert ignored.status_code == 200
    assert ignored.json()["ignored"] is True
    assert client.get("/api/litigation").json()["cases"][0]["ignored"] is True
    client.post(
        "/api/litigation/cases/state",
        json={"case_uid": uid, "ignored": False},
        headers=REQUEST_HEADERS,
    )

    # Link/unlink to a matter.
    matter = client.post(
        "/api/litigation/matters",
        json={"client_pan": PAN, "client_name": CLIENT, "title": "Sample Matter"},
        headers=REQUEST_HEADERS,
    ).json()["matter"]
    linked = client.post(
        "/api/litigation/cases/link",
        json={"case_uid": uid, "matter_id": matter["id"]},
        headers=REQUEST_HEADERS,
    )
    assert linked.status_code == 200
    assert linked.json()["matter_id"] == matter["id"]
    assert client.get("/api/litigation").json()["cases"][0]["matter_id"] == matter["id"]
    assert client.post(
        "/api/litigation/cases/link",
        json={"case_uid": uid, "matter_id": "missing-matter"},
        headers=REQUEST_HEADERS,
    ).status_code == 404


def test_mark_replied_and_ignore_event(build_client, vault, tmp_path):
    _add_client(vault)
    _write_eproc(tmp_path)
    vault.update_setting("download_root_dir", str(tmp_path))
    client, _ = build_client()
    body = client.get("/api/litigation").json()
    uid = body["cases"][0]["uid"]
    reply_event = next(item for item in body["events"] if item["kind"] == "reply_due")

    ignored = client.post(
        "/api/litigation/events/ignore",
        json={"event_uid": reply_event["eid"], "ignored": True},
        headers=REQUEST_HEADERS,
    )
    assert ignored.status_code == 200, ignored.text
    after_ignore = client.get("/api/litigation").json()
    assert all(
        item["visible"] is False
        for item in after_ignore["events"]
        if item["eid"] == reply_event["eid"]
    )

    # Unignore so the reply event is visible again.
    client.post(
        "/api/litigation/events/ignore",
        json={"event_uid": reply_event["eid"], "ignored": False},
        headers=REQUEST_HEADERS,
    )
    replied = client.post(
        "/api/litigation/cases/replied",
        json={"case_uid": uid},
        headers=REQUEST_HEADERS,
    )
    assert replied.status_code == 200, replied.text
    assert replied.json()["changed"] >= 1
    after = client.get("/api/litigation").json()
    assert after["cases"][0]["replied"] is True
    assert any(
        entry["action"] == "replied"
        for entries in after["history"].values()
        for entry in entries
    )

    missing = client.post(
        "/api/litigation/events/ignore",
        json={"event_uid": "missing-event"},
        headers=REQUEST_HEADERS,
    )
    assert missing.status_code == 404


def test_matter_fee_crud_and_totals(build_client, vault):
    _add_client(vault)
    client, _ = build_client()
    matter = client.post(
        "/api/litigation/matters",
        json={
            "client_pan": PAN,
            "client_name": CLIENT,
            "title": "Sample Fee Matter",
            "description": "Initial description",
        },
        headers=REQUEST_HEADERS,
    ).json()["matter"]
    mid = matter["id"]

    updated = client.put(
        f"/api/litigation/matters/{mid}",
        json={"title": "Updated Matter", "description": "Updated description"},
        headers=REQUEST_HEADERS,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["matter"]["title"] == "Updated Matter"
    assert client.put(
        f"/api/litigation/matters/{mid}",
        json={"title": "  "},
        headers=REQUEST_HEADERS,
    ).status_code == 400
    assert client.put(
        "/api/litigation/matters/missing",
        json={"title": "X"},
        headers=REQUEST_HEADERS,
    ).status_code == 404

    fee = client.post(
        "/api/litigation/fees",
        json={
            "matter_id": mid,
            "kind": "fee",
            "label": "Sample Fee",
            "amount": 25000,
            "status": "outstanding",
            "date": "02-Jan-2027",
            "note": "Sample note",
        },
        headers=REQUEST_HEADERS,
    )
    assert fee.status_code == 201, fee.text
    fid = fee.json()["fee"]["id"]
    assert client.post(
        "/api/litigation/fees",
        json={"matter_id": mid, "kind": "odd", "label": "X", "amount": 1},
        headers=REQUEST_HEADERS,
    ).status_code == 400
    assert client.post(
        "/api/litigation/fees",
        json={"matter_id": mid, "kind": "fee", "label": "X", "amount": -1},
        headers=REQUEST_HEADERS,
    ).status_code == 400
    assert client.post(
        "/api/litigation/fees",
        json={"matter_id": "missing", "kind": "fee", "label": "X", "amount": 1},
        headers=REQUEST_HEADERS,
    ).status_code == 404

    paid = client.put(
        f"/api/litigation/fees/{fid}",
        json={"status": "received", "amount": 24000},
        headers=REQUEST_HEADERS,
    )
    assert paid.status_code == 200
    assert paid.json()["fee"]["status"] == "received"

    overview = client.get("/api/litigation").json()
    totals = overview["fee_totals"][mid]
    assert totals["fee"] == 24000
    assert totals["received"] == 24000
    assert totals["outstanding"] == 0

    deleted_fee = client.delete(f"/api/litigation/fees/{fid}", headers=REQUEST_HEADERS)
    assert deleted_fee.status_code == 200
    deleted_matter = client.delete(
        f"/api/litigation/matters/{mid}", headers=REQUEST_HEADERS
    )
    assert deleted_matter.status_code == 200
    assert client.get("/api/litigation").json()["matters"] == []


def test_calendar_ics_export_and_auth(build_client, vault, tmp_path):
    _add_client(vault)
    _write_eproc(tmp_path)
    vault.update_setting("download_root_dir", str(tmp_path))
    client, _ = build_client()
    res = client.get("/api/litigation/calendar.ics")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/calendar")
    text = res.text
    assert "BEGIN:VCALENDAR" in text
    assert "END:VCALENDAR" in text
    assert "BEGIN:VEVENT" in text
    assert "SUMMARY:Reply due - Income Tax" in text
    assert CLIENT not in text
    assert "DTSTART;VALUE=DATE:" in text
    assert str(tmp_path) not in text

    with_names = client.get("/api/litigation/calendar.ics?include_client=1")
    assert with_names.status_code == 200
    assert CLIENT in with_names.text

    token = ensure_access_token(vault)
    secured, _ = build_client(auth_mode="token")
    assert secured.get("/api/litigation/calendar.ics").status_code == 401
    assert token not in res.text
