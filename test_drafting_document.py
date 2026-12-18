"""Tests for core/drafting/document.py — synthetic placeholders only."""

from __future__ import annotations

import json

import pytest

from core.drafting.document import (
    BLOCK_KINDS,
    PAGE_BREAK_MARKER,
    SCHEMA_VERSION,
    Block,
    DraftDocument,
    Section,
    new_document,
    new_id,
)


def _sample_document() -> DraftDocument:
    doc = new_document("Reply to Notice — AABCP1234F", meta={"case_uid": "it:sample-case-001"})
    section = doc.sections[0]
    section.title = ""
    section.add_block(Block.heading("Preliminary Submission", level=1))
    section.add_block(
        Block.paragraph(
            "The assessee **Sample Client** submits that *no addition* is warranted "
            "under the [Act](https://example.com/act) and `section 68`."
        )
    )
    section.add_block(Block.bullet("First bullet"))
    section.add_block(Block.bullet("Nested bullet", level=1))
    section.add_block(Block.bullet("Second bullet"))
    section.add_block(Block.numbered("First ground"))
    section.add_block(Block.numbered("Second ground"))
    section.add_block(
        Block.table(
            [
                ["Particulars", "Amount"],
                ["Sample receipts", "1,000"],
                ["Deductions | allowed", "200"],
            ]
        )
    )
    section.add_block(
        Block.image(
            "assets/sample-evidence.png",
            alt="Sample evidence",
            caption="Exhibit A",
            width=400,
        )
    )
    section.add_block(Block.page_break())
    section.add_block(Block.heading("Prayer", level=2))
    section.add_block(Block.paragraph("The notice may kindly be quashed."))
    return doc


def test_new_document_and_ids():
    doc = new_document("Sample Draft")
    assert doc.id.startswith("doc_")
    assert SCHEMA_VERSION == 1
    assert doc.schema_version == SCHEMA_VERSION
    assert len(doc.sections) == 1
    assert doc.sections[0].id.startswith("sec_")
    blocks = [doc.add_block("paragraph", text="Hello"), doc.add_block("paragraph", text="World")]
    assert {b.id for b in blocks} == set(doc.sections[0].block_ids)
    assert blocks[0].id != blocks[1].id
    assert new_id("x") != new_id("x")
    with pytest.raises(ValueError):
        Block("not_a_kind")
    assert set(BLOCK_KINDS) >= {
        "heading", "paragraph", "numbered_item", "bullet_item", "table", "image", "page_break"
    }


def test_json_roundtrip_preserves_ids_and_schema():
    doc = _sample_document()
    raw = doc.to_json()
    assert raw == doc.to_json()  # canonical / deterministic
    parsed = DraftDocument.from_json(raw)
    assert parsed.id == doc.id
    assert parsed.title == doc.title
    assert parsed.schema_version == SCHEMA_VERSION
    assert parsed.meta == doc.meta
    assert [s.id for s in parsed.sections] == [s.id for s in doc.sections]
    assert [b.id for b in parsed.iter_blocks()] == [b.id for b in doc.iter_blocks()]
    assert parsed.to_dict() == doc.to_dict()
    assert parsed.to_json() == raw
    # dict input is tolerated
    assert DraftDocument.from_json(doc.to_dict()).to_json() == raw
    # indented json is still parseable and preserves the same data
    pretty = doc.to_json(indent=2)
    assert DraftDocument.from_json(pretty).to_dict() == doc.to_dict()
    assert json.loads(raw)["schema_version"] == SCHEMA_VERSION
    # unsupported future schema is rejected clearly
    bad = json.loads(raw)
    bad["schema_version"] = SCHEMA_VERSION + 1
    with pytest.raises(ValueError):
        DraftDocument.from_json(bad)


def test_markdown_roundtrip_blocks():
    md = _sample_document().to_markdown()
    assert "# Preliminary Submission" in md
    assert "- First bullet" in md
    assert "  - Nested bullet" in md
    assert "1. First ground" in md
    assert "2. Second ground" in md
    assert PAGE_BREAK_MARKER in md
    assert "| Particulars | Amount |" in md
    assert "| --- | --- |" in md
    assert r"Deductions \| allowed" in md
    assert "![Sample evidence](assets/sample-evidence.png \"Exhibit A\")" in md
    assert md.endswith("\n")

    parsed = DraftDocument.from_markdown(md)
    original_blocks = list(_sample_document().iter_blocks())
    parsed_blocks = list(parsed.iter_blocks())
    assert len(parsed_blocks) == len(original_blocks)
    for orig, new in zip(original_blocks, parsed_blocks):
        assert new.kind == orig.kind
        assert new.text == orig.text
        assert new.level == orig.level
        assert new.rows == orig.rows
        assert new.src == orig.src
        assert new.alt == orig.alt
        assert new.caption == orig.caption
        assert new.id != orig.id  # fresh stable IDs on parse
    # IDs are unique and stable within the parsed document
    ids = [b.id for b in parsed_blocks]
    assert len(ids) == len(set(ids))
    # markdown source round-trips deterministically
    assert parsed.to_markdown() == md


