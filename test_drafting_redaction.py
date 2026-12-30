"""F-131 Phase 7 — document and PDF redaction."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("pymupdf")

from core.drafting import redaction
from core.drafting.document import Block, DraftDocument, Section


def test_redact_text_terms_patterns_presets_and_errors():
    text = ("Client AABCP1234F, TAN ABCD12345E, GSTIN 00AAAAA0000A0Z0, "
            "Aadhaar 1234 5678 9012, email client@example.com, phone 9876543210, "
            "account 123456789012, DOB 01-01-1990, Sample Client")
    red = redaction.redact_text(
        text, terms=["sample client"],
        presets=["pan", "tan", "gstin", "aadhaar", "email", "phone",
                 "bank_account", "dob"])
    for secret in ("AABCP1234F", "ABCD12345E", "00AAAAA0000A0Z0",
                   "1234 5678 9012", "client@example.com", "9876543210",
                   "123456789012", "01-01-1990", "Sample Client"):
        assert secret.lower() not in red.lower()
    assert "[REDACTED]" in red
    assert redaction.redact_text("AABCP1234F", presets=["pan"],
                                 replacement="###") == "###"
    with pytest.raises(ValueError):
        redaction.redact_text("ABC", presets=["unknown"])
    assert redaction.redact_text("Plain text", terms=["missing"]) == "Plain text"


def test_redact_document_preserves_original_and_redacts_all_block_fields():
    doc = DraftDocument(title="Sample AABCP1234F", sections=[
        Section(title="Facts AABCP1234F", blocks=[
            Block.paragraph("Sample Client PAN AABCP1234F email client@example.com"),
            Block.table([["Client", "PAN"], ["Sample Client", "AABCP1234F"]]),
            Block.image("fig.png", alt="AABCP1234F", caption="PAN AABCP1234F"),
        ], meta={"section_key": "facts"}),
    ])
    doc.meta["case_details"] = {"values": {
        "client_name": "Sample Client", "pan": "AABCP1234F"}}
    doc.meta["cover_page"] = {"template": "default", "fields": {
        "petitioner": "Sample Client AABCP1234F"}}
    doc.meta["registries"] = {"annexures": [
        {"id": "a1", "title": "PAN copy AABCP1234F"}]}
    doc.meta["comments"] = [{"id": "c1", "text": "Email client@example.com"}]
    result = redaction.redact_document(
        doc, presets=["pan", "email"], replacement="[REDACTED]")
    text = result.sections[0].blocks[0].text
    assert "AABCP1234F" not in text and "client@example.com" not in text
    assert "Sample Client" in text
    rows = result.sections[0].blocks[1].rows
    assert rows[1][1] == "[REDACTED]"
    img = result.sections[0].blocks[2]
    assert img.alt == "[REDACTED]" and "AABCP1234F" not in img.caption
    assert "AABCP1234F" not in result.title
    assert "AABCP1234F" not in result.sections[0].title
    assert result.meta["case_details"]["values"]["pan"] == "[REDACTED]"
    assert "AABCP1234F" not in result.meta["cover_page"]["fields"]["petitioner"]
    assert "AABCP1234F" not in result.meta["registries"]["annexures"][0]["title"]
    assert "client@example.com" not in result.meta["comments"][0]["text"]
    meta = result.meta["redaction"]
    assert meta["presets"] == ["pan", "email"]
    assert meta["replacements"] >= 8
    # Original document untouched.
    assert "AABCP1234F" in doc.title
    assert "AABCP1234F" in doc.sections[0].blocks[0].text


def test_redact_pdf_removes_text_and_is_searchable_for_replacement(tmp_path):
    pymupdf = pytest.importorskip("pymupdf")
    src = tmp_path / "source.pdf"
    doc = pymupdf.open()
    try:
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 72),
                         "Sample Client AABCP1234F client@example.com 9876543210",
                         fontsize=12)
        page.insert_text((72, 110), "Second line stays visible.", fontsize=12)
        page2 = doc.new_page(width=595, height=842)
        page2.insert_text((72, 72), "Page two PAN AABCP1234F", fontsize=12)
        doc.save(str(src))
    finally:
        doc.close()
    out = tmp_path / "redacted.pdf"
    result = redaction.redact_pdf(
        str(src), str(out), presets=["pan", "email", "phone"])
    assert result["output"] == str(out)
    assert result["pages"] == 2
    assert result["matched"] >= 3
    assert result["replacements"] >= 1
    with pymupdf.open(out) as red:
        assert red.page_count == 2
        text = "\n".join(p.get_text() for p in red)
    assert "AABCP1234F" not in text
    assert "client@example.com" not in text
    assert "9876543210" not in text
    assert "Sample Client" in text
    assert "Second line stays visible." in text
    assert "[REDACTED]" in text
    # Source PDF untouched.
    with pymupdf.open(src) as orig:
        assert "AABCP1234F" in "\n".join(p.get_text() for p in orig)

    # Literal terms redaction on another copy.
    out2 = tmp_path / "redacted-terms.pdf"
    result2 = redaction.redact_pdf(
        str(src), str(out2), terms=["Second line"], replacement="HIDDEN")
    assert result2["matched"] >= 1
    with pymupdf.open(out2) as red:
        text2 = "\n".join(p.get_text() for p in red)
    assert "Second line stays visible." not in text2

    # An identifier split across separate text spans on one line is matched
    # and redacted as one block.
    split_src = tmp_path / "split.pdf"
    doc = pymupdf.open()
    try:
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 72), "PAN AABCP", fontsize=12, fontname="helv")
        page.insert_text((132, 72), "1234F stays", fontsize=12,
                         fontname="helv", color=(0, 0, 1))
        doc.save(str(split_src))
    finally:
        doc.close()
    split_out = tmp_path / "split-redacted.pdf"
    result_split = redaction.redact_pdf(
        str(split_src), str(split_out), presets=["pan"])
    assert result_split["matched"] >= 1
    with pymupdf.open(split_out) as red:
        split_text = "\n".join(p.get_text() for p in red)
    assert "AABCP1234F" not in split_text and "stays" in split_text
    assert "[REDACTED]" in split_text

    # Redacting in place replaces the source safely and remains readable.
    in_place = tmp_path / "in-place.pdf"
    doc = pymupdf.open()
    try:
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 72), "PAN AABCP1234F", fontsize=12)
        doc.save(str(in_place))
    finally:
        doc.close()
    result_in_place = redaction.redact_pdf(
        str(in_place), str(in_place), presets=["pan"])
    assert result_in_place["matched"] >= 1
    with pymupdf.open(in_place) as red:
        in_place_text = "\n".join(p.get_text() for p in red)
    assert "AABCP1234F" not in in_place_text and "[REDACTED]" in in_place_text
