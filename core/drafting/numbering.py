"""core/drafting/numbering.py — Phase 3 registries, numbering and cross-references.

All helpers are Qt-free and operate on ``DraftDocument`` (deep copies for
mutations).  Registries:

* Paragraphs: derived from body paragraph blocks; display numbers 1..N.
* Grounds: numbered blocks in grounds sections; stable IDs (``grd_...``) with
  derived labels G-1, G-2...
* Annexures: stored in ``doc.meta["registries"]["annexures"]`` with stable IDs
  and derived labels A-1/P-1...; reorder/insert/delete renumbers automatically.
* Authorities: stored in ``doc.meta["registries"]["authorities"]`` with the
  citation as the display label.

Cross-references use ``[[kind:id]]`` tokens with kind in
``para|ground|annexure|authority``.  ``resolve_references`` substitutes known
tokens for their current labels; ``validate_references`` reports unresolved
tokens; ``validate_registries`` reports unused/missing/duplicate annexures and
authority citation presence/format issues.
"""

from __future__ import annotations

import copy
import re
from typing import Any

from core.drafting.document import Block, DraftDocument, Section, new_id

XREF_RE = re.compile(
    r"\[\[\s*(para|ground|annexure|authority)\s*:\s*([A-Za-z0-9_.\-]+)\s*\]\]"
)

_GROUND_SECTION_KEYS = ("grounds", "grounds_of_appeal", "additional_grounds")
_GROUND_SECTION_TITLE_RE = re.compile(r"\bgrounds?\b", re.IGNORECASE)
_NON_PARAGRAPH_SECTION_KEYS = (
    "case_details", "cover_page", "grounds", "grounds_of_appeal",
    "additional_grounds", "annexures", "authorities",
)

# Common Indian citation patterns: (2024) 1 SCC 1, [2023] 150 ITR 10,
# AIR 2022 SC 123, (2024) 40 Taxmann.com 100, ITAT/GSTAT order refs.
_CITATION_RE = re.compile(
    r"(?:\(\d{4}\)\s+\d+\s+(?:SCC|Taxmann\.com|Taxmann|ITR|TS)\s+\d+"
    r"|\[\d{4}\]\s+\d+\s+(?:ITR|SCC|Taxmann|TS)\s+\d+"
    r"|AIR\s+\d{4}\s+[A-Z]{2,5}\s+\d+"
    r"|(?:ITAT|GSTAT)\s+[^,;\n]{0,24}\d{4})"
)
_CITATION_VALID_RES = (
    re.compile(r"^\(\d{4}\)\s+\d+\s+(?:SCC|Taxmann\.com|Taxmann|ITR|TS)\s+\d+$"),
    re.compile(r"^\[\d{4}\]\s+\d+\s+(?:ITR|SCC|Taxmann|TS)\s+\d+$"),
    re.compile(r"^AIR\s+\d{4}\s+[A-Z]{2,5}\s+\d+$"),
    re.compile(r"^(?:ITAT|GSTAT)\b.*\d{4}$"),
)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _copy(doc: DraftDocument) -> DraftDocument:
    if doc is None:
        raise ValueError("A draft document is required")
    return DraftDocument.from_dict(copy.deepcopy(doc.to_dict()))


def _iter_sections(doc: DraftDocument):
    for section in doc.sections:
        yield section


def _is_ground_section(section: Section) -> bool:
    meta = section.meta or {}
    key = str(meta.get("section_key") or "").lower()
    if key in _GROUND_SECTION_KEYS:
        return True
    return bool(_GROUND_SECTION_TITLE_RE.search(section.title or ""))


def _ground_candidates(blocks: list[Block]) -> list[Block]:
    pool = [
        b for b in blocks
        if (b.meta or {}).get("ground_id")
        or b.kind in ("numbered_item", "bullet_item")
    ]
    if not pool:
        pool = [b for b in blocks if b.kind == "paragraph" and b.text.strip()]
    return pool


def _ground_id(block: Block) -> str:
    meta = block.meta or {}
    gid = meta.get("ground_id")
    if not gid:
        gid = f"grd_{block.id}"
    return str(gid)


