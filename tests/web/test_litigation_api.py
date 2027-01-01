# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the F-74 Phase 3 litigation workspace API (synthetic data only)."""

from __future__ import annotations

import json

from server.auth import ensure_access_token

REQUEST_HEADERS = {"X-Requested-With": "AayDocCapioWeb"}

OVERVIEW_KEYS = {
    "matters",
    "fees",
    "fee_totals",
    "all_fee_totals",
    "hearings",
    "history",
    "itat_cases",
    "gstat_cases",
    "cestat_cases",
    "case_matter_map",
    "case_overrides",
    "doc_overrides",
    "cases",
    "events",
    "kpis",
    "breakdown",
    "module_labels",
    "event_kind_labels",
}

MATTER_FIELDS = {
    "id",
    "client_pan",
    "client_name",
    "title",
    "description",
    "created",
}


def _add_sample_client(vault):
    return vault.add_update_assessee(
        name="Sample Client",
        pan="AABCP1234F",
        dob="01-01-1990",
        password="testpass",
        email="client@example.com",
        group="Sample Group",
        gst_username="gstuser01",
        gst_password="gstsecretpass",
        tds_username="tdsuser01",
        tds_password="tdssecretpass",
        enable_income_tax=True,
        enable_gst=True,
        enable_tds=True,
    )


def _assert_no_secret_strings(text: str) -> None:
    for secret in (
        "testpass",
        "01-01-1990",
        "gstsecretpass",
        "tdssecretpass",
    ):
        assert secret not in text
    lowered = text.lower()
    assert "password" not in lowered
    assert "dob" not in lowered
    assert "_enc" not in lowered


def test_empty_overview_returns_expected_shape(build_client):
    client, _ = build_client()
    res = client.get("/api/litigation")
    assert res.status_code == 200
    body = res.json()
    assert set(body.keys()) == OVERVIEW_KEYS
    for key in (
        "matters", "fees", "itat_cases", "gstat_cases", "cestat_cases",
        "cases", "events",
    ):
        assert body[key] == [], key
    for key in (
        "hearings",
        "history",
        "case_matter_map",
        "case_overrides",
        "doc_overrides",
        "fee_totals",
    ):
        assert body[key] == {}, key
    assert body["kpis"]["total"] == 0
    assert body["kpis"]["open"] == 0
    assert body["all_fee_totals"]["outstanding"] == 0


