"""core/drafting/templates.py — Phase 2 template packs, merge fields and case details.

Qt-free template engine for the drafting workspace:

* Built-in forum/case-type packs (ITAT, CIT(A), GST APL-01/GSTAT/High Court,
  writ, stay, synopsis, submission/reply packs) contain only generic legal
  structure and ``{{merge_field}}`` tokens — never real client data.
* Custom templates live in the local SQLite ``templates`` table through
  :class:`TemplateLibrary`; built-ins are code-defined copies.
* Case details fields are merged into template sections and the dedicated
  ``case_details`` section is regenerated as a Field/Details table.
* ``validate_draft`` reports missing required fields, unresolved merge tokens
  and empty required sections for the pre-export checklist.
"""

from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass, field
from typing import Any

from core.drafting.document import (
    Block,
    DraftDocument,
    Section,
    new_id,
)

MERGE_RE = re.compile(r"\{\{\s*([A-Za-z0-9_.-]+)\s*\}\}")
_PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
_GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][0-9A-Z][Z][0-9A-Z]$")


@dataclass
class TemplateField:
    key: str
    label: str = ""
    required: bool = False
    source: str = "case"
    default: str = ""

    def __post_init__(self):
        self.key = str(self.key or "").strip()
        self.label = str(self.label or self.key)
        self.required = bool(self.required)
        self.source = str(self.source or "case")
        self.default = "" if self.default is None else str(self.default)

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "required": self.required,
            "source": self.source,
            "default": self.default,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "TemplateField":
        if isinstance(data, cls):
            return cls(**data.to_dict())
        if isinstance(data, str):
            return cls(key=data, label=data.replace("_", " ").title())
        if not isinstance(data, dict):
            raise TypeError("TemplateField expects a dict or str")
        return cls(
            key=data.get("key") or data.get("id") or "",
            label=data.get("label") or data.get("title") or "",
            required=bool(data.get("required")),
            source=data.get("source") or "case",
            default=data.get("default") or "",
        )


@dataclass
class TemplateSection:
    key: str
    title: str
    included: bool = True
    required: bool = False
    blocks: list[Any] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        self.key = str(self.key or "").strip()
        self.title = str(self.title or self.key.replace("_", " ").title())
        self.included = bool(self.included)
        self.required = bool(self.required)
        self.blocks = list(self.blocks or [])
        self.meta = dict(self.meta or {})

    def to_dict(self) -> dict[str, Any]:
        blocks = []
        for block in self.blocks:
            if isinstance(block, Block):
                blocks.append(block.to_dict())
            elif isinstance(block, dict):
                blocks.append(dict(block))
            else:
                blocks.append({"kind": "paragraph", "text": str(block)})
        return {
            "key": self.key,
            "title": self.title,
            "included": self.included,
            "required": self.required,
            "blocks": blocks,
            "meta": dict(self.meta),
        }

    @classmethod
    def from_dict(cls, data: Any) -> "TemplateSection":
        if isinstance(data, cls):
            return cls.from_dict(data.to_dict())
        if not isinstance(data, dict):
            raise TypeError("TemplateSection expects a dict")
        return cls(
            key=data.get("key") or data.get("id") or "",
            title=data.get("title") or "",
            included=data.get("included", True),
            required=bool(data.get("required")),
            blocks=list(data.get("blocks") or []),
            meta=dict(data.get("meta") or {}),
        )


@dataclass
class Template:
    id: str
    name: str
    description: str = ""
    forum: str = ""
    case_type: str = ""
    draft_type: str = ""
    version: int = 1
    built_in: bool = False
    fields: list[Any] = field(default_factory=list)
    sections: list[Any] = field(default_factory=list)
    standard_prayers: list[str] = field(default_factory=list)
    standard_grounds: list[str] = field(default_factory=list)
    checklist: list[str] = field(default_factory=list)
    export_defaults: dict[str, Any] = field(default_factory=dict)
    meta: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        self.id = str(self.id or new_id("tpl"))
        self.name = str(self.name or "Untitled template")
        self.description = str(self.description or "")
        self.forum = str(self.forum or "")
        self.case_type = str(self.case_type or "")
        self.draft_type = str(self.draft_type or "")
        try:
            self.version = max(1, int(self.version or 1))
        except (TypeError, ValueError):
            self.version = 1
        self.built_in = bool(self.built_in)
        self.fields = [TemplateField.from_dict(f) for f in (self.fields or [])]
        self.sections = [TemplateSection.from_dict(s) for s in (self.sections or [])]
        self.standard_prayers = list(self.standard_prayers or [])
        self.standard_grounds = list(self.standard_grounds or [])
        self.checklist = list(self.checklist or [])
        self.export_defaults = dict(self.export_defaults or {})
        self.meta = dict(self.meta or {})

    def field_dicts(self) -> list[dict[str, Any]]:
        return [f.to_dict() for f in self.fields]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "forum": self.forum,
            "case_type": self.case_type,
            "draft_type": self.draft_type,
            "version": self.version,
            "built_in": self.built_in,
            "fields": self.field_dicts(),
            "sections": [s.to_dict() for s in self.sections],
            "standard_prayers": list(self.standard_prayers),
            "standard_grounds": list(self.standard_grounds),
            "checklist": list(self.checklist),
            "export_defaults": dict(self.export_defaults),
            "meta": dict(self.meta),
        }

    @classmethod
    def from_dict(cls, data: Any) -> "Template":
        if isinstance(data, cls):
            return cls.from_dict(data.to_dict())
        if not isinstance(data, dict):
            raise TypeError("Template expects a dict")
        return cls(
            id=data.get("id") or new_id("tpl"),
            name=data.get("name") or "Untitled template",
            description=data.get("description") or "",
            forum=data.get("forum") or "",
            case_type=data.get("case_type") or "",
            draft_type=data.get("draft_type") or "",
            version=data.get("version") or 1,
            built_in=bool(data.get("built_in")),
            fields=list(data.get("fields") or []),
            sections=list(data.get("sections") or []),
            standard_prayers=list(data.get("standard_prayers") or []),
            standard_grounds=list(data.get("standard_grounds") or []),
            checklist=list(data.get("checklist") or []),
            export_defaults=dict(data.get("export_defaults") or {}),
            meta=dict(data.get("meta") or {}),
        )

    def to_json(self, *, indent: int | None = None) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent,
                          sort_keys=True)

    @classmethod
    def from_json(cls, text: str | bytes | dict[str, Any]) -> "Template":
        if isinstance(text, dict):
            return cls.from_dict(text)
        if isinstance(text, (bytes, bytearray)):
            text = text.decode("utf-8")
        return cls.from_dict(json.loads(text))

    def validate(self) -> list[str]:
        problems: list[str] = []
        if not self.name.strip():
            problems.append("Template name is required")
        if not self.sections:
            problems.append("Template needs at least one section")
        seen_keys: set[str] = set()
        for section in self.sections:
            if not section.key and not section.title:
                problems.append("Every section needs a key or title")
            if section.key:
                if section.key in seen_keys:
                    problems.append(f"Duplicate section key: {section.key}")
                seen_keys.add(section.key)
        for fld in self.fields:
            if not fld.key:
                problems.append("Every field needs a key")
        return problems

    def duplicate(self, new_name: str | None = None) -> "Template":
        data = self.to_dict()
        data["id"] = new_id("tpl")
        data["name"] = (new_name or f"Copy of {self.name}").strip()
        data["built_in"] = False
        data["version"] = 1
        data["meta"] = {k: v for k, v in (self.meta or {}).items()
                        if k != "version_history"}
        return Template.from_dict(data)

    def bump_version(self) -> "Template":
        previous = self.to_dict()
        history = list(self.meta.get("version_history") or [])
        history.append(previous)
        self.meta["version_history"] = history
        self.version += 1
        return self


