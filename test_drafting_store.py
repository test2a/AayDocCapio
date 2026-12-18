"""Tests for core/drafting/store.py — SQLite drafting store, synthetic only."""

from __future__ import annotations

import hashlib
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from core.drafting.document import Block, DraftDocument, new_document
from core.drafting.store import DraftStore, sha256_file

CASE_A = "it:sample-case-001"
CASE_B = "gst:sample-case-002"


def _doc_with(text: str = "Sample initial content") -> DraftDocument:
    doc = new_document("Sample Draft — AABCP1234F")
    doc.add_block(Block.heading("Submission", level=1))
    doc.add_block(Block.paragraph(text))
    return doc


@pytest.fixture()
def store(tmp_path):
    db_path = tmp_path / "drafting" / "nested" / "drafting.db"
    st = DraftStore(db_path)
    yield st, db_path
    st.close()


def test_schema_creation_migration_and_idempotent_reopen(tmp_path):
    db_path = tmp_path / "appdata" / "drafting" / "drafting.db"
    assert not db_path.exists()
    with DraftStore(db_path) as st:
        assert st.schema_version == 1
        tables = {
            r[0]
            for r in st._conn.execute(
                "SELECT name FROM sqlite_master WHERE type IN ('table','view')"
            ).fetchall()
        }
        for expected in (
            "drafts", "draft_sections", "draft_snapshots", "source_documents",
            "document_pages", "document_chunks", "annexures", "grounds",
            "authorities", "citations", "templates", "precedent_items",
            "ai_audit_log", "matter_consents", "action_audit",
            "bundle_exports", "export_manifest", "document_fts", "draft_fts",
        ):
            assert expected in tables
        draft = st.create_draft(CASE_A, "it", "Persisted", _doc_with("keep me"))
        draft_id = draft["id"]
        # journal mode is WAL and foreign keys are on
        assert st._conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert st._conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1

    # Reopen: user_version stays 1, data intact
    with DraftStore(db_path) as st2:
        assert st2.schema_version == 1
        got = st2.get_draft(draft_id)
        assert got is not None
        assert "keep me" in got["doc_json"]
        assert st2.list_drafts(CASE_A)[0]["id"] == draft_id

    # Simulate an older version-0 database (tables already present) and reopen
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA user_version = 0")
    conn.commit()
    conn.close()
    with DraftStore(db_path) as st3:
        assert st3.schema_version == 1
        assert st3.get_draft(draft_id) is not None

    # A future schema version is refused rather than silently downgraded
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA user_version = 99")
    conn.commit()
    conn.close()
    with pytest.raises(RuntimeError):
        DraftStore(db_path)