def test_create_matter_returns_201_and_appears_in_overview(build_client):
    client, _ = build_client()
    res = client.post(
        "/api/litigation/matters",
        json={
            "client_pan": "AABCP1234F",
            "client_name": "Sample Client",
            "title": "Sample Appeal Matter",
            "description": "Synthetic matter for tests",
        },
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert set(body.keys()) == {"matter"}
    matter = body["matter"]
    assert MATTER_FIELDS.issubset(set(matter.keys()))
    assert matter["id"]
    assert matter["client_pan"] == "AABCP1234F"
    assert matter["client_name"] == "Sample Client"
    assert matter["title"] == "Sample Appeal Matter"
    assert matter["description"] == "Synthetic matter for tests"

    overview = client.get("/api/litigation")
    assert overview.status_code == 200
    matters = overview.json()["matters"]
    assert len(matters) == 1
    assert matters[0]["id"] == matter["id"]
    assert matters[0]["title"] == "Sample Appeal Matter"


def test_create_matter_validation_errors_are_400(build_client):
    client, _ = build_client()

    missing_title = client.post(
        "/api/litigation/matters",
        json={
            "client_pan": "AABCP1234F",
            "client_name": "Sample Client",
            "title": "   ",
        },
        headers=REQUEST_HEADERS,
    )
    assert missing_title.status_code == 400
    assert missing_title.json()["detail"] == "Enter a matter title."

    missing_client = client.post(
        "/api/litigation/matters",
        json={
            "client_pan": "",
            "client_name": "",
            "title": "Sample Matter",
        },
        headers=REQUEST_HEADERS,
    )
    assert missing_client.status_code == 400
    assert missing_client.json()["detail"] == "Choose a client for this matter."


def test_create_matter_requires_csrf_header(build_client):
    client, _ = build_client()
    res = client.post(
        "/api/litigation/matters",
        json={
            "client_pan": "AABCP1234F",
            "client_name": "Sample Client",
            "title": "Sample Matter",
        },
    )
    assert res.status_code == 400
    assert res.json()["detail"] == "Missing or invalid request header."


def test_add_hearing_appears_in_overview(build_client):
    client, _ = build_client()
    res = client.post(
        "/api/litigation/hearings",
        json={"case_uid": "it:SYNTH-001", "date_label": "15-Jan-2027"},
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 200, res.text
    assert res.json() == {"hearings": ["15-Jan-2027"]}

    overview = client.get("/api/litigation").json()
    assert overview["hearings"]["it:SYNTH-001"] == ["15-Jan-2027"]

    missing = client.post(
        "/api/litigation/hearings",
        json={"case_uid": "", "date_label": ""},
        headers=REQUEST_HEADERS,
    )
    assert missing.status_code == 400
    assert missing.json()["detail"] == "Enter a case and hearing date."


def test_add_note_appears_in_history(build_client):
    client, _ = build_client()
    res = client.post(
        "/api/litigation/notes",
        json={"case_uid": "it:SYNTH-001", "note": "Call client before hearing."},
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 200, res.text
    history = res.json()["history"]
    assert len(history) == 1
    entry = history[0]
    assert entry["action"] == "note"
    assert entry["label"] == "Call client before hearing."
    assert isinstance(entry["ts"], str) and entry["ts"]

    overview = client.get("/api/litigation").json()
    assert overview["history"]["it:SYNTH-001"][0]["action"] == "note"

    missing = client.post(
        "/api/litigation/notes",
        json={"case_uid": "it:SYNTH-001", "note": "  "},
        headers=REQUEST_HEADERS,
    )
    assert missing.status_code == 400
    assert missing.json()["detail"] == "Enter a case and a note."

    missing_case = client.post(
        "/api/litigation/notes",
        json={"case_uid": "", "note": "Some note"},
        headers=REQUEST_HEADERS,
    )
    assert missing_case.status_code == 400


def test_litigation_requires_auth_in_token_mode(build_client, vault):
    token = ensure_access_token(vault)
    _add_sample_client(vault)
    client, _ = build_client(auth_mode="token")

    assert client.get("/api/litigation").status_code == 401
    assert (
        client.post(
            "/api/litigation/matters",
            json={
                "client_pan": "AABCP1234F",
                "client_name": "Sample Client",
                "title": "Sample Matter",
            },
            headers=REQUEST_HEADERS,
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/litigation/hearings",
            json={"case_uid": "it:SYNTH-001", "date_label": "15-Jan-2027"},
            headers=REQUEST_HEADERS,
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/litigation/notes",
            json={"case_uid": "it:SYNTH-001", "note": "Sample note"},
            headers=REQUEST_HEADERS,
        ).status_code
        == 401
    )

    login = client.post(
        "/api/auth/login", json={"token": token}, headers=REQUEST_HEADERS
    )
    assert login.status_code == 200

    listed = client.get("/api/litigation")
    assert listed.status_code == 200
    created = client.post(
        "/api/litigation/matters",
        json={
            "client_pan": "AABCP1234F",
            "client_name": "Sample Client",
            "title": "Sample Matter",
        },
        headers=REQUEST_HEADERS,
    )
    assert created.status_code == 201

    combined = json.dumps(listed.json()) + created.text
    assert token not in combined
    _assert_no_secret_strings(combined)


def test_open_mode_and_no_secret_leak(build_client, vault):
    _add_sample_client(vault)
    client, _ = build_client(auth_mode="open")

    created = client.post(
        "/api/litigation/matters",
        json={
            "client_pan": "AABCP1234F",
            "client_name": "Sample Client",
            "title": "Sample Matter",
        },
        headers=REQUEST_HEADERS,
    )
    assert created.status_code == 201
    heard = client.post(
        "/api/litigation/hearings",
        json={"case_uid": "it:SYNTH-001", "date_label": "15-Jan-2027"},
        headers=REQUEST_HEADERS,
    )
    assert heard.status_code == 200
    noted = client.post(
        "/api/litigation/notes",
        json={"case_uid": "it:SYNTH-001", "note": "Sample note"},
        headers=REQUEST_HEADERS,
    )
    assert noted.status_code == 200

    overview = client.get("/api/litigation")
    assert overview.status_code == 200
    combined = overview.text + created.text + heard.text + noted.text
    _assert_no_secret_strings(combined)
    assert "AABCP1234F" in combined
    assert "Sample Client" in combined
