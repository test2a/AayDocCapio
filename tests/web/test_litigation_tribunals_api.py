# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the litigation tribunal case APIs (synthetic data only)."""

from __future__ import annotations

from server.auth import ensure_access_token
from core.litigation.store import LitigationStore
from server.routers import litigation as litigation_router

REQUEST_HEADERS = {"X-Requested-With": "AayDocCapioWeb"}


def _create(client, module, payload):
    return client.post(
        f"/api/litigation/tribunals/{module}",
        json=payload,
        headers=REQUEST_HEADERS,
    )


def test_tribunal_options_expose_form_lists(build_client):
    client, _ = build_client()
    res = client.get("/api/litigation/tribunals/options")
    assert res.status_code == 200, res.text
    body = res.json()
    assert set(body.keys()) == {"itat", "gstat", "cestat"}
    assert body["itat"]["bench"]
    assert body["itat"]["appeal_type"]
    assert body["gstat"]["bench"]
    assert body["gstat"]["case_type"]
    assert body["gstat"]["search_type"]
    assert body["cestat"]["bench"]
    assert body["cestat"]["search_by"] == [["Diary No", "dno"], ["Case No", "cno"]]
    assert body["cestat"]["case_type"]


def test_create_edit_delete_itat_case(build_client):
    client, _ = build_client()
    created = _create(
        client,
        "itat",
        {
            "bench": "Delhi",
            "appeal_type": "ITA",
            "appeal_number": "302",
            "year": "2026",
            "client_name": "Sample Client",
            "notes": "Synthetic ITAT case",
        },
    )
    assert created.status_code == 201, created.text
    case = created.json()["case"]
    case_id = case["id"]
    assert case_id.startswith("itat_")
    assert case["bench"] == "201"
    assert case["bench_label"] == "Delhi"
    assert case["appeal_type"] == "ITA"
    assert case["appeal_number"] == "ITA 302/DEL/2026"
    assert case["appeal_number_raw"] == "302"
    assert case["case_status"] == "Not fetched"

    overview = client.get("/api/litigation").json()
    assert len(overview["itat_cases"]) == 1
    assert overview["itat_cases"][0]["id"] == case_id
    assert any(item["uid"] == f"itat:{case_id}" for item in overview["cases"])

    missing_csrf = client.post(
        "/api/litigation/tribunals/itat",
        json={"bench": "Delhi", "appeal_type": "ITA", "appeal_number": "1", "year": "2026"},
    )
    assert missing_csrf.status_code == 400

    invalid = _create(
        client,
        "itat",
        {"bench": "Delhi", "appeal_type": "ITA", "appeal_number": "", "year": "2026"},
    )
    assert invalid.status_code == 400
    assert invalid.json()["detail"] == "Enter the appeal number."
    invalid_bench = _create(
        client,
        "itat",
        {"bench": "Nowhere", "appeal_type": "ITA", "appeal_number": "302", "year": "2026"},
    )
    assert invalid_bench.status_code == 400

    updated = client.put(
        f"/api/litigation/tribunals/itat/{case_id}",
        json={
            "bench": "Mumbai",
            "appeal_type": "CO",
            "appeal_number": "45",
            "year": "2027",
        },
        headers=REQUEST_HEADERS,
    )
    assert updated.status_code == 200, updated.text
    updated_case = updated.json()["case"]
    assert updated_case["bench"] == "199"
    assert updated_case["bench_label"] == "Mumbai"
    assert updated_case["appeal_number"] == "CO 45/MUM/2027"
    assert updated_case["client_name"] == "Sample Client"

    missing = client.put(
        "/api/litigation/tribunals/itat/missing",
        json={"bench": "Delhi", "appeal_type": "ITA", "appeal_number": "1", "year": "2026"},
        headers=REQUEST_HEADERS,
    )
    assert missing.status_code == 404

    deleted = client.delete(
        f"/api/litigation/tribunals/itat/{case_id}",
        headers=REQUEST_HEADERS,
    )
    assert deleted.status_code == 200
    assert deleted.json() == {"ok": True}
    assert client.get("/api/litigation").json()["itat_cases"] == []
    assert (
        client.delete(
            f"/api/litigation/tribunals/itat/{case_id}",
            headers=REQUEST_HEADERS,
        ).status_code
        == 404
    )


