# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the F-74 Phase 3 GST workspace API (synthetic data only)."""

from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path

import pytest

from core.gst_reports import registry as gst_report_registry
from core.gst_reports import workbook as gst_workbook
from core.gst_reports.model import ReportResult
from core.gst_returns import query as gst_query
from core.gst_returns import store as gst_store
from core.gst_returns.helpers import financial_year_choices
from core.gst_returns.model import (
    LedgerWindow,
    Provenance,
    ReturnRecord,
    report_uid,
)
from server.auth import ensure_access_token

PAN = "AABCP1234F"
GST_USERNAME = "GSTUSER01"
CLIENT_NAME = "Sample Client"
DOB = "01-01-1990"
PASSWORD = "testpass"
GSTIN = "00AAAAA0000A0Z0"
FY = "2025-26"

CLIENT_FOLDER = f"{PAN}-{CLIENT_NAME}"


def _write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def _add_sample_client(
    vault,
    *,
    name: str = CLIENT_NAME,
    pan: str = PAN,
    dob: str = DOB,
    password: str = PASSWORD,
    gst_username: str = GST_USERNAME,
) -> str:
    return vault.add_update_assessee(
        name=name,
        pan=pan,
        dob=dob,
        password=password,
        gst_username=gst_username,
        gst_password=PASSWORD if gst_username else "",
        enable_income_tax=True,
        enable_gst=bool(gst_username),
        enable_tds=False,
    )


def _seed_return(
    client_dir: Path,
    code: str,
    period: str,
    payload: dict,
    *,
    fy: str = FY,
    gstin: str = GSTIN,
    status: str = "ok",
    arn: str = "ARN-SAMPLE-0001",
    filed_on: str = "20-05-2025",
    fetched_at: str = "2026-01-01T10:00:00+00:00",
) -> ReturnRecord:
    path = gst_store.report_path(
        str(client_dir), fy, code, gstin, period, ext="json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle)
    record = ReturnRecord(
        report_uid=report_uid(client_dir.name, gstin, code, period),
        client_key=client_dir.name,
        gstin=gstin,
        fy_key=fy,
        period_key=period,
        report_code=code,
        status=status,
        arn=arn,
        filed_on=filed_on,
        fetched_at=fetched_at,
        provenance=Provenance(host="return.gst.gov.in"),
    )
    if status == "ok":
        gst_store.attach_file(str(client_dir), record.files, path, format="json")
    else:
        try:
            os.unlink(path)
        except OSError:
            pass
    gst_store.upsert_return(str(client_dir), record)
    return record


def _seed_ledger(
    client_dir: Path,
    *,
    ledger_code: str = "CREDIT",
    gstin: str = GSTIN,
    start: str = "2025-04-01",
    end: str = "2025-04-30",
) -> LedgerWindow:
    path = gst_store.ledger_path(
        str(client_dir), FY, ledger_code, gstin, start, end, ext="json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Path(path).write_text('{"ledger": []}', encoding="utf-8")
    window = LedgerWindow(
        ledger_code=ledger_code,
        gstin=gstin,
        start=start,
        end=end,
        status="ok",
        fetched_at="2026-01-01T10:00:00+00:00",
    )
    gst_store.attach_file(str(client_dir), window.files, path, format="json")
    gst_store.upsert_ledger_window(str(client_dir), window)
    return window


def _gstr1_payload() -> dict:
    return {
        "b2b": [
            {
                "ctin": "11BBBBB1111B1Z1",
                "inv": [
                    {
                        "inum": "INV-1",
                        "idt": "01-04-2025",
                        "val": "1180",
                        "pos": "11",
                        "rchrg": "N",
                        "itms": [
                            {
                                "num": 1,
                                "itm_det": {
                                    "rt": 18,
                                    "txval": "1000",
                                    "iamt": "180",
                                    "camt": "0",
                                    "samt": "0",
                                    "csamt": "0",
                                },
                            }
                        ],
                    }
                ],
            }
        ]
    }


def _gstr3b_payload() -> dict:
    return {
        "data": {
            "osup_det": {
                "txval": "1000",
                "iamt": "180",
                "camt": "0",
                "samt": "0",
                "csamt": "0",
            },
            "itc_elg": {
                "itc_avl": [
                    {
                        "ty": "OTH",
                        "iamt": "90",
                        "camt": "0",
                        "samt": "0",
                        "csamt": "0",
                    }
                ]
            },
        }
    }


def _gstr2b_payload() -> dict:
    return {
        "data": {
            "fc": 1,
            "itcsumm": {"itcavl": {"iamt": "90", "camt": "0", "samt": "0", "csamt": "0"}},
            "b2b": [],
        }
    }


def _assert_no_secrets(text: str) -> None:
    for secret in (PASSWORD, DOB):
        assert secret not in text
    lowered = text.lower()
    assert "password" not in lowered
    assert "gst_password" not in lowered
    assert "_enc" not in lowered


def _require_symlink(src: Path, dst: Path) -> None:
    try:
        os.symlink(src, dst, target_is_directory=src.is_dir())
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"Symlinks are not available on this platform: {exc}")


# ---------------------------------------------------------------------------
# Overview
# ---------------------------------------------------------------------------

def test_gst_overview_empty_client(build_client, vault, tmp_path):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault)
    client, _ctx = build_client()

    res = client.get("/api/gst/overview", params={"client_id": client_id})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["client_id"] == client_id
    assert body["fy"] == ""
    assert body["fy_choices"] == financial_year_choices(date.today().year)
    assert body["fy_choices"]
    assert body["returns"] == []
    assert body["ledgers"] == []
    assert body["gstins"] == []

    reports = body["reports"]
    assert reports
    expected_codes = [spec.code for spec in gst_report_registry.reports()]
    assert [item["code"] for item in reports] == expected_codes
    for item in reports:
        assert set(item) == {"code", "title", "description", "needs", "grain"}
        assert isinstance(item["needs"], list)
    _assert_no_secrets(res.text)

    unknown = client.get("/api/gst/overview", params={"client_id": "missing"})
    assert unknown.status_code == 404
    assert unknown.json()["detail"] == "Client not found."


