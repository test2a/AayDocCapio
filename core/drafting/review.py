"""Review mode helpers: block-anchored comments and suggested changes (Phase 7)."""

from __future__ import annotations

import copy
from datetime import datetime, timezone

from core.drafting.document import DraftDocument, new_id


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _copy(doc: DraftDocument) -> DraftDocument:
    if doc is None:
        raise ValueError("A draft document is required")
    return DraftDocument.from_dict(copy.deepcopy(doc.to_dict()))


def _block(doc: DraftDocument, block_id: str):
    block = doc.find_block(block_id) if block_id else None
    if block_id and block is None:
        raise KeyError(f"Unknown block: {block_id}")
    return block


def _block_preview(doc: DraftDocument, block_id: str) -> str:
    block = doc.find_block(block_id) if block_id else None
    if block is None:
        return ""
    if block.kind == "table":
        return " | ".join(" / ".join(r) for r in (block.rows or [])[:2])
    return (block.text or block.caption or "")[:120]


# ---------------------------------------------------------------------------
# Comments
# ---------------------------------------------------------------------------

def add_comment(doc: DraftDocument, block_id: str, text: str,
                author: str = "User", created_at: str | None = None):
    result = _copy(doc)
    _block(result, block_id)
    if not str(text or "").strip():
        raise ValueError("Comment text is required")
    comments = list((result.meta or {}).get("comments") or [])
    cid = new_id("cmt")
    comments.append({
        "id": cid,
        "block_id": str(block_id or ""),
        "author": str(author or "User"),
        "text": str(text).strip(),
        "created_at": created_at or _now(),
        "resolved": False,
        "replies": [],
    })
    result.meta["comments"] = comments
    return result, cid


def list_comments(doc: DraftDocument, *, include_resolved: bool = True,
                  block_id: str | None = None) -> list[dict]:
    comments = list((doc.meta or {}).get("comments") or [])
    out = []
    for c in comments:
        if not isinstance(c, dict):
            continue
        if not include_resolved and c.get("resolved"):
            continue
        if block_id is not None and c.get("block_id") != block_id:
            continue
        item = dict(c)
        item["block_preview"] = _block_preview(doc, item.get("block_id", ""))
        out.append(item)
    return out


def resolve_comment(doc: DraftDocument, comment_id: str,
                    resolved: bool = True) -> DraftDocument:
    result = _copy(doc)
    comments = list((result.meta or {}).get("comments") or [])
    found = False
    for c in comments:
        if isinstance(c, dict) and c.get("id") == comment_id:
            c["resolved"] = bool(resolved)
            c["resolved_at"] = _now() if resolved else None
            found = True
            break
    if not found:
        raise KeyError(f"Unknown comment: {comment_id}")
    result.meta["comments"] = comments
    return result


def delete_comment(doc: DraftDocument, comment_id: str) -> DraftDocument:
    result = _copy(doc)
    comments = [c for c in (result.meta or {}).get("comments") or []
                if not (isinstance(c, dict) and c.get("id") == comment_id)]
    if len(comments) == len((result.meta or {}).get("comments") or []):
        raise KeyError(f"Unknown comment: {comment_id}")
    result.meta["comments"] = comments
    return result


def reply_comment(doc: DraftDocument, comment_id: str, text: str,
                  author: str = "User") -> DraftDocument:
    result = _copy(doc)
    comments = list((result.meta or {}).get("comments") or [])
    if not str(text or "").strip():
        raise ValueError("Reply text is required")
    for c in comments:
        if isinstance(c, dict) and c.get("id") == comment_id:
            replies = list(c.get("replies") or [])
            replies.append({"author": str(author or "User"),
                            "text": str(text).strip(),
                            "created_at": _now()})
            c["replies"] = replies
            result.meta["comments"] = comments
            return result
    raise KeyError(f"Unknown comment: {comment_id}")


# ---------------------------------------------------------------------------
# Suggested changes
# ---------------------------------------------------------------------------

