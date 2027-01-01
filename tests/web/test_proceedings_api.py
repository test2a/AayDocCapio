# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the F-74 e-Proceedings and GST proceedings web APIs.

All fixtures use synthetic data only.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from core.litigation.store import LitigationStore
from server.auth import ensure_access_token

REQUEST_HEADERS = {"X-Requested-With": "AayDocCapioWeb"}

PAN = "AABCP1234F"
CLIENT = "Sample Client"
DOB = "01-01-1990"
PASSWORD = "testpass"
GST_USERNAME = "GSTLOGIN01"
GSTIN = "27AABCP1234F1Z5"

EPROC_BYTES = b"%PDF-1.4 eproc sample"
GST_BYTES = b"%PDF-1.4 gst sample"
HEARING_BYTES = b"%PDF-1.4 hearing sample"


def _add_eproc_client(vault):
    return vault.add_update_assessee(
        name=CLIENT,
        pan=PAN,
        dob=DOB,
        password=PASSWORD,
        enable_income_tax=True,
        enable_gst=False,
        enable_tds=False,
    )


def _add_gst_client(vault):
    return vault.add_update_assessee(
        name=CLIENT,
        pan=PAN,
        dob=DOB,
        password=PASSWORD,
        gst_username=GST_USERNAME,
        gst_password=PASSWORD,
        enable_income_tax=True,
        enable_gst=True,
        enable_tds=False,
    )


def _write_eproc(root: Path, *, extra_files: list[str] | None = None) -> Path:
    proc = (
        root / f"{PAN}-{CLIENT}" / "AY_2025_26" / "e-Proceedings"
        / "01-Notice u s 143(2)"
    )
    (proc / "notice-01").mkdir(parents=True)
    (proc / "notice-01" / "notice.pdf").write_bytes(EPROC_BYTES)
    (proc / "hearing-01").mkdir()
    (proc / "hearing-01" / "hearing.pdf").write_bytes(HEARING_BYTES)
    (proc / "secret.txt").write_bytes(b"not in meta")
    notice_files = ["notice-01/notice.pdf", "notice-01/missing.pdf"]
    notice_files.extend(extra_files or [])
    meta = {
        "proceeding": {
            "name": "Assessment u s 143(2)",
            "ay": "2025-26",
            "status": "Open",
        },
        "downloaded_at": "01-Jan-2027 10:00:00",
        "notices": [
            {
                "index": 1,
                "ref_id": "SAMPLE-REF-1",
                "description": "Notice u s 143(2) - production of accounts",
                "issued_on": "01-Jan-2020",
                "response_due": "01-Jan-2035",
                "responded": False,
                "section": "143(2)",
                "is_order": False,
                "files": notice_files,
                "response_files": [],
            }
        ],
        "hearings": [
            {
                "notice_ref": "1",
                "vc_datetime": "05-Jan-2027 11:00",
                "status": "Completed",
                "files": ["hearing-01/hearing.pdf"],
            }
        ],
    }
    (proc / "_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return proc


def _gst_base(root: Path) -> Path:
    return root / f"{GST_USERNAME}-{CLIENT}" / "GST-Proceedings"


def _write_gst(root: Path, notices: list[dict]) -> Path:
    base = _gst_base(root)
    base.mkdir(parents=True, exist_ok=True)
    meta = {
        "schema": 2,
        "module": "gst",
        "downloaded_at": "2026-02-02 10:00:00",
        "notices": notices,
    }
    (base / "_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return base


def _write_file(base: Path, rel: str, content: bytes) -> None:
    path = base / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def _gst_notice(**overrides) -> dict:
    entry = {
        "index": 1,
        "notice_type": "DRC-01",
        "ref_id": "REF-1",
        "section": "61",
        "issued_on": "01-Jan-2020",
        "due_date": "01-Jan-2035",
        "status": "Pending",
        "responded": False,
        "is_order": False,
        "files": ["notice-01/n1.pdf"],
        "reply_files": [],
        "order_files": [],
    }
    entry.update(overrides)
    return entry


def _require_symlink(src: Path, dst: Path) -> None:
    try:
        os.symlink(src, dst, target_is_directory=src.is_dir())
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"Symlinks are not available on this platform: {exc}")


def _require_junction(link: Path, target: Path) -> None:
    link.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(link), str(target)],
        capture_output=True, text=True,
    )
    if result.returncode != 0 or not link.exists():
        pytest.skip("could not create a Windows junction in this environment")


