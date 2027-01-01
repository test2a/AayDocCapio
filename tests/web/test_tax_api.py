# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the F-74 Phase 3 Income Tax and TDS workspace API (synthetic data only)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.parse import quote

from automation.challan_index import (
    classify_status,
    format_size,
    format_timestamp,
)
from server.auth import ensure_access_token

REQUEST_HEADERS = {"X-Requested-With": "AayDocCapioWeb"}

PAN = "AABCP1234F"
TAN = "ABCD12345E"
OTHER_PAN = "AAACP3456F"
CLIENT_NAME = "Sample Client"
TDS_CLIENT_NAME = "Sample Deductor"
DOB = "01-01-1990"
PASSWORD = "testpass"

RETURN_ROW_FIELDS = {
    "pan",
    "client_id",
    "name",
    "year",
    "status",
    "status_date",
    "filing_date",
    "ack_no",
    "section",
    "revised_section",
    "refund_status",
    "filed",
    "revised",
    "rectified",
    "e_verified",
    "processed",
    "everify_pending",
}

CHALLAN_FIELDS = {
    "id",
    "filename",
    "client_id",
    "client_label",
    "client_name",
    "year",
    "status",
    "doc_type",
    "payment_type",
    "size_label",
    "modified",
    "download_url",
}


def _add_pan_client(vault) -> str:
    return vault.add_update_assessee(
        name=CLIENT_NAME,
        pan=PAN,
        dob=DOB,
        password=PASSWORD,
        enable_income_tax=True,
        enable_gst=False,
        enable_tds=False,
    )


def _add_tan_client(vault) -> str:
    return vault.add_update_assessee(
        name=TDS_CLIENT_NAME,
        pan=TAN,
        dob="",
        password="",
        tds_username=TAN,
        tds_password=PASSWORD,
        enable_income_tax=False,
        enable_gst=False,
        enable_tds=True,
    )


def _write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def _seed_return_status(vault) -> None:
    vault.record_return_status(
        PAN,
        "AY 2025-26",
        status="Processed",
        status_date="Aug 3, 2026",
        filing_date="Jul 10, 2026",
        ack_no="123456789012345",
        filed=True,
        section="139(1)",
        revised=False,
        revised_section="",
        rectified=False,
        e_verified=True,
        processed=True,
        refund_status="paid",
        everify_pending=False,
    )
    vault.record_return_status(
        PAN,
        "AY 2024-25",
        status="Filed",
        filing_date="Jul 15, 2024",
        ack_no="987654321098765",
        section="139(1)",
        refund_status="",
    )
    vault.record_return_status(
        OTHER_PAN,
        "AY 2023-24",
        status="Not Filed",
    )


def _seed_challans(vault, root: Path):
    vault.update_setting("download_root_dir", str(root))
    pan_client_id = _add_pan_client(vault)
    tan_client_id = _add_tan_client(vault)

    paid_folder = "Tax Challans (Paid)"
    assert classify_status(paid_folder) == "Paid"

    income_bytes = b"%PDF-1.4\nsample income tax challan\n"
    tds_bytes = b"%PDF-1.4\nsample tds challan\n"

    income_rel = (
        f"{PAN}-{CLIENT_NAME}/AY_2025-26/{paid_folder}/"
        f"{PAN}-Challan-2025_26-CIN123-Advance_Tax.pdf"
    )
    tds_rel = (
        f"{TAN}-{TDS_CLIENT_NAME}/TY_2025-26/{paid_folder}/"
        f"{TAN}-Challan-2025_26-CIN123-TDS_TCS_Payable_by_Taxpayer_200.pdf"
    )
    _write(root / income_rel, income_bytes)
    _write(root / tds_rel, tds_bytes)
    return {
        "pan_client_id": pan_client_id,
        "tan_client_id": tan_client_id,
        "income_rel": income_rel,
        "tds_rel": tds_rel,
        "income_bytes": income_bytes,
        "tds_bytes": tds_bytes,
    }


def _collect_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str):
                yield key
            yield from _collect_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _collect_strings(item)


def _assert_no_secret_strings(text: str) -> None:
    for secret in (PASSWORD, DOB):
        assert secret not in text
    lowered = text.lower()
    assert "password" not in lowered
    assert "dob" not in lowered
    assert "_enc" not in lowered


def _assert_no_root_path(payload, root: Path) -> None:
    raw_root = str(root)
    posix_root = root.as_posix()
    for text in _collect_strings(payload):
        assert raw_root not in text, text
        assert posix_root not in text, text


