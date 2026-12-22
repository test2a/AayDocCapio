"""F-131 related app documents for drafting (returns, reports, statements).

All data is synthetic: Sample Client / AABCP1234F / GSTLOGIN01.
"""

from __future__ import annotations

import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PyQt6")
pytest.importorskip("pymupdf")

from PyQt6.QtWidgets import QApplication  # noqa: E402

CLIENTS = [{"pan": "AABCP1234F", "name": "Sample Client",
            "gst_username": "GSTLOGIN01"}]
GST_CLIENTS = [{"pan": "", "name": "Sample Client",
                "gst_username": "GSTLOGIN01"}]


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


def _pdf(path, text="Sample Client AABCP1234F"):
    import pymupdf
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    doc = pymupdf.open()
    try:
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 72), text, fontsize=11)
        doc.save(str(path))
    finally:
        doc.close()
    return str(path)


def _write(path, text="synthetic"):
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return str(path)


def _make_it_tree(tmp_path):
    root = tmp_path / "downloads"
    base = (root / "AABCP1234F-Sample Client" / "AY_2025_26"
            / "e-Proceedings" / "01-Assessment Proceeding u_s 143(3)")
    notice_rel = "notice-01/notice_143(3)_01102026.pdf"
    reply_rel = "response-01/reply_143(3)_15102026.pdf"
    order_rel = "order-01/order_143(3)_30112026.pdf"
    _pdf(base / notice_rel, "Notice u/s 143(3) Sample Client")
    _pdf(base / reply_rel, "Reply Sample Client")
    _pdf(base / order_rel, "Order Sample Client")
    meta = {
        "proceeding": {"name": "Assessment Proceeding u/s 143(3)",
                       "ay": "2025-26", "status": "Open"},
        "downloaded_at": "2026-10-02 10:00:00",
        "notices": [{
            "index": 1, "ref_id": "REF-001",
            "description": "Notice u/s 143(3)",
            "issued_on": "01-Oct-2026", "response_due": "15-Oct-2026",
            "responded": True, "section": "143(3)", "viewed_by_ao": "",
            "is_order": False, "files": [notice_rel],
            "response_files": [reply_rel],
        }],
        "orders": [{"title": "Order u/s 143(3)",
                    "filename": os.path.basename(order_rel),
                    "files": [order_rel]}],
        "hearings": [],
    }
    (base / "_meta.json").write_text(json.dumps(meta), encoding="utf-8")

    year = root / "AABCP1234F-Sample Client" / "AY_2025_26"
    _pdf(year / "26AS" / "AABCP1234F-26AS-2025_26.pdf", "Form 26AS")
    _write(year / "AIS-TIS" / "AABCP1234F-AIS-2024_25.json", "{}")
    _pdf(year / "AIS-TIS" / "AABCP1234F-TIS-2024_25.pdf", "TIS")
    itr_dir = year / "ITR Returns" / "Original-01102026"
    _pdf(itr_dir / "AABCP1234F-ITR-1-Form.pdf", "ITR Form")
    _pdf(itr_dir / "AABCP1234F-ITR-1-Receipt.pdf", "ITR Receipt")
    _write(itr_dir / "AABCP1234F-ITR-1.json", "{}")
    _pdf(year / "Intimation Orders" / "Original-01102026"
         / "AABCP1234F-Intimation-01102026.pdf", "Intimation")
    _pdf(year / "Tax Challans (Paid)" / "AABCP1234F-Challan-2025_26.pdf",
         "Challan")
    _write(year / "ITR Returns" / "AABCP1234F-ITR-Status-2025_26.xlsx", "x")
    _write(year / "_meta.json", "{}")
    # Unrelated year: must not be pulled into the AY 2025-26 draft.
    _pdf(root / "AABCP1234F-Sample Client" / "AY_2024_25" / "26AS"
         / "old-26AS-2024_25.pdf", "Old 26AS")

    # Filed forms: matching year included, another year excluded.
    _pdf(root / "AABCP1234F-Sample Client" / "Filed IT Forms" / "Form 35"
         / "AY_2025_26" / "Form_35_2025-26.pdf", "Filed Form 35")
    _pdf(root / "AABCP1234F-Sample Client" / "Filed IT Forms" / "Form 35"
         / "AY_2023_24" / "Form_35_2023-24.pdf", "Old Filed Form")

    # Same client's GST returns/reports for the related FY 2024-25 (AY minus 1).
    _write(root / "AABCP1234F-Sample Client" / "GST-Returns" / "2024-25"
           / "GSTR3B" / "GSTR3B_00AABCP1234F1Z9_012025.xlsx", "x")
    _write(root / "AABCP1234F-Sample Client" / "GST-Ledgers" / "2024-25"
           / "CASH" / "CASH_00AABCP1234F1Z9_2025-01.xlsx", "x")
    _write(root / "GSTLOGIN01-Sample Client" / "GST-Reports" / "2024-25"
           / "THREE_WAY_00AABCP1234F1Z9_2024-25_20260101-1000.xlsx", "x")
    _write(root / "AABCP1234F-Sample Client" / "GST-Returns" / "2023-24"
           / "GSTR1" / "GSTR1_old.xlsx", "old")

    # Another client's folder must never be pulled, even with the same year.
    _pdf(root / "AABCP9999Z-Other Client" / "AY_2025_26" / "26AS"
         / "Other-26AS-2025_26.pdf", "Other client")
    return root, "AABCP1234F:01:AY_2025_26", base