def _ground_blocks(doc: DraftDocument):
    out = []
    for section in doc.sections:
        if not _is_ground_section(section):
            continue
        for block in _ground_candidates(section.blocks):
            out.append((section, block))
    return out


def _block_text_replace(block: Block, replacer) -> Block:
    block.text = replacer(block.text)
    block.caption = replacer(block.caption)
    block.alt = replacer(block.alt)
    if block.rows:
        block.rows = [[replacer(str(cell)) for cell in row]
                      for row in block.rows]
    return block


def _all_block_texts(doc: DraftDocument, *, include_annexures: bool = True):
    for section in doc.sections:
        if (not include_annexures
                and (section.meta or {}).get("section_key") == "annexures"):
            continue
        for block in section.blocks:
            yield section, block


def _texts_of_block(block: Block) -> list[str]:
    out = [block.text or "", block.caption or "", block.alt or ""]
    for row in block.rows or []:
        out.extend(str(c) for c in row)
    return out


# ---------------------------------------------------------------------------
# Paragraph numbering
# ---------------------------------------------------------------------------

def _is_counted_paragraph(section: Section, block: Block) -> bool:
    if block.kind != "paragraph":
        return False
    if not (block.text or "").strip():
        return False
    meta = section.meta or {}
    key = str(meta.get("section_key") or "").lower()
    if key in _NON_PARAGRAPH_SECTION_KEYS:
        return False
    title = (section.title or "").lower()
    if "ground" in title:
        return False
    return True


def paragraph_numbers(doc: DraftDocument) -> dict[str, int]:
    """Map counted paragraph block IDs to continuous 1-based numbers."""
    numbers: dict[str, int] = {}
    n = 0
    for section in doc.sections:
        for block in section.blocks:
            if _is_counted_paragraph(section, block):
                n += 1
                numbers[block.id] = n
    return numbers


def number_paragraphs_for_export(doc: DraftDocument) -> DraftDocument:
    """Return a copy with counted paragraph texts prefixed by their number."""
    result = _copy(doc)
    numbers = paragraph_numbers(result)
    for section in result.sections:
        for block in section.blocks:
            n = numbers.get(block.id)
            if n is not None:
                block.text = f"{n}. {block.text}"
    return result


# ---------------------------------------------------------------------------
# Grounds registry (backed by numbered blocks in grounds sections)
# ---------------------------------------------------------------------------

def list_grounds(doc: DraftDocument) -> list[dict[str, Any]]:
    items = []
    counter = 0
    labels: dict[str, str] = {}
    for section, block in _ground_blocks(doc):
        counter += 1
        gid = _ground_id(block)
        label = labels.get(gid) or f"G-{counter}"
        labels[gid] = label
        meta = block.meta or {}
        items.append({
            "id": gid,
            "label": f"G-{counter}",
            "title": meta.get("title") or "",
            "text": block.text or "",
            "block_id": block.id,
            "section_id": section.id,
            "section_key": (section.meta or {}).get("section_key") or "",
        })
    # Recompute labels cleanly in case of duplicate ids (defensive).
    for idx, item in enumerate(items, start=1):
        item["label"] = f"G-{idx}"
    return items


def _find_ground_section(doc: DraftDocument, section_key: str | None = None):
    if section_key:
        for section in doc.sections:
            if ((section.meta or {}).get("section_key") == section_key
                    or section.title.strip().lower() == section_key.replace("_", " ").lower()):
                return section
    for section in doc.sections:
        if _is_ground_section(section):
            return section
    return None


def add_ground(doc: DraftDocument, text: str, title: str = "",
               section_key: str | None = None,
               ground_id: str | None = None):
    result = _copy(doc)
    section = _find_ground_section(result, section_key)
    if section is None:
        section = Section(
            title="Grounds of Appeal",
            meta={"section_key": section_key or "grounds", "included": True},
        )
        result.sections.append(section)
    gid = ground_id or new_id("grd")
    block = Block.numbered(text or "", meta={"ground_id": gid,
                                             "title": title or ""})
    section.blocks.append(block)
    return result, gid