# ---------------------------------------------------------------------------
# Return status
# ---------------------------------------------------------------------------

def test_return_status_empty_returns_empty_lists(build_client):
    client, _ = build_client()
    res = client.get("/api/income-tax/return-status")
    assert res.status_code == 200
    body = res.json()
    assert body["years"] == []
    assert body["rows"] == []
    assert body["year_options"]
    assert all(set(item) == {"value", "label"} for item in body["year_options"])


def test_return_status_rows_years_filter_and_client_mapping(build_client, vault):
    client_id = _add_pan_client(vault)
    _seed_return_status(vault)
    client, _ = build_client()

    res = client.get("/api/income-tax/return-status")
    assert res.status_code == 200
    body = res.json()
    assert set(body.keys()) == {"years", "rows", "year_options"}
    assert body["years"] == ["AY 2025-26", "AY 2024-25", "AY 2023-24"]
    assert len(body["rows"]) == 3
    for row in body["rows"]:
        assert set(row.keys()) == RETURN_ROW_FIELDS

    by_key = {(row["pan"], row["year"]): row for row in body["rows"]}
    current = by_key[(PAN, "AY 2025-26")]
    assert current == {
        "pan": PAN,
        "client_id": client_id,
        "name": CLIENT_NAME,
        "year": "AY 2025-26",
        "status": "Processed",
        "status_date": "Aug 3, 2026",
        "filing_date": "Jul 10, 2026",
        "ack_no": "123456789012345",
        "section": "139(1)",
        "revised_section": "",
        "refund_status": "paid",
        "filed": True,
        "revised": False,
        "rectified": False,
        "e_verified": True,
        "processed": True,
        "everify_pending": False,
    }

    older = by_key[(PAN, "AY 2024-25")]
    assert older["client_id"] == client_id
    assert older["name"] == CLIENT_NAME
    assert older["status"] == "Filed"
    assert older["status_date"] == ""
    assert older["filing_date"] == "Jul 15, 2024"
    assert older["ack_no"] == "987654321098765"
    assert older["section"] == "139(1)"
    assert older["revised_section"] == ""
    assert older["refund_status"] == ""

    unmapped = by_key[(OTHER_PAN, "AY 2023-24")]
    assert unmapped["client_id"] == ""
    assert unmapped["name"] == ""
    assert unmapped["status"] == "Not Filed"
    assert unmapped["filing_date"] == ""

    filtered = client.get(
        "/api/income-tax/return-status", params={"year": "AY 2025-26"}
    )
    assert filtered.status_code == 200
    filtered_body = filtered.json()
    assert filtered_body["years"] == body["years"]
    assert len(filtered_body["rows"]) == 1
    assert filtered_body["rows"][0]["year"] == "AY 2025-26"
    assert filtered_body["rows"][0]["pan"] == PAN

    none = client.get(
        "/api/income-tax/return-status", params={"year": "AY 2099-00"}
    )
    assert none.status_code == 200
    assert none.json()["years"] == body["years"]
    assert none.json()["rows"] == []

    _assert_no_secret_strings(res.text)
    _assert_no_secret_strings(filtered.text)


def test_return_status_ignores_non_dict_entries(build_client, vault):
    client_id = _add_pan_client(vault)
    vault.record_return_status(PAN, "AY 2025-26", status="Processed")
    raw = vault._get_raw()
    history = raw.setdefault("return_status_history", {})
    history["BROKEN"] = "not-a-dict"
    history[PAN]["AY 2099-00"] = "not-a-dict"
    vault._save_raw(raw)

    client, _ = build_client()
    res = client.get("/api/income-tax/return-status")
    assert res.status_code == 200
    body = res.json()
    assert body["years"] == ["AY 2025-26"]
    assert len(body["rows"]) == 1
    assert body["rows"][0]["pan"] == PAN
    assert body["rows"][0]["client_id"] == client_id
    assert body["rows"][0]["year"] == "AY 2025-26"


# ---------------------------------------------------------------------------
# Challans list
# ---------------------------------------------------------------------------

