# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the F-74 Phase 3 full-year GST return preview endpoint (synthetic data)."""

from __future__ import annotations

import json
import os
from pathlib import Path

from core.gst_returns import query as gst_query
from core.gst_returns import store as gst_store
from core.gst_returns.model import (
    Provenance,
    ReportTable,
    ReturnRecord,
    report_uid,
)
from server.auth import ensure_access_token

PAN = "AABCP1234F"
CLIENT_NAME = "Sample Client"
DOB = "01-01-1990"
PASSWORD = "testpass"
GSTIN = "00AAAAA0000A0Z0"
FY = "2025-26"

CLIENT_FOLDER = f"{PAN}-{CLIENT_NAME}"


def _add_sample_client(vault) -> str:
    return vault.add_update_assessee(
        name=CLIENT_NAME,
        pan=PAN,
        dob=DOB,
        password=PASSWORD,
        enable_income_tax=True,
        enable_gst=True,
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


def test_gst_preview_year_combines_stored_months(
    build_client, vault, tmp_path
):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault)
    client_dir = tmp_path / CLIENT_FOLDER
    _seed_return(client_dir, "GSTR1", "042025", _gstr1_payload())
    _seed_return(client_dir, "GSTR1", "052025", _gstr1_payload())

    client, _ctx = build_client()
    res = client.get(
        "/api/gst/returns/preview-year",
        params={
            "client_id": client_id,
            "report_code": "GSTR1",
            "fy": FY,
            "gstin": GSTIN,
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert set(body) == {"tables"}
    assert body["tables"]
    for table in body["tables"]:
        assert set(table) == {"name", "headers", "rows"}
        assert isinstance(table["name"], str)
        assert isinstance(table["headers"], list)
        assert isinstance(table["rows"], list)

    # Every stored month's rows are stacked under a readable month label.
    rows = [
        row
        for table in body["tables"]
        if "Month" in table["headers"]
        for row in table["rows"]
    ]
    assert rows
    assert {row["Month"] for row in rows} >= {"Apr-2025", "May-2025"}
    assert str(tmp_path) not in res.text
    assert PASSWORD not in res.text
    assert DOB not in res.text


def test_gst_preview_year_uses_combined_year_helper(
    build_client, vault, tmp_path, monkeypatch
):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault)
    client_dir = tmp_path / CLIENT_FOLDER
    _seed_return(client_dir, "GSTR1", "042025", _gstr1_payload())
    _seed_return(client_dir, "GSTR1", "052025", _gstr1_payload())

    seen = {}

    def fake_preview_year(client_dir_arg, records, *, period_label=None):
        seen["client_dir"] = client_dir_arg
        seen["periods"] = [record.period_key for record in records]
        assert callable(period_label)
        seen["labels"] = [period_label(period) for period in seen["periods"]]
        return [
            ReportTable(
                name="Summary",
                headers=["Month", "Invoice count"],
                rows=[
                    {"Month": period_label(record.period_key), "Invoice count": 1}
                    for record in records
                ],
            )
        ]

    monkeypatch.setattr(
        gst_query, "preview_tables_for_year", fake_preview_year)
    client, _ctx = build_client()
    res = client.get(
        "/api/gst/returns/preview-year",
        params={
            "client_id": client_id,
            "report_code": "GSTR1",
            "fy": FY,
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body == {
        "tables": [
            {
                "name": "Summary",
                "headers": ["Month", "Invoice count"],
                "rows": [
                    {"Month": "Apr-2025", "Invoice count": 1},
                    {"Month": "May-2025", "Invoice count": 1},
                ],
            }
        ]
    }
    assert seen["periods"] == ["042025", "052025"]
    assert seen["labels"] == ["Apr-2025", "May-2025"]


def test_gst_preview_year_validation_and_missing_data(
    build_client, vault, tmp_path
):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault)
    client_dir = tmp_path / CLIENT_FOLDER
    _seed_return(client_dir, "GSTR1", "042025", _gstr1_payload())

    client, _ctx = build_client()

    bad_fy = client.get(
        "/api/gst/returns/preview-year",
        params={"client_id": client_id, "report_code": "GSTR1", "fy": "2025-99"},
    )
    assert bad_fy.status_code == 400
    assert bad_fy.json()["detail"] == "Choose a valid financial year."

    empty_fy = client.get(
        "/api/gst/returns/preview-year",
        params={"client_id": client_id, "report_code": "GSTR1", "fy": ""},
    )
    assert empty_fy.status_code == 400
    assert empty_fy.json()["detail"] == "Choose a valid financial year."

    unknown_code = client.get(
        "/api/gst/returns/preview-year",
        params={"client_id": client_id, "report_code": "NO_SUCH_CODE", "fy": FY},
    )
    assert unknown_code.status_code == 404
    assert unknown_code.json()["detail"] == "Report not found."

    empty_code = client.get(
        "/api/gst/returns/preview-year",
        params={"client_id": client_id, "report_code": "", "fy": FY},
    )
    assert empty_code.status_code == 404
    assert empty_code.json()["detail"] == "Report not found."

    ledger = client.get(
        "/api/gst/returns/preview-year",
        params={"client_id": client_id, "report_code": "CREDIT", "fy": FY},
    )
    assert ledger.status_code == 400
    assert ledger.json()["detail"] == "Choose a GST return to preview."

    other_fy = client.get(
        "/api/gst/returns/preview-year",
        params={"client_id": client_id, "report_code": "GSTR1", "fy": "2024-25"},
    )
    assert other_fy.status_code == 404
    assert other_fy.json()["detail"] == "That return was not found on the server."

    wrong_gstin = client.get(
        "/api/gst/returns/preview-year",
        params={
            "client_id": client_id,
            "report_code": "GSTR1",
            "fy": FY,
            "gstin": "99ZZZZZ9999Z9Z9",
        },
    )
    assert wrong_gstin.status_code == 404
    assert wrong_gstin.json()["detail"] == "That return was not found on the server."

    other_report = client.get(
        "/api/gst/returns/preview-year",
        params={"client_id": client_id, "report_code": "GSTR3B", "fy": FY},
    )
    assert other_report.status_code == 404
    assert other_report.json()["detail"] == "That return was not found on the server."

    unknown_client = client.get(
        "/api/gst/returns/preview-year",
        params={"client_id": "missing", "report_code": "GSTR1", "fy": FY},
    )
    assert unknown_client.status_code == 404
    assert unknown_client.json()["detail"] == "Client not found."

    for response in (
        bad_fy, empty_fy, unknown_code, empty_code, ledger,
        other_fy, wrong_gstin, other_report, unknown_client,
    ):
        assert str(tmp_path) not in response.text
        assert PASSWORD not in response.text
        assert DOB not in response.text


def test_gst_preview_year_maps_parser_errors_to_plain_400(
    build_client, vault, tmp_path, monkeypatch
):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault)
    client_dir = tmp_path / CLIENT_FOLDER
    _seed_return(client_dir, "GSTR1", "042025", _gstr1_payload())

    def boom(client_dir_arg, records, *, period_label=None):
        raise RuntimeError("secret parser detail C:/private/path")

    monkeypatch.setattr(gst_query, "preview_tables_for_year", boom)
    client, _ctx = build_client()
    res = client.get(
        "/api/gst/returns/preview-year",
        params={"client_id": client_id, "report_code": "GSTR1", "fy": FY},
    )
    assert res.status_code == 400
    assert res.json()["detail"] == "This return could not be previewed."
    assert "secret" not in res.text
    assert "Traceback" not in res.text
    assert str(tmp_path) not in res.text


def test_gst_preview_year_requires_auth_in_token_mode(
    build_client, vault, tmp_path
):
    vault.update_setting("download_root_dir", str(tmp_path))
    ensure_access_token(vault)
    client_id = _add_sample_client(vault)
    client_dir = tmp_path / CLIENT_FOLDER
    _seed_return(client_dir, "GSTR1", "042025", _gstr1_payload())

    client, _ctx = build_client(auth_mode="token")
    res = client.get(
        "/api/gst/returns/preview-year",
        params={"client_id": client_id, "report_code": "GSTR1", "fy": FY},
    )
    assert res.status_code == 401
    assert res.json()["detail"] == "Sign in required."
