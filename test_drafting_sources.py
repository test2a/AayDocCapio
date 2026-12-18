"""Synthetic tests for core.drafting.sources (shared case document scanner).

All data is invented placeholder data: Sample Client / AABCP1234F /
GSTLOGIN01.  No real portal responses or client identifiers are used.
"""
import json
import os
import shutil
import sys

import pymupdf
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core.drafting.index import file_sha256
from core.drafting.sources import (
    classify_file,
    collect_case_documents,
    collect_paths_documents,
    document_issue,
    duplicate_groups,
    refresh_document_status,
    scan_case_folder,
)
from core.litigation.model import UnifiedCase

CLIENTS = [{"pan": "AABCP1234F", "name": "Sample Client"}]
GST_CLIENTS = [{
    "pan": "",
    "name": "Sample Client",
    "gst_username": "GSTLOGIN01",
}]


def _make_pdf(path, text="Sample notice u/s 143(3)"):
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    doc = pymupdf.open()
    try:
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 72), text, fontsize=12)
        doc.save(str(path))
    finally:
        doc.close()
    return str(path)


def _make_it_tree(tmp_path, *, client_pan="AABCP1234F",
                  client_name="Sample Client"):
    root = tmp_path / "downloads"
    base = (root / f"{client_pan}-{client_name}" / "AY_2025_26"
            / "e-Proceedings" / "01-Assessment Proceeding u_s 143(3)")
    notice_rel = "notice-01/notice_143(3)_01102026.pdf"
    reply_rel = "response-01/reply_143(3)_15102026.pdf"
    order_rel = "order-01/order_143(3)_30112026.pdf"
    comp_rel = "order-01/computation_30112026.pdf"
    _make_pdf(base / notice_rel,
              "Notice u/s 143(3) Sample Client AABCP1234F")
    _make_pdf(base / reply_rel, "Reply for Sample Client")
    _make_pdf(base / order_rel, "Order u/s 143(3) Sample Client")
    _make_pdf(base / comp_rel, "Computation Sheet 125000")
    meta = {
        "proceeding": {
            "name": "Assessment Proceeding u/s 143(3)",
            "ay": "2025-26",
            "status": "Open",
        },
        "downloaded_at": "2026-10-02 10:00:00",
        "notices": [{
            "index": 1,
            "ref_id": "REF-001",
            "description": "Notice u/s 143(3)",
            "issued_on": "01-Oct-2026",
            "response_due": "15-Oct-2026",
            "responded": True,
            "section": "143(3)",
            "viewed_by_ao": "",
            "is_order": False,
            "files": [notice_rel],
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
    return root, base, {
        "notice": notice_rel,
        "reply": reply_rel,
        "order": order_rel,
        "computation": comp_rel,
    }


def _it_case():
    native_id = "AABCP1234F:01:AY_2025_26"
    return UnifiedCase(
        uid=f"it:{native_id}",
        module="it",
        native_id=native_id,
        client_pan="AABCP1234F",
        client_name="Sample Client",
        title="Assessment Proceeding u/s 143(3)",
        assessment_year="AY 25-26",
        status="Open",
        urgency="Low",
        case_type="notice",
    )


def test_collect_it_documents_fields_ids_and_existence(tmp_path):
    root, base, rels = _make_it_tree(tmp_path)
    case = _it_case()
    docs = collect_case_documents(case, root, assessees=CLIENTS)

    assert len(docs) == 4
    assert len({doc["id"] for doc in docs}) == 4
    assert {doc["kind"] for doc in docs} == {"notice", "reply", "order"}
    assert all(doc["id"].startswith("doc-") for doc in docs)
    assert all(doc["case_uid"] == case.uid for doc in docs)
    assert all(doc["module"] == "it" for doc in docs)
    assert all(doc["native_id"] == case.native_id for doc in docs)
    assert all(doc["doc_type"] == doc["kind"] for doc in docs)

    for doc in docs:
        for key in ("id", "case_uid", "module", "native_id", "doc_id",
                    "kind", "doc_type", "title", "section", "issued",
                    "filename", "path", "relative_path", "exists",
                    "sha256", "size", "pages", "status"):
            assert key in doc
        assert doc["exists"] is True
        assert doc["status"] == "present"
        assert os.path.isabs(doc["path"]) and os.path.isfile(doc["path"])
        assert doc["sha256"] == file_sha256(doc["path"])
        assert doc["size"] == os.path.getsize(doc["path"])
        assert doc["pages"] == 1
        assert doc["format"] == "pdf"
        assert doc["relative_path"].startswith(
            f"AABCP1234F-Sample Client/AY_2025_26/")
        assert "\\" not in doc["relative_path"]

    by_name = {doc["filename"]: doc for doc in docs}
    notice = by_name[os.path.basename(rels["notice"])]
    assert notice["kind"] == "notice"
    assert notice["title"] == "Notice u/s 143(3)"
    assert notice["section"] == "143(3)"
    assert notice["issued"] == "01-Oct-2026"
    reply = by_name[os.path.basename(rels["reply"])]
    assert reply["kind"] == "reply"
    assert reply["issued"] == "15-Oct-2026"
    # The order model doc has two files; both are emitted with distinct ids.
    order_files = [by_name[os.path.basename(rels["order"])],
                   by_name[os.path.basename(rels["computation"])]]
    assert all(item["kind"] == "order" for item in order_files)
    assert order_files[0]["doc_id"] == order_files[1]["doc_id"]
    assert order_files[0]["id"] != order_files[1]["id"]

    # A dict-shaped case works the same way.
    dict_case = {
        "uid": case.uid, "module": "it", "native_id": case.native_id,
        "client_pan": "AABCP1234F", "client_name": "Sample Client",
        "title": case.title, "assessment_year": "AY 25-26",
    }
    from_dict = collect_case_documents(dict_case, root, assessees=CLIENTS)
    assert [doc["id"] for doc in from_dict] == [doc["id"] for doc in docs]


def test_rescan_keeps_ids_and_missing_file_status(tmp_path):
    root, _, rels = _make_it_tree(tmp_path)
    case = _it_case()
    first = collect_case_documents(case, root, assessees=CLIENTS)
    second = collect_case_documents(case, root, assessees=CLIENTS)
    assert [doc["id"] for doc in first] == [doc["id"] for doc in second]
    assert [doc["sha256"] for doc in first] == [doc["sha256"] for doc in second]

    notice_rel = rels["notice"]
    notice_name = os.path.basename(notice_rel)
    notice_doc = next(d for d in first if d["filename"] == notice_name)
    os.remove(notice_doc["path"])

    rescanned = collect_case_documents(case, root, assessees=CLIENTS)
    missing = next(d for d in rescanned if d["id"] == notice_doc["id"])
    assert missing["exists"] is False
    assert missing["status"] == "missing"
    assert missing["sha256"] is None
    assert missing["pages"] is None
    assert document_issue(missing) == "missing"


def test_b145_presence_filter_and_unknown_case(tmp_path):
    root, _, rels = _make_it_tree(tmp_path)
    case = _it_case()

    # Client missing from the vault: model scan filters the folder out.
    assert collect_case_documents(case, root, assessees=[]) == []
    assert collect_case_documents(
        case, root, assessees=[{"pan": "AABCP1235G", "name": "Other"}]) == []
    assert collect_case_documents(case, root, assessees=None) == []

    # Unknown native id returns nothing for the model scan.
    unknown = UnifiedCase(
        uid="it:AABCP1234F:99:AY_2025_26",
        module="it", native_id="AABCP1234F:99:AY_2025_26",
        client_pan="AABCP1234F", client_name="Sample Client",
        title="Missing proceeding", assessment_year="AY 25-26",
        status="Open", urgency="Low", case_type="notice",
    )
    assert collect_case_documents(unknown, root, assessees=CLIENTS) == []

    # Extra paths are still returned even when the model finds no case.
    extra = tmp_path / "manual.pdf"
    _make_pdf(extra, "Manual synthetic document")
    only_extra = collect_case_documents(
        unknown, root, assessees=CLIENTS, extra_paths=[extra])
    assert len(only_extra) == 1
    assert only_extra[0]["filename"] == "manual.pdf"
    assert only_extra[0]["source"] == "path"

    # A B-145-filtered client is not bypassed via a folder attribute on IT.
    folder_case = {
        "uid": case.uid, "module": "it", "native_id": case.native_id,
        "folder": str(root),
    }
    assert collect_case_documents(folder_case, root, assessees=[]) == []


def test_duplicate_groups_detects_copied_file(tmp_path):
    root, _, rels = _make_it_tree(tmp_path)
    case = _it_case()
    source = root / "AABCP1234F-Sample Client" / "AY_2025_26" \
        / "e-Proceedings" / "01-Assessment Proceeding u_s 143(3)" \
        / rels["notice"]
    extra_dir = root / "extra"
    extra_dir.mkdir()
    duplicate = extra_dir / "notice_copy.pdf"
    shutil.copyfile(source, duplicate)

    docs = collect_case_documents(
        case, root, assessees=CLIENTS, extra_paths=[duplicate])
    assert len(docs) == 5
    groups = duplicate_groups(docs)
    assert len(groups) == 1
    group = groups[0]
    assert len(group) == 2
    assert {doc["sha256"] for doc in group} == {file_sha256(source)}
    assert len({doc["id"] for doc in group}) == 2
    assert len({doc["path"] for doc in group}) == 2
    assert duplicate_groups([]) == []
    assert duplicate_groups([{"sha256": None}, {"sha256": ""}]) == []


def test_extra_paths_classification_and_non_pdf(tmp_path):
    root, _, _ = _make_it_tree(tmp_path)
    case = _it_case()
    extras = root / "extras"
    nested = extras / "nested"
    nested.mkdir(parents=True)
    _make_pdf(extras / "manual.pdf", "Manual PDF")
    Image.new("RGB", (24, 24), "white").save(extras / "scan.png")
    (extras / "notes.txt").write_text("Sample note", encoding="utf-8")
    (extras / "sheet.xlsx").write_bytes(b"not really xlsx")
    (extras / "blob.bin").write_bytes(b"\x00\x01")
    _make_pdf(nested / "deep.pdf", "Nested PDF")
    missing = extras / "missing.pdf"

    docs = collect_case_documents(
        case, root, assessees=CLIENTS, extra_paths=[extras, missing])
    extras_docs = [d for d in docs if d["source"] == "path"]
    by_name = {d["filename"]: d for d in extras_docs}
    assert set(by_name) == {
        "manual.pdf", "scan.png", "notes.txt", "sheet.xlsx", "blob.bin",
        "deep.pdf", "missing.pdf",
    }
    assert by_name["manual.pdf"]["kind"] == "pdf"
    assert by_name["scan.png"]["kind"] == "image"
    assert by_name["scan.png"]["pages"] == 1
    assert by_name["notes.txt"]["kind"] == "text"
    assert by_name["sheet.xlsx"]["kind"] == "spreadsheet"
    assert by_name["blob.bin"]["kind"] == "other"
    assert by_name["deep.pdf"]["kind"] == "pdf"
    assert by_name["deep.pdf"]["exists"] is True
    assert by_name["deep.pdf"]["relative_path"] == "extras/nested/deep.pdf"
    assert by_name["missing.pdf"]["exists"] is False
    assert by_name["missing.pdf"]["status"] == "missing"
    assert by_name["missing.pdf"]["sha256"] is None
    # Hidden files are not picked up from a directory walk.
    assert not any(doc["filename"].startswith(".") for doc in extras_docs)


def test_collect_paths_documents_stable_ids_and_refresh(tmp_path):
    first = tmp_path / "first.pdf"
    second = tmp_path / "second.pdf"
    _make_pdf(first, "First synthetic content")
    shutil.copyfile(first, second)
    image = tmp_path / "scan.png"
    Image.new("RGB", (20, 20), "white").save(image)
    text = tmp_path / "notes.txt"
    text.write_text("Sample text", encoding="utf-8")
    missing = tmp_path / "gone.pdf"

    docs = collect_paths_documents(
        "it:case-x", [first, second, image, text, missing],
        module="it", native_id="case-x", base_dir=tmp_path)
    assert len(docs) == 5
    by_path = {doc["path"]: doc for doc in docs}
    assert by_path[str(first)]["relative_path"] == "first.pdf"
    assert by_path[str(first)]["case_uid"] == "it:case-x"
    assert by_path[str(first)]["module"] == "it"
    assert by_path[str(first)]["native_id"] == "case-x"
    assert by_path[str(missing)]["status"] == "missing"
    assert all(doc["id"].startswith("doc-") for doc in docs)
    assert len({doc["id"] for doc in docs}) == 5

    # Same file paths keep their ids on rescan even when content changes.
    old_doc = by_path[str(first)]
    old_sha = old_doc["sha256"]
    _make_pdf(first, "Changed synthetic content 125000")
    rescanned = collect_paths_documents(
        "it:case-x", [first, second, image, text, missing],
        module="it", native_id="case-x", base_dir=tmp_path)
    new_doc = next(d for d in rescanned if d["path"] == str(first))
    assert new_doc["id"] == old_doc["id"]
    assert new_doc["sha256"] != old_sha

    # Duplicate copies are still grouped by content.
    assert len(duplicate_groups(docs)) == 1

    refreshed = refresh_document_status(old_doc)
    assert refreshed["changed"] is True
    assert refreshed["issue"] == "changed"
    assert refreshed["sha256"] == new_doc["sha256"]
    assert refreshed["previous_sha256"] == old_sha
    assert refreshed["status"] == "present"
    # The original dict is not mutated.
    assert old_doc["sha256"] == old_sha and "changed" not in old_doc

    assert document_issue(new_doc, old_sha) == "changed"
    assert document_issue(new_doc, new_doc["sha256"]) == ""
    assert document_issue(new_doc) == ""

    os.remove(first)
    deleted = refresh_document_status(new_doc)
    assert deleted["exists"] is False
    assert deleted["status"] == "missing"
    assert deleted["issue"] == "missing"
    assert document_issue(deleted) == "missing"


def test_missing_root_and_generic_folder_fallback(tmp_path):
    case = _it_case()
    missing_root = tmp_path / "no-such-root"
    assert collect_case_documents(case, missing_root, assessees=CLIENTS) == []
    not_a_dir = tmp_path / "file.txt"
    not_a_dir.write_text("x", encoding="utf-8")
    assert collect_case_documents(case, not_a_dir, assessees=CLIENTS) == []
    assert collect_case_documents(case, "", assessees=CLIENTS) == []

    folder = tmp_path / "case_folder"
    folder.mkdir()
    _make_pdf(folder / "writ.pdf", "Writ petition Sample Client")
    (folder / "index.txt").write_text("Index", encoding="utf-8")
    generic_case = {
        "uid": "itat:CASE-1",
        "module": "itat",
        "native_id": "CASE-1",
        "folder": str(folder),
    }
    docs = collect_case_documents(generic_case, tmp_path, assessees=[])
    assert {doc["filename"] for doc in docs} == {"writ.pdf", "index.txt"}
    assert all(doc["source"] == "folder" for doc in docs)
    assert all(doc["relative_path"] == doc["filename"] for doc in docs)

    direct = scan_case_folder("itat:CASE-1", folder, "itat", "CASE-1")
    assert [doc["id"] for doc in direct] == [doc["id"] for doc in docs]
    assert scan_case_folder("itat:CASE-1", missing_root) == []
    assert classify_file("a.PDF") == "pdf"
    assert classify_file("a.jpeg") == "image"
    assert classify_file("a.unknown") == "other"


def test_gst_collect_documents_and_b145(tmp_path):
    root = tmp_path / "gst_downloads"
    gst_root = root / "GSTLOGIN01-Sample Client" / "GST-Proceedings"
    notice_path = gst_root / "notice-01" / "notice.pdf"
    reply_path = gst_root / "notice-01" / "reply.pdf"
    _make_pdf(notice_path, "GST notice DRC-01 Sample Client")
    _make_pdf(reply_path, "GST reply Sample Client")
    meta = {
        "schema": 1,
        "module": "gst",
        "downloaded_at": "2026-02-02 10:00:00",
        "notices": [{
            "index": 1,
            "notice_type": "DRC-01",
            "ref_id": "AA000000000000A",
            "gstin": "00AAAAA0000A0Z0",
            "section": "61",
            "issued_on": "01-Jan-2026",
            "due_date": "01-Feb-2026",
            "status": "Pending",
            "responded": True,
            "is_order": False,
            "files": ["notice-01/notice.pdf"],
            "reply_files": ["notice-01/reply.pdf"],
            "order_files": [],
        }],
    }
    (gst_root / "_meta.json").write_text(json.dumps(meta), encoding="utf-8")

    native_id = "GSTLOGIN01:01"
    case = UnifiedCase(
        uid=f"gst:{native_id}",
        module="gst",
        native_id=native_id,
        client_pan="GSTLOGIN01",
        client_name="Sample Client",
        title="DRC-01 u/s 61",
        assessment_year="",
        status="Open",
        urgency="Low",
        case_type="notice",
    )
    docs = collect_case_documents(case, root, assessees=GST_CLIENTS)
    assert len(docs) == 2
    by_kind = {doc["kind"]: doc for doc in docs}
    assert set(by_kind) == {"notice", "reply"}
    assert by_kind["notice"]["path"] == str(notice_path)
    assert by_kind["reply"]["path"] == str(reply_path)
    assert by_kind["notice"]["exists"] is True
    assert by_kind["notice"]["sha256"] == file_sha256(notice_path)
    assert by_kind["notice"]["section"] == "61"
    assert by_kind["notice"]["issued"] == "01-Jan-2026"
    assert by_kind["notice"]["source"] == "gst-model"
    assert all(doc["pages"] == 1 for doc in docs)

    # Stable ids on rescan and B-145 filtered when GST username absent.
    again = collect_case_documents(case, root, assessees=GST_CLIENTS)
    assert [doc["id"] for doc in again] == [doc["id"] for doc in docs]
    assert collect_case_documents(case, root, assessees=[]) == []
    assert collect_case_documents(case, root, assessees=CLIENTS) == []

    # Missing case native id -> [].
    other = UnifiedCase(
        uid="gst:GSTLOGIN01:99", module="gst", native_id="GSTLOGIN01:99",
        client_pan="GSTLOGIN01", client_name="Sample Client",
        title="Other", assessment_year="", status="Open", urgency="Low",
        case_type="notice",
    )
    assert collect_case_documents(other, root, assessees=GST_CLIENTS) == []
