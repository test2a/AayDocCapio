# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the F-76 wrong-credentials web API (synthetic data only)."""

from __future__ import annotations

import asyncio
import csv
import io

from fastapi import Response

from core import credential_events
from core.credential_health import report_credential_failure
from core.credential_import import EXPORT_COLUMNS
from server.auth import ensure_access_token
from server.routers import credentials as credentials_router

REQUEST_HEADERS = {"X-Requested-With": "AayDocCapioWeb"}
XLSX_MEDIA_TYPE = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)

SECRETS = (
    "testpass",
    "01-01-1990",
    "gstsecretpass",
    "tdssecretpass",
)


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


def _assert_no_secrets(content: bytes | str) -> None:
    text = content.decode("utf-8", errors="replace") if isinstance(content, bytes) else content
    for secret in SECRETS:
        assert secret not in text
    assert "password_enc" not in text.lower()
    assert "gst_password_enc" not in text.lower()


def test_wrong_credentials_requires_auth_in_token_mode(build_client, vault):
    token = ensure_access_token(vault)
    client, _ = build_client(auth_mode="token")
    assert client.get("/api/credentials/wrong").status_code == 401
    assert client.get("/api/credentials/wrong/export").status_code == 401
    assert client.post(
        "/api/credentials/wrong/clear",
        json={"entries": [{"client_id": "x", "portal": "gst"}]},
        headers=REQUEST_HEADERS,
    ).status_code == 401
    assert client.post(
        "/api/credentials/wrong/import",
        files={"file": ("wrong.csv", b"x", "text/csv")},
        headers=REQUEST_HEADERS,
    ).status_code == 401

    login = client.post(
        "/api/auth/login", json={"token": token}, headers=REQUEST_HEADERS,
    )
    assert login.status_code == 200
    assert client.get("/api/credentials/wrong").status_code == 200


def test_mutations_require_request_header(build_client):
    client, _ = build_client()
    missing = client.post(
        "/api/credentials/wrong/clear",
        json={"entries": [{"client_id": "x", "portal": "gst"}]},
    )
    assert missing.status_code == 400
    assert missing.json()["detail"] == "Missing or invalid request header."
    missing_import = client.post(
        "/api/credentials/wrong/import",
        files={"file": ("wrong.csv", b"x", "text/csv")},
    )
    assert missing_import.status_code == 400


def test_wrong_list_returns_metadata_without_secrets(build_client, vault):
    client_id = _add_sample_client(vault)
    report_credential_failure(vault, "AABCP1234F", "income_tax", "Login rejected.")
    report_credential_failure(vault, "AABCP1234F", "gst", "GST login rejected.")
    client, _ = build_client()

    res = client.get("/api/credentials/wrong")
    assert res.status_code == 200
    body = res.json()
    assert body["count"] == 2
    assert body["client_count"] == 1
    by_portal = {item["portal"]: item for item in body["items"]}
    assert set(by_portal) == {"income_tax", "gst"}
    it = by_portal["income_tax"]
    assert it["client_id"] == client_id
    assert it["name"] == "Sample Client"
    assert it["pan"] == "AABCP1234F"
    assert it["portal_label"] == "Income Tax"
    assert it["username"] == "AABCP1234F"
    assert it["client_key"] == "AABCP1234F"
    assert it["reason"] == "Login rejected."
    assert it["flagged_at"]
    assert it["last_attempt"]
    assert it["legacy"] is False
    gst = by_portal["gst"]
    assert gst["username"] == "gstuser01"
    assert gst["portal_label"] == "GST"
    assert gst["reason"] == "GST login rejected."
    assert set(it.keys()) == {
        "client_id", "name", "pan", "gst_username", "tds_username",
        "client_key", "portal", "portal_label", "username", "flagged_at",
        "last_attempt", "reason", "legacy",
    }
    _assert_no_secrets(res.text)
    assert "dob" not in res.text.lower()
    assert "_enc" not in res.text.lower()