def _field(key: str, label: str, *, required: bool = False,
           default: str = "", source: str = "case") -> TemplateField:
    return TemplateField(key=key, label=label, required=required,
                         default=default, source=source)


DEFAULT_CASE_FIELDS: list[TemplateField] = [
    _field("client_name", "Client / Appellant name", required=True),
    _field("pan", "PAN"),
    _field("gstin", "GSTIN"),
    _field("assessment_year", "Assessment Year", required=True),
    _field("period", "Tax / Period"),
    _field("forum", "Forum", required=True),
    _field("authority", "Authority / Court", required=True),
    _field("case_number", "Case / Appeal No."),
    _field("case_title", "Cause Title"),
    _field("order_number", "Order / Notice No."),
    _field("order_date", "Order / Notice Date", required=True),
    _field("demand_amount", "Demand / Amount"),
    _field("limitation_date", "Limitation Date"),
    _field("place", "Place"),
    _field("filing_date", "Filing Date"),
    _field("advocate_name", "Advocate / CA Name"),
    _field("status", "Case Status"),
]


def _paragraph(text: str) -> dict[str, Any]:
    return {"kind": "paragraph", "text": text}


def _numbered(text: str) -> dict[str, Any]:
    return {"kind": "numbered_item", "text": text}


def _bullet(text: str) -> dict[str, Any]:
    return {"kind": "bullet_item", "text": text}


# ---------------------------------------------------------------------------
# Standard prayers and grounds library
# ---------------------------------------------------------------------------

STANDARD_PRAYERS: list[dict[str, Any]] = [
    {
        "id": "prayer_allow_appeal",
        "title": "Allow the appeal",
        "text": ("In the premises aforesaid, it is most respectfully prayed "
                 "that this Hon'ble {{forum}} may be pleased to allow the "
                 "present appeal of {{client_name}} and grant such other "
                 "relief as may be deemed just and proper."),
        "tags": ["appeal", "general"],
    },
    {
        "id": "prayer_delete_addition",
        "title": "Delete the addition / demand",
        "text": ("It is respectfully prayed that the addition/demand of "
                 "{{demand_amount}} made in the case of {{client_name}} for "
                 "AY {{assessment_year}} may kindly be deleted and the order "
                 "dated {{order_date}} may be set aside."),
        "tags": ["merits", "demand"],
    },
    {
        "id": "prayer_stay",
        "title": "Stay of recovery / operation",
        "text": ("Pending hearing and final disposal of the present "
                 "proceedings, it is prayed that this Hon'ble {{forum}} may "
                 "be pleased to stay the operation of the order dated "
                 "{{order_date}} and the recovery proceedings against "
                 "{{client_name}}."),
        "tags": ["stay", "interim"],
    },
    {
        "id": "prayer_condonation",
        "title": "Condonation of delay",
        "text": ("It is prayed that this Hon'ble {{forum}} may be pleased to "
                 "condone the delay, if any, in filing the present appeal of "
                 "{{client_name}} in the interest of justice."),
        "tags": ["limitation", "condonation"],
    },
    {
        "id": "prayer_costs",
        "title": "Costs of the proceedings",
        "text": ("The Appellant {{client_name}} further prays for costs of "
                 "the present proceedings in its favour."),
        "tags": ["costs"],
    },
]

STANDARD_GROUNDS: list[dict[str, Any]] = [
    {
        "id": "ground_jurisdiction",
        "title": "Jurisdiction and validity of notice",
        "text": ("Because the notice/order dated {{order_date}} issued by "
                 "{{authority}} is without jurisdiction and fails to satisfy "
                 "the statutory conditions precedent, the proceedings are "
                 "liable to be quashed."),
        "tags": ["jurisdiction", "notice"],
    },
    {
        "id": "ground_natural_justice",
        "title": "Violation of natural justice",
        "text": ("Because {{client_name}} was not afforded an adequate "
                 "opportunity of being heard before the order dated "
                 "{{order_date}} was passed, the principles of natural "
                 "justice stand violated."),
        "tags": ["natural justice", "hearing"],
    },
    {
        "id": "ground_merits",
        "title": "Addition unsustainable on merits",
        "text": ("Because the addition/demand of {{demand_amount}} for AY "
                 "{{assessment_year}} is based on surmises, conjectures and "
                 "ignores the material placed on record, it is unsustainable "
                 "on merits."),
        "tags": ["merits", "demand"],
    },
    {
        "id": "ground_limitation",
        "title": "Bar of limitation",
        "text": ("Because the order dated {{order_date}} is barred by "
                 "limitation under the applicable provisions of law, it "
                 "cannot be sustained."),
        "tags": ["limitation"],
    },
    {
        "id": "ground_evidence",
        "title": "Evidence not considered",
        "text": ("Because the documentary evidence and explanations furnished "
                 "by {{client_name}} were not considered by {{authority}}, "
                 "the findings are perverse and liable to be set aside."),
        "tags": ["evidence", "merits"],
    },
]


def standard_prayers() -> list[dict[str, Any]]:
    return copy.deepcopy(STANDARD_PRAYERS)


def standard_grounds() -> list[dict[str, Any]]:
    return copy.deepcopy(STANDARD_GROUNDS)


def _find_standard_item(item_id_or_title: str, items: list[dict[str, Any]]):
    target = str(item_id_or_title or "").strip().lower()
    for item in items:
        if str(item.get("id", "")).lower() == target:
            return item
    for item in items:
        if str(item.get("title", "")).lower() == target:
            return item
        if target and target in str(item.get("text", "")).lower():
            return item
    return None