def test_draft_crud_autosave_dirty_flag_and_reopen(tmp_path):
    db_path = tmp_path / "drafting.db"
    doc = _doc_with("First version")
    heading_id = doc.sections[0].blocks[0].id

    with DraftStore(db_path) as st:
        created = st.create_draft(
            CASE_A, "it", "Sample Reply", doc, draft_id="draft_sample_001"
        )
        assert created["id"] == "draft_sample_001"
        assert created["case_uid"] == CASE_A
        assert created["module"] == "it"
        assert created["revision"] == 1
        assert created["dirty"] is False
        assert st.get_draft_document(created["id"]).id == doc.id
        sections = st.get_draft_sections(created["id"])
        assert len(sections) == 1 and sections[0]["id"] == doc.sections[0].id

        # other draft in another case is excluded by case filter
        other = st.create_draft(CASE_B, "gst", "GST Reply", _doc_with("Other matter"))
        assert [d["id"] for d in st.list_drafts(CASE_A)] == ["draft_sample_001"]
        assert len(st.list_drafts()) == 2
        assert [d["id"] for d in st.list_drafts(CASE_B)] == [other["id"]]

        # edit + dirty marker survives reopen
        doc2 = DraftDocument.from_json(created["doc_json"])
        doc2.find_block(heading_id).text = "Updated heading"
        doc2.add_block(Block.paragraph("Second paragraph added"))
        assert st.set_draft_dirty(created["id"], True) is True
        assert st.get_draft(created["id"])["dirty"] is True
        assert st.set_draft_dirty("missing_draft", True) is False

    with DraftStore(db_path) as st2:
        reopened = st2.get_draft("draft_sample_001")
        assert reopened["dirty"] is True
        assert reopened["revision"] == 1
        # autosave clears dirty, bumps revision, updates content and FTS sections
        saved = st2.save_draft_content("draft_sample_001", doc2)
        assert saved["dirty"] is False
        assert saved["revision"] == 2
        assert saved["updated_at"] >= reopened["updated_at"]
        parsed = st2.get_draft_document("draft_sample_001")
        assert parsed.find_block(heading_id).text == "Updated heading"
        assert any(b.text == "Second paragraph added" for b in parsed.iter_blocks())
        # dict payloads are accepted too
        saved_dict = st2.save_draft("draft_sample_001", parsed.to_dict(), title="Renamed")
        assert saved_dict["title"] == "Renamed"
        assert saved_dict["revision"] == 3
        assert st2.save_draft("missing_draft", doc2) is None
        assert st2.set_draft_title("draft_sample_001", "Renamed Again") is True
        assert st2.get_draft("draft_sample_001")["title"] == "Renamed Again"

        # delete cleans up draft + FTS + cascaded snapshots/sections
        assert st2.add_snapshot("draft_sample_001", label="before delete") is not None
        assert st2.delete_draft("draft_sample_001") is True
        assert st2.delete_draft("draft_sample_001") is False
        assert st2.get_draft("draft_sample_001") is None
        assert st2.list_snapshots("draft_sample_001") == []
        assert st2.get_draft_sections("draft_sample_001") == []


def test_snapshots_compressed_list_and_restore(store):
    st, _ = store
    created = st.create_draft(CASE_A, "it", "Snapshot Draft", _doc_with("Original wording"))
    draft_id = created["id"]
    first = st.add_snapshot(draft_id, label="v1", reason="manual")
    assert first["id"].startswith("snap_")
    assert first["compressed_size"] <= first["size_bytes"]
    assert st.add_snapshot("missing", label="x") is None

    doc2 = _doc_with("Revised wording that should compress and differ")
    doc2.add_block(Block.paragraph("More revision text"))
    st.save_draft(draft_id, doc2)
    second = st.add_snapshot(draft_id, label="v2", doc=doc2)
    snaps = st.list_snapshots(draft_id)
    assert [s["id"] for s in snaps] == [second["id"], first["id"]]
    assert snaps[0]["label"] == "v2"
    assert "doc_json_z" not in snaps[0]

    restored_json = st.restore_snapshot(first["id"])
    assert isinstance(restored_json, str)
    assert "Original wording" in restored_json
    restored_doc = st.restore_snapshot(first["id"], as_draft=True)
    assert isinstance(restored_doc, DraftDocument)
    assert restored_doc.find_block(restored_doc.sections[0].blocks[1].id).text == "Original wording"
    assert st.restore_snapshot("missing_snap") is None

    # apply=True replaces current content and bumps revision
    rev_before = st.get_draft(draft_id)["revision"]
    st.restore_snapshot(first["id"], apply=True)
    current = st.get_draft_document(draft_id)
    texts = [b.text for b in current.iter_blocks()]
    assert "Original wording" in texts
    assert "More revision text" not in texts
    assert st.get_draft(draft_id)["revision"] == rev_before + 1
    assert st.get_draft(draft_id)["dirty"] is False

    # corrupted snapshot blob raises clearly instead of crashing silently
    with st._lock, st._conn:
        st._conn.execute(
            "UPDATE draft_snapshots SET doc_json_z = ? WHERE id = ?",
            (sqlite3.Binary(b"not-zlib"), first["id"]),
        )
    with pytest.raises(ValueError):
        st.restore_snapshot(first["id"])