def test_wrong_list_includes_legacy_flagged_entry(build_client, vault):
    vault.add_update_assessee(
        name="Sample Client",
        pan="AABCP1234F",
        dob="01-01-1990",
        password="testpass",
        enable_income_tax=True,
        enable_gst=False,
        enable_tds=False,
    )
    # Simulate a pre-F-76 record: flagged boolean, no per-portal metadata.
    raw = vault._get_raw()
    raw["assessees"][0]["credential_invalid"] = True
    raw["assessees"][0]["credential_failures"] = {}
    vault._save_raw(raw)
    client, _ = build_client()

    res = client.get("/api/credentials/wrong")
    assert res.status_code == 200
    body = res.json()
    assert body["count"] == 1
    item = body["items"][0]
    assert item["client_key"] == "AABCP1234F"
    assert item["portal"] == "income_tax"
    assert item["legacy"] is True
    assert item["flagged_at"] == ""
    _assert_no_secrets(res.text)


def test_clear_wrong_credentials_clears_selected_portal(build_client, vault):
    credential_events.reset()
    client_id = _add_sample_client(vault)
    report_credential_failure(vault, "AABCP1234F", "income_tax", "Login rejected.")
    report_credential_failure(vault, "AABCP1234F", "gst", "GST login rejected.")
    vault.record_credential_failure("AABCP1234F", "tds", "TDS rejected.")
    client, _ = build_client()

    empty = client.post(
        "/api/credentials/wrong/clear", json={"entries": []},
        headers=REQUEST_HEADERS,
    )
    assert empty.status_code == 400

    res = client.post(
        "/api/credentials/wrong/clear",
        json={"entries": [{"client_id": client_id, "portal": "gst"}]},
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["cleared"] == 1
    assert body["skipped"] == []

    remaining = client.get("/api/credentials/wrong").json()
    portals = {item["portal"] for item in remaining["items"]}
    assert portals == {"income_tax", "tds"}
    # Still excluded from automatic sync until all selected failures clear.
    assert "AABCP1234F" in vault.get_credential_invalid()

    # Unknown client is reported as skipped, unknown portal too.
    skipped = client.post(
        "/api/credentials/wrong/clear",
        json={"entries": [
            {"client_id": "missing", "portal": "gst"},
            {"client_id": client_id, "portal": "unknown-portal"},
        ]},
        headers=REQUEST_HEADERS,
    )
    assert skipped.status_code == 200
    assert skipped.json()["cleared"] == 0
    assert len(skipped.json()["skipped"]) == 2

    clear_all = client.post(
        "/api/credentials/wrong/clear",
        json={"entries": [{"client_key": "AABCP1234F"}]},
        headers=REQUEST_HEADERS,
    )
    assert clear_all.status_code == 200
    assert clear_all.json()["cleared"] == 1
    assert client.get("/api/credentials/wrong").json()["items"] == []
    assert "AABCP1234F" not in vault.get_credential_invalid()
    credential_events.reset()


def test_export_csv_and_xlsx_have_blank_password_and_no_secrets(build_client, vault):
    _add_sample_client(vault)
    report_credential_failure(vault, "AABCP1234F", "income_tax", "Login rejected.")
    report_credential_failure(vault, "AABCP1234F", "gst", "GST login rejected.")
    client, _ = build_client()

    csv_res = client.get("/api/credentials/wrong/export?format=csv")
    assert csv_res.status_code == 200
    assert csv_res.headers["content-type"].startswith("text/csv")
    disposition = csv_res.headers.get("content-disposition", "")
    assert "attachment" in disposition.lower()
    assert ".csv" in disposition
    _assert_no_secrets(csv_res.content)
    rows = list(csv.reader(io.StringIO(csv_res.content.decode("utf-8-sig"))))
    assert rows[0] == EXPORT_COLUMNS
    assert len(rows) == 3
    by_portal = {row[5]: row for row in rows[1:]}
    assert set(by_portal) == {"Income Tax", "GST"}
    for row in rows[1:]:
        assert len(row) == len(EXPORT_COLUMNS)
        assert row[EXPORT_COLUMNS.index("New Password")] == ""
        assert row[EXPORT_COLUMNS.index("Client ID")]
        assert row[EXPORT_COLUMNS.index("Reason")]
    assert by_portal["GST"][6] == "gstuser01"

    xlsx_res = client.get("/api/credentials/wrong/export?format=xlsx")
    assert xlsx_res.status_code == 200
    assert xlsx_res.headers["content-type"].startswith(XLSX_MEDIA_TYPE)
    assert ".xlsx" in xlsx_res.headers.get("content-disposition", "")
    assert xlsx_res.content.startswith(b"PK")
    _assert_no_secrets(xlsx_res.content)

    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(xlsx_res.content), read_only=True)
    sheet = wb.active
    values = list(sheet.iter_rows(values_only=True))
    wb.close()
    assert list(values[0]) == EXPORT_COLUMNS
    assert len(values) == 3
    password_col = EXPORT_COLUMNS.index("New Password")
    assert all((row[password_col] in (None, "")) for row in values[1:])

    bad = client.get("/api/credentials/wrong/export?format=pdf")
    assert bad.status_code == 400