def update_ground(doc: DraftDocument, ground_id: str, text: str | None = None,
                  title: str | None = None) -> DraftDocument:
    result = _copy(doc)
    for _section, block in _ground_blocks(result):
        if _ground_id(block) == ground_id:
            if text is not None:
                block.text = text
            if title is not None:
                block.meta["title"] = title
            return result
    raise KeyError(f"Unknown ground: {ground_id}")


def delete_ground(doc: DraftDocument, ground_id: str) -> DraftDocument:
    result = _copy(doc)
    for section in result.sections:
        if not _is_ground_section(section):
            continue
        candidates = _ground_candidates(section.blocks)
        target = next((b for b in candidates
                       if _ground_id(b) == ground_id), None)
        if target is not None:
            section.blocks.remove(target)
            return result
    raise KeyError(f"Unknown ground: {ground_id}")


def reorder_grounds(doc: DraftDocument, order_ids: list[str]) -> DraftDocument:
    result = _copy(doc)
    slots = []  # (section, block) for ground candidates in order
    order_map: dict[str, Block] = {}
    for section in result.sections:
        if not _is_ground_section(section):
            continue
        candidates = _ground_candidates(section.blocks)
        for block in candidates:
            gid = _ground_id(block)
            if gid not in order_map:
                order_map[gid] = block
                slots.append((section, block))
    ordered_blocks = []
    seen = set()
    for gid in order_ids:
        block = order_map.get(gid)
        if block is not None and gid not in seen:
            ordered_blocks.append(block)
            seen.add(gid)
    for section, block in slots:
        gid = _ground_id(block)
        if gid not in seen:
            ordered_blocks.append(block)
            seen.add(gid)
    if not slots:
        return result
    # Remove ground candidate blocks from their sections, then reinsert in
    # original slots (handles single or multiple ground sections).
    for section in result.sections:
        if not _is_ground_section(section):
            continue
        candidates = set(id(b) for b in _ground_candidates(section.blocks))
        section.blocks = [b for b in section.blocks if id(b) not in candidates]
    slot_sections = [section for section, _block in slots]
    # Put ordered blocks back one by one into section blocks at the end;
    # for the common single-section case this preserves order cleanly.
    by_section: dict[str, list[Block]] = {}
    for block, section in zip(ordered_blocks, slot_sections):
        by_section.setdefault(section.id, []).append(block)
    for section in result.sections:
        if section.id in by_section:
            section.blocks.extend(by_section[section.id])
    # Ensure every original ground block is present even if counts differ.
    placed = {id(b) for blocks in by_section.values() for b in blocks}
    for block in ordered_blocks:
        if id(block) not in placed:
            target = next((s for s in result.sections if _is_ground_section(s)),
                          None)
            if target is not None:
                target.blocks.append(block)
    return result


def move_ground(doc: DraftDocument, ground_id: str, delta: int) -> DraftDocument:
    ids = [g["id"] for g in list_grounds(doc)]
    if ground_id not in ids:
        raise KeyError(f"Unknown ground: {ground_id}")
    idx = ids.index(ground_id)
    new_idx = max(0, min(len(ids) - 1, idx + int(delta)))
    if new_idx == idx:
        return _copy(doc)
    ids.pop(idx)
    ids.insert(new_idx, ground_id)
    return reorder_grounds(doc, ids)


# ---------------------------------------------------------------------------
# Annexure registry (doc.meta["registries"]["annexures"])
# ---------------------------------------------------------------------------

def _registries(doc: DraftDocument) -> dict[str, Any]:
    meta = doc.meta if isinstance(doc.meta, dict) else {}
    regs = meta.setdefault("registries", {})
    if not isinstance(regs, dict):
        regs = {}
        meta["registries"] = regs
    if not isinstance(regs.get("annexures"), list):
        regs["annexures"] = []
    if not isinstance(regs.get("authorities"), list):
        regs["authorities"] = []
    return regs