def test_source_documents_upsert_status_and_duplicates(tmp_path):
    db_path = tmp_path / "drafting.db"
    base = tmp_path / "matter files"
    base.mkdir()
    pdf_path = base / "AIS_SampleClient_2023-24.pdf"
    content = b"%PDF-1.4 synthetic sample document for tests"
    pdf_path.write_bytes(content)
    digest = hashlib.sha256(content).hexdigest()

    with DraftStore(db_path, base_dir=base) as st:
        rec = st.upsert_source_document(
            {
                "id": "src_sample_001",
                "case_uid": CASE_A,
                "module": "it",
                "native_id": "native-001",
                "type": "ais",
                "title": "AIS Sample Client 2023-24",
                "issue_date": "2024-01-01",
                "path": str(pdf_path),
                "relative_path": pdf_path.name,
                "filename": pdf_path.name,
                "sha256": digest,
                "size": len(content),
                "mtime": pdf_path.stat().st_mtime,
                "pages": 2,
                "tags": ["sample", "fy2023-24"],
            }
        )
        assert rec["id"] == "src_sample_001"
        assert rec["kind"] == "ais"
        assert rec["issued"] == "2024-01-01"
        assert rec["status"] == "present"
        assert rec["meta"]["tags"] == ["sample", "fy2023-24"]
        created_at = rec["created_at"]

        # partial update keeps id/created_at and old fields, new title applied
        updated = st.upsert_source_document(
            {"id": "src_sample_001", "title": "AIS Sample Client (renamed)"}
        )
        assert updated["id"] == "src_sample_001"
        assert updated["created_at"] == created_at
        assert updated["title"] == "AIS Sample Client (renamed)"
        assert updated["filename"] == pdf_path.name
        assert updated["sha256"] == digest
        assert updated["meta"]["tags"] == ["sample", "fy2023-24"]

        # another doc in a different case, and a duplicate in the same case
        st.upsert_source_document(
            {
                "doc_id": "src_other_001",
                "case_uid": CASE_B,
                "module": "gst",
                "title": "GST Sample Order",
                "path": "missing/order.pdf",
                "sha256": digest,
            }
        )
        dup = st.upsert_source_document(
            {
                "id": "src_dup_001",
                "case_uid": CASE_A,
                "title": "Duplicate AIS copy",
                "path": str(pdf_path),
                "sha256": digest,
            }
        )
        assert dup["id"] == "src_dup_001"
        # duplicate helper scoped + excluding self
        same_case = st.find_duplicates_by_sha256(digest, case_uid=CASE_A)
        assert {d["id"] for d in same_case} == {"src_sample_001", "src_dup_001"}
        excluded = st.find_duplicates_by_sha256(
            digest, case_uid=CASE_A, exclude_id="src_dup_001"
        )
        assert [d["id"] for d in excluded] == ["src_sample_001"]
        assert len(st.find_duplicates_by_sha256(digest)) == 3
        assert st.find_duplicates_by_sha256("") == []
        assert st.find_duplicates_by_sha256("0" * 64, case_uid=CASE_A) == []

        # listing filters
        assert len(st.list_source_documents(CASE_A)) == 2
        assert len(st.list_source_documents()) == 3
        assert [d["id"] for d in st.list_source_documents(CASE_B)] == ["src_other_001"]

        # status detection: present -> missing -> changed -> present
        assert st.mark_document_status("src_sample_001") == "present"
        pdf_path.unlink()
        assert st.mark_document_status("src_sample_001") == "missing"
        assert st.get_source_document("src_sample_001")["status"] == "missing"
        pdf_path.write_bytes(content + b" tampered")
        assert st.mark_document_status("src_sample_001") == "changed"
        pdf_path.write_bytes(content)
        assert st.mark_document_status("src_sample_001") == "present"
        assert st.mark_document_status("does_not_exist") is None
        # explicit status override + invalid value rejection
        assert st.mark_document_status("src_sample_001", "changed", note="manual hold") == "changed"
        assert st.get_source_document("src_sample_001")["status_note"] == "manual hold"
        with pytest.raises(ValueError):
            st.mark_document_status("src_sample_001", "bogus")
        # missing path for other-case doc is graceful
        assert st.mark_document_status("src_other_001") == "missing"
        # relative_path + base_dir resolution works
        rel = st.upsert_source_document(
            {
                "id": "src_relative_001",
                "case_uid": CASE_A,
                "title": "Relative path doc",
                "relative_path": pdf_path.name,
                "sha256": digest,
            }
        )
        assert rel["path"] == ""
        assert st.mark_document_status("src_relative_001") == "present"
        # a directory path is reported as changed, not an exception
        st.upsert_source_document(
            {
                "id": "src_dir_001",
                "case_uid": CASE_A,
                "title": "Directory path",
                "path": str(base),
                "sha256": digest,
            }
        )
        assert st.mark_document_status("src_dir_001") == "changed"
        # no path at all -> missing
        st.upsert_source_document(
            {"id": "src_nopath_001", "case_uid": CASE_A, "title": "No path"}
        )
        assert st.mark_document_status("src_nopath_001") == "missing"
        counts = st.refresh_source_document_statuses(CASE_A)
        assert set(counts) == {"present", "missing", "changed"}
        # deletion removes document and its chunks
        assert st.delete_source_document("src_relative_001") is True
        assert st.delete_source_document("src_relative_001") is False
        with pytest.raises(ValueError):
            st.upsert_source_document({"title": "Missing stable id"})

    assert sha256_file(pdf_path) == digest
    assert sha256_file(tmp_path / "missing_file.pdf") is None


