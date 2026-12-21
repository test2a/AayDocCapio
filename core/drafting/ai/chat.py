"""Grounded AI chat service for the Drafting workspace (Phase 4).

Strictly matter-scoped and document-grounded:

* chunks come only from the current case's selected source documents
  (persisted SQLite chunks or on-demand extraction via ``index.py``);
* the Phase 0 prompt/grounding contract is used unchanged (untrusted document
  data, static security system prompt, citation markers);
* model citation markers are parsed, validated against supplied chunks and
  mapped to server-side anchors (doc/page/paragraph/bbox/quote);
* refusals, conflicts and unsupported/fabricated claims are handled explicitly;
* cloud providers require per-matter consent and offline mode hard-blocks
  remote calls; audit entries are persisted without secrets.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Mapping, Optional

from core.drafting.ai.audit import make_audit_entry
from core.drafting.ai.grounding import (
    REFUSAL_TEXT,
    Chunk,
    Citation,
    build_grounded_request,
    detect_chunk_conflicts,
    is_refusal,
    select_chunks,
    strip_unsupported_claims,
    validate_grounded_answer,
)
from core.drafting.ai.providers import (
    OfflineModeError,
    ProviderError,
    ProviderProfile,
    chat as provider_chat,
    is_local_profile,
    redact_secret_text,
)

# Citation marker contract from grounding.SYSTEM_PROMPT:
# [[chunk:<chunk_id>|quote:<exact quote>]]
MARKER_RE = re.compile(
    r"\[\[\s*chunk\s*:\s*([^|\]\n]+?)\s*\|\s*quote\s*:\s*(.*?)\s*\]\]",
    re.IGNORECASE | re.DOTALL,
)

CHAT_STATUSES = (
    "answered", "conflict", "not_found", "consent_required",
    "offline_refused", "error",
)


@dataclass
class ChatAnswer:
    """Normalised grounded-chat result for the UI, tests and audit."""

    question: str = ""
    answer_text: str = ""
    raw_text: str = ""
    status: str = "error"
    citations: list[dict] = field(default_factory=list)
    rejected_citations: list[dict] = field(default_factory=list)
    unsupported_claims: list[str] = field(default_factory=list)
    conflicts: list[dict] = field(default_factory=list)
    unaddressed_conflicts: list[dict] = field(default_factory=list)
    validation: dict = field(default_factory=dict)
    profile_id: str = ""
    provider: str = ""
    model: str = ""
    retrieved_chunk_ids: list[str] = field(default_factory=list)
    selected_doc_ids: list[str] = field(default_factory=list)
    audit_entry: dict = field(default_factory=dict)
    error: str = ""
    latency_ms: float = 0.0
    tokens: dict = field(default_factory=dict)
    offline: bool = False
    consent: bool = False
    local: bool = False

    @property
    def is_refusal(self) -> bool:
        return self.status == "not_found"

    @property
    def ok(self) -> bool:
        return self.status in ("answered", "conflict")

    def to_dict(self) -> dict[str, Any]:
        return {
            "question": self.question,
            "answer_text": self.answer_text,
            "raw_text": self.raw_text,
            "status": self.status,
            "citations": list(self.citations),
            "rejected_citations": list(self.rejected_citations),
            "unsupported_claims": list(self.unsupported_claims),
            "conflicts": list(self.conflicts),
            "unaddressed_conflicts": list(self.unaddressed_conflicts),
            "validation": dict(self.validation),
            "profile_id": self.profile_id,
            "provider": self.provider,
            "model": self.model,
            "retrieved_chunk_ids": list(self.retrieved_chunk_ids),
            "selected_doc_ids": list(self.selected_doc_ids),
            "audit_entry": dict(self.audit_entry),
            "error": self.error,
            "latency_ms": self.latency_ms,
            "tokens": dict(self.tokens),
            "offline": self.offline,
            "consent": self.consent,
            "local": self.local,
        }


# ---------------------------------------------------------------------------
# Chunk loading and indexing
# ---------------------------------------------------------------------------

def _doc_map(documents: Iterable[Any]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for doc in documents or []:
        if isinstance(doc, Mapping):
            did = doc.get("id") or doc.get("doc_id")
            if did:
                out[str(did)] = dict(doc)
        else:
            did = getattr(doc, "id", None)
            if did:
                out[str(did)] = {
                    "id": str(did),
                    "title": getattr(doc, "title", ""),
                    "filename": getattr(doc, "filename", ""),
                    "path": getattr(doc, "path", ""),
                }
    return out


def _chunks_from_store_rows(rows: Iterable[dict]) -> list[Chunk]:
    chunks: list[Chunk] = []
    for row in rows or []:
        try:
            page = int(row.get("page_number") or row.get("page") or 0)
            para = int(row.get("paragraph_index", row.get("paragraph", 0)) or 0)
            if page < 1:
                continue
            text = str(row.get("text") or "").strip()
            if not text:
                continue
            bbox = row.get("bbox")
            if bbox is None:
                bbox = row.get("bbox_json")
                if isinstance(bbox, str):
                    import json
                    try:
                        bbox = json.loads(bbox)
                    except ValueError:
                        bbox = None
            chunks.append(Chunk(
                chunk_id=str(row.get("chunk_id") or f"{row.get('doc_id')}:p{page}:para{para}"),
                doc_id=str(row.get("doc_id") or ""),
                page=page,
                paragraph=para,
                text=text,
                bbox=bbox,
                source=str(row.get("source") or row.get("text_source") or "embedded"),
                metadata={"ocr_confidence": row.get("ocr_confidence")},
            ))
        except Exception:
            continue
    return chunks


def _chunks_from_extracted(doc_id: str, extracted: Mapping[str, Any]) -> list[Chunk]:
    chunks: list[Chunk] = []
    for page in (extracted or {}).get("pages") or []:
        try:
            page_no = int(page.get("page_number") or 0)
            if page_no < 1:
                continue
            source = str(page.get("source") or "embedded")
            for idx, para in enumerate(page.get("paragraphs") or []):
                text = str(para.get("text") or "").strip()
                if not text:
                    continue
                chunks.append(Chunk(
                    chunk_id=f"{doc_id}:p{page_no}:para{idx}",
                    doc_id=doc_id,
                    page=page_no,
                    paragraph=idx,
                    text=text,
                    bbox=para.get("bbox"),
                    source=source,
                    metadata={"ocr_confidence": page.get("ocr_confidence")},
                ))
        except Exception:
            continue
    return chunks


def _persist_chunks(store, doc_id: str, case_uid: str,
                    extracted: Mapping[str, Any], chunks: list[Chunk],
                    doc: Mapping[str, Any] | None = None):
    if store is None:
        return
    try:
        if doc is not None:
            record = {
                "id": doc_id,
                "case_uid": case_uid or doc.get("case_uid") or "",
                "title": doc.get("title") or doc.get("filename") or doc_id,
                "path": doc.get("path") or "",
                "filename": doc.get("filename") or "",
                "sha256": doc.get("sha256") or "",
                "status": doc.get("status") or ("present" if doc.get("exists", True) else "missing"),
            }
            for key in ("module", "native_id", "kind", "issued",
                        "relative_path", "size", "pages", "format"):
                if doc.get(key) not in (None, ""):
                    record[key] = doc.get(key)
            store.upsert_source_document(record)
        for page in (extracted or {}).get("pages") or []:
            page_no = int(page.get("page_number") or 0)
            if page_no < 1:
                continue
            text = "\n".join(str(p.get("text") or "")
                             for p in (page.get("paragraphs") or []))
            store.save_document_page(
                doc_id, page_no, text=text,
                width=page.get("width"), height=page.get("height"),
                text_source=page.get("source") or "embedded",
                ocr_confidence=page.get("ocr_confidence"),
                case_uid=case_uid)
        if chunks:
            rows = []
            for chunk in chunks:
                rows.append({
                    "chunk_id": chunk.chunk_id,
                    "doc_id": chunk.doc_id,
                    "case_uid": case_uid,
                    "page_number": chunk.page,
                    "paragraph_index": chunk.paragraph,
                    "text": chunk.text,
                    "bbox": chunk.bbox,
                    "source": chunk.source,
                    "ocr_confidence": (chunk.metadata or {}).get("ocr_confidence"),
                })
            store.index_document_chunks(doc_id, rows, case_uid=case_uid)
    except Exception:
        # Persisting the cache is best-effort; chat still works with memory chunks.
        pass


def load_case_chunks(store, case_uid: str, documents: Iterable[Any],
                     selected_doc_ids: Optional[Iterable[str]] = None, *,
                     cache_dir: str | None = None,
                     include_missing: bool = False) -> list[Chunk]:
    """Load chunks strictly for ``selected_doc_ids`` within ``case_uid``.

    If chunks already exist in the local store they are reused; otherwise PDF
    text is extracted (cached by SHA-256 when ``cache_dir`` is supplied) and
    persisted into the store. Documents from another case, unselected
    documents and missing files are never included.
    """
    doc_map = _doc_map(documents)
    if selected_doc_ids is None:
        allowed = set(doc_map)
    else:
        allowed = {str(x) for x in selected_doc_ids}
    if not allowed:
        return []
    chunks: list[Chunk] = []
    extract_cache = None
    if cache_dir:
        try:
            from core.drafting.index import ExtractionCache
            extract_cache = ExtractionCache(cache_dir)
        except Exception:
            extract_cache = None
    for doc_id in sorted(allowed):
        doc = doc_map.get(doc_id)
        if not doc:
            continue
        doc_case = str(doc.get("case_uid") or "")
        if case_uid and doc_case and doc_case != str(case_uid):
            continue
        exists = doc.get("exists", True) is not False and doc.get("status") != "missing"
        if not exists and not include_missing:
            continue
        # 1. Reuse persisted chunks from the local SQLite index.
        if store is not None:
            try:
                rows = store.list_document_chunks(doc_id)
                if rows:
                    for chunk in _chunks_from_store_rows(rows):
                        if case_uid:
                            # Case scoping is enforced by the document map;
                            # store rows are keyed by doc_id.
                            pass
                        chunks.append(chunk)
                    continue
            except Exception:
                pass
        path = str(doc.get("path") or "")
        if not path or not exists:
            continue
        fmt = str(doc.get("format") or "").lower()
        extracted = None
        try:
            if fmt == "text" or path.lower().endswith((".txt", ".md")):
                with open(path, "r", encoding="utf-8", errors="replace") as handle:
                    text = handle.read()
                extracted = {
                    "page_count": 1,
                    "pages": [{
                        "page_number": 1, "width": 0, "height": 0,
                        "source": "embedded", "paragraphs": [
                            {"text": line.strip(), "bbox": None, "index": i}
                            for i, line in enumerate(text.splitlines())
                            if line.strip()
                        ],
                    }],
                }
            else:
                from core.drafting.index import extract_cached, extract_document
                if extract_cache is not None:
                    extracted = extract_cached(path, extract_cache)
                else:
                    extracted = extract_document(path)
        except Exception:
            extracted = None
        if not extracted:
            continue
        doc_chunks = _chunks_from_extracted(doc_id, extracted)
        _persist_chunks(store, doc_id, case_uid, extracted, doc_chunks, doc=doc)
        chunks.extend(doc_chunks)
    return chunks


def extract_marker_citations(answer_text: str) -> list[Citation]:
    """Parse model ``[[chunk:<id>|quote:<quote>]]`` markers into Citations."""
    citations: list[Citation] = []
    for match in MARKER_RE.finditer(answer_text or ""):
        chunk_id = match.group(1).strip()
        quote = re.sub(r"\s+", " ", match.group(2)).strip()
        if chunk_id:
            citations.append(Citation(chunk_id=chunk_id, quote=quote))
    return citations


def _citation_output(citation: Citation, doc_map: dict[str, dict]) -> dict:
    data = citation.to_dict()
    doc = doc_map.get(str(citation.doc_id) or "") or {}
    data["doc_title"] = doc.get("title") or doc.get("filename") or str(citation.doc_id or "")
    data["filename"] = doc.get("filename") or ""
    return data


def _audit_doc_meta(doc_ids: Iterable[str], doc_map: dict[str, dict]) -> list[dict]:
    out = []
    for doc_id in doc_ids:
        doc = doc_map.get(str(doc_id))
        if doc:
            out.append({
                "doc_id": str(doc_id),
                "sha256": doc.get("sha256") or "",
            })
    return out


def record_chat_audit(store, entry: Mapping[str, Any], *, case_uid: str = "",
                      draft_id: str | None = None, status: str = "",
                      request: Mapping[str, Any] | None = None,
                      response: Mapping[str, Any] | None = None,
                      purpose: str = "grounded_chat") -> dict:
    """Persist a Phase 0 audit entry through DraftStore (no secrets)."""
    if store is None:
        return {}
    raw_citations = entry.get("citations") or []
    chunk_ids = entry.get("chunk_ids") or []
    safe_draft_id = draft_id
    if safe_draft_id:
        try:
            if store.get_draft(safe_draft_id) is None:
                safe_draft_id = None
        except Exception:
            safe_draft_id = None
    payload = {
        "case_uid": case_uid,
        "draft_id": safe_draft_id,
        "provider": entry.get("provider") or "",
        "model": entry.get("model") or "",
        "purpose": purpose,
        "status": status,
        "request": dict(request or {
            "selection": entry.get("selection") or {},
            "document_ids": entry.get("document_ids") or [],
            "chunk_ids": chunk_ids,
        }),
        "response": dict(response or {}),
        "citations": raw_citations,
        "chunk_ids": chunk_ids,
        "duration_ms": entry.get("latency_ms"),
        "meta": {
            "audit_entry": dict(entry),
        },
    }
    try:
        return store.record_ai_audit(payload)
    except Exception:
        return {}


def has_matter_consent(store, case_uid: str, profile: ProviderProfile | None = None) -> bool:
    """True when an active per-matter cloud consent exists for this provider."""
    if store is None or not case_uid:
        return False
    try:
        rows = store.list_matter_consents(case_uid) or []
    except Exception:
        return False
    provider = (profile.kind if profile is not None else None)
    matching: dict[tuple[str, str], dict] = {}
    for row in rows:
        scope = str(row.get("scope") or "drafting_ai")
        if scope not in ("drafting_ai", "ai_chat"):
            continue
        row_provider = str(row.get("provider") or "cloud")
        if provider is not None and row_provider not in (provider, "cloud", "*", ""):
            continue
        key = (row_provider, scope)
        stamp = (str(row.get("created_at") or ""), str(row.get("granted_at") or ""),
                 str(row.get("revoked_at") or ""))
        prev = matching.get(key)
        if prev is None or stamp >= prev["_stamp"]:
            matching[key] = {**row, "_stamp": stamp}
    for row in matching.values():
        if row.get("granted") and not row.get("revoked_at"):
            return True
    return False


def grant_matter_consent(store, case_uid: str, profile: ProviderProfile | None = None,
                         note: str = "") -> dict:
    if store is None:
        return {}
    provider = profile.kind if profile is not None else "cloud"
    return store.record_matter_consent(
        case_uid, provider=provider, granted=True, scope="drafting_ai",
        note=note or "Cloud processing consent granted for drafting assistant",
        meta={"profile_id": profile.id if profile else "",
              "profile_kind": provider})


def revoke_matter_consent(store, case_uid: str,
                          profile: ProviderProfile | None = None) -> dict:
    if store is None:
        return {}
    provider = profile.kind if profile is not None else "cloud"
    return store.record_matter_consent(
        case_uid, provider=provider, granted=False, scope="drafting_ai",
        note="Cloud processing consent revoked by user")


# ---------------------------------------------------------------------------
# Grounded chat service
# ---------------------------------------------------------------------------

class GroundedChatService:
    """Ask questions grounded strictly in the case's selected source docs."""

    def __init__(self, profile_manager=None, store=None, *, case_uid: str = "",
                 draft_id: str | None = None, documents: Iterable[Any] = (),
                 cache_dir: str | None = None, session: Any = None,
                 transport: Any = None, sleep: Any = None):
        self.profile_manager = profile_manager
        self.store = store
        self.case_uid = str(case_uid or "")
        self.draft_id = draft_id
        self.documents = list(documents or [])
        self.doc_map = _doc_map(self.documents)
        self.cache_dir = cache_dir
        self.session = session
        self.transport = transport
        self.sleep = sleep

    def _resolve_profile(self, profile: ProviderProfile | str | None):
        if isinstance(profile, ProviderProfile):
            return profile
        if profile is not None and self.profile_manager is not None:
            return self.profile_manager.get(str(profile))
        if self.profile_manager is not None:
            return self.profile_manager.task_profile("chat") or self.profile_manager.active_profile()
        return None

    def _offline(self, profile: ProviderProfile) -> bool:
        if self.profile_manager is not None:
            try:
                if self.profile_manager.offline_mode():
                    return True
            except Exception:
                pass
        return bool(getattr(profile, "offline", False))

    def _finish(self, answer: ChatAnswer, profile: ProviderProfile | None,
                status: str, *, request: dict | None = None,
                response: dict | None = None) -> ChatAnswer:
        answer.status = status
        if profile is not None:
            answer.profile_id = profile.id
            answer.provider = profile.kind
            answer.model = answer.model or profile.model
        entry = make_audit_entry(
            provider=answer.provider, model=answer.model,
            profile_id=answer.profile_id,
            profile_name=profile.name if profile is not None else "",
            matter_id=self.case_uid, document_ids=request.get("doc_meta") if request else [],
            chunk_ids=answer.retrieved_chunk_ids,
            selection=request or {},
            citations=answer.citations,
            consent=answer.consent, user_action="grounded_chat",
            latency_ms=answer.latency_ms, tokens=answer.tokens,
            offline=answer.offline, error=answer.error or None,
            profile=profile,
        )
        answer.audit_entry = entry
        if self.store is not None:
            record_chat_audit(
                self.store, entry, case_uid=self.case_uid,
                draft_id=self.draft_id, status=status,
                request=request, response=response)
        return answer

    def ask(self, question: str, *, profile: ProviderProfile | str | None = None,
            selected_doc_ids: Optional[Iterable[str]] = None,
            chunks: Optional[Iterable[Chunk]] = None,
            consent: bool | None = None,
            stream_callback: Optional[Callable[[str], None]] = None,
            session: Any = None, transport: Any = None, sleep: Any = None,
            max_chars: int | None = None) -> ChatAnswer:
        question = str(question or "").strip()
        resolved_profile = self._resolve_profile(profile)
        selected_ids = (sorted({str(x) for x in selected_doc_ids})
                        if selected_doc_ids is not None else [])
        answer = ChatAnswer(
            question=question,
            selected_doc_ids=selected_ids,
            local=bool(resolved_profile is not None and is_local_profile(resolved_profile)),
        )
        if resolved_profile is None:
            answer.answer_text = "No AI provider profile is configured. Open Settings to add one."
            answer.error = "no_profile"
            return self._finish(answer, None, "error")

        profile_obj = resolved_profile
        answer.profile_id = profile_obj.id
        answer.provider = profile_obj.kind
        answer.model = profile_obj.model
        answer.local = is_local_profile(profile_obj)
        offline = self._offline(profile_obj)
        answer.offline = offline

        if offline and not answer.local:
            answer.answer_text = (
                "Offline mode is on: remote provider calls are disabled. "
                "Choose a local model (Ollama / local OpenAI-compatible) or "
                "turn off offline mode in AI Settings.")
            answer.error = "offline_refused"
            return self._finish(answer, profile_obj, "offline_refused")

        # Remote providers need explicit per-matter consent before any call.
        if not answer.local:
            if consent is None:
                consent = has_matter_consent(self.store, self.case_uid, profile_obj)
            if not consent:
                answer.answer_text = (
                    "Cloud processing consent is required for this matter before "
                    "sending document text to a remote provider.")
                answer.error = "consent_required"
                return self._finish(answer, profile_obj, "consent_required")
            answer.consent = True

        if not question:
            answer.answer_text = "Enter a question about the selected documents."
            answer.error = "empty_question"
            return self._finish(answer, profile_obj, "error")

        doc_meta = _audit_doc_meta(selected_ids, self.doc_map)
        request_meta = {
            "query": question,
            "selected_doc_ids": selected_ids,
            "doc_meta": doc_meta,
            "strategy": "selected_docs_keyword",
        }

        if chunks is None:
            loaded = load_case_chunks(
                self.store, self.case_uid, self.documents, selected_ids,
                cache_dir=self.cache_dir)
        else:
            loaded = list(chunks)
            allowed = set(selected_ids)
            loaded = [c for c in loaded if c.doc_id in allowed]
        if not loaded:
            answer.answer_text = REFUSAL_TEXT
            request_meta["chunk_ids"] = []
            return self._finish(answer, profile_obj, "not_found", request=request_meta)

        if max_chars is None:
            try:
                max_chars = max(4000, min(24000, int(profile_obj.context_limit or 8192) * 3))
            except (TypeError, ValueError):
                max_chars = 12000
        req = build_grounded_request(
            profile_obj, question, loaded,
            selected_doc_ids=selected_ids, max_chars=max_chars)
        selected_chunks = list(req.chunks or [])
        answer.retrieved_chunk_ids = [c.chunk_id for c in selected_chunks]
        request_meta["chunk_ids"] = list(answer.retrieved_chunk_ids)
        request_meta["returned_count"] = len(selected_chunks)
        if not selected_chunks:
            answer.answer_text = REFUSAL_TEXT
            return self._finish(answer, profile_obj, "not_found", request=request_meta)

        try:
            response = provider_chat(
                profile_obj, req.messages,
                session=session if session is not None else self.session,
                transport=transport if transport is not None else self.transport,
                stream_callback=stream_callback,
                offline=offline,
                sleep=sleep if sleep is not None else self.sleep)
        except OfflineModeError as exc:
            answer.answer_text = str(exc)
            answer.error = "offline_refused"
            return self._finish(answer, profile_obj, "offline_refused", request=request_meta)
        except ProviderError as exc:
            answer.error = redact_secret_text(str(exc), [profile_obj.api_key])
            answer.answer_text = f"Provider error: {answer.error}"
            return self._finish(answer, profile_obj, "error", request=request_meta)
        except Exception as exc:  # noqa: BLE001 - shown safely in UI
            answer.error = redact_secret_text(str(exc), [profile_obj.api_key])
            answer.answer_text = f"Provider error: {answer.error}"
            return self._finish(answer, profile_obj, "error", request=request_meta)

        raw_text = str(response.text or "")
        answer.raw_text = raw_text
        answer.model = response.model or profile_obj.model
        answer.latency_ms = float(getattr(response, "latency_ms", 0.0) or 0.0)
        answer.tokens = dict(getattr(response, "usage", {}) or {})
        raw_citations = extract_marker_citations(raw_text)
        validation = validate_grounded_answer(raw_text, raw_citations, selected_chunks)
        answer.validation = validation.to_dict()
        answer.rejected_citations = list(validation.rejected)
        answer.unsupported_claims = list(validation.unsupported_claims)
        answer.conflicts = list(validation.conflicts)
        answer.unaddressed_conflicts = list(validation.unaddressed_conflicts)
        response_meta = {"raw_text": raw_text, "answer_text": ""}

        if is_refusal(raw_text) or validation.is_refusal:
            answer.answer_text = REFUSAL_TEXT
            response_meta["answer_text"] = answer.answer_text
            return self._finish(answer, profile_obj, "not_found",
                                request=request_meta, response=response_meta)

        accepted = list(validation.accepted)
        if not accepted:
            answer.answer_text = REFUSAL_TEXT
            response_meta["answer_text"] = answer.answer_text
            return self._finish(answer, profile_obj, "not_found",
                                request=request_meta, response=response_meta)

        cleaned = strip_unsupported_claims(raw_text, accepted, selected_chunks)
        if not cleaned or cleaned == REFUSAL_TEXT:
            answer.answer_text = REFUSAL_TEXT
            response_meta["answer_text"] = answer.answer_text
            return self._finish(answer, profile_obj, "not_found",
                                request=request_meta, response=response_meta)
        answer.answer_text = cleaned
        answer.citations = [_citation_output(c, self.doc_map) for c in accepted]
        response_meta["answer_text"] = cleaned
        response_meta["citations"] = list(answer.citations)
        status = "conflict" if validation.unaddressed_conflicts else "answered"
        return self._finish(answer, profile_obj, status,
                            request=request_meta, response=response_meta)


def ask_grounded(question: str, profile: ProviderProfile,
                 chunks: Iterable[Chunk], selected_doc_ids: Iterable[str],
                 *, store=None, case_uid: str = "", draft_id: str | None = None,
                 documents: Iterable[Any] = (), consent: bool | None = None,
                 session: Any = None, transport: Any = None,
                 stream_callback: Optional[Callable[[str], None]] = None,
                 max_chars: int | None = None,
                 profile_manager=None) -> ChatAnswer:
    """Convenience wrapper constructing a :class:`GroundedChatService`."""
    service = GroundedChatService(
        profile_manager=profile_manager, store=store, case_uid=case_uid,
        draft_id=draft_id, documents=documents, session=session,
        transport=transport)
    return service.ask(
        question, profile=profile, selected_doc_ids=selected_doc_ids,
        chunks=chunks, consent=consent, stream_callback=stream_callback,
        max_chars=max_chars)