def _wrong_csv(rows: list[dict[str, str]]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(EXPORT_COLUMNS)
    for row in rows:
        writer.writerow([row.get(col, "") for col in EXPORT_COLUMNS])
    return buffer.getvalue().encode("utf-8-sig")


def test_import_updates_credentials_clears_flags_and_never_echoes_passwords(
    build_client, vault,
):
    credential_events.reset()
    client_id = _add_sample_client(vault)
    report_credential_failure(vault, "AABCP1234F", "income_tax", "Login rejected.")
    report_credential_failure(vault, "AABCP1234F", "gst", "GST login rejected.")
    client, _ = build_client()

    new_it = "newitpass99"
    new_gst = "newgstpass99"
    base = {
        "Client ID": client_id,
        "Name": "Sample Client",
        "PAN": "AABCP1234F",
        "GST Username": "gstuser01",
        "Username": "",
    }
    csv_data = _wrong_csv([
        {**base, "Portal": "Income Tax", "Username": "AABCP1234F",
         "New Password": new_it},
        {**base, "Portal": "GST", "New Password": ""},
    ])
    res = client.post(
        "/api/credentials/wrong/import",
        files={"file": ("wrong.csv", csv_data, "text/csv")},
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["counts"] == {"updated": 1, "unmatched": 0, "invalid": 1}
    assert body["updated"][0]["row"] == 2
    assert body["updated"][0]["client_id"] == client_id
    assert body["updated"][0]["portal"] == "Income Tax"
    assert body["invalid"][0]["row"] == 3
    assert body["invalid"][0]["reason"] == "New password is required."
    assert new_it not in res.text
    assert new_gst not in res.text
    assert "testpass" not in res.text

    entry = next(c for c in vault.get_all_assessees() if c["id"] == client_id)
    assert entry["password"] == new_it
    assert entry["gst_password"] == "gstsecretpass"
    remaining = client.get("/api/credentials/wrong").json()
    assert [item["portal"] for item in remaining["items"]] == ["gst"]
    assert entry["credential_invalid"] is True

    csv_data = _wrong_csv([
        {**base, "Portal": "GST", "New Password": new_gst},
    ])
    res = client.post(
        "/api/credentials/wrong/import",
        files={"file": ("wrong.csv", csv_data, "text/csv")},
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 200
    assert res.json()["counts"] == {"updated": 1, "unmatched": 0, "invalid": 0}
    assert new_gst not in res.text
    entry = next(c for c in vault.get_all_assessees() if c["id"] == client_id)
    assert entry["gst_password"] == new_gst
    assert entry["credential_invalid"] is False
    assert vault.get_credential_invalid() == set()
    assert client.get("/api/credentials/wrong").json()["items"] == []
    credential_events.reset()


def test_import_xlsx_and_reports_unmatched_invalid_rows(build_client, vault):
    client_id = _add_sample_client(vault)
    report_credential_failure(vault, "AABCP1234F", "tds", "TDS rejected.")
    client, _ = build_client()

    from openpyxl import Workbook

    wb = Workbook()
    sheet = wb.active
    sheet.append(EXPORT_COLUMNS)
    sheet.append([
        client_id, "Sample Client", "AABCP1234F", "gstuser01", "tdsuser01",
        "TDS", "tdsuser01", "", "", "", "newtdspass77",
    ])
    sheet.append([
        client_id, "Sample Client", "AABCP1234F", "gstuser01", "tdsuser01",
        "Magic Portal", "", "", "", "", "something",
    ])
    sheet.append([
        "missing-id", "Someone Else", "ZZZP9999Z", "", "",
        "Income Tax", "ZZZP9999Z", "", "", "", "newpass88",
    ])
    sheet.append([
        "", "Unknown PAN", "ZZZQ8888Z", "", "",
        "GST", "unknown-gst", "", "", "", "newpass99",
    ])
    stream = io.BytesIO()
    wb.save(stream)
    res = client.post(
        "/api/credentials/wrong/import",
        files={
            "file": (
                "wrong.xlsx",
                stream.getvalue(),
                XLSX_MEDIA_TYPE,
            )
        },
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["counts"] == {"updated": 1, "unmatched": 2, "invalid": 1}
    assert body["updated"][0]["row"] == 2
    assert body["updated"][0]["portal"] == "TDS"
    assert body["updated"][0]["client_id"] == client_id
    invalid = body["invalid"][0]
    assert invalid["row"] == 3
    assert "Unknown portal" in invalid["reason"]
    unmatched_rows = {row["row"] for row in body["unmatched"]}
    assert unmatched_rows == {4, 5}
    reason_by_row = {row["row"]: row["reason"] for row in body["unmatched"]}
    assert "No matching client" in reason_by_row[4]
    assert "No matching client" in reason_by_row[5]
    for secret in ("newtdspass77", "newpass88", "newpass99"):
        assert secret not in res.text
    assert "testpass" not in res.text

    entry = next(c for c in vault.get_all_assessees() if c["id"] == client_id)
    assert entry["tds_password"] == "newtdspass77"
    assert entry["credential_invalid"] is False
    assert client.get("/api/credentials/wrong").json()["items"] == []


def test_import_rejects_bad_files(build_client, vault):
    _add_sample_client(vault)
    client, _ = build_client()

    wrong_ext = client.post(
        "/api/credentials/wrong/import",
        files={"file": ("wrong.txt", b"hello", "text/plain")},
        headers=REQUEST_HEADERS,
    )
    assert wrong_ext.status_code == 400
    assert wrong_ext.json()["detail"] == "Choose an .xlsx or .csv file."

    empty = client.post(
        "/api/credentials/wrong/import",
        files={"file": ("wrong.csv", b"", "text/csv")},
        headers=REQUEST_HEADERS,
    )
    assert empty.status_code == 400
    assert "empty" in empty.json()["detail"].lower()

    missing_cols = client.post(
        "/api/credentials/wrong/import",
        files={"file": ("wrong.csv", b"Portal,Name\nGST,Sample Client\n", "text/csv")},
        headers=REQUEST_HEADERS,
    )
    assert missing_cols.status_code == 400
    assert "New Password" in missing_cols.json()["detail"]

    oversized = client.post(
        "/api/credentials/wrong/import",
        files={
            "file": (
                "wrong.csv",
                b"a" * (10 * 1024 * 1024 + 1),
                "text/csv",
            )
        },
        headers=REQUEST_HEADERS,
    )
    assert oversized.status_code == 400
    assert "too large" in oversized.json()["detail"].lower()


class _FakeState:
    def __init__(self, ctx):
        self.ctx = ctx


class _FakeApp:
    def __init__(self, ctx):
        self.state = _FakeState(ctx)


class _FakeRequest:
    def __init__(self, ctx, headers=None):
        self.app = _FakeApp(ctx)
        self.headers = headers or {}
        self.disconnected = False

    async def is_disconnected(self):
        return self.disconnected


def test_sse_stream_sends_hello_and_failure_events(build_client, vault):
    credential_events.reset()
    _add_sample_client(vault)
    client, ctx = build_client()

    async def scenario():
        request = _FakeRequest(ctx)
        result = await credentials_router.credential_events_stream(
            request, Response(),
        )
        assert result.media_type == "text/event-stream"
        assert result.headers.get("cache-control") == "no-cache"
        stream = result.body_iterator
        hello = await stream.__anext__()
        assert '"type":"hello"' in hello
        assert hello.startswith("data: ")

        report_credential_failure(vault, "AABCP1234F", "gst", "GST login rejected.")
        frame = await stream.__anext__()
        assert '"type":"credential_failure"' in frame
        assert '"portal":"gst"' in frame
        assert '"client_name":"Sample Client"' in frame
        assert "testpass" not in frame
        assert "password" not in frame.lower()
        assert "id: " in frame

        request.disconnected = True
        try:
            await stream.__anext__()
        except StopAsyncIteration:
            pass
        else:  # pragma: no cover - generator should close on disconnect
            raise AssertionError("SSE stream did not close on disconnect")

    try:
        asyncio.run(scenario())
        assert credential_events.HUB.subscriber_count() == 0
    finally:
        credential_events.reset()
