"""F-131 Phase 7 — review comments/suggestions, citation status, compare/redline."""

from __future__ import annotations

import time

import pytest

from core.drafting import citation_check, compare, numbering, review
from core.drafting.document import Block, DraftDocument, Section


def _doc():
    return DraftDocument(title="Sample Draft", sections=[
        Section(title="Facts", blocks=[
            Block.paragraph("Sample Client received a notice on 01-Oct-2026."),
            Block.paragraph("The demand was 125000."),
        ], meta={"section_key": "facts", "included": True}),
        Section(title="Prayer", blocks=[
            Block.paragraph("The demand may be deleted."),
        ], meta={"section_key": "prayer", "included": True}),
    ])


def test_comments_add_list_resolve_reply_delete_and_summary():
    doc = _doc()
    block_id = doc.sections[0].blocks[0].id
    doc, cid = review.add_comment(doc, block_id, "Check the date",
                                  author="Sample Reviewer")
    assert doc.sections[0].blocks[0].text.startswith("Sample Client")
    comments = review.list_comments(doc)
    assert len(comments) == 1
    assert comments[0]["id"] == cid
    assert comments[0]["author"] == "Sample Reviewer"
    assert comments[0]["resolved"] is False
    assert "Sample Client" in comments[0]["block_preview"]
    assert review.list_comments(doc, block_id=block_id)[0]["id"] == cid
    assert review.list_comments(doc, block_id="other") == []

    resolved = review.resolve_comment(doc, cid, True)
    assert review.list_comments(resolved)[0]["resolved"] is True
    assert review.list_comments(resolved, include_resolved=False) == []
    assert review.list_comments(doc)[0]["resolved"] is False  # original unchanged
    reopened = review.resolve_comment(resolved, cid, False)
    assert review.list_comments(reopened)[0]["resolved"] is False

    replied = review.reply_comment(doc, cid, "Verified against notice.",
                                   author="Senior")
    assert review.list_comments(replied)[0]["replies"][0]["text"] == \
        "Verified against notice."
    assert review.list_comments(replied)[0]["replies"][0]["author"] == "Senior"

    deleted = review.delete_comment(replied, cid)
    assert review.list_comments(deleted) == []
    summary = review.review_summary(replied)
    assert summary["comments"] == 1 and summary["open_comments"] == 1
    with pytest.raises(KeyError):
        review.add_comment(doc, "missing-block", "Text")
    with pytest.raises(ValueError):
        review.add_comment(doc, block_id, "  ")
    with pytest.raises(KeyError):
        review.resolve_comment(doc, "missing")
    with pytest.raises(KeyError):
        review.delete_comment(doc, "missing")
    with pytest.raises(KeyError):
        review.reply_comment(doc, "missing", "Reply")


def test_suggestions_add_accept_reject_and_block_edit():
    doc = _doc()
    block = doc.sections[0].blocks[0]
    doc2, sid = review.add_suggestion(
        doc, block.id, "Sample Client received a notice dated 01-Oct-2026.",
        reason="Use precise wording")
    assert review.list_suggestions(doc2)[0]["status"] == "pending"
    assert review.list_suggestions(doc2)[0]["original"] == block.text
    assert review.list_suggestions(doc)[0] if review.list_suggestions(doc) else True
    # Original unchanged.
    assert doc.sections[0].blocks[0].text == block.text

    accepted = review.accept_suggestion(doc2, sid)
    assert accepted.sections[0].blocks[0].text == \
        "Sample Client received a notice dated 01-Oct-2026."
    assert review.list_suggestions(accepted)[0]["status"] == "accepted"
    assert review.review_summary(accepted)["accepted_suggestions"] == 1
    with pytest.raises(ValueError):
        review.accept_suggestion(accepted, sid)
    assert accepted.sections[0].blocks[0].text == \
        "Sample Client received a notice dated 01-Oct-2026."
    with pytest.raises(ValueError):
        review.reject_suggestion(accepted, sid)

    # Reject flow, then accept must fail.
    doc3, sid2 = review.add_suggestion(doc, block.id,
                                       "Completely new fact text.")
    rejected = review.reject_suggestion(doc3, sid2)
    assert review.list_suggestions(rejected, status="rejected")[0]["id"] == sid2
    with pytest.raises(ValueError):
        review.accept_suggestion(rejected, sid2)
    with pytest.raises(ValueError):
        review.add_suggestion(doc, block.id, block.text)  # identical
    with pytest.raises(KeyError):
        review.accept_suggestion(doc, "missing")
    with pytest.raises(KeyError):
        review.add_suggestion(doc, "missing", "Text")