def _annexure_list(doc: DraftDocument) -> list[dict[str, Any]]:
    regs = _registries(doc)
    out = []
    for raw in regs.get("annexures") or []:
        if not isinstance(raw, dict):
            continue
        prefix = str(raw.get("prefix") or "A").strip() or "A"
        out.append({
            "id": str(raw.get("id") or new_id("anx")),
            "title": str(raw.get("title") or ""),
            "prefix": prefix,
            "source_document_id": str(raw.get("source_document_id") or ""),
            "notes": str(raw.get("notes") or ""),
            **{k: v for k, v in raw.items()
               if k not in ("id", "title", "prefix", "source_document_id",
                            "notes")},
        })
    return out


def _save_annexure_list(doc: DraftDocument, items: list[dict[str, Any]]):
    regs = _registries(doc)
    clean = []
    for item in items:
        clean.append({
            "id": item["id"],
            "title": item.get("title", ""),
            "prefix": item.get("prefix", "A") or "A",
            "source_document_id": item.get("source_document_id", ""),
            "notes": item.get("notes", ""),
            **{k: v for k, v in item.items()
               if k not in ("id", "title", "prefix", "source_document_id",
                            "notes")},
        })
    regs["annexures"] = clean


def list_annexures(doc: DraftDocument) -> list[dict[str, Any]]:
    items = _annexure_list(doc)
    counts: dict[str, int] = {}
    out = []
    for item in items:
        prefix = item.get("prefix") or "A"
        counts[prefix] = counts.get(prefix, 0) + 1
        data = dict(item)
        data["label"] = f"{prefix}-{counts[prefix]}"
        out.append(data)
    return out


def add_annexure(doc: DraftDocument, title: str, *, prefix: str = "A",
                 source_document_id: str = "", notes: str = "",
                 annexure_id: str | None = None):
    result = _copy(doc)
    items = _annexure_list(result)
    aid = annexure_id or new_id("anx")
    items.append({
        "id": aid,
        "title": title or "",
        "prefix": (prefix or "A").strip() or "A",
        "source_document_id": source_document_id or "",
        "notes": notes or "",
    })
    _save_annexure_list(result, items)
    return result, aid


def update_annexure(doc: DraftDocument, annexure_id: str,
                    **fields: Any) -> DraftDocument:
    result = _copy(doc)
    items = _annexure_list(result)
    for item in items:
        if item["id"] == annexure_id:
            for key in ("title", "prefix", "source_document_id", "notes"):
                if key in fields and fields[key] is not None:
                    item[key] = str(fields[key])
            _save_annexure_list(result, items)
            return result
    raise KeyError(f"Unknown annexure: {annexure_id}")


def delete_annexure(doc: DraftDocument, annexure_id: str) -> DraftDocument:
    result = _copy(doc)
    items = _annexure_list(result)
    remaining = [i for i in items if i["id"] != annexure_id]
    if len(remaining) == len(items):
        raise KeyError(f"Unknown annexure: {annexure_id}")
    _save_annexure_list(result, remaining)
    return result


def reorder_annexures(doc: DraftDocument, order_ids: list[str]) -> DraftDocument:
    result = _copy(doc)
    items = _annexure_list(result)
    by_id = {item["id"]: item for item in items}
    ordered = [by_id[aid] for aid in order_ids if aid in by_id]
    ordered.extend(item for item in items if item not in ordered)
    _save_annexure_list(result, ordered)
    return result


def move_annexure(doc: DraftDocument, annexure_id: str,
                  delta: int) -> DraftDocument:
    items = _annexure_list(doc)
    ids = [i["id"] for i in items]
    if annexure_id not in ids:
        raise KeyError(f"Unknown annexure: {annexure_id}")
    idx = ids.index(annexure_id)
    new_idx = max(0, min(len(ids) - 1, idx + int(delta)))
    if new_idx == idx:
        return _copy(doc)
    ids.pop(idx)
    ids.insert(new_idx, annexure_id)
    return reorder_annexures(doc, ids)


def sync_annexure_section(doc: DraftDocument) -> DraftDocument:
    """Rebuild the annexures section as a table when annexures exist."""
    result = _copy(doc)
    annexures = list_annexures(result)
    target = None
    for section in result.sections:
        key = (section.meta or {}).get("section_key") or ""
        title = (section.title or "").strip().lower()
        if key == "annexures" or title.startswith("annexure"):
            target = section
            break
    if target is None:
        target = Section(title="Annexures", blocks=[],
                         meta={"section_key": "annexures", "included": True})
        result.sections.append(target)
    if not annexures:
        return result
    rows = [["Annexure", "Title", "Source document", "Notes"]]
    for item in annexures:
        rows.append([
            item["label"], item.get("title", ""),
            item.get("source_document_id", ""), item.get("notes", ""),
        ])
    target.blocks = [Block.table(rows)]
    return result