# ---------------------------------------------------------------------------
# Income Tax e-Proceedings
# ---------------------------------------------------------------------------

def test_eproc_overview_serialization(build_client, vault, tmp_path):
    _add_eproc_client(vault)
    _write_eproc(tmp_path)
    vault.update_setting("download_root_dir", str(tmp_path))
    client, _ctx = build_client()

    res = client.get("/api/income-tax/proceedings")
    assert res.status_code == 200, res.text
    body = res.json()

    assert body["sections"] == ["143(2)"]
    assert body["kpis"]["cases"] == 1
    assert body["kpis"]["open_cases"] == 1
    assert body["radar"]["notices_issued"] == {
        "today": 0, "d7": 0, "d15": 0, "d30": 0,
    }
    for key in ("notices_issued", "replies_due", "replies_filed",
                "orders_passed"):
        assert set(body["radar"][key]) == {"today", "d7", "d15", "d30"}

    assert len(body["cases"]) == 1
    case = body["cases"][0]
    assert case["id"] == f"{PAN}:01:AY_2025_26"
    assert case["pan"] == PAN
    assert case["name"] == CLIENT
    assert case["case_open"] is True
    assert "proc_dir" not in case
    assert case["doc_counts"] == {"notice": 1}
    assert case["related_ids"] == []
    assert isinstance(case["limitations"], list)
    for row in case["limitations"]:
        assert set(row) == {
            "key", "title", "provision", "due_date", "status",
            "elapsed_pct", "source_doc",
        }
    assert len(case["docs"]) == 1
    doc = case["docs"][0]
    assert doc["status"]
    assert doc["files"] == [
        "notice-01/notice.pdf", "notice-01/missing.pdf",
    ]
    assert len(case["hearings"]) == 1

    assert str(tmp_path) not in res.text
    assert PASSWORD not in res.text
    assert DOB not in res.text


def test_eproc_case_close_and_reopen_mirrors_state(
    build_client, vault, tmp_path
):
    _add_eproc_client(vault)
    _write_eproc(tmp_path)
    vault.update_setting("download_root_dir", str(tmp_path))
    client, _ctx = build_client()
    case_id = client.get(
        "/api/income-tax/proceedings"
    ).json()["cases"][0]["id"]

    # Missing CSRF header rejected.
    missing_csrf = client.post(
        "/api/income-tax/proceedings/case",
        json={"case_id": case_id, "closed": True},
    )
    assert missing_csrf.status_code == 400
    assert missing_csrf.json()["detail"] == (
        "Missing or invalid request header."
    )

    for bad_id in ("", "UNKNOWN"):
        res = client.post(
            "/api/income-tax/proceedings/case",
            json={"case_id": bad_id, "closed": True},
            headers=REQUEST_HEADERS,
        )
        assert res.status_code == 404
        assert res.json()["detail"] == "That case was not found."

    closed = client.post(
        "/api/income-tax/proceedings/case",
        json={"case_id": case_id, "closed": True},
        headers=REQUEST_HEADERS,
    )
    assert closed.status_code == 200, closed.text
    assert closed.json() == {
        "ok": True, "case_id": case_id, "closed": True,
    }
    state = vault.get_setting("eproc_case_state", {})
    assert state[case_id]["closed"] is True
    assert LitigationStore(vault).case_closed(f"it:{case_id}") is True

    after_close = client.get("/api/income-tax/proceedings").json()
    assert after_close["cases"][0]["case_open"] is False
    assert after_close["cases"][0]["docs"][0]["status"] == "Closed"
    assert after_close["kpis"]["open_cases"] == 0

    reopened = client.post(
        "/api/income-tax/proceedings/case",
        json={"case_id": case_id, "closed": False},
        headers=REQUEST_HEADERS,
    )
    assert reopened.status_code == 200, reopened.text
    assert reopened.json() == {
        "ok": True, "case_id": case_id, "closed": False,
    }
    state = vault.get_setting("eproc_case_state", {})
    assert state[case_id]["closed"] is False
    assert LitigationStore(vault).case_closed(f"it:{case_id}") is False
    after_reopen = client.get("/api/income-tax/proceedings").json()
    assert after_reopen["cases"][0]["case_open"] is True