def test_gst_overview_lists_returns_ledgers_reports_and_gstins(
    build_client, vault, tmp_path
):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault)
    client_dir = tmp_path / CLIENT_FOLDER

    _seed_return(client_dir, "GSTR1", "042025", _gstr1_payload())
    _seed_return(client_dir, "GSTR1", "052025", _gstr1_payload())
    _seed_return(client_dir, "GSTR3B", "052025", _gstr3b_payload())
    _seed_ledger(client_dir)

    # A malformed stored metadata entry must be ignored rather than break the page.
    bad_folder = Path(gst_store.report_dir(
        str(client_dir), FY, "GSTR2B"))
    bad_folder.mkdir(parents=True, exist_ok=True)
    gst_store.save_meta(str(bad_folder), {
        "records": {"bad": {"report_code": "GSTR2B"}}
    })

    client, _ctx = build_client()
    res = client.get("/api/gst/overview", params={"client_id": client_id})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["fy"] == ""
    assert body["gstins"] == [GSTIN]

    returns = body["returns"]
    assert len(returns) == 3
    periods = [item["period_key"] for item in returns]
    assert periods[0] == "052025"
    assert periods[-1] == "042025"

    first = next(
        item for item in returns
        if item["report_code"] == "GSTR1" and item["period_key"] == "042025"
    )
    assert first["report_title"] == "GSTR-1"
    assert first["gstin"] == GSTIN
    assert first["fy_key"] == FY
    assert first["period_label"] == "Apr-2025"
    assert first["status"] == "ok"
    assert first["arn"] == "ARN-SAMPLE-0001"
    assert first["filed_on"] == "20-05-2025"
    assert first["fetched_at"] == "2026-01-01T10:00:00+00:00"
    assert len(first["files"]) == 1
    entry = first["files"][0]
    assert set(entry) == {"name", "rel_path", "format"}
    assert entry["format"] == "json"
    assert entry["rel_path"].startswith("GST-Returns/2025-26/GSTR1/")
    assert entry["name"] == entry["rel_path"].rsplit("/", 1)[-1]

    ledgers = body["ledgers"]
    assert len(ledgers) == 1
    ledger = ledgers[0]
    assert ledger["ledger_code"] == "CREDIT"
    assert ledger["ledger_title"] == "Electronic Credit Ledger"
    assert ledger["gstin"] == GSTIN
    assert ledger["start"] == "2025-04-01"
    assert ledger["end"] == "2025-04-30"
    assert ledger["status"] == "ok"
    assert ledger["files"][0]["format"] == "json"
    assert ledger["files"][0]["name"].endswith(".json")

    filtered = client.get(
        "/api/gst/overview",
        params={"client_id": client_id, "fy": "2024-25"},
    )
    assert filtered.status_code == 200, filtered.text
    filtered_body = filtered.json()
    assert filtered_body["fy"] == "2024-25"
    assert filtered_body["returns"] == []

    scoped = client.get(
        "/api/gst/overview",
        params={"client_id": client_id, "fy": FY},
    )
    assert scoped.status_code == 200, scoped.text
    assert len(scoped.json()["returns"]) == 3
    _assert_no_secrets(res.text)