# ---------------------------------------------------------------------------
# Authorities registry
# ---------------------------------------------------------------------------

def citation_format_issue(citation: str) -> str:
    text = (citation or "").strip()
    if not text:
        return "Citation is empty"
    if any(pattern.match(text) for pattern in _CITATION_VALID_RES):
        return ""
    return "Unrecognised Indian citation format"


def citation_format_valid(citation: str) -> bool:
    return citation_format_issue(citation) == ""


def extract_citations(text: str) -> list[str]:
    found = []
    for match in _CITATION_RE.finditer(text or ""):
        value = match.group(0).strip(" ,;.")
        if value and value not in found:
            found.append(value)
    return found


def list_authorities(doc: DraftDocument) -> list[dict[str, Any]]:
    regs = _registries(doc)
    out = []
    for raw in regs.get("authorities") or []:
        if not isinstance(raw, dict):
            continue
        out.append({
            "id": str(raw.get("id") or new_id("auth")),
            "citation": str(raw.get("citation") or ""),
            "title": str(raw.get("title") or ""),
            "forum": str(raw.get("forum") or ""),
            "year": raw.get("year"),
            "tags": list(raw.get("tags") or []),
            **{k: v for k, v in raw.items()
               if k not in ("id", "citation", "title", "forum", "year", "tags")},
        })
    return out


def _save_authority_list(doc: DraftDocument, items: list[dict[str, Any]]):
    regs = _registries(doc)
    regs["authorities"] = [dict(item) for item in items]


def add_authority(doc: DraftDocument, citation: str, title: str = "",
                  forum: str = "", year: int | None = None,
                  tags: list[str] | None = None,
                  authority_id: str | None = None):
    result = _copy(doc)
    items = list_authorities(result)
    aid = authority_id or new_id("auth")
    items.append({
        "id": aid, "citation": citation or "", "title": title or "",
        "forum": forum or "", "year": year, "tags": list(tags or []),
    })
    _save_authority_list(result, items)
    return result, aid


def update_authority(doc: DraftDocument, authority_id: str,
                     **fields: Any) -> DraftDocument:
    result = _copy(doc)
    items = list_authorities(result)
    for item in items:
        if item["id"] == authority_id:
            for key in ("citation", "title", "forum", "year", "tags"):
                if key in fields and fields[key] is not None:
                    if key == "tags":
                        item[key] = list(fields[key])
                    elif key == "year":
                        item[key] = int(fields[key])
                    else:
                        item[key] = str(fields[key])
            _save_authority_list(result, items)
            return result
    raise KeyError(f"Unknown authority: {authority_id}")


def delete_authority(doc: DraftDocument, authority_id: str) -> DraftDocument:
    result = _copy(doc)
    items = list_authorities(result)
    remaining = [i for i in items if i["id"] != authority_id]
    if len(remaining) == len(items):
        raise KeyError(f"Unknown authority: {authority_id}")
    _save_authority_list(result, remaining)
    return result


# ---------------------------------------------------------------------------
# Cross-reference resolution and validation
# ---------------------------------------------------------------------------

def _reference_maps(doc: DraftDocument):
    paragraphs = paragraph_numbers(doc)
    grounds = {g["id"]: g["label"] for g in list_grounds(doc)}
    annexures = {a["id"]: a["label"] for a in list_annexures(doc)}
    authorities = {a["id"]: a["citation"] for a in list_authorities(doc)}
    return {
        "para": {bid: str(num) for bid, num in paragraphs.items()},
        "ground": grounds,
        "annexure": annexures,
        "authority": authorities,
    }


