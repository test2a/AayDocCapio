"""F-131 Phase 11 — portable drafting workspace backup and restore.

Synthetic placeholder data only: Sample Client / AABCP1234F.
"""

from __future__ import annotations

import json
import os
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from core.drafting.document import Block, DraftDocument, Section  # noqa: E402
from core.drafting.workspace_backup import (  # noqa: E402
    backup_workspace,
    inspect_workspace_backup,
    restore_workspace_backup,
    workspace_info,
)

CLIENTS = [{"pan": "AABCP1234F", "name": "Sample Client"}]


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


def _libre_doc(title="Sample Draft", text="Sample Client draft text."):
    return DraftDocument(title=title, sections=[
        Section(title="Facts", blocks=[Block.paragraph(text)],
                meta={"section_key": "facts", "included": True}),
    ])


def test_workspace_backup_restore_roundtrip_and_validation(tmp_path):
    from core.drafting.store import DraftStore
    db_path = str(tmp_path / "drafting.db")
    with DraftStore(db_path) as store:
        draft = store.create_draft(
            "it:DEMO", "it", "Sample Draft", _libre_doc())
        store.add_snapshot(draft["id"], label="v1", reason="manual")
        store.create_draft(
            "it:DEMO", "it", "Other Draft", _libre_doc("Other Draft"))
    info = workspace_info(db_path)
    assert info["exists"] is True
    assert info["counts"]["drafts"] == 2
    assert info["counts"]["draft_snapshots"] == 1

    archive = tmp_path / "workspace.adcws.zip"
    result = backup_workspace(db_path, str(archive))
    assert result["ok"] and archive.is_file()
    assert result["manifest"]["counts"]["drafts"] == 2
    assert result["manifest"]["counts"]["draft_snapshots"] == 1
    inspected = inspect_workspace_backup(str(archive))
    assert inspected["manifest"]["db_sha256"] == result["manifest"]["db_sha256"]

    # Add a third draft after the backup, then restore and verify it vanishes.
    with DraftStore(db_path) as store:
        store.create_draft(
            "it:DEMO", "it", "After Backup", _libre_doc("After Backup"))
    assert workspace_info(db_path)["counts"]["drafts"] == 3
    restored = restore_workspace_backup(str(archive), db_path)
    assert restored["ok"] is True
    assert restored["counts"]["drafts"] == 2
    assert restored["safety_backup"] and os.path.isfile(
        restored["safety_backup"])
    assert workspace_info(db_path)["counts"]["drafts"] == 2
    with DraftStore(db_path) as store:
        titles = {d["title"] for d in store.list_drafts(case_uid="it:DEMO")}
        assert titles == {"Sample Draft", "Other Draft"}
        restored_draft = store.list_drafts(case_uid="it:DEMO")[0]
        doc = store.get_draft_document(restored_draft["id"])
        assert doc is not None and "Sample Client" in doc.text_content()

    # Missing file / bad archive / tampered checksum are rejected.
    with pytest.raises(FileNotFoundError):
        inspect_workspace_backup(str(tmp_path / "missing.zip"))
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"not a zip")
    with pytest.raises(ValueError):
        inspect_workspace_backup(str(bad))
    tampered = tmp_path / "tampered.adcws.zip"
    with zipfile.ZipFile(archive, "r") as src, \
            zipfile.ZipFile(tampered, "w") as dst:
        for name in src.namelist():
            data = src.read(name)
            if name == "drafting.db":
                data = data[:-1] + bytes([(data[-1] + 1) % 256])
            dst.writestr(name, data)
    with pytest.raises(ValueError):
        inspect_workspace_backup(str(tampered))
    with pytest.raises(FileNotFoundError):
        backup_workspace(str(tmp_path / "missing.db"), str(tmp_path / "x.zip"))


def _make_pdf(path, text="Notice u/s 143(3) Sample Client"):
    import pymupdf
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    doc = pymupdf.open()
    try:
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 72), text, fontsize=12)
        doc.save(str(path))
    finally:
        doc.close()
    return str(path)