# ---------------------------------------------------------------------------
# Preview
# ---------------------------------------------------------------------------

def test_gst_preview_returns_tables_and_reports_missing_returns(
    build_client, vault, tmp_path
):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault)
    client_dir = tmp_path / CLIENT_FOLDER
    _seed_return(client_dir, "GSTR1", "042025", _gstr1_payload())

    client, _ctx = build_client()
    res = client.get(
        "/api/gst/returns/preview",
        params={
            "client_id": client_id,
            "report_code": "GSTR1",
            "period": "042025",
            "gstin": GSTIN,
            "fy": FY,
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert isinstance(body["tables"], list)
    assert body["tables"]
    for table in body["tables"]:
        assert set(table) == {"name", "headers", "rows"}
        assert isinstance(table["headers"], list)
        assert isinstance(table["rows"], list)
    _assert_no_secrets(res.text)

    missing = client.get(
        "/api/gst/returns/preview",
        params={
            "client_id": client_id,
            "report_code": "GSTR1",
            "period": "032025",
            "gstin": GSTIN,
            "fy": FY,
        },
    )
    assert missing.status_code == 404
    assert missing.json()["detail"] == "That return was not found on the server."

    wrong_gstin = client.get(
        "/api/gst/returns/preview",
        params={
            "client_id": client_id,
            "report_code": "GSTR1",
            "period": "042025",
            "gstin": "99ZZZZZ9999Z9Z9",
            "fy": FY,
        },
    )
    assert wrong_gstin.status_code == 404
    assert wrong_gstin.json()["detail"] == "That return was not found on the server."

    unknown = client.get(
        "/api/gst/returns/preview",
        params={
            "client_id": "missing",
            "report_code": "GSTR1",
            "period": "042025",
        },
    )
    assert unknown.status_code == 404
    assert unknown.json()["detail"] == "Client not found."


def test_gst_preview_maps_parser_errors_to_plain_400(
    build_client, vault, tmp_path, monkeypatch
):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault)
    client_dir = tmp_path / CLIENT_FOLDER
    _seed_return(client_dir, "GSTR1", "042025", _gstr1_payload())

    def boom(client_dir, record):
        raise RuntimeError("secret parser detail C:/private/path")

    monkeypatch.setattr(gst_query, "preview_tables", boom)
    client, _ctx = build_client()
    res = client.get(
        "/api/gst/returns/preview",
        params={
            "client_id": client_id,
            "report_code": "GSTR1",
            "period": "042025",
            "gstin": GSTIN,
        },
    )
    assert res.status_code == 400
    assert res.json()["detail"] == "This return could not be previewed."
    assert "secret" not in res.text
    assert str(tmp_path) not in res.text


# ---------------------------------------------------------------------------
# File download
# ---------------------------------------------------------------------------

def test_gst_file_download_and_path_safety(build_client, vault, tmp_path):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault)
    client_dir = tmp_path / CLIENT_FOLDER
    rel = "GST-Returns/2025-26/GSTR1/return.json"
    _write(client_dir / "GST-Returns" / "2025-26" / "GSTR1" / "return.json",
           b'{"ok": true}')
    _write(tmp_path / "outside.txt", b"outside")

    client, _ctx = build_client()
    res = client.get(
        "/api/gst/file",
        params={"client_id": client_id, "rel_path": rel},
    )
    assert res.status_code == 200, res.text
    assert res.content == b'{"ok": true}'
    assert res.headers["content-type"].startswith("application/json")
    disposition = res.headers.get("content-disposition", "").lower()
    assert "attachment" in disposition
    assert "return.json" in disposition

    # Backslash separators from the browser are accepted after normalisation.
    backslash = client.get(
        "/api/gst/file",
        params={
            "client_id": client_id,
            "rel_path": rel.replace("/", "\\"),
        },
    )
    assert backslash.status_code == 200
    assert backslash.content == b'{"ok": true}'

    bad_paths = (
        "",
        "../outside.txt",
        "sub/../../outside.txt",
        "..\\outside.txt",
        "/etc/passwd",
        "C:/Windows/win.ini",
        "C:\\Windows\\win.ini",
        "bad\x00name.txt",
        "GST-Returns",
    )
    for bad_path in bad_paths:
        bad = client.get(
            "/api/gst/file",
            params={"client_id": client_id, "rel_path": bad_path},
        )
        assert bad.status_code in (400, 404), bad_path
        detail = bad.json().get("detail")
        assert isinstance(detail, str) and detail
        assert "Traceback" not in bad.text
        assert str(tmp_path) not in bad.text

    missing = client.get(
        "/api/gst/file",
        params={"client_id": client_id, "rel_path": "GST-Returns/missing.json"},
    )
    assert missing.status_code == 404
    assert missing.json()["detail"] == "That file was not found."

    unknown = client.get(
        "/api/gst/file",
        params={"client_id": "missing", "rel_path": rel},
    )
    assert unknown.status_code == 404
    assert unknown.json()["detail"] == "Client not found."