# ---------------------------------------------------------------------------
# Merge fields / case values
# ---------------------------------------------------------------------------


def merge_fields(text: str, values: dict[str, Any] | None) -> str:
    values = values or {}

    def _replace(match: re.Match) -> str:
        key = match.group(1)
        value = values.get(key)
        if value is None:
            return match.group(0)
        value = str(value).strip()
        return value if value else match.group(0)

    return MERGE_RE.sub(_replace, "" if text is None else str(text))


def _block_texts(doc_or_text) -> list[str]:
    if doc_or_text is None:
        return []
    if isinstance(doc_or_text, str):
        return [doc_or_text]
    if isinstance(doc_or_text, dict):
        out = []
        for key in ("text", "caption", "alt"):
            if doc_or_text.get(key):
                out.append(str(doc_or_text[key]))
        for row in doc_or_text.get("rows") or []:
            if isinstance(row, dict):
                row = row.get("cells", [])
            out.extend(str(c) for c in (row or []))
        for block in doc_or_text.get("blocks") or []:
            out.extend(_block_texts(block))
        for section in doc_or_text.get("sections") or []:
            out.extend(_block_texts(section))
        return out
    if isinstance(doc_or_text, Block):
        return _block_texts(doc_or_text.to_dict())
    if isinstance(doc_or_text, Section):
        return _block_texts(doc_or_text.to_dict())
    if isinstance(doc_or_text, DraftDocument):
        return _block_texts(doc_or_text.to_dict())
    return []


def find_merge_fields(text_or_doc) -> list[str]:
    found: list[str] = []
    for text in _block_texts(text_or_doc):
        for match in MERGE_RE.finditer(text):
            key = match.group(1)
            if key not in found:
                found.append(key)
    return found


def _doc_blocks_for_check(doc: DraftDocument, *, included_only: bool):
    for section in doc.sections:
        if included_only and section.meta.get("included", True) is False:
            continue
        yield from section.blocks


def unresolved_fields(doc: DraftDocument, *, included_only: bool = False) -> list[str]:
    found: list[str] = []
    for block in _doc_blocks_for_check(doc, included_only=included_only):
        for key in find_merge_fields(block):
            if key not in found:
                found.append(key)
    return found


def _case_value(case: Any, *names: str, default: str = "") -> str:
    for name in names:
        if isinstance(case, dict):
            value = case.get(name)
        else:
            value = getattr(case, name, None)
        if value not in (None, ""):
            return str(value)
    return default


def case_field_values(case: Any, extras: dict[str, Any] | None = None) -> dict[str, str]:
    module = _case_value(case, "module").lower()
    module_label = _case_value(case, "module_label") or module.upper()
    client_pan = _case_value(case, "client_pan").strip().upper()
    pan = client_pan if _PAN_RE.match(client_pan) else ""
    gstin = client_pan if _GSTIN_RE.match(client_pan) else ""
    if module == "gst" and not gstin:
        gstin = ""
    title = _case_value(case, "title")
    values = {
        "client_name": _case_value(case, "client_name"),
        "pan": pan,
        "gstin": gstin,
        "assessment_year": _case_value(case, "assessment_year"),
        "period": _case_value(case, "assessment_year"),
        "forum": module_label,
        "authority": title,
        "case_number": _case_value(case, "native_id"),
        "case_title": title,
        "order_number": "",
        "order_date": _case_value(case, "issued"),
        "demand_amount": "",
        "limitation_date": _case_value(case, "limitation"),
        "place": "",
        "filing_date": "",
        "advocate_name": "",
        "status": _case_value(case, "status"),
    }
    for key, value in (extras or {}).items():
        if value is not None:
            values[str(key)] = str(value)
    return values


def _merge_block(block: Block, values: dict[str, Any]) -> Block:
    block.text = merge_fields(block.text, values)
    block.caption = merge_fields(block.caption, values)
    block.alt = merge_fields(block.alt, values)
    if block.rows:
        block.rows = [[merge_fields(str(cell), values) for cell in row]
                      for row in block.rows]
    return block


def _coerce_fields(fields: Any) -> list[TemplateField]:
    if fields is None:
        return [TemplateField.from_dict(f.to_dict()) for f in DEFAULT_CASE_FIELDS]
    return [TemplateField.from_dict(f) for f in fields]


def validate_case_details(fields: Any, values: dict[str, Any] | None) -> list[str]:
    values = values or {}
    missing: list[str] = []
    for fld in _coerce_fields(fields):
        if not fld.required:
            continue
        value = values.get(fld.key)
        if value is None or str(value).strip() == "":
            value = fld.default
        if value is None or str(value).strip() == "":
            if fld.key not in missing:
                missing.append(fld.key)
    return missing


def apply_case_details(
    doc: DraftDocument,
    fields: Any,
    values: dict[str, Any] | None,
    locked: list[str] | None = None,
    approved: list[str] | None = None,
) -> DraftDocument:
    """Return a copy of ``doc`` with merge fields substituted and case table rebuilt."""
    if doc is None:
        raise ValueError("A draft document is required")
    result = DraftDocument.from_dict(doc.to_dict())
    field_defs = _coerce_fields(fields)
    clean_values = {str(k): ("" if v is None else str(v))
                    for k, v in (values or {}).items()}
    # Fill defaults for fields not supplied.
    for fld in field_defs:
        if not clean_values.get(fld.key) and fld.default:
            clean_values[fld.key] = fld.default
    result.meta["case_details"] = {
        "values": clean_values,
        "locked": sorted(str(k) for k in (locked or [])),
        "approved": sorted(str(k) for k in (approved or [])),
    }
    result.meta["template_fields"] = [f.to_dict() for f in field_defs]
    for block in result.iter_blocks():
        _merge_block(block, clean_values)
    # Rebuild the dedicated case-details section as a Field/Details table.
    target = None
    for section in result.sections:
        if (section.meta.get("section_key") == "case_details"
                or section.title.strip().lower() == "case details"):
            target = section
            break
    if target is not None:
        rows = [["Field", "Details"]]
        for fld in field_defs:
            value = str(clean_values.get(fld.key, "") or "").strip()
            rows.append([fld.label or fld.key, value or "—"])
        target.blocks = [Block.table(rows, id=(target.blocks[0].id
                                              if target.blocks else new_id("blk")))]
        target.meta.setdefault("section_key", "case_details")
    return result


