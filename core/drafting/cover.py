"""core/drafting/cover.py — Phase 3 cover-page templates and per-case overrides.

A cover page is stored both as a top section (``meta.section_key ==
"cover_page"``) so the existing sections navigator can include/exclude and
reorder it, and in ``doc.meta["cover_page"]`` for versioned fields/template.
"""

from __future__ import annotations

from typing import Any

from core.drafting.document import Block, DraftDocument, Section, new_id
from core.drafting.templates import TemplateField, merge_fields
from core.drafting.numbering import (  # noqa: F401 - re-export helper context
    XREF_RE,
)


COVER_FIELDS: list[TemplateField] = [
    TemplateField("forum", "Forum / Court", source="case"),
    TemplateField("cause_title", "Cause Title", source="case"),
    TemplateField("petitioner", "Petitioner / Appellant", source="case"),
    TemplateField("respondent", "Respondent", source="case"),
    TemplateField("case_number", "Case / Appeal No.", source="case"),
    TemplateField("assessment_year", "Assessment Year / Period", source="case"),
    TemplateField("authority", "Authority", source="case"),
    TemplateField("advocate_name", "Advocate / CA", source="case"),
    TemplateField("filing_date", "Filing Date", source="case"),
    TemplateField("place", "Place", source="case"),
]

COVER_TEMPLATES: dict[str, dict[str, Any]] = {
    "default": {
        "name": "Default cover page",
        "title": "BEFORE THE {{forum}}",
        "subtitle": "",
        "blocks": [
            {"kind": "heading", "level": 1, "text": "BEFORE THE {{forum}}"},
            {"kind": "paragraph", "text": "IN THE MATTER OF AY / PERIOD {{assessment_year}}"},
            {"kind": "table", "rows": [
                ["Party", "Particulars"],
                ["Petitioner / Appellant", "{{petitioner}}"],
                ["Respondent", "{{respondent}}"],
                ["Case / Appeal No.", "{{case_number}}"],
                ["Authority", "{{authority}}"],
                ["Advocate / CA", "{{advocate_name}}"],
                ["Filing Date", "{{filing_date}}"],
                ["Place", "{{place}}"],
            ]},
            {"kind": "paragraph", "text": "{{cause_title}}"},
        ],
        "page_break": True,
    },
    "itat": {
        "name": "ITAT cover page",
        "blocks": [
            {"kind": "heading", "level": 1,
             "text": "IN THE INCOME TAX APPELLATE TRIBUNAL"},
            {"kind": "paragraph", "text": "{{forum}}"},
            {"kind": "paragraph", "text": "AY / PERIOD: {{assessment_year}}"},
            {"kind": "table", "rows": [
                ["Particulars", "Details"],
                ["Appellant", "{{petitioner}}"],
                ["Respondent", "{{respondent}}"],
                ["Appeal No.", "{{case_number}}"],
                ["Authority", "{{authority}}"],
                ["Advocate / CA", "{{advocate_name}}"],
                ["Filed on", "{{filing_date}}"],
                ["Place", "{{place}}"],
            ]},
        ],
        "page_break": True,
    },
    "high_court": {
        "name": "High Court cover page",
        "blocks": [
            {"kind": "heading", "level": 1, "text": "IN THE HIGH COURT"},
            {"kind": "paragraph", "text": "{{forum}}"},
            {"kind": "paragraph", "text": "{{cause_title}}"},
            {"kind": "table", "rows": [
                ["Particulars", "Details"],
                ["Petitioner", "{{petitioner}}"],
                ["Respondent", "{{respondent}}"],
                ["Case / Writ No.", "{{case_number}}"],
                ["AY / Period", "{{assessment_year}}"],
                ["Authority", "{{authority}}"],
                ["Advocate / CA", "{{advocate_name}}"],
                ["Filed on", "{{filing_date}}"],
                ["Place", "{{place}}"],
            ]},
        ],
        "page_break": True,
    },
    "gst": {
        "name": "GST cover page",
        "blocks": [
            {"kind": "heading", "level": 1, "text": "BEFORE THE GST APPELLATE AUTHORITY"},
            {"kind": "paragraph", "text": "{{forum}}"},
            {"kind": "paragraph", "text": "Period: {{assessment_year}}"},
            {"kind": "table", "rows": [
                ["Particulars", "Details"],
                ["Appellant", "{{petitioner}}"],
                ["Respondent", "{{respondent}}"],
                ["Appeal No.", "{{case_number}}"],
                ["Order / Authority", "{{authority}}"],
                ["Authorised Representative", "{{advocate_name}}"],
                ["Filed on", "{{filing_date}}"],
                ["Place", "{{place}}"],
            ]},
        ],
        "page_break": True,
    },
}