def test_eproc_file_download_and_validation(build_client, vault, tmp_path):
    _add_eproc_client(vault)
    _write_eproc(tmp_path)
    vault.update_setting("download_root_dir", str(tmp_path))
    client, _ctx = build_client()
    case_id = client.get(
        "/api/income-tax/proceedings"
    ).json()["cases"][0]["id"]
    url = "/api/income-tax/proceedings/file"

    notice = client.get(url, params={
        "case_id": case_id, "path": "notice-01/notice.pdf",
    })
    assert notice.status_code == 200
    assert notice.content == EPROC_BYTES
    assert notice.headers["content-type"].startswith("application/pdf")
    disposition = notice.headers.get("content-disposition", "").lower()
    assert "attachment" in disposition
    assert "notice.pdf" in disposition

    hearing = client.get(url, params={
        "case_id": case_id, "path": "hearing-01/hearing.pdf",
    })
    assert hearing.status_code == 200
    assert hearing.content == HEARING_BYTES

    missing_case = client.get(url, params={
        "case_id": "UNKNOWN", "path": "notice-01/notice.pdf",
    })
    assert missing_case.status_code == 404
    assert missing_case.json()["detail"] == "That case was not found."

    unsafe_paths = (
        "",
        "../secret.txt",
        "notice-01/../../secret.txt",
        str(tmp_path / "secret.txt"),
        "C:/Windows/win.ini",
        "notice-01/\x00notice.pdf",
        "notice-01//notice.pdf",
        "./notice-01/notice.pdf",
        "notice-01/bad:name.pdf",
    )
    for path in unsafe_paths:
        res = client.get(url, params={"case_id": case_id, "path": path})
        assert res.status_code == 400, path
        assert res.json()["detail"] == "That file is not allowed.", path
        assert str(tmp_path) not in res.text

    not_whitelisted = client.get(url, params={
        "case_id": case_id, "path": "secret.txt",
    })
    assert not_whitelisted.status_code == 404
    assert not_whitelisted.json()["detail"] == "That file was not found."

    missing_file = client.get(url, params={
        "case_id": case_id, "path": "notice-01/missing.pdf",
    })
    assert missing_file.status_code == 404
    assert missing_file.json()["detail"] == "That file was not found."


def test_eproc_file_rejects_symlink_escape(build_client, vault, tmp_path):
    _add_eproc_client(vault)
    proc = _write_eproc(tmp_path, extra_files=["notice-01/link.pdf"])
    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"outside")
    _require_symlink(outside, proc / "notice-01" / "link.pdf")
    vault.update_setting("download_root_dir", str(tmp_path))
    client, _ctx = build_client()
    case_id = client.get(
        "/api/income-tax/proceedings"
    ).json()["cases"][0]["id"]

    res = client.get(
        "/api/income-tax/proceedings/file",
        params={"case_id": case_id, "path": "notice-01/link.pdf"},
    )
    assert res.status_code == 400
    assert res.json()["detail"] == "That file is not allowed."
    assert str(tmp_path) not in res.text