def validate_draft(doc: DraftDocument) -> dict[str, Any]:
    meta = getattr(doc, "meta", {}) or {}
    field_dicts = meta.get("template_fields") or []
    fields = [TemplateField.from_dict(f) for f in field_dicts] if field_dicts else []
    case_meta = meta.get("case_details") or {}
    values = case_meta.get("values") if isinstance(case_meta, dict) else {}
    missing_keys = validate_case_details(fields, values) if fields else []
    missing_fields = []
    for key in missing_keys:
        fld = next((f for f in fields if f.key == key), None)
        missing_fields.append({"key": key,
                               "label": (fld.label if fld else key)})
    unresolved = unresolved_fields(doc, included_only=True)
    missing_sections = []
    for section in doc.sections:
        if section.meta.get("required") and section.meta.get("included", True) is not False:
            has_content = any(
                (b.kind == "table" and bool(b.rows))
                or (b.kind == "image" and bool(b.src))
                or (b.kind == "page_break")
                or bool(str(b.text or "").strip())
                for b in section.blocks)
            if not has_content:
                missing_sections.append({
                    "key": section.meta.get("section_key") or section.id,
                    "title": section.title or "Untitled section",
                })
    items: list[dict[str, Any]] = []
    for fld in fields:
        ok = fld.key not in missing_keys
        items.append({"key": f"field:{fld.key}", "label": fld.label,
                      "kind": "field", "ok": ok})
    for token in unresolved:
        items.append({"key": f"merge:{token}",
                      "label": f"Resolve merge field: {token}",
                      "kind": "merge_field", "ok": False})
    for section in missing_sections:
        items.append({"key": f"section:{section['key']}",
                      "label": f"Required section needs content: {section['title']}",
                      "kind": "section", "ok": False})
    return {
        "ok": not missing_fields and not unresolved and not missing_sections,
        "missing_fields": missing_fields,
        "unresolved_fields": unresolved,
        "missing_sections": missing_sections,
        "items": items,
    }


def visible_document(doc: DraftDocument) -> DraftDocument:
    if doc is None:
        return None
    copy_doc = DraftDocument.from_dict(doc.to_dict())
    copy_doc.sections = [
        s for s in copy_doc.sections
        if s.meta.get("included", True) is not False
    ]
    return copy_doc


def insert_standard_item(
    doc: DraftDocument,
    item_id_or_title: str,
    kind: str = "prayer",
    section_key: str | None = None,
) -> DraftDocument:
    if doc is None:
        raise ValueError("A draft document is required")
    result = DraftDocument.from_dict(doc.to_dict())
    kind = (kind or "prayer").lower()
    pool = STANDARD_PRAYERS if kind.startswith("prayer") else STANDARD_GROUNDS
    item = _find_standard_item(item_id_or_title, pool)
    text = (item or {}).get("text") if item else str(item_id_or_title or "")
    if not text:
        raise ValueError("Standard item not found")
    preferred = [section_key] if section_key else (
        ["prayer"] if kind.startswith("prayer")
        else ["grounds", "grounds_of_appeal", "additional_grounds"])
    target = None
    for wanted in preferred:
        if not wanted:
            continue
        target = next((s for s in result.sections
                       if s.meta.get("section_key") == wanted
                       or s.title.strip().lower() == wanted.replace("_", " ").lower()),
                      None)
        if target is not None:
            break
    if target is None:
        title = "Prayer" if kind.startswith("prayer") else "Grounds of Appeal"
        target = Section(title=title, meta={"section_key": preferred[0],
                                             "included": True})
        result.sections.append(target)
    target.blocks.append(Block.paragraph(text))
    return result


# ---------------------------------------------------------------------------
# Template section helpers and built-in packs
# ---------------------------------------------------------------------------


def _finalize_template_fields(tpl: Template) -> Template:
    """Mark every field that appears as a merge token as required.

    A token in a template body must resolve before export; treating it as a
    required field keeps the checklist and the unresolved-token guard aligned.
    Fields that are explicitly optional and never placed as tokens stay
    optional (for merge support later).
    """
    tokens: list[str] = []
    for sec in tpl.sections:
        for key in find_merge_fields(sec.to_dict()):
            if key not in tokens:
                tokens.append(key)
    by_key = {f.key: f for f in tpl.fields}
    for key in tokens:
        if key in by_key:
            by_key[key].required = True
        else:
            tpl.fields.append(TemplateField(
                key=key, label=key.replace("_", " ").title(), required=True))
    return tpl

_CASE_DETAILS_SECTION = TemplateSection(
    key="case_details", title="Case Details", included=True, required=True,
    blocks=[])


def _sec(key: str, title: str, blocks: list[dict[str, Any]], *,
         included: bool = True, required: bool = False) -> TemplateSection:
    return TemplateSection(key=key, title=title, included=included,
                           required=required, blocks=blocks)


def _fields_for(required_keys: list[str] | None = None,
                *, extra: list[TemplateField] | None = None) -> list[TemplateField]:
    required = set(required_keys or [])
    defs: list[TemplateField] = []
    for base in DEFAULT_CASE_FIELDS:
        defs.append(TemplateField(key=base.key, label=base.label,
                                  required=(base.key in required),
                                  source=base.source, default=base.default))
    for fld in (extra or []):
        defs.append(TemplateField.from_dict(fld))
    return defs


def _intro_paragraph(case_family: str) -> str:
    if case_family == "gst":
        return ("The Appellant {{client_name}} (GSTIN {{gstin}}) challenges "
                "the order dated {{order_date}} passed by {{authority}} for "
                "the period {{period}}, preferring this appeal before the "
                "{{forum}}.")
    if case_family == "writ":
        return ("The Petitioner {{client_name}} (PAN {{pan}}) approaches "
                "this Hon'ble {{forum}} under Articles 226/227 of the "
                "Constitution of India challenging the order/action dated "
                "{{order_date}} of {{authority}}.")
    if case_family == "reply":
        return ("This reply is submitted on behalf of {{client_name}} (PAN "
                "{{pan}}) before {{authority}} in response to the notice "
                "dated {{order_date}} for AY {{assessment_year}}.")
    return ("The Appellant {{client_name}} (PAN {{pan}}) assails the order "
            "dated {{order_date}} passed by {{authority}} for AY "
            "{{assessment_year}}, preferring this appeal before the "
            "{{forum}}.")


