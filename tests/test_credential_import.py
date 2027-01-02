# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""P2 tests for F-76 wrong-credentials export/import-back."""

from __future__ import annotations

import csv
import io
import json

import pytest

from core import credential_events
from core.credential_import import (
    EXPORT_COLUMNS,
    CredentialImportError,
    apply_import_rows,
    build_wrong_rows,
    export_bytes,
    format_import_report,
    import_credentials,
    parse_import_file,
)
from vault import VaultManager

PAN = "AABCP1234F"
GST_USER = "GSTLOGIN01"
TDS_USER = "TDSLOGIN01"


@pytest.fixture
def vault(tmp_path):
    return VaultManager(vault_path=str(tmp_path / "tax_vault.json"))


@pytest.fixture(autouse=True)
def _clean_events():
    credential_events.reset()
    yield
    credential_events.reset()


def _add_full_client(vault: VaultManager) -> str:
    return vault.add_update_assessee(
        "Sample Client", PAN, "01-01-1990", "testpass",
        gst_username=GST_USER, gst_password="testpass", enable_gst=True,
        tds_username=TDS_USER, tds_password="testpass", enable_tds=True,
        enable_income_tax=True,
    )


def _flag_all(vault: VaultManager) -> None:
    vault.record_credential_failure(PAN, "income_tax", "Rejected IT login")
    vault.record_credential_failure(PAN, "gst", "Rejected GST login")
    vault.record_credential_failure(PAN, "tds", "Rejected TDS login")