def test_gst_file_rejects_symlink_escape(build_client, vault, tmp_path):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault)
    client_dir = tmp_path / CLIENT_FOLDER
    _write(client_dir / "GST-Returns" / "inside.txt", b"inside")
    outside = tmp_path / "outside.txt"
    _write(outside, b"outside")
    _require_symlink(outside, client_dir / "GST-Returns" / "escape.txt")

    client, _ctx = build_client()
    res = client.get(
        "/api/gst/file",
        params={
            "client_id": client_id,
            "rel_path": "GST-Returns/escape.txt",
        },
    )
    assert res.status_code in (400, 404)
    assert str(tmp_path) not in res.text


# ---------------------------------------------------------------------------
# Reconciliation download
# ---------------------------------------------------------------------------

def test_gst_reconciliation_download_validation(build_client, vault, tmp_path):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault)
    client, _ctx = build_client()

    bad_fy = client.get(
        "/api/gst/reconciliation/download",
        params={"client_id": client_id, "fy": "2025-99", "report_code": "THREE_WAY"},
    )
    assert bad_fy.status_code == 400
    assert bad_fy.json()["detail"] == "Choose a valid financial year."

    bad_report = client.get(
        "/api/gst/reconciliation/download",
        params={"client_id": client_id, "fy": FY, "report_code": "NOT_A_REPORT"},
    )
    assert bad_report.status_code == 404
    assert bad_report.json()["detail"] == "Report not found."

    no_data = client.get(
        "/api/gst/reconciliation/download",
        params={"client_id": client_id, "fy": FY, "report_code": "THREE_WAY"},
    )
    assert no_data.status_code == 400
    assert no_data.json()["detail"] == "No GST returns are stored for this client and year."

    unknown = client.get(
        "/api/gst/reconciliation/download",
        params={"client_id": "missing", "fy": FY, "report_code": "THREE_WAY"},
    )
    assert unknown.status_code == 404
    assert unknown.json()["detail"] == "Client not found."

    # Records exist, but not for the requested GSTIN.
    client_dir = tmp_path / CLIENT_FOLDER
    _seed_return(client_dir, "GSTR1", "042025", _gstr1_payload())
    wrong_gstin = client.get(
        "/api/gst/reconciliation/download",
        params={
            "client_id": client_id,
            "fy": FY,
            "report_code": "THREE_WAY",
            "gstin": "99ZZZZZ9999Z9Z9",
        },
    )
    assert wrong_gstin.status_code == 400
    assert "GSTIN" in wrong_gstin.json()["detail"]