def cover_templates() -> list[dict[str, Any]]:
    return [{"id": tid, "name": info["name"]}
            for tid, info in COVER_TEMPLATES.items()]


def default_cover_fields() -> list[dict[str, Any]]:
    return [f.to_dict() for f in COVER_FIELDS]


def case_cover_values(case: Any, extras: dict[str, Any] | None = None) -> dict[str, str]:
    def _val(*names):
        for name in names:
            if isinstance(case, dict):
                v = case.get(name)
            else:
                v = getattr(case, name, None)
            if v not in (None, ""):
                return str(v)
        return ""

    module_label = _val("module_label") or _val("module").upper()
    client = _val("client_name") or _val("client_pan")
    title = _val("title")
    values = {
        "forum": module_label,
        "cause_title": title,
        "petitioner": client,
        "respondent": "",
        "case_number": _val("native_id"),
        "assessment_year": _val("assessment_year"),
        "authority": title,
        "advocate_name": "",
        "filing_date": "",
        "place": "",
    }
    for key, value in (extras or {}).items():
        if value is not None:
            values[str(key)] = str(value)
    return values


def _template_info(template_id: str) -> dict[str, Any]:
    return COVER_TEMPLATES.get(str(template_id or "default"),
                               COVER_TEMPLATES["default"])


def _fill_blank_tokens(text: str) -> str:
    from core.drafting.templates import MERGE_RE
    return MERGE_RE.sub("____________", text or "")


def build_cover_blocks(template_id: str, fields: dict[str, Any],
                       fields_defs=None) -> list[Block]:
    template = _template_info(template_id)
    values = dict(fields or {})
    blocks: list[Block] = []

    def merged(text: str) -> str:
        return _fill_blank_tokens(merge_fields(text, values))

    for raw in template.get("blocks") or []:
        kind = raw.get("kind", "paragraph")
        if kind == "heading":
            blocks.append(Block.heading(
                merged(raw.get("text", "")),
                level=int(raw.get("level", 1))))
        elif kind == "table":
            rows = []
            for row in raw.get("rows") or []:
                rows.append([merged(str(cell)) for cell in row])
            blocks.append(Block.table(rows))
        else:
            blocks.append(Block.paragraph(merged(raw.get("text", ""))))
    if template.get("page_break"):
        blocks.append(Block.page_break())
    return blocks


def cover_page_info(doc: DraftDocument) -> dict[str, Any]:
    info = (doc.meta or {}).get("cover_page") or {}
    if not isinstance(info, dict):
        info = {}
    return {
        "template": info.get("template") or "default",
        "fields": dict(info.get("fields") or {}),
        "included": bool(info.get("included", True)),
        "fields_defs": default_cover_fields(),
    }


def apply_cover_page(doc: DraftDocument, template: str = "default",
                     fields: dict[str, Any] | None = None,
                     included: bool = True) -> DraftDocument:
    if doc is None:
        raise ValueError("A draft document is required")
    template = str(template or "default")
    if template not in COVER_TEMPLATES:
        template = "default"
    values = dict(fields or {})
    info = cover_page_info(doc)
    merged_values = dict(info.get("fields") or {})
    merged_values.update({k: ("" if v is None else str(v))
                          for k, v in values.items()})
    import copy as _copy_mod
    result = DraftDocument.from_dict(_copy_mod.deepcopy(doc.to_dict()))
    existing = None
    for idx, section in enumerate(result.sections):
        if ((section.meta or {}).get("section_key") == "cover_page"
                or (section.title or "").strip().lower() == "cover page"):
            existing = (idx, section)
            break
    blocks = build_cover_blocks(template, merged_values)
    meta = {"section_key": "cover_page", "included": bool(included),
            "required": False}
    if existing is not None:
        idx, section = existing
        section.title = "Cover Page"
        section.blocks = blocks
        section.meta.update(meta)
    else:
        result.sections.insert(0, Section(
            id=new_id("sec"), title="Cover Page", blocks=blocks, meta=meta))
    result.meta["cover_page"] = {
        "template": template,
        "fields": merged_values,
        "included": bool(included),
    }
    return result