@pytest.mark.skipif(os.name != "nt", reason="Windows junction test")
def test_proceedings_file_rejects_windows_junction(
    build_client, vault, tmp_path
):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.pdf").write_bytes(b"outside")

    _add_gst_client(vault)
    proc = _write_eproc(tmp_path, extra_files=["notice-01/linkdir/secret.pdf"])
    base = _write_gst(tmp_path, [
        _gst_notice(files=["notice-01/linkdir/secret.pdf"]),
    ])
    eproc_link = proc / "notice-01" / "linkdir"
    gst_link = base / "notice-01" / "linkdir"
    _require_junction(eproc_link, outside)
    _require_junction(gst_link, outside)
    try:
        vault.update_setting("download_root_dir", str(tmp_path))
        client, _ctx = build_client()
        cases = client.get("/api/income-tax/proceedings").json()["cases"]
        eproc_id = cases[0]["id"]
        gst_id = client.get(
            "/api/gst/proceedings"
        ).json()["cases"][0]["id"]

        for url, case_id in (
            ("/api/income-tax/proceedings/file", eproc_id),
            ("/api/gst/proceedings/file", gst_id),
        ):
            res = client.get(url, params={
                "case_id": case_id,
                "path": "notice-01/linkdir/secret.pdf",
            })
            assert res.status_code == 400, (url, res.text)
            assert res.json()["detail"] == "That file is not allowed."
            assert str(tmp_path) not in res.text
    finally:
        for link in (eproc_link, gst_link):
            try:
                os.rmdir(link)
            except OSError:
                pass


# ---------------------------------------------------------------------------
# GST proceedings
# ---------------------------------------------------------------------------

def test_gst_overview_serialization(build_client, vault, tmp_path):
    _add_gst_client(vault)
    base = _write_gst(tmp_path, [
        _gst_notice(
            index=1,
            notice_type="DRC-07",
            ref_id="ORD-1",
            section="73",
            issued_on="01-Jan-2020",
            due_date="01-Jan-2035",
            status="Order passed",
            responded=True,
            is_order=True,
            amount="1,000.50",
            files=[],
            order_files=["order-01/order.pdf"],
            gstin=GSTIN,
        ),
        _gst_notice(
            index=2,
            notice_type="Appeal",
            ref_id="APP-1",
            section="",
            issued_on="01-Feb-2020",
            due_date="01-Jan-2035",
            status="Pending",
            responded=False,
            is_order=False,
            case_tpe_cd="APPEL",
            case_type_name="First Appeal",
            details=[{"appealed_order": "ORD-1"}],
            files=["appeal-01/appeal.pdf"],
            gstin=GSTIN,
        ),
    ])
    _write_file(base, "order-01/order.pdf", GST_BYTES)
    _write_file(base, "appeal-01/appeal.pdf", GST_BYTES)
    vault.update_setting("download_root_dir", str(tmp_path))
    client, _ctx = build_client()

    res = client.get("/api/gst/proceedings")
    assert res.status_code == 200, res.text
    body = res.json()

    assert body["notice_types"] == ["Appeal", "DRC-07"]
    assert body["kpis"]["total"] == 2
    assert body["kpis"]["orders"] == 1
    assert body["kpis"]["notices"] == 1
    assert body["kpis"]["files"] == 2
    assert body["kpis"]["demand"] == pytest.approx(1000.5)

    assert len(body["cases"]) == 2
    by_id = {case["id"]: case for case in body["cases"]}
    order = by_id[f"{GST_USERNAME}:01"]
    appeal = by_id[f"{GST_USERNAME}:02"]

    brief_keys = {
        "id", "title", "reference", "status", "is_order", "issued",
        "case_open",
    }
    for case in (order, appeal):
        assert "root" not in case
        assert "details" not in case
        assert case["title"]
        assert case["issued"]
        assert case["due"]
        assert case["limitations"] is not None
        for row in case["limitations"]:
            assert "basis" in row
        assert case["docs"]
        assert case["history"]
        assert len(case["chains"]) == 2
        for brief in case["chains"]:
            assert set(brief) == brief_keys

    assert order["reference"] == "ORD-1"
    assert order["is_order"] is True
    assert order["amount_value"] == pytest.approx(1000.5)
    assert order["title"].startswith("DRC-07")
    assert order["linked_order"] is None

    assert appeal["reference"] == "APP-1"
    assert appeal["is_order"] is False
    assert appeal["linked_order"] is not None
    assert set(appeal["linked_order"]) == brief_keys
    assert appeal["linked_order"]["id"] == order["id"]
    assert appeal["linked_order"]["reference"] == "ORD-1"
    assert appeal["linked_order"]["is_order"] is True
    assert appeal["has_appeal"] is True

    assert str(tmp_path) not in res.text
    assert PASSWORD not in res.text
    assert DOB not in res.text