def test_gst_reconciliation_download_success_cleans_temp_and_hides_errors(
    build_client, vault, tmp_path, monkeypatch
):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault)
    client_dir = tmp_path / CLIENT_FOLDER
    _seed_return(client_dir, "GSTR1", "042025", _gstr1_payload())

    built: dict = {}
    written: dict = {}

    def fake_build(self, context):
        built["code"] = self.code
        built["gstin"] = context.gstin
        built["fy"] = context.fy_key
        built["client"] = context.client_name
        return ReportResult(code=self.code, title=self.title)

    def fake_save(client_dir_arg, result, *, client="", gstin="", fy="", generated=None):
        written["root"] = client_dir_arg
        folder = Path(client_dir_arg) / "GST-Reports" / fy
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "report.xlsx"
        path.write_bytes(b"PK\x03\x04fake-xlsx")
        written["path"] = str(path)
        return str(path)

    monkeypatch.setattr(gst_report_registry.ReportSpec, "build", fake_build)
    monkeypatch.setattr(gst_workbook, "save_report_workbook", fake_save)

    client, _ctx = build_client()
    res = client.get(
        "/api/gst/reconciliation/download",
        params={"client_id": client_id, "fy": FY, "report_code": "THREE_WAY"},
    )
    assert res.status_code == 200, res.text
    assert res.content == b"PK\x03\x04fake-xlsx"
    assert res.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    disposition = res.headers.get("content-disposition", "").lower()
    assert "attachment" in disposition
    assert f"gst-reconciliation-three_way-{FY}.xlsx" in disposition
    assert built == {
        "code": "THREE_WAY",
        "gstin": GSTIN,
        "fy": FY,
        "client": CLIENT_NAME,
    }
    # The temporary workbook and its temp folder are removed after the download.
    assert not Path(written["path"]).exists()
    assert not Path(written["root"]).exists()
    assert str(tmp_path) not in res.text

    # A builder failure maps to a plain 400 without leaking its internal message.
    def failing_build(self, context):
        raise RuntimeError("C:/private/server/path failed")

    monkeypatch.setattr(gst_report_registry.ReportSpec, "build", failing_build)
    failed = client.get(
        "/api/gst/reconciliation/download",
        params={"client_id": client_id, "fy": FY, "report_code": "THREE_WAY"},
    )
    assert failed.status_code == 400
    assert failed.json()["detail"] == (
        "The report could not be generated. Make sure the needed GST returns are downloaded."
    )
    assert "private" not in failed.text
    assert str(tmp_path) not in failed.text

    # ValueError keeps its plain message.
    def value_error_build(self, context):
        raise ValueError("No return is stored for this month.")

    monkeypatch.setattr(gst_report_registry.ReportSpec, "build", value_error_build)
    val_err = client.get(
        "/api/gst/reconciliation/download",
        params={"client_id": client_id, "fy": FY, "report_code": "THREE_WAY"},
    )
    assert val_err.status_code == 400
    assert val_err.json()["detail"] == "No return is stored for this month."
    _assert_no_secrets(failed.text)


def test_gst_reconciliation_download_real_workbook(
    build_client, vault, tmp_path
):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault)
    client_dir = tmp_path / CLIENT_FOLDER
    _seed_return(client_dir, "GSTR1", "042025", _gstr1_payload())
    _seed_return(client_dir, "GSTR3B", "042025", _gstr3b_payload())
    _seed_return(client_dir, "GSTR2B", "042025", _gstr2b_payload())

    client, _ctx = build_client()
    res = client.get(
        "/api/gst/reconciliation/download",
        params={"client_id": client_id, "fy": FY, "report_code": "THREE_WAY"},
    )
    assert res.status_code == 200, res.text
    assert res.content.startswith(b"PK")
    disposition = res.headers.get("content-disposition", "").lower()
    assert f"gst-reconciliation-three_way-{FY}.xlsx" in disposition
    # The download must not leave a report copy inside the client's folder.
    assert not (client_dir / "GST-Reports").exists()


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

def test_gst_endpoints_require_auth_in_token_mode(build_client, vault, tmp_path):
    vault.update_setting("download_root_dir", str(tmp_path))
    ensure_access_token(vault)
    client_id = _add_sample_client(vault)
    client_dir = tmp_path / CLIENT_FOLDER
    _seed_return(client_dir, "GSTR1", "042025", _gstr1_payload())

    client, _ctx = build_client(auth_mode="token")
    requests = (
        ("/api/gst/overview", {"client_id": client_id}),
        (
            "/api/gst/returns/preview",
            {
                "client_id": client_id,
                "report_code": "GSTR1",
                "period": "042025",
                "gstin": GSTIN,
            },
        ),
        (
            "/api/gst/file",
            {
                "client_id": client_id,
                "rel_path": "GST-Returns/2025-26/GSTR1/return.json",
            },
        ),
        (
            "/api/gst/reconciliation/download",
            {"client_id": client_id, "fy": FY, "report_code": "THREE_WAY"},
        ),
    )
    for url, params in requests:
        res = client.get(url, params=params)
        assert res.status_code == 401, url
        assert res.json()["detail"] == "Sign in required."