def _appeal_pack(
    template_id: str,
    name: str,
    forum: str,
    case_type: str,
    draft_type: str,
    *,
    family: str = "it",
    extra_sections: list[TemplateSection] | None = None,
    description: str = "",
) -> Template:
    gst = family == "gst"
    required = ["client_name", "period" if gst else "assessment_year",
                "forum", "authority", "order_date",
                "gstin" if gst else "pan"]
    facts = _sec("facts", "Statement of Facts", [
        _paragraph(_intro_paragraph(family)),
        _numbered("The facts and circumstances giving rise to the present "
                  "proceedings are briefly stated herein."),
        _numbered("The Appellant has complied with the statutory "
                  "requirements and is filing the present appeal within "
                  "the prescribed limitation."),
    ], required=True)
    grounds_blocks = [
        _paragraph(_intro_paragraph(family)),
        _numbered("Because the order dated {{order_date}} passed by "
                  "{{authority}} is arbitrary, unsustainable and contrary "
                  "to the record."),
        _numbered("Because the addition/demand raised in the impugned order "
                  "ignores the explanation and evidence furnished by "
                  "{{client_name}}."),
        _numbered("Because the principles of natural justice were not "
                  "observed before passing the impugned order."),
    ]
    grounds = _sec("grounds", "Grounds of Appeal", grounds_blocks,
                   required=True)
    prayer = _sec("prayer", "Prayer", [
        _paragraph("In the premises aforesaid, it is most respectfully "
                   "prayed that this Hon'ble {{forum}} may be pleased to "
                   "allow the present appeal of {{client_name}}, set aside "
                   "the order dated {{order_date}}, and grant such other "
                   "relief as may be deemed just and proper."),
    ], required=True)
    verification = _sec("verification", "Verification", [
        _paragraph("I, {{client_name}}, the Appellant/authorised "
                   "representative, do hereby verify that the contents of "
                   "the above appeal are true and correct to the best of my "
                   "knowledge, information and belief. Verified at "
                   "{{place}} on {{filing_date}}."),
    ])
    annexures = _sec("annexures", "Annexures / Paper Book", [
        _paragraph("A compilation of the documents relied upon, including "
                   "the notice and the impugned order dated {{order_date}}, "
                   "will be filed as part of the paper book."),
    ], included=True)
    sections = [_CASE_DETAILS_SECTION, facts, grounds]
    if extra_sections:
        sections.extend(extra_sections)
    else:
        sections.append(_sec("timeline", "Timeline / List of Dates", [
            _paragraph("-- List of key dates and events from the notice "
                       "dated {{order_date}} onwards --"),
        ], included=False))
    sections.extend([prayer, verification, annexures])
    return _finalize_template_fields(Template(
        id=template_id, name=name, description=description, forum=forum,
        case_type=case_type, draft_type=draft_type, built_in=True,
        fields=_fields_for(required),
        sections=sections,
        standard_prayers=[p["id"] for p in STANDARD_PRAYERS],
        standard_grounds=[g["id"] for g in STANDARD_GROUNDS],
        checklist=["Cause title and party names verified",
                   "Impugned order and date match the record",
                   "Limitation / condonation considered",
                   "Verification signed with place and date"],
        export_defaults={"page_size": "A4", "font_family": "Times New Roman",
                         "font_size": 12, "line_spacing": 1.5,
                         "include_toc": True, "page_numbers": True},
        meta={"family": family},
    ))


def _extra_pack(
    template_id: str,
    name: str,
    forum: str,
    case_type: str,
    draft_type: str,
    *,
    family: str = "it",
    sections: list[TemplateSection],
    required: list[str] | None = None,
    description: str = "",
) -> Template:
    gst = family == "gst"
    req = required or ["client_name", "forum", "authority", "order_date"]
    if family in ("it", "writ") and "pan" not in req:
        req.append("pan")
    if gst and "gstin" not in req:
        req.append("gstin")
    return _finalize_template_fields(Template(
        id=template_id, name=name, description=description, forum=forum,
        case_type=case_type, draft_type=draft_type, built_in=True,
        fields=_fields_for(req),
        sections=[_CASE_DETAILS_SECTION] + sections,
        standard_prayers=[p["id"] for p in STANDARD_PRAYERS],
        standard_grounds=[g["id"] for g in STANDARD_GROUNDS],
        checklist=["Cause title and party names verified",
                   "Impugned order and dates match the record",
                   "Verification / affidavit signed with place and date"],
        export_defaults={"page_size": "A4", "font_family": "Times New Roman",
                         "font_size": 12, "line_spacing": 1.5,
                         "include_toc": True, "page_numbers": True},
        meta={"family": family},
    ))


