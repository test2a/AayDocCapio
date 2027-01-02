# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""P4 tests for F-76 desktop wrong-credentials banner and dialog."""

from __future__ import annotations

import csv
import io
import queue

import pytest

pytest.importorskip("PyQt6")

from core import credential_events  # noqa: E402
from core.credential_health import report_credential_failure  # noqa: E402
from ui.dialogs import WrongCredentialsDialog  # noqa: E402
from vault import VaultManager  # noqa: E402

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


def _add_client(vault: VaultManager) -> str:
    client_id = vault.add_update_assessee(
        "Sample Client", PAN, "01-01-1990", "testpass",
        gst_username=GST_USER, gst_password="testpass", enable_gst=True,
        tds_username=TDS_USER, tds_password="testpass", enable_tds=True,
        enable_income_tax=True,
    )
    vault.record_credential_failure(PAN, "income_tax", "ITD rejected login")
    vault.record_credential_failure(PAN, "gst", "GST rejected login")
    vault.record_credential_failure(PAN, "tds", "TDS rejected login")
    return client_id


def _cell_texts(dlg: WrongCredentialsDialog) -> list[str]:
    texts = []
    for r in range(dlg._table.rowCount()):
        for c in range(dlg._table.columnCount()):
            item = dlg._table.item(r, c)
            texts.append(item.text() if item else "")
    return texts


@pytest.mark.gui
def test_dialog_lists_flagged_logins_without_password(qapp, vault):
    _add_client(vault)
    dlg = WrongCredentialsDialog(None, vault)
    try:
        rows = dlg.rows()
        assert len(rows) == 3
        assert dlg._table.rowCount() == 3
        assert dlg._empty_lbl.isHidden()
        texts = _cell_texts(dlg)
        assert "Sample Client" in texts
        assert "Income Tax" in texts and "GST" in texts and "TDS" in texts
        assert "GST rejected login" in texts
        assert all("testpass" not in text for text in texts)
        # Nothing selected yet: edit/clear single disabled, bulk actions enabled.
        assert not dlg._btn_edit.isEnabled()
        assert not dlg._btn_clear.isEnabled()
        assert dlg._btn_clear_all.isEnabled()
        assert dlg._btn_export_csv.isEnabled()
        assert dlg._btn_export_xlsx.isEnabled()
    finally:
        dlg.deleteLater()


@pytest.mark.gui
def test_dialog_quick_edit_passes_failing_portal_and_clears_one(qapp, vault):
    _add_client(vault)
    calls = []
    dlg = WrongCredentialsDialog(
        None, vault, on_edit=lambda client, portal: calls.append(
            (client.get("pan"), portal)))
    try:
        index = next(i for i, item in enumerate(dlg.rows())
                     if item["portal"] == "gst")
        dlg.select_row(index)
        assert dlg._btn_edit.isEnabled()
        assert dlg.edit_selected() is True
        assert calls == [(PAN, "gst")]

        # Re-select the GST row (refresh rebuilds rows) and clear only GST.
        index = next(i for i, item in enumerate(dlg.rows())
                     if item["portal"] == "gst")
        dlg.select_row(index)
        assert dlg.clear_selected() == 1
        remaining = {r["portal"] for r in vault.get_credential_failures()}
        assert remaining == {"income_tax", "tds"}
        assert "Cleared warning" in dlg.report_text()
        assert "Sample Client" in dlg.report_text()
        assert "testpass" not in dlg.report_text()
    finally:
        dlg.deleteLater()


@pytest.mark.gui
def test_dialog_clear_all_removes_every_flag(qapp, vault):
    _add_client(vault)
    vault.add_update_assessee(
        "Second Client", "AABCP1235G", "01-01-1991", "testpass",
        enable_income_tax=True,
    )
    vault.record_credential_failure("AABCP1235G", "income_tax", "Rejected")
    dlg = WrongCredentialsDialog(None, vault)
    try:
        assert len(dlg.rows()) == 4
        assert dlg.clear_all(confirm=False) == 2
        assert dlg.rows() == []
        assert vault.get_credential_failures() == []
        assert dlg._empty_lbl.isVisible() or not dlg._table.isVisible()
        assert not dlg._btn_clear_all.isEnabled()
        assert "Cleared warnings for 2 client(s)" in dlg.report_text()
    finally:
        dlg.deleteLater()