def test_create_gstat_and_cestat_cases_validate_required_fields(build_client):
    client, _ = build_client()
    gstat_missing = _create(
        client,
        "gstat",
        {"bench": "Delhi", "case_type": "Appeal", "search_type": "Filing No",
         "search_value": "", "year": "2026"},
    )
    assert gstat_missing.status_code == 400
    assert gstat_missing.json()["detail"] == "Enter the search value."

    gstat = _create(
        client,
        "gstat",
        {
            "bench": "Delhi",
            "case_type": "Appeal",
            "search_type": "Filing No",
            "search_value": "GSTAT-001",
            "year": "2026",
            "client_name": "Sample Client",
        },
    )
    assert gstat.status_code == 201, gstat.text
    gcase = gstat.json()["case"]
    assert gcase["id"].startswith("gstat_")
    assert gcase["bench"] == "7"
    assert gcase["bench_label"] == "Delhi"
    assert gcase["case_type"] == "1"
    assert gcase["search_type"] == "1"
    assert gcase["search_value"] == "GSTAT-001"

    gstat_updated = client.put(
        f"/api/litigation/tribunals/gstat/{gcase['id']}",
        json={"search_value": "GSTAT-002"},
        headers=REQUEST_HEADERS,
    )
    assert gstat_updated.status_code == 200, gstat_updated.text
    assert gstat_updated.json()["case"]["search_value"] == "GSTAT-002"
    assert gstat_updated.json()["case"]["bench_label"] == "Delhi"

    bad_number = _create(
        client,
        "cestat",
        {"bench": "Delhi", "search_by": "dno", "case_type": "Customs",
         "number": "12A", "year": "2026"},
    )
    assert bad_number.status_code == 400
    assert bad_number.json()["detail"] == "Number must be 1 to 6 digits."

    bad_year = _create(
        client,
        "cestat",
        {"bench": "Delhi", "search_by": "dno", "case_type": "Customs",
         "number": "123", "year": "26"},
    )
    assert bad_year.status_code == 400
    assert bad_year.json()["detail"] == "Year must be 4 digits."

    cestat = _create(
        client,
        "cestat",
        {
            "bench": "Delhi",
            "search_by": "dno",
            "case_type": "Customs",
            "number": "12345",
            "year": "2026",
            "client_name": "Sample Client",
        },
    )
    assert cestat.status_code == 201, cestat.text
    ccase = cestat.json()["case"]
    assert ccase["id"].startswith("cestat_")
    assert ccase["bench"] == "delhi"
    assert ccase["search_by"] == "dno"
    assert ccase["number"] == "12345"

    overview = client.get("/api/litigation").json()
    assert [row["id"] for row in overview["gstat_cases"]] == [gcase["id"]]
    assert [row["id"] for row in overview["cestat_cases"]] == [ccase["id"]]

    assert (
        client.delete(
            f"/api/litigation/tribunals/gstat/{gcase['id']}",
            headers=REQUEST_HEADERS,
        ).status_code
        == 200
    )
    assert (
        client.delete(
            f"/api/litigation/tribunals/cestat/{ccase['id']}",
            headers=REQUEST_HEADERS,
        ).status_code
        == 200
    )