def test_income_tax_and_tds_challans_list_filter_and_fields(
    build_client, vault, tmp_path
):
    seeded = _seed_challans(vault, tmp_path)
    client, _ = build_client()

    income_res = client.get("/api/income-tax/challans")
    assert income_res.status_code == 200
    income_body = income_res.json()
    assert set(income_body.keys()) == {"challans"}
    assert len(income_body["challans"]) == 1
    income = income_body["challans"][0]
    assert set(income.keys()) == CHALLAN_FIELDS
    assert income["id"] == seeded["income_rel"]
    assert income["filename"] == seeded["income_rel"].rsplit("/", 1)[-1]
    assert income["client_id"] == seeded["pan_client_id"]
    assert income["client_label"] == PAN
    assert income["client_name"] == CLIENT_NAME
    assert income["year"] == "AY 2025-26"
    assert income["status"] == "Paid"
    assert income["doc_type"] == "Income Tax"
    assert income["payment_type"] == "Advance Tax"
    assert income["size_label"] == format_size(len(seeded["income_bytes"]))
    expected_mtime = (tmp_path / seeded["income_rel"]).stat().st_mtime
    assert income["modified"] == format_timestamp(expected_mtime)
    assert income["download_url"] == (
        "/api/income-tax/challans/download?path="
        + quote(seeded["income_rel"], safe="/")
    )

    tds_res = client.get("/api/tds/challans")
    assert tds_res.status_code == 200
    tds_body = tds_res.json()
    assert set(tds_body.keys()) == {"challans"}
    assert len(tds_body["challans"]) == 1
    tds = tds_body["challans"][0]
    assert set(tds.keys()) == CHALLAN_FIELDS
    assert tds["id"] == seeded["tds_rel"]
    assert tds["filename"] == seeded["tds_rel"].rsplit("/", 1)[-1]
    assert tds["client_id"] == seeded["tan_client_id"]
    assert tds["client_label"] == TAN
    assert tds["client_name"] == TDS_CLIENT_NAME
    assert tds["year"] == "TY 2025-26"
    assert tds["status"] == "Paid"
    assert tds["doc_type"] == "TDS/TCS"
    assert tds["payment_type"] == "TDS/TCS"
    assert tds["size_label"] == format_size(len(seeded["tds_bytes"]))
    assert tds["modified"] == format_timestamp(
        (tmp_path / seeded["tds_rel"]).stat().st_mtime
    )
    assert tds["download_url"] == (
        "/api/tds/challans/download?path="
        + quote(seeded["tds_rel"], safe="/")
    )

    # The two endpoints keep their doc types separate.
    assert income["id"] != tds["id"]
    assert income["doc_type"] != tds["doc_type"]

    # Client filter uses the mapped vault client id.
    assert [
        row["id"]
        for row in client.get(
            "/api/income-tax/challans",
            params={"client_id": seeded["pan_client_id"]},
        ).json()["challans"]
    ] == [seeded["income_rel"]]
    assert client.get(
        "/api/income-tax/challans",
        params={"client_id": seeded["tan_client_id"]},
    ).json()["challans"] == []
    assert [
        row["id"]
        for row in client.get(
            "/api/tds/challans",
            params={"client_id": seeded["tan_client_id"]},
        ).json()["challans"]
    ] == [seeded["tds_rel"]]
    assert client.get(
        "/api/tds/challans",
        params={"client_id": seeded["pan_client_id"]},
    ).json()["challans"] == []

    # Year filter is an exact match on the stored display label.
    assert len(
        client.get(
            "/api/income-tax/challans", params={"year": "AY 2025-26"}
        ).json()["challans"]
    ) == 1
    assert client.get(
        "/api/income-tax/challans", params={"year": "AY 2024-25"}
    ).json()["challans"] == []
    assert len(
        client.get(
            "/api/tds/challans", params={"year": "TY 2025-26"}
        ).json()["challans"]
    ) == 1
    assert client.get(
        "/api/tds/challans", params={"year": "TY 2024-25"}
    ).json()["challans"] == []

    for res in (income_res, tds_res):
        _assert_no_secret_strings(res.text)
        _assert_no_root_path(res.json(), tmp_path)
        assert not os.path.isabs(res.json()["challans"][0]["id"])
        assert ".." not in res.json()["challans"][0]["id"].split("/")


def test_challans_return_empty_when_download_root_missing(
    build_client, vault, tmp_path
):
    _add_pan_client(vault)
    vault.update_setting("download_root_dir", str(tmp_path / "missing-root"))
    client, _ = build_client()

    for path in ("/api/income-tax/challans", "/api/tds/challans"):
        res = client.get(path)
        assert res.status_code == 200
        assert res.json() == {"challans": []}

    download = client.get(
        "/api/income-tax/challans/download", params={"path": "anything.pdf"}
    )
    assert download.status_code == 404
    assert download.json()["detail"] == "That challan file was not found."


