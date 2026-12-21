"""User-owned precedent, grounds and prayer library (Phase 5).

Local-only library stored in SQLite ``precedent_items`` through DraftStore.
Items contain reusable drafting text with ``{{merge_field}}`` tokens, never
client-specific data.  Supports tags, approval/rating, usage counts, duplicate
and conflicting-entry detection, insert into a draft with variables resolved,
and JSON export/import.
"""

from __future__ import annotations

import json
import re
from typing import Any, Iterable

from core.drafting.document import Block, DraftDocument, new_id
from core.drafting.templates import (
    merge_fields,
    standard_grounds,
    standard_prayers,
)

KINDS = ("ground", "prayer", "submission", "pattern")


def _norm(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


def _clean_tags(tags: Any) -> list[str]:
    if tags is None:
        return []
    if isinstance(tags, str):
        tags = re.split(r"[,\n]+", tags)
    out = []
    for tag in tags or []:
        value = str(tag or "").strip()
        if value and value not in out:
            out.append(value)
    return out


class PrecedentLibrary:
    """CRUD/search/approval/insert/import-export over ``precedent_items``."""

    def __init__(self, store):
        self.store = store

    # -- read ------------------------------------------------------------

    def list_items(self, *, kind: str | None = None, tags: Iterable[str] | None = None,
                   search: str | None = None,
                   approved_only: bool = False) -> list[dict[str, Any]]:
        if self.store is None:
            return []
        items = self.store.list_precedent_items()
        wanted_tags = [t.strip().lower() for t in (tags or []) if str(t).strip()]
        needle = (search or "").strip().lower()
        out = []
        for item in items:
            if kind and str(item.get("kind") or "") != str(kind):
                continue
            if approved_only and not item.get("approved"):
                continue
            item_tags = [str(t).lower() for t in (item.get("tags") or [])]
            if wanted_tags and not all(t in item_tags for t in wanted_tags):
                continue
            if needle:
                haystack = " ".join([
                    str(item.get("title") or ""), str(item.get("text") or ""),
                    " ".join(str(t) for t in (item.get("tags") or [])),
                    str(item.get("forum") or ""), str(item.get("act") or ""),
                    str(item.get("section") or ""), str(item.get("issue") or ""),
                ]).lower()
                if needle not in haystack:
                    continue
            out.append(item)
        return out

    def get(self, item_id: str) -> dict[str, Any] | None:
        return self.store.get_precedent_item(item_id) if self.store else None

    def count(self) -> int:
        return len(self.list_items())

    # -- write -----------------------------------------------------------

    def add(self, kind: str = "ground", title: str = "", text: str = "",
            *, tags: Any = None, forum: str = "", act: str = "",
            section: str = "", issue: str = "", year: Any = None,
            outcome: str = "", source: str = "", approved: bool = False,
            rating: int = 0, item_id: str | None = None,
            meta: dict | None = None) -> dict[str, Any]:
        if self.store is None:
            raise RuntimeError("A DraftStore is required for the precedent library")
        kind = str(kind or "ground").lower()
        if kind not in KINDS:
            kind = "ground"
        if not str(text or "").strip():
            raise ValueError("Precedent item text is required")
        title = str(title or "").strip() or str(text).strip().splitlines()[0][:80]
        record = {
            "id": item_id or new_id("prec"),
            "kind": kind,
            "title": title,
            "text": str(text),
            "tags": _clean_tags(tags),
            "forum": str(forum or ""),
            "act": str(act or ""),
            "section": str(section or ""),
            "issue": str(issue or ""),
            "year": year,
            "outcome": str(outcome or ""),
            "source": str(source or ""),
            "approved": bool(approved),
            "rating": max(0, min(5, int(rating or 0))),
            "usage_count": 0,
            "meta": dict(meta or {}),
        }
        return self.store.save_precedent_item(record)

    def update(self, item_id: str, **fields: Any) -> dict[str, Any] | None:
        existing = self.get(item_id)
        if existing is None:
            return None
        record = dict(existing)
        if "tags" in fields:
            fields["tags"] = _clean_tags(fields["tags"])
        if "rating" in fields and fields["rating"] is not None:
            fields["rating"] = max(0, min(5, int(fields["rating"])))
        if "kind" in fields and str(fields["kind"]).lower() in KINDS:
            fields["kind"] = str(fields["kind"]).lower()
        for key in ("kind", "title", "text", "tags", "forum", "act",
                    "section", "issue", "year", "outcome", "source",
                    "approved", "rating", "usage_count"):
            if key in fields:
                record[key] = fields[key]
        if "meta" in fields and isinstance(fields["meta"], dict):
            merged_meta = dict(existing.get("meta") or {})
            merged_meta.update(fields["meta"])
            record["meta"] = merged_meta
        return self.store.save_precedent_item(record)

    def delete(self, item_id: str) -> bool:
        return bool(self.store and self.store.delete_precedent_item(item_id))

    def approve(self, item_id: str, approved: bool = True) -> dict[str, Any] | None:
        return self.update(item_id, approved=bool(approved))

    def rate(self, item_id: str, rating: int) -> dict[str, Any] | None:
        return self.update(item_id, rating=int(rating))

    def record_usage(self, item_id: str) -> dict[str, Any] | None:
        existing = self.get(item_id)
        if existing is None:
            return None
        count = int(existing.get("usage_count") or 0) + 1
        return self.update(item_id, usage_count=count)

    # -- duplicate / conflict checks ------------------------------------

    def duplicate_conflicts(self) -> dict[str, list[dict[str, Any]]]:
        """Flag duplicate texts and same-title/different-text conflicts."""
        items = self.list_items()
        by_text: dict[str, list[dict]] = {}
        by_title: dict[tuple[str, str], list[dict]] = {}
        for item in items:
            text_key = _norm(item.get("text"))
            if text_key:
                by_text.setdefault(text_key, []).append(item)
            title_key = (str(item.get("kind") or ""),
                         _norm(item.get("title")))
            if title_key[1]:
                by_title.setdefault(title_key, []).append(item)
        duplicates = []
        seen_dup: set[str] = set()
        for group in by_text.values():
            if len(group) > 1:
                for item in group:
                    if item["id"] not in seen_dup:
                        seen_dup.add(item["id"])
                        duplicates.append(item)
        conflicting = []
        for group in by_title.values():
            if len(group) > 1:
                distinct = {_norm(i.get("text")) for i in group}
                if len(distinct) > 1:
                    conflicting.append(group)
        return {"duplicates": duplicates, "conflicting": conflicting}

    # -- export / import -------------------------------------------------

    def export_json(self) -> str:
        items = self.list_items()
        clean = []
        for item in items:
            clean.append({k: v for k, v in item.items()
                          if k not in ("meta", "created_at", "updated_at")})
        return json.dumps({"schema": 1, "items": clean},
                          ensure_ascii=False, indent=2, sort_keys=True)

    def import_json(self, text_or_data, *, skip_duplicates: bool = True) -> dict[str, int]:
        if self.store is None:
            raise RuntimeError("A DraftStore is required for import")
        if isinstance(text_or_data, bytes):
            text_or_data = text_or_data.decode("utf-8")
        data = json.loads(text_or_data) if isinstance(text_or_data, str) else text_or_data
        items = data.get("items", []) if isinstance(data, dict) else (data or [])
        existing_texts = {_norm(i.get("text")) for i in self.list_items()}
        added = 0
        skipped = 0
        for raw in items:
            if not isinstance(raw, dict):
                skipped += 1
                continue
            text = str(raw.get("text") or "")
            if not text.strip():
                skipped += 1
                continue
            if skip_duplicates and _norm(text) in existing_texts:
                skipped += 1
                continue
            try:
                self.add(
                    kind=raw.get("kind") or "ground",
                    title=raw.get("title") or "",
                    text=text,
                    tags=raw.get("tags"),
                    forum=raw.get("forum") or "",
                    act=raw.get("act") or "",
                    section=raw.get("section") or "",
                    issue=raw.get("issue") or "",
                    year=raw.get("year"),
                    outcome=raw.get("outcome") or "",
                    source=raw.get("source") or "",
                    approved=bool(raw.get("approved")),
                    rating=raw.get("rating") or 0,
                )
                existing_texts.add(_norm(text))
                added += 1
            except Exception:
                skipped += 1
        return {"added": added, "skipped": skipped}

    def seed_standard(self) -> int:
        """Add Phase 2 standard prayers/grounds into the library once."""
        if self.store is None:
            return 0
        existing = {_norm(i.get("text")) for i in self.list_items()}
        added = 0
        for kind, pool in (("prayer", standard_prayers()),
                           ("ground", standard_grounds())):
            for raw in pool:
                text = str(raw.get("text") or "")
                if not text or _norm(text) in existing:
                    continue
                self.add(
                    kind=kind, title=raw.get("title") or "",
                    text=text,
                    tags=["standard"] + list(raw.get("tags") or []),
                    source="standard_library", approved=True, rating=4)
                existing.add(_norm(text))
                added += 1
        return added

    # -- insert into draft -----------------------------------------------

    def insert_into_draft(self, doc: DraftDocument, item_id: str,
                          *, section_key: str | None = None,
                          values: dict[str, Any] | None = None) -> DraftDocument:
        item = self.get(item_id)
        if item is None:
            raise KeyError(f"Unknown precedent item: {item_id}")
        if doc is None:
            raise ValueError("A draft document is required")
        result = DraftDocument.from_dict(json.loads(json.dumps(doc.to_dict())))
        merge_values = dict(values or {})
        case_meta = (doc.meta or {}).get("case_details") or {}
        for key, value in (case_meta.get("values") or {}).items():
            merge_values.setdefault(key, value)
        text = merge_fields(str(item.get("text") or ""), merge_values)
        kind = str(item.get("kind") or "ground")
        preferred = section_key or {
            "ground": "grounds",
            "prayer": "prayer",
            "submission": "submissions",
        }.get(kind, "submissions")
        target = None
        for section in result.sections:
            if ((section.meta or {}).get("section_key") == preferred
                    or section.title.strip().lower() == preferred.replace("_", " ").lower()):
                target = section
                break
        block_kind = "numbered_item" if kind == "ground" else "paragraph"
        if target is None:
            from core.drafting.document import Section
            title = {"grounds": "Grounds of Appeal", "prayer": "Prayer",
                     "submissions": "Submissions"}.get(preferred, preferred.replace("_", " ").title())
            target = Section(title=title, blocks=[],
                             meta={"section_key": preferred, "included": True})
            result.sections.append(target)
        block = Block(kind=block_kind, text=text,
                      meta={"precedent_id": item_id, "precedent_title": item.get("title") or ""})
        if kind == "ground":
            block.meta["ground_id"] = f"grd_{block.id}"
        target.blocks.append(block)
        self.record_usage(item_id)
        return result