def test_pages_chunks_fts5_search_scoped_by_case(store):
    st, _ = store
    st.upsert_source_document(
        {
            "id": "doc_a1",
            "case_uid": CASE_A,
            "module": "it",
            "title": "Sample Notice",
            "filename": "notice.pdf",
            "sha256": "a" * 64,
        }
    )
    st.upsert_source_document(
        {
            "id": "doc_a2",
            "case_uid": CASE_A,
            "module": "it",
            "title": "Sample Annexure",
            "filename": "annexure.pdf",
            "sha256": "b" * 64,
        }
    )
    st.upsert_source_document(
        {
            "id": "doc_b1",
            "case_uid": CASE_B,
            "module": "gst",
            "title": "Other Matter Order",
            "filename": "order.pdf",
            "sha256": "c" * 64,
        }
    )

    page = st.save_document_page(
        "doc_a1",
        1,
        text="Sample notice page text",
        width=595.0,
        height=842.0,
        text_source="embedded",
        meta={"rotation": 0},
    )
    assert page["doc_id"] == "doc_a1" and page["page_number"] == 1
    assert page["meta"] == {"rotation": 0}
    st.save_document_page("doc_a1", 1, text="Sample notice page text revised")
    st.save_document_page("doc_a1", 2, text="Second page text", text_source="ocr", ocr_confidence=0.91)
    pages = st.list_document_pages("doc_a1")
    assert [p["page_number"] for p in pages] == [1, 2]
    assert pages[0]["text"] == "Sample notice page text revised"
    assert pages[1]["text_source"] == "ocr" and pages[1]["ocr_confidence"] == 0.91

    saved = st.index_document_chunks(
        "doc_a1",
        [
            {
                "chunk_id": "chunk_a1_p1_0",
                "page_number": 1,
                "paragraph_index": 0,
                "text": "The Sample Client received a notice under section 143",
                "bbox": [10, 20, 300, 40],
                "source": "embedded",
            },
            {
                "chunk_id": "chunk_a1_p2_0",
                "page_number": 2,
                "paragraph_index": 0,
                "text": "Scanned annexure mentions sample turnover figure",
                "bbox": {"x0": 5, "y0": 6, "x1": 100, "y1": 20},
                "source": "ocr",
                "ocr_confidence": 0.87,
                "char_start": 0,
                "char_end": 45,
            },
        ],
    )
    assert {c["chunk_id"] for c in saved} == {"chunk_a1_p1_0", "chunk_a1_p2_0"}
    st.save_chunk(
        {
            "chunk_id": "chunk_a2_p1_0",
            "doc_id": "doc_a2",
            "page_number": 1,
            "paragraph_index": 1,
            "text": "Annexure table lists sample receipts",
            "bbox": [1, 2, 3, 4],
        }
    )
    st.index_document_chunks(
        "doc_b1",
        [
            {
                "chunk_id": "chunk_b1_p1_0",
                "page_number": 1,
                "paragraph_index": 0,
                "text": "Other matter sample order with sample demand",
                "bbox": [0, 0, 50, 50],
            }
        ],
    )

    # case-scoped search only returns hits from that matter
    hits_a = st.search_documents("sample", case_uid=CASE_A)
    assert {h["doc_id"] for h in hits_a} == {"doc_a1", "doc_a2"}
    hits_b = st.search_documents("sample", case_uid=CASE_B)
    assert [h["doc_id"] for h in hits_b] == ["doc_b1"]
    all_hits = st.search_documents("sample")
    assert {h["doc_id"] for h in all_hits} == {"doc_a1", "doc_a2", "doc_b1"}

    hit = next(h for h in hits_a if h["chunk_id"] == "chunk_a1_p1_0")
    assert hit["doc_id"] == "doc_a1"
    assert hit["case_uid"] == CASE_A
    assert hit["page"] == 1 and hit["paragraph"] == 0
    assert hit["bbox"] == [10, 20, 300, 40]
    assert hit["source"] == "embedded"
    assert "[Sample]" in hit["snippet"]
    assert isinstance(hit["rank"], float) and isinstance(hit["ranking"], float)
    assert hit["ranking"] == hit["rank"]

    ocr_hit = next(h for h in hits_a if h["chunk_id"] == "chunk_a1_p2_0")
    assert ocr_hit["source"] == "ocr" and ocr_hit["ocr_confidence"] == 0.87
    assert ocr_hit["bbox"]["x0"] == 5
    assert ocr_hit["page"] == 2

    # multi-word query is ANDed
    hits_and = st.search_documents("sample turnover", case_uid=CASE_A)
    assert [h["chunk_id"] for h in hits_and] == ["chunk_a1_p2_0"]
    # doc filter works
    hits_doc_filter = st.search_documents("sample", case_uid=CASE_A, doc_ids=["doc_a2"])
    assert [h["chunk_id"] for h in hits_doc_filter] == ["chunk_a2_p1_0"]
    assert st.search_documents("sample", limit=1) and len(st.search_documents("sample", limit=1)) == 1
    assert st.search_documents("") == []
    assert st.search_documents("!!! ???") == []
    # punctuation / injection-looking query is parameterized and safe
    assert st.search_documents("\"'; DROP TABLE drafts; --", case_uid=CASE_A) == []
    assert st.list_drafts() == []  # drafts table still exists

    # re-indexing replaces chunks and removes stale FTS terms
    st.index_document_chunks(
        "doc_a1",
        [
            {
                "chunk_id": "chunk_a1_p1_0",
                "page_number": 1,
                "paragraph_index": 0,
                "text": "Revised notice wording about assessment year",
                "bbox": [10, 20, 300, 40],
            }
        ],
    )
    assert st.search_documents("turnover", case_uid=CASE_A) == []
    revised_hits = st.search_documents("revised", case_uid=CASE_A)
    assert [h["chunk_id"] for h in revised_hits] == ["chunk_a1_p1_0"]
    chunks = st.list_document_chunks("doc_a1")
    assert len(chunks) == 1 and chunks[0]["bbox"] == [10, 20, 300, 40]
    # save_chunk updates an existing chunk in place and keeps created_at
    before = chunks[0]
    updated = st.save_chunk(
        {
            "chunk_id": "chunk_a1_p1_0",
            "doc_id": "doc_a1",
            "page_number": 1,
            "paragraph_index": 0,
            "text": "Replacement text for chunk one",
        }
    )
    assert updated["created_at"] == before["created_at"]
    assert st.search_documents("replacement", case_uid=CASE_A)[0]["chunk_id"] == "chunk_a1_p1_0"
    assert st.search_documents("revised", case_uid=CASE_A) == []
    assert st.clear_document_chunks("doc_a1") == 1
    assert st.search_documents("replacement", case_uid=CASE_A) == []
    # unknown source document fails clearly
    with pytest.raises(ValueError):
        st.save_document_page("missing_doc", 1, text="x")
    with pytest.raises(ValueError):
        st.save_chunk({"doc_id": "missing_doc", "text": "x"})
    with pytest.raises(ValueError):
        st.index_document_chunks("missing_doc", [])


