# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""P1 tests for F-76 wrong-credential metadata, helper and event hub."""

from __future__ import annotations

import json

import pytest

from core import credential_events
from core.credential_health import (
    clear_credential_flags,
    format_failure_notice,
    latest_failure_row,
    report_credential_failure,
)
from vault import VaultManager

PAN = "AABCP1234F"


@pytest.fixture
def vault(tmp_path):
    return VaultManager(vault_path=str(tmp_path / "tax_vault.json"))


@pytest.fixture(autouse=True)
def _clean_events():
    credential_events.reset()
    yield
    credential_events.reset()


def _add_sample(vault: VaultManager, **overrides) -> str:
    kwargs = dict(
        name="Sample Client",
        pan=PAN,
        dob="01-01-1990",
        password="testpass",
    )
    kwargs.update(overrides)
    return vault.add_update_assessee(**kwargs)


def test_mark_two_portals_sets_metadata_and_boolean(vault):
    _add_sample(vault, gst_username="GSTLOGIN01", gst_password="testpass",
                enable_gst=True)
    assert vault.record_credential_failure(PAN, "income_tax", "Rejected") is True
    assert vault.record_credential_failure(PAN, "gst", "Rejected") is True

    raw = vault._get_raw()["assessees"][0]
    assert raw["credential_invalid"] is True
    assert set(raw["credential_failures"]) == {"income_tax", "gst"}
    assert raw["credential_failures"]["income_tax"]["flagged_at"]
    assert raw["credential_failures"]["income_tax"]["reason"] == "Rejected"

    rows = vault.get_credential_failures()
    assert len(rows) == 2
    by_portal = {r["portal"]: r for r in rows}
    assert by_portal["income_tax"]["portal_label"] == "Income Tax"
    assert by_portal["income_tax"]["username"] == PAN
    assert by_portal["gst"]["username"] == "GSTLOGIN01"
    assert by_portal["gst"]["name"] == "Sample Client"
    for row in rows:
        assert "password" not in row


def test_repeat_failure_preserves_flagged_at_and_updates_last_attempt(vault):
    _add_sample(vault)
    vault.record_credential_failure(PAN, "income_tax", "First rejection")
    raw = vault._get_raw()
    raw["assessees"][0]["credential_failures"]["income_tax"]["flagged_at"] = (
        "2020-01-01T10:00:00"
    )
    vault._save_raw(raw)

    vault.record_credential_failure(PAN, "income_tax", "Second rejection")
    meta = vault._get_raw()["assessees"][0]["credential_failures"]["income_tax"]
    assert meta["flagged_at"] == "2020-01-01T10:00:00"
    assert meta["last_attempt"] != "2020-01-01T10:00:00"
    assert meta["reason"] == "Second rejection"


def test_clear_one_portal_keeps_other_and_clear_last_clears_boolean(vault):
    _add_sample(vault, gst_username="GSTLOGIN01", gst_password="testpass",
                enable_gst=True)
    vault.record_credential_failure(PAN, "income_tax", "Rejected")
    vault.record_credential_failure(PAN, "gst", "Rejected")

    assert vault.clear_credential_failure(PAN, "income_tax") is True
    raw = vault._get_raw()["assessees"][0]
    assert raw["credential_invalid"] is True
    assert set(raw["credential_failures"]) == {"gst"}

    assert vault.clear_credential_failure(PAN, "gst") is True
    raw = vault._get_raw()["assessees"][0]
    assert raw["credential_invalid"] is False
    assert raw["credential_failures"] == {}
    assert vault.get_credential_failures() == []


def test_updating_it_password_clears_only_income_tax(vault):
    client_id = _add_sample(
        vault, gst_username="GSTLOGIN01", gst_password="testpass",
        enable_gst=True,
    )
    vault.record_credential_failure(PAN, "income_tax", "Rejected")
    vault.record_credential_failure(PAN, "gst", "Rejected")
    gst_flagged = vault.get_credential_failures(PAN)
    gst_flagged_at = next(
        r["flagged_at"] for r in gst_flagged if r["portal"] == "gst")

    vault.add_update_assessee(
        "Sample Client", PAN, "01-01-1990", "newpass", assessee_id=client_id,
        gst_username="GSTLOGIN01", gst_password="testpass", enable_gst=True,
        enable_income_tax=True,
    )
    raw = vault._get_raw()["assessees"][0]
    assert raw["credential_invalid"] is True
    assert set(raw["credential_failures"]) == {"gst"}
    assert raw["credential_failures"]["gst"]["flagged_at"] == gst_flagged_at

    vault.add_update_assessee(
        "Sample Client", PAN, "01-01-1990", "newpass", assessee_id=client_id,
        gst_username="GSTLOGIN01", gst_password="newpass", enable_gst=True,
        enable_income_tax=True,
    )
    raw = vault._get_raw()["assessees"][0]
    assert raw["credential_invalid"] is False
    assert raw["credential_failures"] == {}


