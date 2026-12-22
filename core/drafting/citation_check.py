"""Citation-status ledger and report (Phase 7)."""

from __future__ import annotations

import copy
import re
from datetime import datetime, timezone

from core.drafting.document import DraftDocument

CITATION_STATUSES = ("verified", "unverified", "overruled", "doubtful")


def _key(citation: str) -> str:
    return re.sub(r"\s+", " ", str(citation or "")).strip().lower()


def _copy(doc: DraftDocument) -> DraftDocument:
    if doc is None:
        raise ValueError("A draft document is required")
    return DraftDocument.from_dict(copy.deepcopy(doc.to_dict()))


def citation_statuses(doc: DraftDocument) -> dict[str, dict]:
    raw = (doc.meta or {}).get("citation_status") or {}
    if not isinstance(raw, dict):
        return {}
    return {str(k): dict(v) if isinstance(v, dict) else {"status": str(v)}
            for k, v in raw.items()}


def set_citation_status(doc: DraftDocument, citation: str, status: str,
                        note: str = "") -> DraftDocument:
    if status not in CITATION_STATUSES:
        raise ValueError(f"status must be one of {', '.join(CITATION_STATUSES)}")
    key = _key(citation)
    if not key:
        raise ValueError("citation is required")
    result = _copy(doc)
    mapping = dict(citation_statuses(result))
    mapping[key] = {
        "status": status,
        "note": str(note or ""),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    result.meta["citation_status"] = mapping
    return result


def get_citation_status(doc: DraftDocument, citation: str) -> dict:
    mapping = citation_statuses(doc)
    return mapping.get(_key(citation), {"status": "unverified", "note": ""})


def citation_report(doc: DraftDocument) -> dict:
    from core.drafting import numbering
    toa = numbering.table_of_authorities(doc)
    auth = numbering.validate_authorities(doc)
    statuses = citation_statuses(doc)
    items = []
    overruled_cited = []
    for entry in toa:
        citation = entry.get("citation") or ""
        stored = statuses.get(_key(citation), {})
        status = stored.get("status") or "unverified"
        item = dict(entry)
        item["status"] = status
        item["note"] = stored.get("note", "")
        items.append(item)
        if status == "overruled" and entry.get("cited"):
            overruled_cited.append(item)
    invalid = list(auth.get("invalid_format") or [])
    duplicates = list(auth.get("duplicates") or [])
    missing = list(auth.get("missing_from_library") or [])
    not_cited = list(auth.get("not_cited") or [])
    issues = []
    for item in invalid:
        issues.append(f"Invalid citation format: {item.get('citation', '')}")
    if duplicates:
        issues.append(f"Duplicate authorit{('ies' if len(duplicates) != 1 else 'y')} in library")
    for citation in missing:
        issues.append(f"Citation not in library: {citation}")
    for item in not_cited:
        issues.append(f"Authority not cited: {item.get('citation', '')}")
    for item in overruled_cited:
        issues.append(f"Overruled authority still cited: {item.get('citation', '')}")
    ok = not invalid and not duplicates and not overruled_cited
    return {
        "ok": ok,
        "items": items,
        "issues": issues,
        "invalid_format": invalid,
        "duplicates": duplicates,
        "missing_from_library": missing,
        "not_cited": not_cited,
        "overruled_cited": overruled_cited,
    }