@pytest.mark.gui
def test_dialog_export_and_import_back_round_trip(qapp, vault, tmp_path):
    _add_client(vault)
    dlg = WrongCredentialsDialog(None, vault)
    try:
        csv_path = tmp_path / "wrong.csv"
        dlg.export_to(str(csv_path), "csv")
        text = csv_path.read_text(encoding="utf-8-sig")
        assert "New Password" in text
        assert "testpass" not in text
        parsed = list(csv.DictReader(io.StringIO(text)))
        assert len(parsed) == 3
        for row in parsed:
            if row["Portal"] == "GST":
                row["New Password"] = "newgstpass"

        edited = io.StringIO(newline="")
        writer = csv.DictWriter(edited, fieldnames=list(parsed[0].keys()))
        writer.writeheader()
        writer.writerows(parsed)
        edited_path = tmp_path / "edited.csv"
        edited_path.write_text(edited.getvalue(), encoding="utf-8")

        report = dlg.import_from(str(edited_path))
        assert len(report["updated"]) == 1
        assert report["unmatched"] == []
        # Rows left with a blank New Password are reported as invalid.
        assert len(report["invalid"]) == 2
        assert report["invalid"][0]["row"] in (2, 3, 4)
        assert "Updated: 1" in dlg.report_text()
        assert "Invalid: 2" in dlg.report_text()
        assert "testpass" not in dlg.report_text()
        assert "newgstpass" not in dlg.report_text()
        remaining = {r["portal"] for r in vault.get_credential_failures()}
        assert remaining == {"income_tax", "tds"}

        xlsx_path = tmp_path / "wrong.xlsx"
        dlg.export_to(str(xlsx_path), "xlsx")
        assert xlsx_path.read_bytes()[:4] == b"PK\x03\x04"
    finally:
        dlg.deleteLater()


class _FakeWidget:
    def __init__(self):
        self.text = ""
        self.tooltip = ""
        self.visible = True

    def setText(self, text):
        self.text = text

    def setToolTip(self, text):
        self.tooltip = text

    def setVisible(self, visible):
        self.visible = visible


class _BannerHost:
    """Just enough of AayDocCapioApp to drive the banner/event bridge."""

    from app import AayDocCapioApp as _App

    _refresh_credential_banner = _App._refresh_credential_banner
    _dismiss_credential_banner = _App._dismiss_credential_banner
    _drain_credential_events = _App._drain_credential_events
    _on_credential_event = _App._on_credential_event

    def __init__(self, vault):
        self.vault = vault
        self._cred_banner = {
            "frame": _FakeWidget(),
            "label": _FakeWidget(),
            "update": _FakeWidget(),
            "view": _FakeWidget(),
            "dismiss": _FakeWidget(),
        }
        self._cred_banner_event = None
        self._cred_banner_row = None
        self._cred_banner_dismissed = False
        self._credential_queue = queue.Queue()
        self._wrong_dialog = None
        self.logs = []

    def log(self, message):
        self.logs.append(message)

    def _refresh_credential_ui(self):
        self._refresh_credential_banner()


@pytest.mark.gui
def test_banner_bridge_surfaces_failure_without_password_and_can_dismiss(qapp, vault):
    client_id = vault.add_update_assessee(
        "Sample Client", PAN, "01-01-1990", "testpass",
        enable_income_tax=True,
    )
    host = _BannerHost(vault)
    host._refresh_credential_banner()
    assert host._cred_banner["frame"].visible is False
    assert host._cred_banner_row is None

    client = vault.get_all_assessees()[0]
    host._credential_queue = credential_events.subscribe()
    try:
        report_credential_failure(
            vault, client, "income_tax", "ITD rejected login")
        host._drain_credential_events()

        banner = host._cred_banner
        assert banner["frame"].visible is True
        assert "Sample Client" in banner["label"].text
        assert "Income Tax" in banner["label"].text
        assert "Update it to resume automatic sync" in banner["label"].text
        assert banner["label"].tooltip == "ITD rejected login"
        assert "testpass" not in banner["label"].text
        assert host._cred_banner_row["client_id"] == client_id
        assert any("Sample Client" in line and "Income Tax" in line
                   for line in host.logs)
        assert all("testpass" not in line for line in host.logs)

        host._dismiss_credential_banner()
        assert banner["frame"].visible is False and host._cred_banner_row is None

        # A new failure re-shows the banner even after an earlier dismiss.
        report_credential_failure(
            vault, client, "income_tax", "Rejected again")
        host._drain_credential_events()
        assert banner["frame"].visible is True
        assert "Sample Client" in banner["label"].text
        assert banner["label"].tooltip == "Rejected again"
    finally:
        credential_events.unsubscribe(host._credential_queue)