def test_gst_file_download_and_validation(build_client, vault, tmp_path):
    _add_gst_client(vault)
    base = _write_gst(tmp_path, [
        _gst_notice(
            index=1,
            files=["notice-01/n1.pdf", "notice-01/missing.pdf"],
            reply_files=["reply-01/r1.pdf"],
        ),
        _gst_notice(
            index=2,
            notice_type="DRC-07",
            ref_id="REF-2",
            files=[],
            order_files=["order-01/o1.pdf"],
            is_order=True,
            status="Order passed",
        ),
    ])
    _write_file(base, "notice-01/n1.pdf", GST_BYTES)
    _write_file(base, "reply-01/r1.pdf", GST_BYTES)
    _write_file(base, "order-01/o1.pdf", GST_BYTES)
    _write_file(base, "secret.txt", b"not in meta")
    vault.update_setting("download_root_dir", str(tmp_path))
    client, _ctx = build_client()
    cases = client.get("/api/gst/proceedings").json()["cases"]
    by_id = {case["id"]: case for case in cases}
    notice_id = f"{GST_USERNAME}:01"
    order_id = f"{GST_USERNAME}:02"
    assert notice_id in by_id and order_id in by_id
    url = "/api/gst/proceedings/file"

    for case_id, rel in (
        (notice_id, "notice-01/n1.pdf"),
        (notice_id, "reply-01/r1.pdf"),
        (order_id, "order-01/o1.pdf"),
    ):
        res = client.get(url, params={"case_id": case_id, "path": rel})
        assert res.status_code == 200, (case_id, rel, res.text)
        assert res.content == GST_BYTES
        assert res.headers["content-type"].startswith("application/pdf")
        disposition = res.headers.get("content-disposition", "").lower()
        assert "attachment" in disposition

    missing_case = client.get(url, params={
        "case_id": "UNKNOWN", "path": "notice-01/n1.pdf",
    })
    assert missing_case.status_code == 404
    assert missing_case.json()["detail"] == "That case was not found."

    unsafe_paths = (
        "",
        "../secret.txt",
        "notice-01/../../secret.txt",
        str(tmp_path / "secret.txt"),
        "C:/Windows/win.ini",
        "notice-01/\x00n1.pdf",
        "notice-01//n1.pdf",
        "./notice-01/n1.pdf",
        "notice-01/bad:name.pdf",
    )
    for path in unsafe_paths:
        res = client.get(url, params={"case_id": notice_id, "path": path})
        assert res.status_code == 400, path
        assert res.json()["detail"] == "That file is not allowed.", path
        assert str(tmp_path) not in res.text

    not_whitelisted = client.get(url, params={
        "case_id": notice_id, "path": "secret.txt",
    })
    assert not_whitelisted.status_code == 404
    assert not_whitelisted.json()["detail"] == "That file was not found."

    missing_file = client.get(url, params={
        "case_id": notice_id, "path": "notice-01/missing.pdf",
    })
    assert missing_file.status_code == 404
    assert missing_file.json()["detail"] == "That file was not found."