def _build_builtins() -> list[Template]:
    packs: list[Template] = []

    packs.append(_appeal_pack(
        "itat_form_36", "ITAT Appeal — Form 36", "ITAT", "Appeal",
        "ITAT Appeal (Form 36)", family="it",
        description="Income Tax Appellate Tribunal appeal with statement of "
                    "facts, grounds and paper-book placeholder."))
    packs.append(_appeal_pack(
        "cita_form_35", "CIT(A) Appeal — Form 35", "CIT(A)",
        "First Appeal", "CIT(A) Appeal (Form 35)", family="it",
        description="First appeal before the Commissioner of Income-tax "
                    "(Appeals) with grounds and statement of facts."))
    packs.append(_appeal_pack(
        "gst_apl_01", "GST First Appeal — APL-01",
        "GST Appellate Authority", "First Appeal",
        "GST First Appeal (APL-01)", family="gst",
        description="First appeal under GST against an order/notice with "
                    "pre-deposit placeholder."))
    packs.append(_appeal_pack(
        "gstat_apl_05", "GSTAT Appeal — APL-05", "GSTAT", "Appeal",
        "GSTAT Appeal (APL-05)", family="gst",
        description="Appeal before the Goods and Services Tax Appellate "
                    "Tribunal."))
    packs.append(_appeal_pack(
        "hc_apl_08", "High Court Tax Appeal — APL-08", "High Court",
        "Tax Appeal", "High Court Tax Appeal (APL-08)", family="it",
        description="Tax appeal before the High Court with grounds framed "
                    "for admission."))

    packs.append(_extra_pack(
        "hc_writ_226", "High Court Writ Petition (Articles 226/227)",
        "High Court", "Writ Petition", "Writ Petition", family="writ",
        required=["client_name", "forum", "authority", "order_date", "pan"],
        description="Writ petition with synopsis, facts, grounds and prayer.",
        sections=[
            _sec("synopsis", "Synopsis", [
                _paragraph("The Petitioner {{client_name}} (PAN {{pan}}) "
                           "invokes the writ jurisdiction of this Hon'ble "
                           "{{forum}} against the order/action dated "
                           "{{order_date}} of {{authority}}."),
            ]),
            _sec("facts", "Facts", [
                _paragraph(_intro_paragraph("writ")),
                _numbered("The Petitioner has been diligently complying "
                          "with applicable statutory requirements."),
                _numbered("The impugned order/action is contrary to the "
                          "record and the settled position of law."),
            ], required=True),
            _sec("grounds", "Grounds", [
                _numbered("Because the impugned order/action is without "
                          "authority and violates Article 14 and 19(1)(g) "
                          "of the Constitution of India."),
                _numbered("Because the Petitioner was not granted a "
                          "meaningful opportunity of hearing."),
            ], required=True),
            _sec("timeline", "Timeline / List of Dates", [
                _paragraph("-- Chronology of events starting from "
                           "{{order_date}} --"),
            ], included=False),
            _sec("prayer", "Prayer", [
                _paragraph("In the premises aforesaid, it is prayed that "
                           "this Hon'ble {{forum}} may be pleased to issue "
                           "an appropriate writ, order or direction, quash "
                           "the impugned order/action dated {{order_date}}, "
                           "and grant interim protection in favour of "
                           "{{client_name}}."),
            ], required=True),
            _sec("verification", "Affidavit / Verification", [
                _paragraph("I, {{client_name}}, the Petitioner, solemnly "
                           "affirm that the contents of this petition are "
                           "true and correct to the best of my knowledge "
                           "and belief. Verified at {{place}} on "
                           "{{filing_date}}."),
            ]),
        ],
    ))

    packs.append(_extra_pack(
        "hc_stay", "Stay Application", "High Court", "Application",
        "Stay Application", family="writ",
        required=["client_name", "forum", "authority", "order_date", "pan"],
        description="Application seeking stay of operation/recovery pending "
                    "proceedings.",
        sections=[
            _sec("synopsis", "Synopsis", [
                _paragraph("The Applicant {{client_name}} (PAN {{pan}}) "
                           "seeks interim stay of the order dated "
                           "{{order_date}} passed by {{authority}}."),
            ]),
            _sec("facts", "Facts", [
                _paragraph("The Applicant has filed the accompanying "
                           "proceedings and has a strong prima facie case."),
                _numbered("Irreparable injury will be caused if recovery is "
                          "pursued during the pendency of proceedings."),
            ], required=True),
            _sec("grounds", "Grounds", [
                _numbered("Because the balance of convenience lies in "
                          "favour of the Applicant."),
                _numbered("Because the impugned demand is prima facie "
                          "unsustainable."),
            ]),
            _sec("prayer", "Prayer", [
                _paragraph("It is prayed that this Hon'ble {{forum}} may be "
                           "pleased to stay the operation of the order dated "
                           "{{order_date}} and recovery proceedings against "
                           "{{client_name}} pending disposal of the case."),
            ], required=True),
            _sec("verification", "Affidavit / Verification", [
                _paragraph("I, {{client_name}}, verify the above "
                           "application is true and correct. Verified at "
                           "{{place}} on {{filing_date}}."),
            ]),
        ],
    ))

    packs.append(_extra_pack(
        "synopsis", "Synopsis / Case Summary for Court", "High Court",
        "Synopsis", "Synopsis", family="it",
        required=["client_name", "pan", "forum", "authority", "order_date"],
        description="Short synopsis of the case with facts, issues and "
                    "prayer for court files.",
        sections=[
            _sec("synopsis", "Synopsis", [
                _paragraph("The Petitioner/Appellant {{client_name}} (PAN "
                           "{{pan}}) challenges the order dated "
                           "{{order_date}} passed by {{authority}} before "
                           "{{forum}}."),
            ], required=True),
            _sec("facts", "Facts", [
                _paragraph(_intro_paragraph("it")),
            ]),
            _sec("timeline", "Timeline / List of Dates", [
                _paragraph("-- Chronology of events starting from "
                           "{{order_date}} --"),
            ], included=False),
            _sec("prayer", "Prayer", [
                _paragraph("It is prayed that the impugned order dated "
                           "{{order_date}} be set aside and appropriate "
                           "relief be granted to {{client_name}}."),
            ]),
        ],
    ))

    packs.append(_extra_pack(
        "written_submissions", "Written Submissions", "ITAT", "Submission",
        "Written Submissions", family="it",
        required=["client_name", "pan", "forum", "authority", "order_date"],
        description="Written submissions with synopsis, submissions and "
                    "authorities placeholder.",
        sections=[
            _sec("synopsis", "Synopsis", [
                _paragraph("These written submissions are filed on behalf of "
                           "{{client_name}} (PAN {{pan}}) before {{forum}} "
                           "in relation to the order dated {{order_date}}."),
            ]),
            _sec("submissions", "Submissions", [
                _numbered("Because the order dated {{order_date}} passed by "
                          "{{authority}} is unsustainable on facts and law."),
                _numbered("Because the material on record supports the "
                          "submissions of {{client_name}}."),
            ], required=True),
            _sec("authorities", "Authorities / Bibliography", [
                _paragraph("-- List of authorities relied upon --"),
            ], included=False),
            _sec("prayer", "Prayer", [
                _paragraph("It is prayed that the submissions of "
                           "{{client_name}} may be accepted and relief "
                           "granted accordingly."),
            ]),
        ],
    ))

    packs.append(_extra_pack(
        "reply_scn", "Reply to Show-Cause / Notice", "Assessing Officer",
        "Reply", "Reply to Show-Cause Notice", family="reply",
        required=["client_name", "pan", "authority", "order_date",
                  "assessment_year"],
        description="Reply to a show-cause or notice with facts, submissions "
                    "and evidence.",
        sections=[
            _sec("facts", "Facts", [
                _paragraph(_intro_paragraph("reply")),
                _numbered("The facts and documents relevant to the notice "
                          "dated {{order_date}} are set out below."),
            ], required=True),
            _sec("submissions", "Submissions", [
                _numbered("Because the proposed addition/demand is contrary "
                          "to the record and the material furnished by "
                          "{{client_name}}."),
                _numbered("Because the notice dated {{order_date}} fails to "
                          "make out a case for the proposed action."),
            ], required=True),
            _sec("evidence", "Evidence / Documents Relied Upon", [
                _paragraph("-- List of documents and enclosures relied "
                          "upon --"),
            ], included=False),
            _sec("prayer", "Prayer", [
                _paragraph("In view of the above, it is prayed that "
                           "{{authority}} may be pleased to drop the "
                           "proposed addition/demand and accept the "
                           "submissions of {{client_name}}."),
            ], required=True),
            _sec("verification", "Verification", [
                _paragraph("I, {{client_name}}, verify that the reply dated "
                           "{{filing_date}} is true and correct."),
            ]),
        ],
    ))

    packs.append(_extra_pack(
        "assessment_reply", "Assessment Reply / Response", "Assessing Officer",
        "Reply", "Assessment Reply", family="reply",
        required=["client_name", "pan", "authority", "order_date",
                  "assessment_year"],
        description="Detailed reply to an assessment notice with facts and "
                    "submissions.",
        sections=[
            _sec("facts", "Facts", [_paragraph(_intro_paragraph("reply"))],
                 required=True),
            _sec("submissions", "Submissions", [
                _numbered("The return of income and supporting records have "
                          "been duly furnished."),
                _numbered("The proposed addition is unsustainable in law."),
            ], required=True),
            _sec("prayer", "Prayer", [
                _paragraph("It is prayed that the assessment be completed "
                           "in accordance with the submissions of "
                           "{{client_name}}."),
            ], required=True),
            _sec("verification", "Verification", [
                _paragraph("Verified by {{client_name}} on {{filing_date}}."),
            ]),
        ],
    ))

    packs.append(_extra_pack(
        "rectification", "Rectification Application", "Assessing Officer",
        "Rectification", "Rectification Application", family="it",
        required=["client_name", "pan", "authority", "order_date",
                  "assessment_year"],
        description="Application for rectification of a mistake apparent "
                    "from the record.",
        sections=[
            _sec("facts", "Facts", [
                _paragraph("The Applicant {{client_name}} (PAN {{pan}}) "
                           "seeks rectification of the order dated "
                           "{{order_date}} passed by {{authority}} for AY "
                           "{{assessment_year}}."),
            ], required=True),
            _sec("grounds", "Grounds", [
                _numbered("Because a mistake apparent from the record "
                          "exists in the order dated {{order_date}}."),
            ], required=True),
            _sec("prayer", "Prayer", [
                _paragraph("It is prayed that the order dated {{order_date}} "
                           "may be rectified accordingly."),
            ], required=True),
            _sec("verification", "Verification", [
                _paragraph("Verified by {{client_name}} at {{place}} on "
                           "{{filing_date}}."),
            ]),
        ],
    ))

    packs.append(_extra_pack(
        "cross_objections", "Cross-Objections", "ITAT", "Cross Objections",
        "Cross-Objections", family="it",
        required=["client_name", "pan", "forum", "authority", "order_date"],
        description="Cross-objections with facts, grounds and prayer.",
        sections=[
            _sec("facts", "Statement of Facts", [
                _paragraph(_intro_paragraph("it")),
            ], required=True),
            _sec("grounds", "Grounds of Cross-Objection", [
                _numbered("Because the findings in the order dated "
                          "{{order_date}} are contrary to the record."),
            ], required=True),
            _sec("prayer", "Prayer", [
                _paragraph("It is prayed that the cross-objections filed by "
                           "{{client_name}} be allowed."),
            ], required=True),
            _sec("verification", "Verification", [
                _paragraph("Verified by {{client_name}} at {{place}} on "
                           "{{filing_date}}."),
            ]),
        ],
    ))

    packs.append(_extra_pack(
        "additional_grounds", "Additional Grounds of Appeal", "ITAT",
        "Additional Grounds", "Additional Grounds", family="it",
        required=["client_name", "pan", "forum", "authority", "order_date"],
        description="Application for raising additional grounds of appeal.",
        sections=[
            _sec("grounds", "Additional Grounds", [
                _numbered("Because the additional ground arises purely from "
                          "the record and involves a question of law."),
                _numbered("Because the ground is material to the just "
                          "decision of the appeal dated {{order_date}}."),
            ], required=True),
            _sec("prayer", "Prayer", [
                _paragraph("It is prayed that this Hon'ble {{forum}} may be "
                           "pleased to permit {{client_name}} to raise the "
                           "additional grounds."),
            ], required=True),
        ],
    ))

    packs.append(_extra_pack(
        "condonation", "Condonation of Delay Application", "ITAT",
        "Application", "Condonation of Delay", family="it",
        required=["client_name", "pan", "forum", "authority", "order_date"],
        description="Application explaining sufficient cause for delay.",
        sections=[
            _sec("facts", "Facts", [
                _paragraph("{{client_name}} (PAN {{pan}}) seeks condonation "
                           "of delay in filing the appeal against the order "
                           "dated {{order_date}} passed by {{authority}}."),
                _numbered("The delay, if any, was bona fide and occurred "
                          "for reasons beyond the control of the Appellant."),
            ], required=True),
            _sec("grounds", "Grounds", [
                _numbered("Because sufficient cause is made out for "
                          "condonation of delay in the interest of justice."),
            ], required=True),
            _sec("prayer", "Prayer", [
                _paragraph("It is prayed that this Hon'ble {{forum}} may "
                           "please condone the delay in filing the appeal."),
            ], required=True),
            _sec("verification", "Verification", [
                _paragraph("Verified by {{client_name}} at {{place}} on "
                           "{{filing_date}}."),
            ]),
        ],
    ))

    packs.append(_extra_pack(
        "compilation_notes", "Compilation Notes", "ITAT", "Compilation",
        "Compilation Notes", family="it",
        required=["client_name", "pan", "forum", "authority", "order_date"],
        description="Compilation notes with index of documents and "
                    "submissions placeholder.",
        sections=[
            _sec("submissions", "Compilation Notes", [
                _paragraph("Compilation notes for the appeal of "
                           "{{client_name}} (PAN {{pan}}) against the order "
                           "dated {{order_date}}."),
                _numbered("Index of documents and paper book pages to be "
                          "updated here."),
            ], required=True),
            _sec("annexures", "Annexures / Index", [
                _paragraph("-- Annexure index placeholder --"),
            ]),
            _sec("prayer", "Prayer", [
                _paragraph("It is prayed that the compilation may be taken "
                           "on record."),
            ]),
        ],
    ))

    packs.append(_extra_pack(
        "case_summary", "Case Summary Note", "High Court", "Summary",
        "Case Summary", family="it",
        required=["client_name", "pan", "forum", "authority", "order_date"],
        description="Internal/court case summary with synopsis, facts and "
                    "timeline.",
        sections=[
            _sec("synopsis", "Synopsis", [
                _paragraph("Case summary of {{client_name}} (PAN {{pan}}) "
                           "against the order dated {{order_date}} passed "
                           "by {{authority}}."),
            ], required=True),
            _sec("facts", "Facts", [
                _paragraph(_intro_paragraph("it")),
            ]),
            _sec("timeline", "Timeline / List of Dates", [
                _paragraph("-- Chronology placeholder --"),
            ]),
            _sec("authorities", "Authorities / Bibliography", [
                _paragraph("-- Authorities placeholder --"),
            ], included=False),
            _sec("prayer", "Relief Sought", [
                _paragraph("Relief sought: setting aside of the order dated "
                           "{{order_date}} and consequential relief."),
            ]),
        ],
    ))
    return packs