def _it_case(native_id):
    from core.litigation.model import UnifiedCase
    return UnifiedCase(
        uid=f"it:{native_id}", module="it", native_id=native_id,
        client_pan="AABCP1234F", client_name="Sample Client",
        title="Assessment Proceeding u/s 143(3)",
        assessment_year="AY 25-26, 2025-26", status="Open", urgency="Low",
        case_type="notice")


def test_collect_app_documents_pulls_returns_reports_statements_for_year(
        tmp_path):
    from core.drafting.app_docs import collect_app_documents
    root, native_id, _base = _make_it_tree(tmp_path)
    case = _it_case(native_id)
    docs = collect_app_documents(case, root, CLIENTS)
    names = {d["filename"] for d in docs}
    expected = {
        "AABCP1234F-26AS-2025_26.pdf",
        "AABCP1234F-AIS-2024_25.json",
        "AABCP1234F-TIS-2024_25.pdf",
        "AABCP1234F-ITR-1-Form.pdf",
        "AABCP1234F-ITR-1-Receipt.pdf",
        "AABCP1234F-ITR-1.json",
        "AABCP1234F-Intimation-01102026.pdf",
        "AABCP1234F-Challan-2025_26.pdf",
        "AABCP1234F-ITR-Status-2025_26.xlsx",
        "Form_35_2025-26.pdf",
        "GSTR3B_00AABCP1234F1Z9_012025.xlsx",
        "CASH_00AABCP1234F1Z9_2025-01.xlsx",
        "THREE_WAY_00AABCP1234F1Z9_2024-25_20260101-1000.xlsx",
    }
    assert expected <= names
    assert "old-26AS-2024_25.pdf" not in names
    assert "Form_35_2023-24.pdf" not in names
    assert "GSTR1_old.xlsx" not in names
    assert "Other-26AS-2025_26.pdf" not in names
    assert not any(n.startswith("_") for n in names)
    kinds = {d["kind"] for d in docs}
    assert {"26as", "ais", "tis", "itr", "intim", "challan", "form",
            "return", "ledger", "report"} <= kinds
    assert all(d["case_uid"] == case.uid for d in docs)
    assert all(d["id"].startswith("doc-") for d in docs)
    assert all(d["exists"] is True for d in docs)
    # IDs stay stable on rescan.
    again = collect_app_documents(case, root, CLIENTS)
    assert [d["id"] for d in again] == [d["id"] for d in docs]