def test_gst_actions_close_reopen_replied(build_client, vault, tmp_path):
    _add_gst_client(vault)
    base = _write_gst(tmp_path, [_gst_notice()])
    _write_file(base, "notice-01/n1.pdf", GST_BYTES)
    vault.update_setting("download_root_dir", str(tmp_path))
    client, _ctx = build_client()
    case_id = client.get("/api/gst/proceedings").json()["cases"][0]["id"]
    assert case_id == f"{GST_USERNAME}:01"
    url = "/api/gst/proceedings/action"
    store = LitigationStore(vault)
    uid = f"gst:{case_id}"

    missing_csrf = client.post(
        url, json={"action": "close", "case_ids": [case_id]},
    )
    assert missing_csrf.status_code == 400
    assert missing_csrf.json()["detail"] == (
        "Missing or invalid request header."
    )

    invalid = client.post(
        url,
        json={"action": "delete", "case_ids": [case_id]},
        headers=REQUEST_HEADERS,
    )
    assert invalid.status_code == 400
    assert invalid.json()["detail"] == "Choose a valid action."

    for payload in (
        {"action": "close", "case_ids": []},
        {"action": "close"},
        {"action": "close", "case_ids": ["", "  "]},
    ):
        empty = client.post(url, json=payload, headers=REQUEST_HEADERS)
        assert empty.status_code == 400, payload
        assert empty.json()["detail"] == "Select at least one case."

    closed = client.post(
        url,
        json={"action": "close", "case_ids": [case_id]},
        headers=REQUEST_HEADERS,
    )
    assert closed.status_code == 200, closed.text
    assert closed.json() == {
        "action": "close", "changed": 1, "message": "1 case closed",
    }
    entry = vault.get_setting("gst_case_state", {})[case_id]
    assert entry["closed"] is True
    assert entry["ref_id"] == "REF-1"
    assert entry["updated"]
    assert store.case_closed(uid) is True
    after_close = client.get("/api/gst/proceedings").json()["cases"][0]
    assert after_close["case_open"] is False
    assert after_close["status"] == "Closed"

    closed_again = client.post(
        url,
        json={"action": "close", "case_ids": [case_id]},
        headers=REQUEST_HEADERS,
    )
    assert closed_again.status_code == 200
    assert closed_again.json() == {
        "action": "close", "changed": 0, "message": "No cases to close",
    }

    reopened = client.post(
        url,
        json={"action": "reopen", "case_ids": [case_id]},
        headers=REQUEST_HEADERS,
    )
    assert reopened.status_code == 200, reopened.text
    assert reopened.json() == {
        "action": "reopen", "changed": 1, "message": "1 case reopened",
    }
    entry = vault.get_setting("gst_case_state", {})[case_id]
    assert entry["closed"] is False
    assert store.case_closed(uid) is False
    after_reopen = client.get("/api/gst/proceedings").json()["cases"][0]
    assert after_reopen["case_open"] is True
    assert after_reopen["status"] == "Open"

    replied = client.post(
        url,
        json={"action": "replied", "case_ids": [case_id]},
        headers=REQUEST_HEADERS,
    )
    assert replied.status_code == 200, replied.text
    assert replied.json() == {
        "action": "replied",
        "changed": 1,
        "message": "1 case marked replied",
    }
    assert store.doc_replied(uid) is True
    after_reply = client.get("/api/gst/proceedings").json()
    assert after_reply["cases"][0]["responded"] is True
    assert after_reply["cases"][0]["status"] == "Replied"
    assert after_reply["kpis"]["replied"] == 1

    replied_again = client.post(
        url,
        json={"action": "replied", "case_ids": [case_id]},
        headers=REQUEST_HEADERS,
    )
    assert replied_again.status_code == 200
    assert replied_again.json()["changed"] == 0
    assert replied_again.json()["message"] == (
        "No cases to mark replied"
    )


