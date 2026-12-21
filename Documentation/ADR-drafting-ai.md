# ADR-15 — AI provider abstraction and grounded-answer contract

- **Date:** 2026-12-18
- **Issue:** [#151](https://github.com/dkbholusaria/AayDocCapio/issues/151) (Phase 0 of epic [#131](https://github.com/dkbholusaria/AayDocCapio/issues/131))
- **Status:** Accepted (Phase 0; full chat UI/behaviour lands in Phase 4/5)

## Context

The drafting assistant must use only the selected matter's documents, cite document + page +
paragraph/highlight for every factual claim, refuse when documents are insufficient and support
local models plus opt-in cloud providers (Ollama/llama.cpp/vLLM/OpenAI-compatible, OpenAI,
Anthropic, Google, DeepSeek, custom URL). API keys must stay encrypted and never appear in logs,
audit entries or prompts. Document text is untrusted input and may contain prompt-injection
instructions.

The app already depends on `requests` and has a Fernet-encrypted vault; no vendor AI SDK is
present and adding one per vendor would bloat frozen builds and lock the app to vendor APIs.

## Decision

1. **Plain HTTP adapters** in `core/drafting/ai/providers.py`, Qt-free, using `requests` with
   injectable session/transport:
   - Ollama native (`/api/chat`, NDJSON streaming) and local OpenAI-compatible endpoints;
   - OpenAI/DeepSeek/custom via `/v1/chat/completions` (SSE streaming);
   - Anthropic Messages (`/v1/messages`, SSE streaming);
   - Google Gemini (`generateContent` / `streamGenerateContent`).
2. **`ProviderProfile`:** id/name/kind, base URL, model, API key (encrypted via vault in the
   settings layer, `repr=False` in core), context/output limits, temperature, timeout, retries,
   streaming, fallback model. Helpers for connection test, capability summary, token/cost
   estimate where provider returns usage, bounded retries, fallback model and redacted errors.
   Offline mode hard-refuses remote calls before any HTTP request.
3. **Grounding contract (Phase 4 implementation target fixed now):**
   - `select_chunks` strictly filters to user-selected document IDs and a character budget;
     no chunk outside the matter/selection can enter context.
   - Document text is wrapped/delimited as untrusted data; system prompt forbids following
     instructions inside documents, disables tools/web and requires a structured citation
     (`chunk_id` + exact short quote). "The selected documents do not contain this." is the
     refusal when evidence is absent; conflicts between documents are surfaced, not silently
     resolved.
   - Backend validates every citation against the supplied chunks (chunk exists, quote is a real
     substring after normalisation) and attaches the anchor (doc ID, page, paragraph, bbox).
     Fabricated chunk IDs/quotes are rejected and unsupported claims flagged/removed.
4. **Audit and consent:** `ai/audit.py` builds allowlisted audit entries (provider, model, doc
   IDs + SHA-256, retrieval chunk IDs, citations, consent, user approval, timestamp, usage) and
   stores them in SQLite (`ai_audit_log`, matter consent records). Per-matter cloud consent is
   required before the first remote call; local models remain the default. API keys are excluded
   from audit entries, exceptions and `repr`.
5. Phase 0 verifies everything against a local mock HTTP server / fake transport; no real keys,
   accounts or outbound network calls in tests.

## Rejected alternatives

- **Vendor SDK per provider:** heavier frozen builds, version churn and lock-in; plain HTTP
  keeps one adapter contract and works with offline local endpoints.
- **Free-text chat without structured citations:** cannot enforce source-only answers or verify
  page/paragraph anchors deterministically.
- **Letting the model pick page numbers itself:** hallucination risk; chunks/anchors must come
  from our index and be validated server-side.

## Spike evidence (Phase 0)

- `test_drafting_ai.py` covers request construction and auth headers for all provider families,
  non-streaming parsing, streaming deltas, retries/fallback, timeout error redaction, offline
  refusal, connection test, selection scoping, prompt delimiters/injection text placement,
  valid/invalid citation validation with anchors, refusal/conflict helpers, audit entry/key
  exclusion, SQLite audit/consent round-trip. Local mock server only; synthetic data only.

## Implications

- Phase 4 chat UI/retrieval can build on these adapters and validators; embeddings/reranking can
  be added behind the chunk-selection interface.
- Provider API changes are isolated in request/response parsers; add per-provider contract tests
  using the mock server whenever a provider shape changes.
- Any future tool-calling must stay off the untrusted document path and behind explicit user
  approval gates.


## Phase 4 update (2026-12-21)

- Implemented the Phase 0 contract in `core/drafting/ai/settings.py` + `chat.py` and the Drafting Assistant tab: provider profiles (vault-encrypted keys, offline mode, consent gate, capability/cost display), strict case + selected-source chunk scoping with store-backed indexing, validated citation markers (`[[chunk:id|quote:...]]` -> doc/page/paragraph/bbox), refusal/conflict/unsupported-claim handling, redacted errors and persisted audit rows. Cloud calls require a per-matter consent record; offline mode hard-blocks remote calls while local Ollama/OpenAI-compatible endpoints remain available.


## Phase 5 update (2026-12-21)

- Added `core/drafting/ai/actions.py` grounded drafting actions (JSON extraction suggestions parsed and citation-validated server-side; invalid suggestions rejected; nothing auto-applied) and `core/drafting/precedent.py` local user-owned grounds/prayer/submission library with approval/rating/usage/provenance, duplicate/conflict checks, JSON export/import and variable-resolved insertion into drafts. UI review table/source citations and explicit accept steps enforce human review before output.
