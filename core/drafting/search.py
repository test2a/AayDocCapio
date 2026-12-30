"""Matter-wide search across selected-case documents and drafts (Phase 9)."""

from __future__ import annotations

from typing import Any, Iterable, Mapping


def index_case_documents(store, case_uid: str, documents: Iterable[Any],
                         *, cache_dir: str | None = None) -> dict:
    """Extract and persist chunk/FTS rows for every present case document.

    Reuses ``load_case_chunks`` so cached chunks are not re-extracted. Text
    and PDF documents are indexed; unsupported/binary files (e.g. spreadsheets)
    are skipped gracefully by the shared extractor.
    """
    if store is None or not case_uid:
        return {"chunks": 0}
    docs = []
    for doc in documents or []:
        if isinstance(doc, Mapping):
            docs.append(dict(doc))
    if not docs:
        return {"chunks": 0}
    from core.drafting.ai.chat import load_case_chunks
    chunks = load_case_chunks(
        store, str(case_uid), docs, selected_doc_ids=None,
        cache_dir=cache_dir)
    return {"chunks": len(chunks)}


def matter_search(store, case_uid: str, query: str, *,
                  documents: Iterable[Any] | None = None,
                  cache_dir: str | None = None,
                  limit: int = 50, draft_limit: int = 20) -> dict:
    """Search indexed case documents and saved drafts, scoped to one matter.

    ``documents`` are the current case's document metadata rows (from the
    Drafting page); when supplied they are indexed first and used to enrich
    document hits with titles/filenames. Results never cross into another
    case because both FTS queries filter by ``case_uid`` and doc IDs.
    """
    q = str(query or "").strip()
    empty = {"query": q, "documents": [], "drafts": [],
             "document_count": 0, "draft_count": 0}
    if not q:
        return empty
    if store is None:
        return {**empty, "error": "Drafting storage is unavailable"}

    docs = [dict(d) for d in (documents or [])
            if isinstance(d, Mapping) and d.get("id")]
    if docs:
        try:
            index_case_documents(store, case_uid, docs, cache_dir=cache_dir)
        except Exception:
            # Search existing index even if one document fails extraction.
            pass
    doc_map = {str(d.get("id")): d for d in docs}
    doc_ids = sorted(doc_map)

    try:
        raw_doc_hits = store.search_documents(
            q, case_uid=case_uid,
            doc_ids=doc_ids if doc_ids else None,
            limit=max(1, int(limit)))
    except Exception as exc:
        return {**empty, "error": str(exc)}
    doc_hits = []
    for hit in raw_doc_hits:
        meta = doc_map.get(str(hit.get("doc_id") or ""), {})
        item = dict(hit)
        item["doc_title"] = (meta.get("title") or meta.get("filename")
                             or str(hit.get("doc_id") or ""))
        item["filename"] = meta.get("filename") or ""
        item["path"] = meta.get("path") or ""
        item["format"] = meta.get("format") or ""
        doc_hits.append(item)

    try:
        draft_hits = store.search_drafts(
            q, case_uid=case_uid, limit=max(1, int(draft_limit)))
    except Exception:
        draft_hits = []

    return {
        "query": q,
        "documents": doc_hits,
        "drafts": list(draft_hits or []),
        "document_count": len(doc_hits),
        "draft_count": len(draft_hits or []),
    }