# ---------------------------------------------------------------------------
# Challan download
# ---------------------------------------------------------------------------

def test_challan_download_returns_bytes_and_rejects_missing_or_unsafe(
    build_client, vault, tmp_path
):
    seeded = _seed_challans(vault, tmp_path)
    client, _ = build_client()

    listing = client.get("/api/income-tax/challans").json()["challans"]
    download = client.get(listing[0]["download_url"])
    assert download.status_code == 200
    assert download.content == seeded["income_bytes"]
    assert download.headers["content-type"].startswith("application/pdf")
    disposition = download.headers.get("content-disposition", "").lower()
    assert "attachment" in disposition
    assert Path(seeded["income_rel"]).name.lower() in disposition

    by_params = client.get(
        "/api/income-tax/challans/download",
        params={"path": seeded["income_rel"]},
    )
    assert by_params.status_code == 200
    assert by_params.content == seeded["income_bytes"]

    tds_listing = client.get("/api/tds/challans").json()["challans"]
    tds_download = client.get(tds_listing[0]["download_url"])
    assert tds_download.status_code == 200
    assert tds_download.content == seeded["tds_bytes"]
    tds_disposition = tds_download.headers.get("content-disposition", "").lower()
    assert "attachment" in tds_disposition
    assert Path(seeded["tds_rel"]).name.lower() in tds_disposition

    # Wrong endpoint for the doc type is not whitelisted.
    wrong = client.get(
        "/api/tds/challans/download",
        params={"path": seeded["income_rel"]},
    )
    assert wrong.status_code == 404
    assert wrong.json()["detail"] == "That challan file was not found."

    # Unsafe path shapes are rejected with a plain message.
    for unsafe_path in (
        "",
        "../" + seeded["income_rel"],
        "..\\" + seeded["income_rel"],
        str(tmp_path / seeded["income_rel"]),
        "C:/Windows/win.ini",
        seeded["income_rel"] + "\x00",
    ):
        res = client.get(
            "/api/income-tax/challans/download",
            params={"path": unsafe_path},
        )
        assert res.status_code == 400, (unsafe_path, res.text)
        assert res.json()["detail"] == "That file is not allowed."
        assert str(tmp_path) not in res.text

    # Unknown relative path and missing file are 404.
    unknown = client.get(
        "/api/income-tax/challans/download",
        params={"path": "AABCP1234F-Sample Client/unknown.pdf"},
    )
    assert unknown.status_code == 404
    assert unknown.json()["detail"] == "That challan file was not found."

    (tmp_path / seeded["income_rel"]).unlink()
    missing = client.get(
        "/api/income-tax/challans/download",
        params={"path": seeded["income_rel"]},
    )
    assert missing.status_code == 404
    assert missing.json()["detail"] == "That challan file was not found."


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

def test_tax_endpoints_require_auth_in_token_mode(build_client, vault, tmp_path):
    seeded = _seed_challans(vault, tmp_path)
    _seed_return_status(vault)
    token = ensure_access_token(vault)
    client, _ = build_client(auth_mode="token")

    paths = (
        "/api/income-tax/return-status",
        "/api/income-tax/challans",
        "/api/tds/challans",
        "/api/income-tax/challans/download?path="
        + quote(seeded["income_rel"], safe="/"),
        "/api/tds/challans/download?path="
        + quote(seeded["tds_rel"], safe="/"),
    )
    for path in paths:
        res = client.get(path)
        assert res.status_code == 401, path

    login = client.post(
        "/api/auth/login", json={"token": token}, headers=REQUEST_HEADERS
    )
    assert login.status_code == 200

    status_res = client.get("/api/income-tax/return-status")
    assert status_res.status_code == 200
    assert len(status_res.json()["rows"]) == 3

    income_res = client.get("/api/income-tax/challans")
    assert income_res.status_code == 200
    assert len(income_res.json()["challans"]) == 1

    tds_res = client.get("/api/tds/challans")
    assert tds_res.status_code == 200
    assert len(tds_res.json()["challans"]) == 1

    download = client.get(paths[3])
    assert download.status_code == 200
    assert download.content == seeded["income_bytes"]

    combined = json.dumps(
        {
            "status": status_res.json(),
            "income": income_res.json(),
            "tds": tds_res.json(),
        }
    )
    assert token not in combined
    _assert_no_secret_strings(combined)
    _assert_no_root_path(json.loads(combined), tmp_path)
