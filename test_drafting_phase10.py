"""F-131 Phase 10 — preview and indexing for text, JSON, CSV, HTML and XLSX.

Synthetic placeholder data only: Sample Client / AABCP1234F.
"""

from __future__ import annotations

import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PyQt6")
pytest.importorskip("pymupdf")
pytest.importorskip("openpyxl")

from PyQt6.QtWidgets import QApplication  # noqa: E402

CLIENTS = [{"pan": "AABCP1234F", "name": "Sample Client"}]


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


def _make_pdf(path, pages_text):
    import pymupdf
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    doc = pymupdf.open()
    try:
        for text in pages_text:
            page = doc.new_page(width=595, height=842)
            page.insert_text((72, 72), text, fontsize=12)
        doc.save(str(path))
    finally:
        doc.close()
    return str(path)


def _make_xlsx(path, rows):
    from openpyxl import Workbook
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "GSTR3B"
    for row in rows:
        ws.append(list(row))
    ws2 = wb.create_sheet("Summary")
    ws2.append(["Total", "125000"])
    wb.save(str(path))
    wb.close()
    return str(path)


def _make_it_tree(tmp_path):
    root = tmp_path / "downloads"
    base = (root / "AABCP1234F-Sample Client" / "AY_2025_26"
            / "e-Proceedings" / "01-Assessment Proceeding u_s 143(3)")
    notice_rel = "notice-01/notice_143(3)_01102026.pdf"
    _make_pdf(base / notice_rel, ["Notice u/s 143(3) Sample Client"])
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


def test_extract_render_search_text_json_csv_html_and_xlsx(tmp_path):
    from core.drafting.index import (
        document_format,
        extract_document,
        find_hits,
        page_count,
        render_page,
    )
    xlsx = _make_xlsx(tmp_path / "return.xlsx", [
        ["Field", "Value"],
        ["Taxable value", "125000"],
        ["UNIQUE_XLSX_TOKEN", "abc"],
    ])
    assert document_format(xlsx) == "spreadsheet"
    data = extract_document(xlsx)
    assert data["document_format"] == "spreadsheet"
    assert data["page_count"] >= 1
    text = "\n".join(p["text"] for p in data["pages"][0]["paragraphs"])
    assert "Sheet: GSTR3B" in text and "UNIQUE_XLSX_TOKEN | abc" in text
    assert "Sheet: Summary" in "\n".join(
        p["text"] for page in data["pages"] for p in page["paragraphs"])
    hits = find_hits(data, "UNIQUE_XLSX_TOKEN")
    assert hits and hits[0]["page"] == 1 and hits[0]["bbox"]
    rendered = render_page(xlsx, 1, zoom=1.0)
    assert rendered["width"] == 595 and rendered["height"] == 842
    assert rendered["page_count"] == data["page_count"]
    assert rendered["png"].startswith(b"\x89PNG")
    assert page_count(xlsx) == data["page_count"]

    json_path = tmp_path / "ais.json"
    json_path.write_text(json.dumps({
        "pan": "AABCP1234F", "token": "UNIQUE_JSON_TOKEN", "amount": 125000
    }), encoding="utf-8")
    jdata = extract_document(str(json_path))
    jtext = "\n".join(p["text"] for p in jdata["pages"][0]["paragraphs"])
    assert "UNIQUE_JSON_TOKEN" in jtext and "AABCP1234F" in jtext
    assert document_format(str(json_path)) == "text"

    csv_path = tmp_path / "ledger.csv"
    csv_path.write_text("Field,Value\nUNIQUE_CSV_TOKEN,125000\n",
                        encoding="utf-8")
    cdata = extract_document(str(csv_path))
    assert "UNIQUE_CSV_TOKEN | 125000" in "\n".join(
        p["text"] for p in cdata["pages"][0]["paragraphs"])

    html_path = tmp_path / "page.html"
    html_path.write_text(
        "<html><body><p>UNIQUE_HTML_TOKEN</p><script>secret()</script>"
        "</body></html>", encoding="utf-8")
    hdata = extract_document(str(html_path))
    htext = "\n".join(p["text"] for p in hdata["pages"][0]["paragraphs"])
    assert "UNIQUE_HTML_TOKEN" in htext and "secret" not in htext

    bad_xls = tmp_path / "old.xls"
    bad_xls.write_bytes(b"not a workbook")
    with pytest.raises(ValueError):
        extract_document(str(bad_xls))
    with pytest.raises(FileNotFoundError):
        extract_document(str(tmp_path / "missing.xlsx"))
    with pytest.raises(ValueError):
        render_page(xlsx, 99)


def test_viewer_previews_and_searches_spreadsheet_and_json(qapp, tmp_path):
    from ui.drafting.viewer import DocumentViewer
    xlsx = _make_xlsx(tmp_path / "return.xlsx", [
        ["Field", "Value"],
        ["UNIQUE_VIEWER_TOKEN", "abc"],
    ])
    viewer = DocumentViewer()
    viewer.load_document(xlsx)
    assert viewer.page_count >= 1
    assert viewer.page == 1
    assert viewer._has_text() is True
    assert not viewer._canvas.pixmap().isNull()
    hits = viewer.search("UNIQUE_VIEWER_TOKEN")
    assert hits and hits[0]["page"] == 1
    assert viewer.hit_index == 0 and viewer.page == 1
    json_path = tmp_path / "data.json"
    json_path.write_text(json.dumps({"token": "UNIQUE_JSON_VIEWER"}), "utf-8")
    viewer.load_document(str(json_path))
    assert viewer._has_text() is True
    assert viewer.search("UNIQUE_JSON_VIEWER")
    viewer.clear()


def test_matter_search_and_ai_chunks_include_spreadsheet(qapp, tmp_path):
    from core.drafting.ai.chat import load_case_chunks
    from vault import VaultManager
    from ui.litigation.page import LitigationPage
    root = _make_it_tree(tmp_path)
    xlsx = _make_xlsx(tmp_path / "related-return.xlsx", [
        ["Field", "Value"],
        ["UNIQUE_XLSX_TOKEN", "125000"],
    ])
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
    drafting.add_files([xlsx])
    drafting.flush_autosave()
    try:
        docs = {d["filename"]: d for d in drafting.documents()}
        assert "related-return.xlsx" in docs
        res = drafting.search_matter("UNIQUE_XLSX_TOKEN")
        assert res["document_count"] >= 1
        hit = next(h for h in res["documents"]
                   if h["filename"] == "related-return.xlsx")
        assert hit["page"] == 1 and hit["doc_title"]
        assert drafting.open_search_hit(hit) is True
        assert drafting._viewer.current_path.endswith("related-return.xlsx")
        assert drafting._viewer.page == 1
        xdoc = docs["related-return.xlsx"]
        chunks = load_case_chunks(
            drafting._store(), drafting.current_case().uid, [xdoc],
            [xdoc["id"]],
            cache_dir=os.path.join(drafting._data_dir(), "cache"))
        assert any("UNIQUE_XLSX_TOKEN" in c.text for c in chunks)
        assert any(c.page == 1 for c in chunks)
    finally:
        drafting.close_store()