def _make_it_tree(tmp_path):
    root = tmp_path / "downloads"
    base = (root / "AABCP1234F-Sample Client" / "AY_2025_26"
            / "e-Proceedings" / "01-Assessment Proceeding u_s 143(3)")
    notice_rel = "notice-01/notice_143(3)_01102026.pdf"
    _make_pdf(base / notice_rel)
    meta = {
        "proceeding": {
            "name": "Assessment Proceeding u/s 143(3)",
            "ay": "2025-26", "status": "Open",
        },
        "downloaded_at": "2026-10-02 10:00:00",
        "notices": [{
            "index": 1, "ref_id": "REF-001",
            "description": "Notice u/s 143(3)",
            "issued_on": "01-Oct-2026", "response_due": "15-Oct-2026",
            "responded": False, "section": "143(3)", "viewed_by_ao": "",
            "is_order": False, "files": [notice_rel], "response_files": [],
        }],
        "orders": [], "hearings": [],
    }
    (base / "_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return str(root)


def test_page_workspace_backup_restore_dialog_and_audit(qapp, tmp_path):
    from themes import get_theme
    from vault import VaultManager
    from ui.drafting.workspace_ui import WorkspaceBackupDialog
    from ui.litigation.page import LitigationPage
    root = _make_it_tree(tmp_path)
    vault = VaultManager(vault_path=str(tmp_path / "tax_vault.json"))
    vault.update_setting("download_root_dir", root)
    page = LitigationPage(vault, lambda: list(CLIENTS))
    page._switch(6)
    drafting = page._drafting
    drafting.on_shown()
    draft = drafting.new_draft_from_template("itat_form_36")
    assert draft is not None
    drafting.set_case_details({
        "client_name": "Sample Client", "pan": "AABCP1234F",
        "assessment_year": "2025-26", "forum": "ITAT",
        "authority": "Sample Authority", "order_date": "01-Oct-2026",
        "case_number": "ITA/001/2026", "place": "New Delhi",
        "filing_date": "21-Dec-2026",
    })
    drafting.flush_autosave()
    drafting.take_snapshot("Baseline")
    try:
        assert drafting._workspace_btn.accessibleName()
        assert drafting._workspace_btn.isEnabled()
        info = drafting.workspace_info()
        assert info["exists"] and info["counts"]["drafts"] >= 1

        dlg = WorkspaceBackupDialog(drafting, drafting)
        assert "Drafts:" in dlg._info_lbl.text()
        archive = tmp_path / "page-workspace.adcws.zip"
        result = dlg.backup(str(archive))
        assert result["ok"] and archive.is_file()
        assert "Backed up workspace" in dlg._log.toPlainText()
        assert dlg.last_backup()["path"] == str(archive)

        # Create an extra draft after the backup, then restore and verify it
        # is replaced by the archived workspace.
        drafting.new_draft(title="Temporary After Backup")
        drafting.flush_autosave()
        assert drafting.workspace_info()["counts"]["drafts"] >= 2
        restored = dlg.restore(str(archive))
        assert restored["ok"] is True
        assert "Restored workspace" in dlg._log.toPlainText()
        assert dlg.last_restore()["ok"] is True
        assert drafting.workspace_info()["counts"]["drafts"] == 1
        rows = drafting._store().list_action_audit(action="workspace.restore")
        assert rows
        assert "Workspace restored" in drafting.save_state_text()

        # Invalid restore fails cleanly and leaves the reopened store usable.
        bad = tmp_path / "not-a-workspace.zip"
        bad.write_bytes(b"nope")
        with pytest.raises(ValueError):
            drafting.restore_drafting_workspace(str(bad))
        assert drafting.workspace_info()["counts"]["drafts"] == 1
        dlg.repaint_theme(get_theme("dark"))
        dlg.repaint_theme(get_theme("light"))
        dlg.accept()
    finally:
        drafting.close_store()