def add_suggestion(doc: DraftDocument, block_id: str, proposed: str,
                   *, original: str | None = None, reason: str = "",
                   author: str = "User", created_at: str | None = None):
    result = _copy(doc)
    block = _block(result, block_id)
    if block is None:
        raise ValueError("A block_id is required for a suggestion")
    proposed = str(proposed if proposed is not None else "")
    if original is None:
        if block.kind == "table":
            original = "\n".join(" | ".join(r) for r in block.rows or [])
        else:
            original = block.text or ""
    if proposed == original:
        raise ValueError("Suggested text is identical to the original")
    suggestions = list((result.meta or {}).get("suggestions") or [])
    sid = new_id("sug")
    suggestions.append({
        "id": sid,
        "block_id": str(block_id),
        "original": str(original),
        "proposed": proposed,
        "reason": str(reason or ""),
        "author": str(author or "User"),
        "created_at": created_at or _now(),
        "status": "pending",
        "decided_at": None,
    })
    result.meta["suggestions"] = suggestions
    return result, sid


def list_suggestions(doc: DraftDocument, *, status: str | None = None,
                     block_id: str | None = None) -> list[dict]:
    out = []
    for s in (doc.meta or {}).get("suggestions") or []:
        if not isinstance(s, dict):
            continue
        if status is not None and s.get("status") != status:
            continue
        if block_id is not None and s.get("block_id") != block_id:
            continue
        item = dict(s)
        item["block_preview"] = _block_preview(doc, item.get("block_id", ""))
        out.append(item)
    return out


def accept_suggestion(doc: DraftDocument, suggestion_id: str) -> DraftDocument:
    result = _copy(doc)
    suggestions = list((result.meta or {}).get("suggestions") or [])
    for s in suggestions:
        if isinstance(s, dict) and s.get("id") == suggestion_id:
            if s.get("status") == "rejected":
                raise ValueError("Suggestion was already rejected")
            if s.get("status") == "accepted":
                raise ValueError("Suggestion was already accepted")
            block = result.find_block(str(s.get("block_id") or ""))
            if block is None:
                raise KeyError(f"Unknown block: {s.get('block_id')}")
            original = str(s.get("original") or "")
            proposed = str(s.get("proposed") or "")
            if block.kind == "table":
                rows = []
                for line in proposed.splitlines():
                    rows.append([c.strip() for c in line.split("|")])
                block.rows = rows
            elif original and original in (block.text or ""):
                block.text = (block.text or "").replace(original, proposed, 1)
            else:
                block.text = proposed
            s["status"] = "accepted"
            s["decided_at"] = _now()
            result.meta["suggestions"] = suggestions
            return result
    raise KeyError(f"Unknown suggestion: {suggestion_id}")


def reject_suggestion(doc: DraftDocument, suggestion_id: str) -> DraftDocument:
    result = _copy(doc)
    suggestions = list((result.meta or {}).get("suggestions") or [])
    for s in suggestions:
        if isinstance(s, dict) and s.get("id") == suggestion_id:
            if s.get("status") == "accepted":
                raise ValueError("Suggestion was already accepted")
            s["status"] = "rejected"
            s["decided_at"] = _now()
            result.meta["suggestions"] = suggestions
            return result
    raise KeyError(f"Unknown suggestion: {suggestion_id}")


def review_summary(doc: DraftDocument) -> dict:
    comments = list((doc.meta or {}).get("comments") or [])
    suggestions = list((doc.meta or {}).get("suggestions") or [])
    return {
        "comments": len(comments),
        "open_comments": sum(1 for c in comments
                             if isinstance(c, dict) and not c.get("resolved")),
        "resolved_comments": sum(1 for c in comments
                                 if isinstance(c, dict) and c.get("resolved")),
        "suggestions": len(suggestions),
        "pending_suggestions": sum(1 for s in suggestions
                                   if isinstance(s, dict)
                                   and s.get("status") == "pending"),
        "accepted_suggestions": sum(1 for s in suggestions
                                    if isinstance(s, dict)
                                    and s.get("status") == "accepted"),
        "rejected_suggestions": sum(1 for s in suggestions
                                    if isinstance(s, dict)
                                    and s.get("status") == "rejected"),
    }