def test_updating_gst_or_tds_password_clears_that_portal(vault):
    client_id = _add_sample(
        vault,
        gst_username="GSTLOGIN01", gst_password="testpass", enable_gst=True,
        tds_username="TDSLOGIN01", tds_password="testpass", enable_tds=True,
    )
    vault.record_credential_failure(PAN, "income_tax", "Rejected")
    vault.record_credential_failure(PAN, "gst", "Rejected")
    vault.record_credential_failure(PAN, "tds", "Rejected")

    vault.add_update_assessee(
        "Sample Client", PAN, "01-01-1990", "testpass", assessee_id=client_id,
        gst_username="GSTLOGIN01", gst_password="newpass", enable_gst=True,
        tds_username="TDSLOGIN01", tds_password="testpass", enable_tds=True,
        enable_income_tax=True,
    )
    raw = vault._get_raw()["assessees"][0]
    assert set(raw["credential_failures"]) == {"income_tax", "tds"}

    vault.add_update_assessee(
        "Sample Client", PAN, "01-01-1990", "testpass", assessee_id=client_id,
        gst_username="GSTLOGIN01", gst_password="newpass", enable_gst=True,
        tds_username="TDSLOGIN01", tds_password="newpass", enable_tds=True,
        enable_income_tax=True,
    )
    raw = vault._get_raw()["assessees"][0]
    assert set(raw["credential_failures"]) == {"income_tax"}
    assert raw["credential_invalid"] is True


def test_legacy_flagged_entry_infers_portal_without_timestamps(vault):
    _add_sample(vault)
    raw = vault._get_raw()
    raw["assessees"][0]["credential_invalid"] = True
    raw["assessees"][0].pop("credential_failures", None)
    vault._save_raw(raw)

    rows = vault.get_credential_failures()
    assert len(rows) == 1
    assert rows[0]["portal"] == "income_tax"
    assert rows[0]["legacy"] is True
    assert rows[0]["flagged_at"] == ""
    assert rows[0]["last_attempt"] == ""


def test_legacy_gst_only_entry_infers_gst(vault):
    vault.add_update_assessee(
        "Sample Client", "", "", "", gst_username="GSTLOGIN01",
        gst_password="testpass", enable_gst=True, enable_income_tax=False,
    )
    raw = vault._get_raw()
    raw["assessees"][0]["credential_invalid"] = True
    raw["assessees"][0]["credential_failures"] = {}
    vault._save_raw(raw)

    rows = vault.get_credential_failures()
    assert [r["portal"] for r in rows] == ["gst"]
    assert rows[0]["legacy"] is True


def test_helper_publishes_event_without_password_and_formats_notice(vault):
    client_id = _add_sample(vault)
    client = vault.get_all_assessees()[0]
    subscriber = credential_events.subscribe()
    try:
        assert report_credential_failure(
            vault, client, "income_tax", "Portal rejected the saved password."
        ) is True
        event = subscriber.get_nowait()
    finally:
        credential_events.unsubscribe(subscriber)

    assert event["type"] == "credential_failure"
    assert event["client_id"] == client_id
    assert event["client_name"] == "Sample Client"
    assert event["portal"] == "income_tax"
    assert event["portal_label"] == "Income Tax"
    assert event["flagged_at"]
    assert event["last_attempt"]
    payload = json.dumps(event)
    assert "testpass" not in payload
    assert "password" not in event
    notice = format_failure_notice(event)
    assert "Sample Client" in notice
    assert "Income Tax" in notice
    assert "testpass" not in notice


def test_clear_helper_clears_all_portals_without_key_match(vault):
    _add_sample(vault, gst_username="GSTLOGIN01", gst_password="testpass",
                enable_gst=True)
    vault.record_credential_failure(PAN, "income_tax", "Rejected")
    vault.record_credential_failure(PAN, "gst", "Rejected")
    assert clear_credential_flags(vault, PAN) is True
    assert vault.get_credential_invalid() == set()


def test_unknown_portal_rejected(vault):
    _add_sample(vault)
    with pytest.raises(ValueError):
        vault.record_credential_failure(PAN, "unknown", "Rejected")
    with pytest.raises(ValueError):
        report_credential_failure(vault, {"pan": PAN}, "unknown", "Rejected")


def test_latest_failure_row_prefers_matching_event_and_newest_attempt(vault):
    _add_sample(vault, gst_username="GSTLOGIN01", gst_password="testpass",
                enable_gst=True)
    vault.record_credential_failure(PAN, "income_tax", "ITD rejected")
    vault.record_credential_failure(PAN, "gst", "GST rejected")
    rows = vault.get_credential_failures()

    event = {
        "client_id": rows[0]["client_id"],
        "client_key": PAN,
        "client_name": "Sample Client",
        "portal": "gst",
        "portal_label": "GST",
        "reason": "GST rejected",
        "flagged_at": "2026-01-02T10:00:00",
        "last_attempt": "2026-01-02T10:05:00",
    }
    picked = latest_failure_row(rows, event)
    assert picked["portal"] == "gst"
    assert picked["reason"] == "GST rejected"

    # Without an event the most recent attempt timestamp wins.
    rows[0]["last_attempt"] = "2026-01-02T09:00:00"
    rows[1]["last_attempt"] = "2026-01-02T11:00:00"
    assert latest_failure_row(rows)["portal"] == "gst"
    assert latest_failure_row([]) is None

    # Event fallback when the row is not yet visible (no secrets involved).
    fallback = latest_failure_row([], event)
    assert fallback["name"] == "Sample Client"
    assert fallback["portal"] == "gst"
    assert fallback["portal_label"] == "GST"
    assert "testpass" not in json.dumps(fallback)