def test_draft_fts_search_and_scope(store):
    st, _ = store
    draft_a = st.create_draft(
        CASE_A, "it", "Notice Reply Alpha",
        _doc_with("UniqueAlphaWording appears only in matter A."),
    )
    draft_b = st.create_draft(
        CASE_B, "gst", "GST Reply Beta",
        _doc_with("UniqueBetaWording belongs to matter B."),
    )

    hits = st.search_drafts("UniqueAlphaWording")
    assert [h["draft_id"] for h in hits] == [draft_a["id"]]
    assert hits[0]["case_uid"] == CASE_A
    assert hits[0]["title"] == "Notice Reply Alpha"
    assert "[UniqueAlphaWording]" in hits[0]["snippet"]
    assert isinstance(hits[0]["rank"], float)
    assert st.search_drafts("UniqueAlphaWording", case_uid=CASE_B) == []
    assert [h["draft_id"] for h in st.search_drafts("UniqueBetaWording", case_uid=CASE_B)] == [
        draft_b["id"]
    ]
    # title is searchable
    assert [h["draft_id"] for h in st.search_drafts("GST Reply", case_uid=CASE_B)] == [
        draft_b["id"]
    ]

    # saving new content removes stale terms from the index
    st.save_draft(draft_a["id"], _doc_with("ReplacementWordsOnly now in matter A."))
    assert st.search_drafts("UniqueAlphaWording") == []
    assert [h["draft_id"] for h in st.search_drafts("ReplacementWordsOnly")] == [draft_a["id"]]
    # nonexistent id save returns None and leaves index intact
    assert st.save_draft("missing_draft", _doc_with("nothing")) is None
    # delete removes from search
    assert st.delete_draft(draft_a["id"]) is True
    assert st.search_drafts("ReplacementWordsOnly") == []
    assert st.search_drafts("") == []
    assert st.search_drafts("!!!") == []


