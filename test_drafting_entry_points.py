"""F-131 cross-page drafting entry points (AI Draft buttons → Drafting).

Synthetic placeholder data only: Sample Client / AABCP1234F / GSTLOGIN01.
"""

from __future__ import annotations

import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PyQt6")
pytest.importorskip("pymupdf")

from PyQt6.QtWidgets import QApplication, QPushButton  # noqa: E402

IT_CLIENTS = [{"pan": "AABCP1234F", "name": "Sample Client"}]
GST_CLIENTS = [{
    "pan": "",
    "name": "Sample Client",
    "gst_username": "GSTLOGIN01",
}]


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


def _make_pdf(path, text):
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
    reply_rel = "response-01/reply_143(3)_15102026.pdf"
    order_rel = "order-01/order_143(3)_30112026.pdf"
    comp_rel = "order-01/computation_30112026.pdf"
    _make_pdf(base / notice_rel, "Notice u/s 143(3) Sample Client")
    _make_pdf(base / reply_rel, "Reply for Sample Client")
    _make_pdf(base / order_rel, "Order u/s 143(3) Sample Client")
    _make_pdf(base / comp_rel, "Computation Sheet 125000")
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
            "responded": True, "section": "143(3)", "viewed_by_ao": "",
            "is_order": False, "files": [notice_rel],
            "response_files": [reply_rel],
        }],
        "orders": [{
            "title": "Order u/s 143(3)",
            "filename": os.path.basename(order_rel),
            "files": [order_rel, comp_rel],
        }],
        "hearings": [],
    }
    (base / "_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return root, "AABCP1234F:01:AY_2025_26", [notice_rel, reply_rel, order_rel]


def _make_gst_tree(tmp_path):
    root = tmp_path / "gst_downloads"
    gst_root = root / "GSTLOGIN01-Sample Client" / "GST-Proceedings"
    notice_rel = "notice-01/notice.pdf"
    reply_rel = "notice-01/reply.pdf"
    order_rel = "notice-01/order.pdf"
    _make_pdf(gst_root / notice_rel, "GST notice DRC-01 Sample Client")
    _make_pdf(gst_root / reply_rel, "GST reply Sample Client")
    _make_pdf(gst_root / order_rel, "GST order Sample Client")
    meta = {
        "schema": 1, "module": "gst",
        "downloaded_at": "2026-02-02 10:00:00",
        "notices": [{
            "index": 1, "notice_type": "DRC-01", "ref_id": "AA000000000000A",
            "gstin": "00AAAAA0000A0Z0", "section": "61",
            "issued_on": "01-Jan-2026", "due_date": "01-Feb-2026",
            "status": "Pending", "responded": True, "is_order": False,
            "files": [notice_rel], "reply_files": [reply_rel],
            "order_files": [order_rel],
        }],
    }
    (gst_root / "_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return root, "GSTLOGIN01:01", [notice_rel, reply_rel, order_rel]


def _click_button(widget, text):
    for button in widget.findChildren(QPushButton):
        if button.text().strip() == text and button.isEnabled():
            button.click()
            return True
    return False


def test_e_proceedings_ai_draft_opens_litigation_drafting_with_all_documents(
        qapp, tmp_path):
    from vault import VaultManager
    from ui.eproceedings import EProceedingsWorkspace
    from ui.litigation.page import LitigationPage
    root, native_id, rels = _make_it_tree(tmp_path)
    vault = VaultManager(vault_path=str(tmp_path / "vault.json"))
    vault.update_setting("download_root_dir", str(root))
    clients = list(IT_CLIENTS)

    ws = EProceedingsWorkspace(vault, lambda: clients)
    ws.refresh()
    selected = ws._selected_case()
    assert selected is not None
    ws.goto_case(selected.id)
    emitted = []
    ws.draftRequested.connect(lambda module, cid: emitted.append((module, cid)))
    assert _click_button(ws, "AI Draft")
    assert emitted == [("it", selected.id)]

    page = LitigationPage(vault, lambda: clients)
    try:
        module, cid = emitted[0]
        assert page.open_drafting_for_case(module, cid) is True
        assert page._stack.currentIndex() == 6
        drafting = page._drafting
        assert drafting.current_case() is not None
        assert drafting.current_case().native_id == native_id
        draft_id = drafting.current_draft_id()
        assert draft_id
        kinds = {d.get("kind") for d in drafting._documents}
        assert {"notice", "reply", "order"} <= kinds
        names = {d.get("filename") for d in drafting._documents}
        assert {os.path.basename(rel) for rel in rels} <= names
        present_ids = {d["id"] for d in drafting._documents
                       if d.get("id") and d.get("exists", True)}
        assert present_ids <= drafting._source_ids
        stored = drafting._store().get_draft_document(draft_id)
        assert present_ids <= set(stored.meta.get("source_documents") or [])
        assert "related document" in drafting.save_state_text()
        assert page.open_drafting_for_case("it", "missing-case") is False
    finally:
        page._drafting.close_store()


def test_gst_ai_draft_opens_litigation_drafting_with_notice_reply_order(
        qapp, tmp_path):
    from vault import VaultManager
    from ui.gst_proceedings import GstProceedingsWorkspace
    from ui.litigation.page import LitigationPage
    root, native_id, rels = _make_gst_tree(tmp_path)
    vault = VaultManager(vault_path=str(tmp_path / "vault.json"))
    vault.update_setting("download_root_dir", str(root))
    clients = list(GST_CLIENTS)

    ws = GstProceedingsWorkspace(vault, lambda: clients)
    ws.refresh()
    selected = ws._selected_case()
    assert selected is not None
    ws.goto_case(selected.id)
    emitted = []
    ws.draftRequested.connect(lambda module, cid: emitted.append((module, cid)))
    assert _click_button(ws, "AI Draft")
    assert emitted == [("gst", selected.id)]

    page = LitigationPage(vault, lambda: clients)
    try:
        assert page.open_drafting_for_case(emitted[0][0], emitted[0][1]) is True
        drafting = page._drafting
        assert drafting.current_case().native_id == native_id
        assert drafting.current_draft_id()
        kinds = {d.get("kind") for d in drafting._documents}
        assert {"notice", "reply", "order"} <= kinds
        names = {d.get("filename") for d in drafting._documents}
        assert {os.path.basename(rel) for rel in rels} <= names
    finally:
        page._drafting.close_store()


def test_litigation_dashboard_and_tribunal_views_route_to_drafting(
        qapp, tmp_path):
    from vault import VaultManager
    from ui.litigation.page import LitigationPage
    root, native_id, _rels = _make_it_tree(tmp_path)
    vault = VaultManager(vault_path=str(tmp_path / "vault.json"))
    vault.update_setting("download_root_dir", str(root))
    clients = list(IT_CLIENTS)
    page = LitigationPage(vault, lambda: clients)
    try:
        dashboard = page._dashboard
        assert dashboard._side_draft.text() == "AI Draft"
        assert not dashboard._side_draft.isEnabled()
        assert dashboard._table.rowCount() >= 1
        dashboard._table.selectRow(0)
        qapp.processEvents()
        assert dashboard._side_draft.isEnabled()
        dashboard._side_draft.click()
        qapp.processEvents()
        assert page._stack.currentIndex() == 6
        drafting = page._drafting
        assert drafting.current_draft_id()
        assert drafting.current_case().native_id == native_id
        # Tribunal tabs expose the same entry point; it unlocks on a row.
        for view in (page._itat, page._gstat, page._cestat):
            assert view.btn_draft.text() == "AI Draft"
            assert not view.btn_draft.isEnabled()
    finally:
        page._drafting.close_store()


class _FakeNav:
    def __init__(self):
        self.goto = []

    def go(self, key):
        self.goto.append(key)


class _FakeLitigationPage:
    def __init__(self, result=True):
        self.result = result
        self.calls = []

    def open_drafting_for_case(self, module, native_id):
        self.calls.append((module, native_id))
        return self.result


def _fake_window(page):
    import types
    return types.SimpleNamespace(
        _litigation_page=page,
        _nav_shell=_FakeNav(),
        log_messages=[],
        log=lambda text: None,
    )


def test_app_start_drafting_routes_to_litigation_drafting(qapp):
    import app as appmod
    page = _FakeLitigationPage(result=True)
    window = _fake_window(page)
    appmod.AayDocCapioApp._start_drafting_for_case(
        window, "it", "AABCP1234F:01:AY_2025_26")
    assert window._nav_shell.goto == ["litigation"]
    assert page.calls == [("it", "AABCP1234F:01:AY_2025_26")]


def test_app_start_drafting_explains_missing_case(qapp, monkeypatch):
    import app as appmod
    messages = []
    monkeypatch.setattr(appmod.QMessageBox, "warning",
                        lambda *args, **kwargs: messages.append(args[2]))
    page = _FakeLitigationPage(result=False)
    window = _fake_window(page)
    appmod.AayDocCapioApp._start_drafting_for_case(window, "gst", "GSTLOGIN01:01")
    assert window._nav_shell.goto == ["litigation"]
    assert messages and "Could not find this case" in messages[0]