def test_gst_close_expands_proceeding_chain(build_client, vault, tmp_path):
    _add_gst_client(vault)
    base = _write_gst(tmp_path, [
        _gst_notice(
            index=1,
            notice_type="DRC-07",
            ref_id="ORD-1",
            section="73",
            status="Order passed",
            responded=True,
            is_order=True,
            files=[],
            order_files=["order-01/order.pdf"],
        ),
        _gst_notice(
            index=2,
            notice_type="Appeal",
            ref_id="APP-1",
            section="",
            issued_on="01-Feb-2020",
            case_tpe_cd="APPEL",
            case_type_name="First Appeal",
            details=[{"appealed_order": "ORD-1"}],
            files=["appeal-01/appeal.pdf"],
        ),
    ])
    _write_file(base, "order-01/order.pdf", GST_BYTES)
    _write_file(base, "appeal-01/appeal.pdf", GST_BYTES)
    vault.update_setting("download_root_dir", str(tmp_path))
    client, _ctx = build_client()
    appeal_id = f"{GST_USERNAME}:02"

    closed = client.post(
        "/api/gst/proceedings/action",
        json={"action": "close", "case_ids": [appeal_id]},
        headers=REQUEST_HEADERS,
    )
    assert closed.status_code == 200, closed.text
    assert closed.json()["changed"] == 2
    assert closed.json()["message"] == "2 cases closed"

    cases = client.get("/api/gst/proceedings").json()["cases"]
    assert len(cases) == 2
    assert all(case["case_open"] is False for case in cases)


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

def test_proceedings_require_auth_in_token_mode(
    build_client, vault, tmp_path
):
    token = ensure_access_token(vault)
    vault.add_update_assessee(
        name=CLIENT,
        pan=PAN,
        dob=DOB,
        password=PASSWORD,
        gst_username=GST_USERNAME,
        gst_password=PASSWORD,
        enable_income_tax=True,
        enable_gst=True,
        enable_tds=False,
    )
    _write_eproc(tmp_path)
    base = _write_gst(tmp_path, [_gst_notice()])
    _write_file(base, "notice-01/n1.pdf", GST_BYTES)
    vault.update_setting("download_root_dir", str(tmp_path))
    client, _ctx = build_client(auth_mode="token")
    eproc_id = f"{PAN}:01:AY_2025_26"
    gst_id = f"{GST_USERNAME}:01"

    gets = (
        ("/api/income-tax/proceedings", {}),
        ("/api/income-tax/proceedings/file", {
            "case_id": eproc_id, "path": "notice-01/notice.pdf",
        }),
        ("/api/gst/proceedings", {}),
        ("/api/gst/proceedings/file", {
            "case_id": gst_id, "path": "notice-01/n1.pdf",
        }),
    )
    for url, params in gets:
        res = client.get(url, params=params)
        assert res.status_code == 401, url
        assert res.json()["detail"] == "Sign in required."

    posts = (
        ("/api/income-tax/proceedings/case",
         {"case_id": eproc_id, "closed": True}),
        ("/api/gst/proceedings/action",
         {"action": "close", "case_ids": [gst_id]}),
    )
    for url, payload in posts:
        res = client.post(url, json=payload, headers=REQUEST_HEADERS)
        assert res.status_code == 401, url
        assert res.json()["detail"] == "Sign in required."

    login = client.post(
        "/api/auth/login", json={"token": token}, headers=REQUEST_HEADERS
    )
    assert login.status_code == 200

    eproc_res = client.get("/api/income-tax/proceedings")
    assert eproc_res.status_code == 200
    assert len(eproc_res.json()["cases"]) == 1
    gst_res = client.get("/api/gst/proceedings")
    assert gst_res.status_code == 200
    assert len(gst_res.json()["cases"]) == 1

    eproc_close = client.post(
        posts[0][0], json=posts[0][1], headers=REQUEST_HEADERS
    )
    assert eproc_close.status_code == 200
    gst_close = client.post(
        posts[1][0], json=posts[1][1], headers=REQUEST_HEADERS
    )
    assert gst_close.status_code == 200
    assert gst_close.json()["changed"] == 1

    combined = eproc_res.text + gst_res.text + eproc_close.text + gst_close.text
    assert token not in combined
    assert str(tmp_path) not in combined
    assert PASSWORD not in combined
    assert DOB not in combined