def _csv_bytes(rows: list[dict[str, str]]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(EXPORT_COLUMNS)
    for row in rows:
        writer.writerow([row.get(col, "") for col in EXPORT_COLUMNS])
    return buffer.getvalue().encode("utf-8")


def test_wrong_list_rows_and_csv_export_never_include_password(vault):
    client_id = _add_full_client(vault)
    _flag_all(vault)

    rows = build_wrong_rows(vault)
    assert len(rows) == 3
    assert {r["Portal"] for r in rows} == {"Income Tax", "GST", "TDS"}
    for row in rows:
        assert row["Client ID"] == client_id
        assert row["Name"] == "Sample Client"
        assert row["New Password"] == ""
        assert row["First Flagged"]
        assert row["Last Failed Attempt"]
    assert next(r for r in rows if r["Portal"] == "GST")["Username"] == GST_USER

    csv_data = export_bytes(rows, "csv")
    text = csv_data.decode("utf-8-sig")
    assert "New Password" in text
    assert "testpass" not in text
    parsed = list(csv.DictReader(io.StringIO(text)))
    assert len(parsed) == 3
    assert all(row["New Password"] == "" for row in parsed)


def test_xlsx_round_trip_import_updates_only_matching_portal(vault):
    client_id = _add_full_client(vault)
    _flag_all(vault)

    rows = build_wrong_rows(vault)
    for row in rows:
        if row["Portal"] == "GST":
            row["New Password"] = "newgstpass"
    data = export_bytes(rows, "xlsx")
    assert data[:4] == b"PK\x03\x04"

    parsed = parse_import_file(data, "wrong.xlsx")
    assert len(parsed) == 3
    report = apply_import_rows(vault, parsed)

    assert len(report["updated"]) == 1
    assert report["updated"][0]["client_id"] == client_id
    assert report["updated"][0]["portal"] == "GST"
    assert report["updated"][0]["row"] == 3
    assert report["unmatched"] == []
    # Blank passwords on the other two rows are invalid, not unmatched.
    assert len(report["invalid"]) == 2
    assert {item["row"] for item in report["invalid"]} == {2, 4}

    payload = json.dumps(report)
    assert "newgstpass" not in payload
    assert "testpass" not in payload

    clients = vault.get_all_assessees()
    entry = clients[0]
    assert entry["gst_password"] == "newgstpass"
    assert entry["password"] == "testpass"
    assert entry["tds_password"] == "testpass"
    raw = vault._get_raw()["assessees"][0]
    assert raw["credential_invalid"] is True
    assert set(raw["credential_failures"]) == {"income_tax", "tds"}


def test_import_all_portals_clears_flags_and_resumes_sync(vault):
    _add_full_client(vault)
    _flag_all(vault)
    assert PAN in vault.get_credential_invalid()

    rows = build_wrong_rows(vault)
    data = export_bytes(rows, "csv")
    parsed = parse_import_file(data, "wrong.csv")
    for _, record in parsed:
        record["New Password"] = "newpass"
    report = apply_import_rows(vault, parsed)

    assert len(report["updated"]) == 3
    assert report["unmatched"] == [] and report["invalid"] == []
    raw = vault._get_raw()["assessees"][0]
    assert raw["credential_invalid"] is False
    assert raw["credential_failures"] == {}
    assert vault.get_credential_invalid() == set()
    assert "newpass" not in json.dumps(report)


def test_import_matching_by_pan_gst_and_tds_without_client_id(vault):
    _add_full_client(vault)
    _flag_all(vault)
    rows = build_wrong_rows(vault)
    for row in rows:
        row.pop("Client ID", None)
        row["New Password"] = "newpass"
    report = import_credentials(vault, _csv_bytes(rows), "wrong.csv")
    assert len(report["updated"]) == 3
    assert report["invalid"] == []
    assert report["unmatched"] == []
    entry = vault.get_all_assessees()[0]
    assert entry["password"] == "newpass"
    assert entry["gst_password"] == "newpass"
    assert entry["tds_password"] == "newpass"


def test_unknown_portal_missing_password_and_duplicates_are_invalid(vault):
    _add_full_client(vault)
    _flag_all(vault)
    rows = build_wrong_rows(vault)
    bad_portal = dict(rows[0], Portal="Weird Portal", **{"New Password": "newpass"})
    short_password = dict(rows[0], **{"New Password": "abc"})
    missing_password = dict(rows[0], **{"New Password": ""})
    duplicate_conflict = [
        dict(rows[1], **{"New Password": "firstpass"}),
        dict(rows[1], **{"New Password": "secondpass"}),
    ]
    report = apply_import_rows(
        vault,
        parse_import_file(
            _csv_bytes(
                [bad_portal, short_password, missing_password] + duplicate_conflict
            ),
            "wrong.csv",
        ),
    )
    assert report["updated"] == []
    assert report["unmatched"] == []
    assert len(report["invalid"]) == 5
    reasons = " ".join(item["reason"] for item in report["invalid"])
    assert "Unknown portal" in reasons
    assert "too short" in reasons
    assert "required" in reasons
    assert "Conflicting duplicate" in reasons
    # No partial write from the conflicting pair or invalid rows.
    entry = vault.get_all_assessees()[0]
    assert entry["password"] == "testpass"
    assert entry["gst_password"] == "testpass"
    assert PAN in vault.get_credential_invalid()


def test_unknown_client_and_unconfigured_portal_are_unmatched(vault):
    _add_full_client(vault)
    _flag_all(vault)
    rows = build_wrong_rows(vault)
    unknown = dict(rows[0], **{
        "Client ID": "missing-id", "PAN": "", "Username": "",
        "New Password": "newpass",
    })
    gst_only = vault.add_update_assessee(
        "GST Only", "", "", "", gst_username="GSTONLY1",
        gst_password="testpass", enable_gst=True, enable_income_tax=False,
    )
    assert gst_only
    unconfigured = {
        "Client ID": gst_only,
        "Portal": "Income Tax",
        "PAN": "",
        "Username": "",
        "New Password": "newpass",
    }
    report = apply_import_rows(
        vault, parse_import_file(_csv_bytes([unknown, unconfigured]), "x.csv")
    )
    assert report["updated"] == []
    assert len(report["unmatched"]) == 2
    assert report["invalid"] == []


def test_invalid_files_raise_credential_import_error():
    with pytest.raises(CredentialImportError):
        parse_import_file(b"", "empty.csv")
    with pytest.raises(CredentialImportError):
        parse_import_file(b"Name,Portal\nSample Client,GST\n", "missing.csv")
    with pytest.raises(CredentialImportError):
        parse_import_file(b"Name,New Password\nSample Client,newpass\n", "noid.csv")
    with pytest.raises(CredentialImportError):
        parse_import_file(b"not a workbook", "broken.xlsx")
    with pytest.raises(ValueError):
        export_bytes([], "pdf")


def test_header_aliases_and_blank_rows_are_accepted(vault):
    _add_full_client(vault)
    _flag_all(vault)
    text = (
        "pan,portal,new_password\n"
        f"{PAN},income tax,newpass\n"
        "\n"
        ",,\n"
    )
    parsed = parse_import_file(text.encode("utf-8"), "alias.csv")
    assert len(parsed) == 1
    report = apply_import_rows(vault, parsed)
    assert len(report["updated"]) == 1
    entry = vault.get_all_assessees()[0]
    assert entry["password"] == "newpass"
    raw = vault._get_raw()["assessees"][0]
    assert set(raw["credential_failures"]) == {"gst", "tds"}


def test_format_import_report_has_counts_row_numbers_and_no_password():
    report = {
        "updated": [{
            "row": 2, "client": "Sample Client", "portal": "GST",
            "message": "GST password updated; warning cleared.",
        }],
        "unmatched": [{
            "row": 3, "client": "Unknown", "portal": "Income Tax",
            "reason": "No matching client was found for this portal login.",
        }],
        "invalid": [{
            "row": 4, "client": "Sample Client", "portal": "TDS",
            "reason": "New password is required.",
        }],
    }
    text = format_import_report(report)
    assert "Updated: 1" in text
    assert "Unmatched: 1" in text
    assert "Invalid: 1" in text
    assert "Row 2" in text
    assert "Sample Client | GST | GST password updated; warning cleared." in text
    assert "Row 3" in text
    assert "Row 4" in text
    assert "testpass" not in text