def find_references(doc: DraftDocument, *, include_annexures: bool = True):
    maps = _reference_maps(doc)
    items = []
    for section, block in _all_block_texts(doc, include_annexures=include_annexures):
        for text in _texts_of_block(block):
            for match in XREF_RE.finditer(text):
                kind, ref_id = match.group(1), match.group(2)
                resolved = ref_id in (maps.get(kind) or {})
                items.append({
                    "kind": kind,
                    "id": ref_id,
                    "token": match.group(0),
                    "block_id": block.id,
                    "section_id": section.id,
                    "resolved": resolved,
                    "label": (maps.get(kind) or {}).get(ref_id, ""),
                })
    return items


def resolve_references(doc: DraftDocument) -> DraftDocument:
    """Return a copy with known ``[[kind:id]]`` tokens replaced by labels."""
    result = _copy(doc)
    maps = _reference_maps(result)

    def replace_text(text: str) -> str:
        def _sub(match: re.Match) -> str:
            kind, ref_id = match.group(1), match.group(2)
            label = (maps.get(kind) or {}).get(ref_id)
            return label if label else match.group(0)
        return XREF_RE.sub(_sub, text or "")

    for _section, block in _all_block_texts(result):
        _block_text_replace(block, replace_text)
    return result


def validate_references(doc: DraftDocument) -> dict[str, Any]:
    refs = find_references(doc)
    unresolved = [r for r in refs if not r["resolved"]]
    return {
        "ok": not unresolved,
        "count": len(refs),
        "unresolved": unresolved,
        "items": refs,
    }


def validate_authorities(doc: DraftDocument) -> dict[str, Any]:
    authorities = list_authorities(doc)
    refs = find_references(doc)
    cited_ids = {r["id"] for r in refs if r["kind"] == "authority"}
    body_text = "\n".join(
        text for _section, block in _all_block_texts(doc)
        for text in _texts_of_block(block))
    free_citations = extract_citations(XREF_RE.sub(" ", body_text))
    registry_citations = {a["citation"].strip().lower(): a
                          for a in authorities if a.get("citation")}
    invalid_format = [a for a in authorities
                      if citation_format_issue(a.get("citation", ""))]
    missing_from_library = []
    for citation in free_citations:
        if citation.lower() not in registry_citations:
            missing_from_library.append(citation)
    not_cited = []
    for a in authorities:
        cit = (a.get("citation") or "").strip()
        if a["id"] in cited_ids:
            continue
        if cit and cit.lower() in body_text.lower():
            continue
        not_cited.append(a)
    seen: dict[str, list[dict]] = {}
    for a in authorities:
        key = (a.get("citation") or "").strip().lower()
        if key:
            seen.setdefault(key, []).append(a)
    duplicates = [group[1:] for group in seen.values() if len(group) > 1]
    return {
        "ok": not invalid_format and not duplicates and not not_cited,
        "invalid_format": invalid_format,
        "missing_from_library": missing_from_library,
        "not_cited": not_cited,
        "duplicates": duplicates,
    }


def validate_registries(doc: DraftDocument, source_documents=None) -> dict[str, Any]:
    annexures = list_annexures(doc)
    refs = find_references(doc, include_annexures=False)
    referenced_annexures = {r["id"] for r in refs if r["kind"] == "annexure"}
    available_docs = None
    if source_documents is not None:
        available_docs = {}
        for doc_item in source_documents:
            if isinstance(doc_item, dict):
                did = doc_item.get("id")
                if did:
                    available_docs[did] = doc_item
            else:
                available_docs[str(doc_item)] = {"id": str(doc_item),
                                                 "status": "present"}
    unused = []
    missing = []
    for item in annexures:
        if item["id"] not in referenced_annexures:
            unused.append(item)
        source_id = item.get("source_document_id") or ""
        if not source_id:
            missing.append(item)
        elif available_docs is not None:
            linked = available_docs.get(source_id)
            if linked is None or linked.get("status") == "missing" \
                    or linked.get("exists") is False:
                missing.append(item)
    duplicate_items = []
    by_title: dict[str, list[dict]] = {}
    by_source: dict[str, list[dict]] = {}
    for item in annexures:
        title = (item.get("title") or "").strip().lower()
        if title:
            by_title.setdefault(title, []).append(item)
        sid = (item.get("source_document_id") or "").strip()
        if sid:
            by_source.setdefault(sid, []).append(item)
    seen_ids = set()
    for group in list(by_title.values()) + list(by_source.values()):
        if len(group) > 1:
            for entry in group[1:]:
                if entry["id"] not in seen_ids:
                    seen_ids.add(entry["id"])
                    duplicate_items.append(entry)
    authority_report = validate_authorities(doc)
    annexure_ok = not unused and not missing and not duplicate_items
    return {
        "ok": annexure_ok and authority_report["ok"],
        "annexures": {
            "ok": annexure_ok,
            "items": annexures,
            "unused": unused,
            "missing": missing,
            "duplicate": duplicate_items,
        },
        "authorities": authority_report,
    }