def test_citation_status_ledger_and_report():
    doc = _doc()
    doc, a1 = numbering.add_authority(doc, "(2024) 1 SCC 1",
                                      title="Sample Case", forum="SC")
    doc, a2 = numbering.add_authority(doc, "Sample Bad Citation")
    doc = DraftDocument.from_dict(doc.to_dict())
    doc.sections[0].blocks[0].text = (
        f"Rely on [[authority:{a1}]] and [[authority:{a2}]].")
    assert citation_check.get_citation_status(doc, "(2024) 1 SCC 1")["status"] == \
        "unverified"
    report = citation_check.citation_report(doc)
    assert report["items"]
    by_cit = {i["citation"]: i for i in report["items"]}
    assert by_cit["(2024) 1 SCC 1"]["status"] == "unverified"
    assert any("Invalid citation format" in x for x in report["issues"])
    assert report["ok"] is False

    doc2 = citation_check.set_citation_status(
        doc, "(2024) 1 SCC 1", "verified", note="Checked reporter")
    status = citation_check.get_citation_status(doc2, "(2024) 1 SCC 1")
    assert status["status"] == "verified" and status["note"] == "Checked reporter"
    # Original doc ledger not mutated.
    assert citation_check.get_citation_status(doc, "(2024) 1 SCC 1")["status"] \
        == "unverified"

    doc3 = citation_check.set_citation_status(
        doc, "(2024) 1 SCC 1", "overruled", note="Later larger bench")
    rep3 = citation_check.citation_report(doc3)
    assert rep3["overruled_cited"]
    assert any("Overruled authority still cited" in x for x in rep3["issues"])
    assert rep3["ok"] is False
    with pytest.raises(ValueError):
        citation_check.set_citation_status(doc, "(2024) 1 SCC 1", "bogus")
    with pytest.raises(ValueError):
        citation_check.set_citation_status(doc, "", "verified")

    # Duplicate authorities flagged.
    doc4, _dup = numbering.add_authority(doc, "(2024) 1 SCC 1",
                                         title="Duplicate Case")
    rep4 = citation_check.citation_report(doc4)
    assert rep4["duplicates"]


def test_compare_documents_redline_html_and_text():
    old = _doc()
    # Changed paragraph -> word-level redline.
    changed_doc = DraftDocument.from_dict(old.to_dict())
    changed_doc.sections[0].blocks[0].text = \
        "Sample Client received a notice dated 05-Oct-2026."
    diff = compare.diff_documents(old, changed_doc)
    assert [c["kind"] for c in diff["changes"]] == ["changed"]
    changed = diff["changes"][0]
    assert "<del>" in changed["redline_html"] and "<ins>" in changed["redline_html"]
    assert "01-Oct-2026" in changed["redline_html"]
    assert "05-Oct-2026" in changed["redline_html"]
    assert diff["summary"]["changed"] == 1
    assert diff["summary"]["identical"] is False
    assert "---" in diff["unified_text"] and "+++" in diff["unified_text"]

    # Added block.
    added_doc = DraftDocument.from_dict(old.to_dict())
    added_doc.sections[0].blocks.append(Block.paragraph("Additional fact."))
    diff_add = compare.diff_documents(old, added_doc)
    assert [c["kind"] for c in diff_add["changes"]] == ["added"]
    assert diff_add["summary"]["added"] == 1
    assert "<ins>" in diff_add["changes"][0]["redline_html"]

    # Removed block.
    removed_doc = DraftDocument.from_dict(old.to_dict())
    removed_doc.sections[1].blocks = []
    diff_rem = compare.diff_documents(old, removed_doc)
    assert [c["kind"] for c in diff_rem["changes"]] == ["removed"]
    assert diff_rem["summary"]["removed"] == 1
    assert "<del>" in diff_rem["changes"][0]["redline_html"]

    same = compare.diff_documents(old, old)
    assert same["summary"]["identical"] is True and same["changes"] == []
    html = compare.render_redline_html(diff)
    assert "redline-summary" in html and "<del>" in html and "<ins>" in html
    same_html = compare.render_redline_html(same)
    assert "No differences" in same_html
    from_json = compare.diff_from_json(old.to_json(), changed_doc.to_json())
    assert from_json["summary"]["total"] == diff["summary"]["total"]


def test_large_document_diff_performance():
    old_blocks = [Block.paragraph(f"Paragraph {i} sample text for compare.")
                  for i in range(400)]
    new_blocks = [Block.paragraph(
        f"Paragraph {i} sample text for compare." + (" edited" if i % 37 == 0 else ""))
        for i in range(400)]
    old = DraftDocument(title="Old", sections=[Section(title="Body", blocks=old_blocks)])
    new = DraftDocument(title="New", sections=[Section(title="Body", blocks=new_blocks)])
    started = time.monotonic()
    diff = compare.diff_documents(old, new)
    elapsed = time.monotonic() - started
    assert diff["summary"]["changed"] == len([i for i in range(400) if i % 37 == 0])
    assert elapsed < 10.0
