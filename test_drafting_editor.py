"""Phase 1 — rich-text / Markdown drafting editor tests.

All fixtures are synthetic: Sample Client / AABCP1234F and invented text.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtCore import Qt, QUrl  # noqa: E402
from PyQt6.QtGui import (  # noqa: E402
    QImage,
    QTextCursor,
    QTextDocument,
    QTextTable,
)
from PyQt6.QtWidgets import QApplication  # noqa: E402

from core.drafting.document import (  # noqa: E402
    Block,
    DraftDocument,
    Section,
    new_document,
)
from ui.drafting.editor import DraftEditor  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


def _make_png(tmp_path):
    path = tmp_path / "sample_figure.png"
    image = QImage(24, 16, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.white)
    assert image.save(str(path), "PNG")
    return str(path)


def _sample_document(tmp_path):
    image_path = _make_png(tmp_path)
    blocks = [
        Block.heading("Synopsis", level=1, id="blk_h1"),
        Block.paragraph(
            "This **bold** and *italic* with `code` and "
            "[Sample link](https://example.com).",
            id="blk_p1",
        ),
        Block.bullet("First point", level=0, id="blk_b1"),
        Block.bullet("Second point", level=0, id="blk_b2"),
        Block.numbered("Step one", level=0, id="blk_n1"),
        Block.numbered("Step two", level=0, id="blk_n2"),
        Block.table(
            [["Head A", "Head B"], ["One", "Two"]],
            id="blk_t1",
            meta={"source": "synthetic"},
        ),
        Block.image(
            src=image_path,
            alt="Sample figure",
            caption="Figure caption",
            width=160,
            id="blk_img",
            meta={"role": "figure"},
        ),
        Block.page_break(id="blk_pb", meta={"label": "break"}),
        Block.paragraph("Closing paragraph.", id="blk_p2"),
    ]
    section = Section(id="sec_sample", title="", blocks=blocks)
    return DraftDocument(
        id="doc_sample",
        title="Sample Draft",
        meta={"pan": "AABCP1234F"},
        sections=[section],
    )


def _kinds(doc):
    return [b.kind for b in doc.iter_blocks()]


def test_rich_to_model_roundtrip_preserves_everything(qapp, tmp_path):
    doc = _sample_document(tmp_path)
    editor = DraftEditor()
    editor.set_document(doc)

    # Rich view is populated with real Qt rich objects.
    qdoc = editor._rich.document()
    assert any(
        isinstance(frame, QTextTable)
        for frame in qdoc.rootFrame().childFrames()
    )
    assert "Page break" in editor._rich.toPlainText()
    assert any(
        frag_is_image(block)
        for block in _iter_blocks(qdoc)
    )

    result = editor.document()
    assert result.id == "doc_sample"
    assert result.title == "Sample Draft"
    assert result.meta == {"pan": "AABCP1234F"}
    assert [s.id for s in result.sections] == ["sec_sample"]

    expected_kinds = [
        "heading", "paragraph", "bullet_item", "bullet_item",
        "numbered_item", "numbered_item", "table", "image",
        "page_break", "paragraph",
    ]
    assert _kinds(result) == expected_kinds
    blocks = list(result.iter_blocks())
    assert [b.id for b in blocks] == [
        "blk_h1", "blk_p1", "blk_b1", "blk_b2", "blk_n1",
        "blk_n2", "blk_t1", "blk_img", "blk_pb", "blk_p2",
    ]
    assert blocks[0].text == "Synopsis" and blocks[0].level == 1
    assert blocks[1].text == (
        "This **bold** and *italic* with `code` and "
        "[Sample link](https://example.com)."
    )
    assert blocks[2].kind == "bullet_item" and blocks[2].level == 0
    assert blocks[4].kind == "numbered_item" and blocks[4].text == "Step one"
    assert blocks[6].rows == [["Head A", "Head B"], ["One", "Two"]]
    assert blocks[6].meta == {"source": "synthetic"}
    assert blocks[7].src == str(tmp_path / "sample_figure.png")
    assert blocks[7].alt == "Sample figure"
    assert blocks[7].caption == "Figure caption"
    assert blocks[7].width == 160
    assert blocks[7].meta == {"role": "figure"}
    assert blocks[8].kind == "page_break"
    assert blocks[8].meta == {"label": "break"}
    assert blocks[9].text == "Closing paragraph."

    # Feeding the model back into the rich view and reading it again is stable.
    editor.set_document(result)
    again = editor.document()
    assert [b.id for b in again.iter_blocks()] == [b.id for b in blocks]
    assert _kinds(again) == expected_kinds
    assert again.find_block("blk_p1").text == blocks[1].text
    assert again.find_block("blk_t1").rows == blocks[6].rows
    assert again.find_block("blk_img").caption == "Figure caption"


def frag_is_image(block):
    from ui.drafting.richtext_io import _first_image_fragment

    return _first_image_fragment(block) is not None


def _iter_blocks(qdoc):
    block = qdoc.begin()
    while block.isValid():
        yield block
        block = block.next()


def test_markdown_roundtrip_and_switching_preserves_content(qapp, tmp_path):
    doc = _sample_document(tmp_path)
    md = doc.to_markdown(include_title=False)
    assert "# Synopsis" in md
    assert "| Head A | Head B |" in md
    assert "![Sample figure](" in md
    assert "<!-- page-break -->" in md

    editor = DraftEditor()
    editor.set_document(doc)
    editor.set_mode("markdown")
    assert editor.mode == "markdown"
    assert editor.markdown_text() == md

    # Mode switching without edits preserves block IDs and every block kind.
    md_model = editor.document()
    assert [b.id for b in md_model.iter_blocks()] == [
        b.id for b in doc.iter_blocks()
    ]
    assert _kinds(md_model) == _kinds(doc)
    editor.set_mode("rich")
    assert editor.mode == "rich"
    rich_model = editor.document()
    assert [b.id for b in rich_model.iter_blocks()] == [
        b.id for b in doc.iter_blocks()
    ]
    assert rich_model.find_block("blk_t1").rows == [
        ["Head A", "Head B"], ["One", "Two"]
    ]
    assert rich_model.find_block("blk_img").caption == "Figure caption"
    assert rich_model.find_block("blk_pb").kind == "page_break"

    # A fresh Markdown load parses to the same canonical Markdown.
    fresh = DraftEditor()
    fresh.set_markdown(md)
    assert fresh.mode == "markdown"
    parsed = fresh.document()
    assert _kinds(parsed) == _kinds(doc)
    assert parsed.find_block  # model is usable
    assert parsed.to_markdown(include_title=False) == md
    image_block = next(
        b for b in parsed.iter_blocks() if b.kind == "image"
    )
    assert image_block.src == str(tmp_path / "sample_figure.png")
    assert image_block.alt == "Sample figure"
    assert image_block.caption == "Figure caption"
    table_block = next(
        b for b in parsed.iter_blocks() if b.kind == "table"
    )
    assert table_block.rows == [["Head A", "Head B"], ["One", "Two"]]

    # Markdown -> rich -> Markdown after loading Markdown source.
    fresh.set_mode("rich")
    assert fresh.document().to_markdown(include_title=False) == md


def test_toolbar_actions_and_editing(qapp, tmp_path):
    image_path = _make_png(tmp_path)
    editor = DraftEditor()
    editor.set_document(
        DraftDocument(
            title="Toolbar",
            sections=[Section(id="sec_t", blocks=[
                Block.paragraph("Sample text here", id="blk_p")
            ])],
        )
    )
    events = []
    editor.contentEdited.connect(lambda: events.append(1))

    # Bold / italic selection formatting.
    text = editor._rich.toPlainText()
    start = text.index("text")
    cursor = editor._rich.textCursor()
    cursor.setPosition(start)
    cursor.setPosition(start + 4, QTextCursor.MoveMode.KeepAnchor)
    editor._rich.setTextCursor(cursor)
    before_events = len(events)
    editor.toggle_bold()
    assert len(events) > before_events
    para = editor.document().find_block("blk_p")
    assert para.text == "Sample **text** here"

    cursor = editor._rich.textCursor()
    cursor.setPosition(0)
    cursor.setPosition(len("Sample"), QTextCursor.MoveMode.KeepAnchor)
    editor._rich.setTextCursor(cursor)
    editor.toggle_italic()
    assert editor.document().find_block("blk_p").text == (
        "*Sample* **text** here"
    )

    # Reset to a clean paragraph, then exercise headings and paragraph.
    editor.set_document(
        DraftDocument(
            title="Toolbar 2",
            sections=[Section(id="sec_t2", blocks=[
                Block.paragraph("Heading candidate", id="blk_h")
            ])],
        )
    )
    editor.set_heading(2)
    head = editor.document().find_block("blk_h")
    assert head.kind == "heading" and head.level == 2
    editor.set_paragraph()
    para2 = editor.document().find_block("blk_h")
    assert para2.kind == "paragraph"

    editor.toggle_bullet_list()
    assert editor.document().find_block("blk_h").kind == "bullet_item"
    editor.toggle_bullet_list()
    assert editor.document().find_block("blk_h").kind == "paragraph"
    editor.toggle_numbered_list()
    assert editor.document().find_block("blk_h").kind == "numbered_item"

    # Insert table, image, link and page break programmatically.
    table_id = editor.insert_table(2, 2)
    assert table_id
    table_block = editor.document().find_block(table_id)
    assert table_block is not None
    assert table_block.kind == "table"
    assert len(table_block.rows) == 2 and len(table_block.rows[0]) == 2
    assert table_block.rows[0] == ["Column 1", "Column 2"]

    image_id = editor.insert_image(
        image_path, alt="Synthetic graphic", caption="Figure one"
    )
    assert image_id
    img_block = editor.document().find_block(image_id)
    assert img_block is not None and img_block.kind == "image"
    assert img_block.src == image_path
    assert img_block.alt == "Synthetic graphic"
    assert img_block.caption == "Figure one"
    from ui.drafting.richtext_io import _image_resource_key

    resource = editor._rich.document().resource(
        QTextDocument.ResourceType.ImageResource,
        QUrl(_image_resource_key(image_path)),
    )
    assert isinstance(resource, QImage)
    assert resource.isNull() is False

    editor.insert_link("Sample link", "https://example.com")
    assert "[Sample link](https://example.com)" in (
        editor.document().text_content()
    )

    break_id = editor.insert_page_break()
    assert break_id
    break_block = editor.document().find_block(break_id)
    assert break_block is not None and break_block.kind == "page_break"
    assert "Page break" in editor._rich.toPlainText()

    # Markdown mode still supports programmatic insert actions.
    editor.set_mode("markdown")
    assert editor._bold_btn.isEnabled() is False
    editor.insert_table(2, 2)
    editor.insert_page_break()
    md = editor.markdown_text()
    assert "| Column 1 | Column 2 |" in md
    assert "<!-- page-break -->" in md


def test_find_and_replace_both_modes(qapp, tmp_path):
    editor = DraftEditor()
    editor.set_document(
        DraftDocument(
            title="Find",
            sections=[Section(id="sec_f", blocks=[
                Block.paragraph(
                    "Sample Client AABCP1234F Sample Client",
                    id="blk_f",
                )
            ])],
        )
    )
    assert editor._find_bar.isHidden() is True
    editor.show_find_bar()
    assert editor._find_bar.isHidden() is False

    assert editor.find_text("Sample") is True
    assert editor._rich.textCursor().selectedText() == "Sample"
    assert editor.replace_current("Test") is True
    assert editor.document().find_block("blk_f").text == (
        "Test Client AABCP1234F Sample Client"
    )
    count = editor.replace_all("Sample", "Test")
    assert count == 1
    assert editor.document().find_block("blk_f").text == (
        "Test Client AABCP1234F Test Client"
    )
    assert editor.find_text("NotPresent") is False

    editor.set_mode("markdown")
    editor.set_markdown(
        "# Notice\n\nSample Client Sample Client\n"
    )
    assert editor.find_text("Sample") is True
    assert editor.replace_current("Test") is True
    assert "Test Client Sample Client" in editor._md.toPlainText()
    assert editor.replace_all("Sample", "Test") == 1
    assert "Test Client Test Client" in editor._md.toPlainText()
    assert editor.find_text("missing") is False
    # Replacing must not corrupt the block structure.
    assert _kinds(editor.document()) == ["heading", "paragraph"]


def test_markdown_setters_and_content_edited_signal(qapp):
    editor = DraftEditor()
    events = []
    editor.contentEdited.connect(lambda: events.append(1))

    # Loading a document and switching modes are silent.
    doc = new_document("Signal test")
    doc.sections[0].blocks.append(Block.paragraph("Initial text"))
    editor.set_document(doc)
    assert events == []
    editor.set_mode("markdown")
    assert events == []
    editor.set_mode("rich")
    assert events == []

    # Actual editing emits contentEdited in rich mode.
    cursor = editor._rich.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.End)
    cursor.insertText("\nmore")
    assert len(events) >= 1
    assert "more" in editor.document().text_content()

    # Markdown edits also emit.
    editor.set_mode("markdown")
    events.clear()
    editor._md.insertPlainText(" extra")
    assert len(events) >= 1
    assert "extra" in editor._md.toPlainText()

    # Programmatic set_markdown replaces source and emits when changed.
    events.clear()
    editor.set_markdown(
        "# Heading\n\nSample **bold** para.\n\n- Item one\n- Item two\n"
    )
    assert len(events) >= 1
    md = editor.markdown_text()
    assert "# Heading" in md
    assert "**bold**" in md
    assert "- Item one" in md and "- Item two" in md
    parsed = editor.document()
    assert _kinds(parsed) == [
        "heading", "paragraph", "bullet_item", "bullet_item"
    ]


def test_section_title_roundtrip_and_shortcuts_theme(qapp, tmp_path):
    doc = DraftDocument(
        id="doc_title",
        title="Titled",
        sections=[
            Section(
                id="sec_title",
                title="Preliminary",
                meta={"kind": "body"},
                blocks=[Block.paragraph("Sample body.")],
            )
        ],
    )
    editor = DraftEditor()
    editor.set_document(doc)
    result = editor.document()
    assert result.sections[0].id == "sec_title"
    assert result.sections[0].title == "Preliminary"
    assert result.sections[0].meta == {"kind": "body"}
    assert [b.kind for b in result.iter_blocks()] == ["paragraph"]

    # Shortcuts list exists and keeps the core shell bindings.
    assert len(editor._shortcuts) >= 3
    sequences = {sc.key().toString() for sc in editor._shortcuts}
    assert {"Ctrl+S", "Ctrl+1", "Ctrl+2", "Ctrl+F"} <= sequences

    from themes import get_theme

    editor.repaint_theme(get_theme("dark"))
    editor.repaint_theme(get_theme("light"))
    assert editor.document().text_content() == "Sample body."
    # Find/replace bar controls exist for both modes.
    assert editor._find_input is not None
    assert editor._replace_input is not None
    assert editor._find_next_btn is not None
    assert editor._replace_all_btn is not None