def insert_reference(doc: DraftDocument, kind: str, ref_id: str,
                     section_key: str | None = None) -> DraftDocument:
    """Append a cross-reference token to a suitable section in the draft."""
    result = _copy(doc)
    kind = (kind or "").lower()
    token = f"[[{kind}:{ref_id}]]"
    preferred = [section_key] if section_key else {
        "ground": ["grounds", "grounds_of_appeal"],
        "annexure": ["annexures", "submissions"],
        "authority": ["submissions", "authorities"],
        "para": [],
    }.get(kind, [])
    target = None
    for key in preferred:
        if not key:
            continue
        target = next((s for s in result.sections
                       if (s.meta or {}).get("section_key") == key
                       or s.title.strip().lower() == key.replace("_", " ").lower()),
                      None)
        if target is not None:
            break
    if target is None:
        target = result.sections[-1] if result.sections else None
    if target is None:
        target = Section(title="Submissions", blocks=[],
                         meta={"section_key": "submissions", "included": True})
        result.sections.append(target)
    block = next((b for b in reversed(target.blocks)
                  if b.kind in ("paragraph", "numbered_item", "bullet_item")),
                 None)
    if block is None:
        block = Block.paragraph("")
        target.blocks.append(block)
    block.text = (block.text + " " + token).strip() if block.text else token
    return result


# ---------------------------------------------------------------------------
# TOC / index builders
# ---------------------------------------------------------------------------

def build_toc(doc: DraftDocument) -> list[dict[str, Any]]:
    entries = []
    for section in doc.sections:
        title = (section.title or "").strip()
        first_heading = next((b for b in section.blocks
                              if b.kind == "heading"), None)
        if title and not (first_heading is not None
                          and first_heading.text.strip() == title):
            entries.append({
                "title": title,
                "level": 1,
                "block_id": "",
                "section_id": section.id,
                "section_title": section.title,
            })
        for block in section.blocks:
            if block.kind == "heading":
                entries.append({
                    "title": block.text,
                    "level": block.level or 1,
                    "block_id": block.id,
                    "section_id": section.id,
                    "section_title": section.title,
                })
    return entries


def annexure_index_entries(doc: DraftDocument) -> list[dict[str, Any]]:
    return [{"id": a["id"], "label": a["label"], "title": a.get("title", ""),
             "source_document_id": a.get("source_document_id", "")}
            for a in list_annexures(doc)]


def table_of_authorities(doc: DraftDocument) -> list[dict[str, Any]]:
    refs = find_references(doc)
    cited_ids = {r["id"] for r in refs if r["kind"] == "authority"}
    body_text = "\n".join(
        text for _section, block in _all_block_texts(doc)
        for text in _texts_of_block(block)).lower()
    out = []
    for a in list_authorities(doc):
        citation = a.get("citation") or ""
        cited = (a["id"] in cited_ids
                 or (citation and citation.lower() in body_text))
        out.append({
            "id": a["id"], "citation": citation, "title": a.get("title", ""),
            "forum": a.get("forum", ""), "year": a.get("year"),
            "cited": bool(cited),
            "format_valid": citation_format_valid(citation),
        })
    return out


def build_index(doc: DraftDocument) -> dict[str, Any]:
    return {
        "toc": build_toc(doc),
        "paragraphs": paragraph_numbers(doc),
        "grounds": list_grounds(doc),
        "annexures": annexure_index_entries(doc),
        "authorities": table_of_authorities(doc),
    }