_BUILTINS: list[Template] = _build_builtins()
_BUILTIN_BY_ID = {tpl.id: tpl for tpl in _BUILTINS}


def builtin_templates() -> list[Template]:
    return [Template.from_dict(t.to_dict()) for t in _BUILTINS]


def get_builtin_template(template_id: str) -> Template | None:
    tpl = _BUILTIN_BY_ID.get(str(template_id or ""))
    return Template.from_dict(tpl.to_dict()) if tpl else None


# ---------------------------------------------------------------------------
# Template library
# ---------------------------------------------------------------------------


class TemplateLibrary:
    """Built-in + locally persisted custom templates."""

    def __init__(self, store=None):
        self.store = store

    def list_builtin(self) -> list[Template]:
        return builtin_templates()

    def list_custom(self) -> list[Template]:
        if self.store is None:
            return []
        out = []
        for record in self.store.list_templates():
            tpl = record.get("template") or {}
            if not isinstance(tpl, dict):
                tpl = {}
            tpl = dict(tpl)
            tpl.setdefault("id", record.get("id"))
            tpl.setdefault("name", record.get("name"))
            tpl.setdefault("description", record.get("description"))
            tpl["built_in"] = False
            try:
                out.append(Template.from_dict(tpl))
            except Exception:
                continue
        return out

    def list_all(self) -> list[Template]:
        return self.list_builtin() + self.list_custom()

    def get(self, template_id: str) -> Template | None:
        builtin = get_builtin_template(template_id)
        if builtin is not None:
            return builtin
        if self.store is None:
            return None
        record = self.store.get_template(str(template_id or ""))
        if not record:
            return None
        tpl = dict(record.get("template") or {})
        tpl.setdefault("id", record.get("id"))
        tpl.setdefault("name", record.get("name"))
        tpl.setdefault("description", record.get("description"))
        tpl["built_in"] = False
        try:
            return Template.from_dict(tpl)
        except Exception:
            return None

    def count(self) -> int:
        return len(self.list_all())

    def save(self, template: Any, *, bump_version: bool = False) -> Template:
        if self.store is None:
            raise RuntimeError("A DraftStore is required to save templates")
        tpl = Template.from_dict(template)
        if tpl.built_in:
            raise ValueError("Built-in templates cannot be overwritten; duplicate first")
        if tpl.id in _BUILTIN_BY_ID:
            tpl.id = new_id("tpl")
        existing = self.get(tpl.id)
        if existing is not None and existing.built_in:
            tpl.id = new_id("tpl")
            existing = None
        if existing is not None and bump_version:
            previous = existing.to_dict()
            history = list(existing.meta.get("version_history") or [])
            history.append(previous)
            tpl.meta["version_history"] = history
            tpl.version = existing.version + 1
        elif existing is not None:
            if not tpl.meta.get("version_history") and existing.meta.get("version_history"):
                tpl.meta["version_history"] = existing.meta["version_history"]
            tpl.version = max(tpl.version, existing.version)
        problems = tpl.validate()
        if problems:
            raise ValueError("; ".join(problems))
        tpl.built_in = False
        self.store.save_template({
            "id": tpl.id,
            "name": tpl.name,
            "description": tpl.description,
            "template": tpl.to_dict(),
            "meta": tpl.meta,
        })
        return self.get(tpl.id) or tpl

    def duplicate(self, template_id: str, new_name: str | None = None) -> Template:
        tpl = self.get(template_id)
        if tpl is None:
            raise KeyError(f"Unknown template: {template_id}")
        copy_tpl = tpl.duplicate(new_name)
        return self.save(copy_tpl)

    def delete(self, template_id: str) -> bool:
        if str(template_id) in _BUILTIN_BY_ID:
            return False
        if self.store is None:
            return False
        return bool(self.store.delete_template(str(template_id)))

    def export_template(self, template_id: str) -> str:
        tpl = self.get(template_id)
        if tpl is None:
            raise KeyError(f"Unknown template: {template_id}")
        return tpl.to_json(indent=2)

    def import_template(self, text_or_data, *,
                        name_suffix: str | None = None) -> Template:
        if isinstance(text_or_data, Template):
            data = text_or_data.to_dict()
        elif isinstance(text_or_data, bytes):
            data = json.loads(text_or_data.decode("utf-8"))
        elif isinstance(text_or_data, str):
            data = json.loads(text_or_data)
        else:
            data = dict(text_or_data)
        tpl = Template.from_dict(data)
        tpl.id = new_id("tpl")
        tpl.built_in = False
        if name_suffix:
            tpl.name = f"{tpl.name} {name_suffix}".strip()
        tpl.meta.pop("version_history", None)
        return self.save(tpl)

    def _instantiate_values(self, template: Template, values: dict[str, Any],
                            title: str | None = None) -> DraftDocument:
        doc = DraftDocument(title=title or template.name, sections=[])
        for ts in template.sections:
            blocks = []
            for raw in ts.blocks:
                try:
                    blocks.append(Block.from_dict(dict(raw))
                                  if isinstance(raw, dict)
                                  else Block.paragraph(str(raw)))
                except Exception:
                    continue
            meta = dict(ts.meta or {})
            meta.update({
                "section_key": ts.key,
                "required": bool(ts.required),
                "included": bool(ts.included),
            })
            doc.sections.append(Section(
                title=ts.title, blocks=blocks, meta=meta))
        if not any(s.meta.get("section_key") == "case_details"
                   for s in doc.sections):
            doc.sections.insert(0, Section(
                title="Case Details", blocks=[],
                meta={"section_key": "case_details", "required": True,
                      "included": True}))
        doc.meta.update({
            "template_id": template.id,
            "template_name": template.name,
            "template_version": template.version,
            "forum": template.forum,
            "case_type": template.case_type,
            "draft_type": template.draft_type,
            "template_fields": [f.to_dict() for f in template.fields],
            "export_defaults": dict(template.export_defaults or {}),
        })
        doc = apply_case_details(doc, template.fields, values)
        return doc

    def instantiate(self, template_id_or_template, case: Any,
                    values: dict[str, Any] | None = None,
                    title: str | None = None) -> DraftDocument:
        if isinstance(template_id_or_template, Template):
            template = template_id_or_template
        else:
            template = self.get(str(template_id_or_template))
        if template is None:
            raise KeyError(f"Unknown template: {template_id_or_template}")
        merged = case_field_values(case, values or {})
        # Template-specific fields not in DEFAULT_CASE_FIELDS keep extras.
        return self._instantiate_values(template, merged, title=title)

    def render_preview(self, template_id_or_template,
                       values: dict[str, Any] | None = None) -> str:
        if isinstance(template_id_or_template, Template):
            template = template_id_or_template
        else:
            template = self.get(str(template_id_or_template))
        if template is None:
            raise KeyError(f"Unknown template: {template_id_or_template}")
        merged = {f.key: f.default for f in template.fields if f.default}
        merged.update({k: str(v) for k, v in (values or {}).items()
                       if v is not None})
        doc = self._instantiate_values(template, merged)
        return doc.to_markdown(include_title=True)