def test_markdown_parsing_and_page_break_marker():
    md = (
        "# Heading One\n\n"
        "Line one of paragraph\nline two of paragraph.\n\n"
        "- bullet a\n"
        "- bullet b\n\n"
        "1. numbered a\n"
        "2. numbered b\n\n"
        "| Name | Value |\n"
        "| --- | --- |\n"
        "| Sample | 42 |\n\n"
        "<!-- page-break -->\n\n"
        "## Closing\n\n"
        "Done."
    )
    doc = DraftDocument.from_markdown(md, title="Sample")
    kinds = [b.kind for b in doc.iter_blocks()]
    assert kinds == [
        "heading", "paragraph", "bullet_item", "bullet_item",
        "numbered_item", "numbered_item", "table", "page_break",
        "heading", "paragraph",
    ]
    blocks = list(doc.iter_blocks())
    assert blocks[0].level == 1 and blocks[0].text == "Heading One"
    assert blocks[1].text == "Line one of paragraph\nline two of paragraph."
    assert blocks[6].rows == [["Name", "Value"], ["Sample", "42"]]
    assert blocks[8].level == 2
    # Non-marker text is not a page break
    no_break = DraftDocument.from_markdown("Just text\n\nstill text")
    assert all(b.kind != "page_break" for b in no_break.iter_blocks())


def test_markdown_document_title_optional():
    doc = _sample_document()
    with_title = doc.to_markdown(include_title=True)
    assert with_title.startswith("# Reply to Notice — AABCP1234F\n\n")
    without_title = doc.to_markdown(include_title=False)
    assert not without_title.startswith("# Reply to Notice")
    assert DraftDocument.from_markdown(without_title).to_markdown() == without_title


def test_html_output_escaped_and_structured():
    doc = new_document("Sample <Draft> & Reply")
    doc.add_block(Block.heading("Facts <script>alert(1)</script>", level=2))
    doc.add_block(Block.paragraph("A & B **bold** *italic* `code` [Act](https://example.com/a?x=1&y=2)"))
    doc.add_block(Block.paragraph("[bad](javascript:alert(1))"))
    doc.add_block(Block.bullet("Bullet one"))
    doc.add_block(Block.bullet("Nested", level=1))
    doc.add_block(Block.numbered("Number one"))
    doc.add_block(
        Block.table([["Head & 1", "Head 2"], ["Cell <x>", "Cell 2"]])
    )
    doc.add_block(Block.image("assets/sample.png", alt='Alt "quoted"', caption="Figure 1", width=300))
    doc.add_block(Block.page_break())

    html = doc.to_html()
    assert html == doc.to_html()  # deterministic
    assert '<article class="draft-document"' in html
    assert doc.id in html
    assert "Sample &lt;Draft&gt; &amp; Reply" in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<script>" not in html
    assert "<h2 " in html and ">Facts" in html
    assert "<strong>bold</strong>" in html
    assert "<em>italic</em>" in html
    assert "<code>code</code>" in html
    assert '<a href="https://example.com/a?x=1&amp;y=2">Act</a>' in html
    assert 'href="javascript:' not in html
    assert '<a href="#">bad</a>' in html
    assert "<ul " in html and "<li " in html and "Bullet one" in html
    assert "<ol " in html and "Number one" in html
    assert "<table " in html and "<thead>" in html and "<th>Head &amp; 1</th>" in html
    assert "<td>Cell &lt;x&gt;</td>" in html
    assert '<figure class="draft-image"' in html
    assert '<img src="assets/sample.png" alt="Alt &quot;quoted&quot;" width="300">' in html
    assert "<figcaption>Figure 1</figcaption>" in html
    assert 'class="page-break"' in html
    assert 'data-page-break="true"' in html
    # include_title=False omits the document title heading
    no_title = doc.to_html(include_title=False)
    assert "draft-title" not in no_title


def test_text_content_and_lookup_helpers():
    doc = new_document("Lookup")
    heading = doc.add_block(Block.heading("Heading", 1))
    para = doc.add_block(Block.paragraph("Body"))
    section = doc.add_section("Second", position=0)
    second_block = doc.add_block(Block.paragraph("In second"), section_id=section.id)
    assert doc.sections[0].id == section.id
    assert doc.find_block(para.id) is para
    assert doc.find_block("missing") is None
    assert doc.find_section(section.id) is section
    assert doc.find_section("missing") is None
    assert "Heading" in doc.text_content() and "In second" in doc.text_content()
    with pytest.raises(KeyError):
        doc.add_block(Block.paragraph("x"), section_id="no_such_section")
    # sections serialize with stable ids
    clone = DraftDocument.from_json(doc.to_json())
    assert clone.find_block(second_block.id).text == "In second"
    assert clone.find_section(section.id).title == "Second"
    assert heading.id in clone.sections[1].block_ids