def test_audit_and_consent_helpers(store):
    st, _ = store
    draft = st.create_draft(CASE_A, "it", "Audit Draft", _doc_with("Audit content"))

    a1 = st.record_action(
        "draft.created",
        case_uid=CASE_A,
        draft_id=draft["id"],
        actor="Test User",
        target_type="draft",
        target_id=draft["id"],
        detail={"source": "test"},
    )
    assert a1["id"].startswith("audit_")
    assert a1["detail"] == {"source": "test"}
    a2 = st.record_action_audit(
        {
            "action": "draft.autosaved",
            "case_uid": CASE_A,
            "draft_id": draft["id"],
            "detail": ["step", 2],
            "meta": {"revision": 2},
        }
    )
    assert a2["detail"] == ["step", 2] and a2["meta"] == {"revision": 2}
    st.record_action("other.case.action", case_uid=CASE_B)
    assert [r["id"] for r in st.list_action_audit(case_uid=CASE_A)] == [a2["id"], a1["id"]]
    assert len(st.list_action_audit(case_uid=CASE_A, action="draft.created")) == 1
    assert len(st.list_action_audit(draft_id=draft["id"])) == 2
    assert len(st.list_action_audit(limit=1)) == 1
    with pytest.raises(ValueError):
        st.record_action_audit({"case_uid": CASE_A})

    ai = st.record_ai_audit(
        {
            "case_uid": CASE_A,
            "draft_id": draft["id"],
            "provider": "local-mock",
            "model": "sample-model",
            "purpose": "suggest_grounds",
            "status": "ok",
            "request": {"prompt": "Synthetic prompt"},
            "response": {"text": "Synthetic response"},
            "citations": [{"chunk_id": "chunk_1", "quote": "sample"}],
            "chunk_ids": ["chunk_1"],
            "duration_ms": 12.5,
            "meta": {"consent": True},
        }
    )
    assert ai["id"].startswith("aiaudit_")
    assert ai["request"] == {"prompt": "Synthetic prompt"}
    assert ai["response"] == {"text": "Synthetic response"}
    assert ai["citations"] == [{"chunk_id": "chunk_1", "quote": "sample"}]
    assert ai["chunk_ids"] == ["chunk_1"]
    assert ai["meta"] == {"consent": True}
    listed = st.list_ai_audit(case_uid=CASE_A)
    assert [r["id"] for r in listed] == [ai["id"]]
    assert st.list_ai_audit(case_uid=CASE_B) == []
    assert len(st.list_ai_audit(draft_id=draft["id"])) == 1

    # consent lifecycle per matter
    assert st.get_active_matter_consent(CASE_A, provider="local-mock") is None
    consent = st.record_matter_consent(
        CASE_A, provider="local-mock", scope="drafting_ai", note="Synthetic consent", meta={"v": 1}
    )
    assert consent["granted"] is True
    assert consent["meta"] == {"v": 1}
    active = st.get_active_matter_consent(CASE_A, provider="local-mock")
    assert active["id"] == consent["id"]
    assert st.get_active_matter_consent(CASE_B, provider="local-mock") is None
    assert [c["id"] for c in st.list_matter_consents(CASE_A)] == [consent["id"]]
    assert st.revoke_matter_consent(consent["id"]) is True
    assert st.get_active_matter_consent(CASE_A, provider="local-mock") is None
    assert st.revoke_matter_consent("missing_consent") is False
    declined = st.record_matter_consent(CASE_A, provider="local-mock", granted=False)
    assert declined["granted"] is False and declined["revoked_at"] is not None
    assert st.get_active_matter_consent(CASE_A, provider="local-mock") is None
    assert len(st.list_matter_consents(CASE_A)) == 2
    assert st.list_matter_consents(CASE_B) == []
    with pytest.raises(ValueError):
        st.record_matter_consent("")


def test_threaded_writes_are_serialized_and_graceful(store):
    st, _ = store
    draft = st.create_draft(CASE_A, "it", "Threaded Draft", _doc_with("thread base"))

    def work(i: int) -> str:
        action = st.record_action("thread.event", case_uid=CASE_A, detail={"i": i})
        snapshot = st.add_snapshot(draft["id"], label=f"t{i}")
        return action["id"] + ":" + (snapshot["id"] if snapshot else "")

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(work, range(8)))
    assert len(results) == 8
    assert len(st.list_action_audit(case_uid=CASE_A)) == 8
    assert len(st.list_snapshots(draft["id"])) == 8
    # context-manager close is idempotent
    st.close()
    st.close()