def test_fetch_updates_case_and_archives_previous_hearing(build_client, vault, monkeypatch):
    client, ctx = build_client()
    created = _create(
        client,
        "itat",
        {"bench": "Delhi", "appeal_type": "ITA", "appeal_number": "302", "year": "2026"},
    ).json()["case"]
    case_id = created["id"]
    store = LitigationStore(vault)
    assert store.update_itat_case(case_id, next_hearing="10-Jan-2027")

    seen = {}

    def fake_fetch(module, params):
        seen["module"] = module
        seen["params"] = params
        return {
            "ok": True,
            "reason": "result",
            "rows": [
                {
                    "appeal_number": "ITA 302/DEL/2026",
                    "parties": "Sample Client vs Income Tax Department",
                    "case_status": "Pending",
                    "next_hearing": "15-Feb-2027",
                    "bench": "DELHI",
                    "details_url": "https://itat.gov.in/sample",
                    "secret_token": "should-not-leak",
                }
            ],
            "dialogs": [],
        }

    monkeypatch.setattr(litigation_router, "_run_tribunal_fetch", fake_fetch)
    res = client.post(
        f"/api/litigation/tribunals/itat/{case_id}/fetch",
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ok"] is True
    assert body["changed"] is True
    assert body["case"]["case_status"] == "Pending"
    assert body["case"]["next_hearing"] == "15-Feb-2027"
    assert "15-Feb-2027" in body["message"]
    assert seen["module"] == "itat"
    assert seen["params"]["appeal_number"] == "302"
    assert seen["params"]["headless"] is True

    overview = client.get("/api/litigation").json()
    row = overview["itat_cases"][0]
    assert row["next_hearing"] == "15-Feb-2027"
    assert row["last_fetched"]
    assert "last_fetch_result" not in row
    assert "should-not-leak" not in res.text
    assert "should-not-leak" not in str(overview)
    assert overview["hearings"][f"itat:{case_id}"] == ["10-Jan-2027"]

    # Missing CSRF header is rejected before any fetch runs.
    assert (
        client.post(f"/api/litigation/tribunals/itat/{case_id}/fetch").status_code == 400
    )
    assert (
        client.post(
            "/api/litigation/tribunals/itat/missing/fetch",
            headers=REQUEST_HEADERS,
        ).status_code
        == 404
    )


def test_fetch_failure_reports_plain_message_and_gstat_saves_options(
    build_client, vault, monkeypatch
):
    client, _ = build_client()
    created = _create(
        client,
        "gstat",
        {
            "bench": "Delhi",
            "case_type": "Appeal",
            "search_type": "Filing No",
            "search_value": "GSTAT-001",
            "year": "2026",
        },
    ).json()["case"]
    case_id = created["id"]

    def failing_fetch(_module, _params):
        return {"ok": False, "reason": "exhausted", "rows": [], "dialogs": []}

    monkeypatch.setattr(litigation_router, "_run_tribunal_fetch", failing_fetch)
    res = client.post(
        f"/api/litigation/tribunals/gstat/{case_id}/fetch",
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ok"] is False
    assert body["reason"] == "exhausted"
    assert "security code" in body["message"]
    assert client.get("/api/litigation").json()["gstat_cases"][0]["case_status"] == "Not fetched"

    def ok_fetch(_module, _params):
        return {
            "ok": True,
            "reason": "result",
            "rows": [{
                "name": "Sample Client",
                "court": "Court Room 1",
                "status": "Pending",
                "filing_no": "GSTAT-001",
                "next_hearing": "20-Feb-2027",
            }],
            "options": {
                "bench": [["Delhi", "7"], ["Sample New Bench", "99"]],
                "case_type": [["Appeal", "1"]],
                "search_type": [["filing no", "1"]],
            },
        }

    monkeypatch.setattr(litigation_router, "_run_tribunal_fetch", ok_fetch)
    fetched = client.post(
        f"/api/litigation/tribunals/gstat/{case_id}/fetch",
        headers=REQUEST_HEADERS,
    )
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["ok"] is True
    assert fetched.json()["case"]["case_status"] == "Pending"
    assert fetched.json()["case"]["filing_no"] == "GSTAT-001"

    options = client.get("/api/litigation/tribunals/options").json()
    assert ["Sample New Bench", "99"] in options["gstat"]["bench"]
    assert options["gstat"]["fetched"]


def test_fetch_exception_is_handled(build_client, monkeypatch):
    client, _ = build_client()
    created = _create(
        client,
        "cestat",
        {"bench": "Delhi", "search_by": "dno", "case_type": "Customs",
         "number": "123", "year": "2026"},
    ).json()["case"]

    def boom(_module, _params):
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(litigation_router, "_run_tribunal_fetch", boom)
    res = client.post(
        f"/api/litigation/tribunals/cestat/{created['id']}/fetch",
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 200
    assert res.json()["ok"] is False
    assert res.json()["reason"] == "error:RuntimeError"
    assert "synthetic failure" not in res.text


def test_remove_hearing_endpoint(build_client):
    client, _ = build_client()
    assert (
        client.post(
            "/api/litigation/hearings",
            json={"case_uid": "itat:sample-1", "date_label": "15-Jan-2027"},
            headers=REQUEST_HEADERS,
        ).status_code
        == 200
    )
    assert (
        client.request(
            "DELETE",
            "/api/litigation/hearings",
            json={"case_uid": "itat:sample-1", "date_label": "15-Jan-2027"},
        ).status_code
        == 400
    )
    removed = client.request(
        "DELETE",
        "/api/litigation/hearings",
        json={"case_uid": "itat:sample-1", "date_label": "15-Jan-2027"},
        headers=REQUEST_HEADERS,
    )
    assert removed.status_code == 200, removed.text
    assert removed.json() == {"hearings": []}
    assert client.get("/api/litigation").json()["hearings"]["itat:sample-1"] == []
    missing = client.request(
        "DELETE",
        "/api/litigation/hearings",
        json={"case_uid": "itat:sample-1", "date_label": "15-Jan-2027"},
        headers=REQUEST_HEADERS,
    )
    assert missing.status_code == 404


def test_tribunal_endpoints_require_auth_in_token_mode(build_client, vault):
    ensure_access_token(vault)
    client, _ = build_client(auth_mode="token")
    assert client.get("/api/litigation/tribunals/options").status_code == 401
    assert (
        client.post(
            "/api/litigation/tribunals/itat",
            json={"bench": "Delhi", "appeal_type": "ITA",
                  "appeal_number": "302", "year": "2026"},
            headers=REQUEST_HEADERS,
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/litigation/tribunals/itat/sample/fetch",
            headers=REQUEST_HEADERS,
        ).status_code
        == 401
    )