def test_drafting_workspace_auto_loads_related_app_documents(qapp, tmp_path):
    from vault import VaultManager
    from ui.litigation.page import LitigationPage
    root, native_id, _base = _make_it_tree(tmp_path)
    vault = VaultManager(vault_path=str(tmp_path / "tax_vault.json"))
    vault.update_setting("download_root_dir", str(root))
    page = LitigationPage(vault, lambda: list(CLIENTS))
    try:
        assert page.open_drafting_for_case("it", native_id) is True
        drafting = page._drafting
        names = {d["filename"] for d in drafting.documents()}
        # Case documents and related app documents are both present.
        assert "notice_143(3)_01102026.pdf" in names
        assert "reply_143(3)_15102026.pdf" in names
        assert "order_143(3)_30112026.pdf" in names
        assert "AABCP1234F-26AS-2025_26.pdf" in names
        assert "AABCP1234F-ITR-1.json" in names
        assert "GSTR3B_00AABCP1234F1Z9_012025.xlsx" in names
        assert "THREE_WAY_00AABCP1234F1Z9_2024-25_20260101-1000.xlsx" in names
        assert "old-26AS-2024_25.pdf" not in names
        present = {d["id"] for d in drafting.documents()
                   if d.get("id") and d.get("exists", True)}
        assert present <= set(drafting.source_document_ids())
        stored = drafting._store().get_draft_document(
            drafting.current_draft_id())
        assert present <= set(stored.meta.get("source_documents") or [])
    finally:
        page._drafting.close_store()


def test_gst_case_pulls_returns_reports_for_its_financial_year(tmp_path):
    from core.drafting.app_docs import collect_app_documents, year_context
    from core.litigation.model import UnifiedCase
    root = tmp_path / "gst_downloads"
    gst_root = root / "GSTLOGIN01-Sample Client" / "GST-Proceedings"
    _pdf(gst_root / "notice-01" / "notice.pdf", "GST notice")
    meta = {
        "schema": 1, "module": "gst",
        "downloaded_at": "2026-01-02 10:00:00",
        "notices": [{
            "index": 1, "notice_type": "DRC-01", "ref_id": "AA000000000000A",
            "gstin": "00AABCP1234F1Z9", "section": "61",
            "issued_on": "01-Jan-2026", "due_date": "15-Jan-2026",
            "status": "Pending", "responded": False, "is_order": False,
            "files": ["notice-01/notice.pdf"],
            "period_from": "2024-25",
        }],
    }
    (gst_root / "_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    client = root / "GSTLOGIN01-Sample Client"
    _write(client / "GST-Returns" / "2024-25" / "GSTR1"
           / "GSTR1_00AABCP1234F1Z9_012024.xlsx", "x")
    _write(client / "GST-Reports" / "2024-25"
           / "THREE_WAY_00AABCP1234F1Z9_2024-25_20260101-1000.xlsx", "x")
    _write(client / "GST-Reports" / "2023-24"
           / "THREE_WAY_old_20230101-1000.xlsx", "old")
    _pdf(gst_root / "notice-01" / "additional-attachment.pdf",
         "Extra attachment beside the GST notice")

    case = UnifiedCase(
        uid="gst:GSTLOGIN01:01", module="gst", native_id="GSTLOGIN01:01",
        client_pan="GSTLOGIN01", client_name="Sample Client",
        title="DRC-01 u/s 61", assessment_year="", status="Open",
        urgency="High", case_type="notice", issued="01-Jan-2026")
    ctx = year_context(case, root, GST_CLIENTS)
    assert "2024-25" in ctx["fy_years"]
    docs = collect_app_documents(case, root, GST_CLIENTS)
    names = {d["filename"] for d in docs}
    assert "GSTR1_00AABCP1234F1Z9_012024.xlsx" in names
    assert "THREE_WAY_00AABCP1234F1Z9_2024-25_20260101-1000.xlsx" in names
    assert "THREE_WAY_old_20230101-1000.xlsx" not in names

    # Extra files saved beside a GST notice are part of the case documents.
    from core.drafting.sources import collect_case_documents
    case_docs = collect_case_documents(case, root, assessees=GST_CLIENTS)
    assert "additional-attachment.pdf" in {d["filename"] for d in case_docs}
