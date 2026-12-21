"""F-131 Phase 4 — grounded chat service, scoping, citations, consent, audit."""

from __future__ import annotations

import json

import pytest

from core.drafting.ai.chat import (
    GroundedChatService,
    extract_marker_citations,
    grant_matter_consent,
    has_matter_consent,
    load_case_chunks,
    revoke_matter_consent,
)
from core.drafting.ai.grounding import REFUSAL_TEXT, Chunk
from core.drafting.ai.providers import ProviderProfile
from core.drafting.store import DraftStore

SECRET = "test-secret-key-do-not-leak-789"
CASE = "it:AABCP1234F:01:AY_2025_26"


class FakeResponse:
    def __init__(self, status_code=200, json_data=None):
        self.status_code = status_code
        self._json_data = json_data
        self.text = json.dumps(json_data or {})

    def json(self):
        return self._json_data

    def close(self):
        pass


class FakeTransport:
    def __init__(self, content="", *, kind="openai", status=200, body=None):
        self.content = content
        self.kind = kind
        self.status = status
        self.body = body
        self.calls = []

    def __call__(self, method, url, **kwargs):
        self.calls.append({"method": method, "url": url, "body": kwargs.get("json")})
        if self.body is not None:
            return FakeResponse(self.status, self.body)
        if self.kind == "ollama":
            return FakeResponse(200, {
                "model": "sample-local-model",
                "message": {"content": self.content},
                "done": True,
                "prompt_eval_count": 12, "eval_count": 5,
            })
        return FakeResponse(200, {
            "model": "sample-model",
            "choices": [{"message": {"content": self.content},
                         "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 5,
                      "total_tokens": 17},
        })


class FakeManager:
    def __init__(self, profile, offline=False):
        self.profile = profile
        self.offline = offline

    def task_profile(self, task="chat"):
        return self.profile

    def active_profile(self):
        return self.profile

    def get(self, profile_id):
        return self.profile if profile_id == self.profile.id else None

    def offline_mode(self):
        return self.offline


def _docs(tmp_path):
    doc1 = tmp_path / "doc1.txt"
    doc1.write_text(
        "Order dated: 01-Oct-2026\n"
        "Demand: 125000\n"
        "The order raised a demand of 125000 for Sample Client.\n",
        encoding="utf-8")
    doc2 = tmp_path / "doc2.txt"
    doc2.write_text(
        "Demand: 150000\n"
        "The appeal order confirmed a demand of 150000.\n",
        encoding="utf-8")
    doc3 = tmp_path / "doc3.txt"
    doc3.write_text("UNSELECTED SECRET TEXT Demand: 999999\n", encoding="utf-8")
    doc4 = tmp_path / "doc4.txt"
    doc4.write_text("OTHER MATTER SECRET TEXT\n", encoding="utf-8")
    return [
        {"id": "doc-1", "case_uid": CASE, "path": str(doc1), "exists": True,
         "format": "text", "filename": "doc1.txt", "title": "Notice note",
         "sha256": "aa" * 32},
        {"id": "doc-2", "case_uid": CASE, "path": str(doc2), "exists": True,
         "format": "text", "filename": "doc2.txt", "title": "Appeal note",
         "sha256": "bb" * 32},
        {"id": "doc-3", "case_uid": CASE, "path": str(doc3), "exists": True,
         "format": "text", "filename": "doc3.txt", "title": "Unselected",
         "sha256": "cc" * 32},
        {"id": "doc-4", "case_uid": "it:OTHER", "path": str(doc4),
         "exists": True, "format": "text", "filename": "doc4.txt",
         "title": "Other matter", "sha256": "dd" * 32},
    ]


def _local_profile(**overrides):
    defaults = dict(
        id="local-openai", name="Local OpenAI-compatible",
        kind="openai_compatible", base_url="http://127.0.0.1:8080/v1",
        model="sample-model", api_key=SECRET, timeout=5, retries=0)
    defaults.update(overrides)
    return ProviderProfile(**defaults)


def _remote_profile(**overrides):
    defaults = dict(
        id="remote-openai", name="Remote OpenAI", kind="openai",
        base_url="https://api.example.invalid/v1", model="sample-model",
        api_key=SECRET, timeout=5, retries=0)
    defaults.update(overrides)
    return ProviderProfile(**defaults)


def test_load_case_chunks_scoping_persistence_and_case_isolation(tmp_path):
    store = DraftStore(tmp_path / "drafting.db")
    try:
        docs = _docs(tmp_path)
        chunks = load_case_chunks(store, CASE, docs, {"doc-1"})
        assert chunks
        assert all(c.doc_id == "doc-1" for c in chunks)
        assert [c.chunk_id for c in chunks] == [
            "doc-1:p1:para0", "doc-1:p1:para1", "doc-1:p1:para2"]
        assert "UNSELECTED" not in " ".join(c.text for c in chunks)
        # Persisted chunks are reused on the next call.
        stored = store.list_document_chunks("doc-1")
        assert len(stored) == 3
        again = load_case_chunks(store, CASE, docs, {"doc-1"})
        assert [c.chunk_id for c in again] == [c.chunk_id for c in chunks]

        both = load_case_chunks(store, CASE, docs, {"doc-1", "doc-2"})
        assert {c.doc_id for c in both} == {"doc-1", "doc-2"}
        # Unselected doc and another-case doc are never loaded.
        scoped = load_case_chunks(store, CASE, docs,
                                  {"doc-1", "doc-3", "doc-4"})
        assert {c.doc_id for c in scoped} == {"doc-1", "doc-3"}
        assert load_case_chunks(store, CASE, docs, set()) == []
        # Missing file skipped without crashing.
        missing = dict(docs[0], id="doc-missing",
                       path=str(tmp_path / "nope.txt"), exists=False,
                       status="missing")
        assert load_case_chunks(store, CASE, [missing], {"doc-missing"}) == []
    finally:
        store.close()


def test_answer_with_valid_citation_source_anchors_and_audit(tmp_path):
    store = DraftStore(tmp_path / "drafting.db")
    try:
        docs = _docs(tmp_path)
        profile = _local_profile()
        draft = store.create_draft(CASE, "it", "Audit Draft")
        answer_text = (
            "The order raised a demand of 125000 for Sample Client "
            "[[chunk:doc-1:p1:para2|quote:demand of 125000 for Sample Client]].")
        transport = FakeTransport(answer_text)
        service = GroundedChatService(
            profile_manager=FakeManager(profile), store=store, case_uid=CASE,
            draft_id=draft["id"], documents=docs, transport=transport)
        answer = service.ask(
            "What demand was raised?", profile=profile,
            selected_doc_ids={"doc-1"})
        assert answer.status == "answered" and answer.ok
        assert answer.answer_text.startswith("The order raised a demand")
        assert "[[chunk:" not in answer.answer_text
        assert len(answer.citations) == 1
        cit = answer.citations[0]
        assert cit["doc_id"] == "doc-1" and cit["page"] == 1
        assert cit["paragraph"] == 2
        assert cit["quote"] == "demand of 125000 for Sample Client"
        assert cit["doc_title"] == "Notice note"
        assert answer.selected_doc_ids == ["doc-1"]
        assert answer.retrieved_chunk_ids
        assert all(cid.startswith("doc-1:") for cid in answer.retrieved_chunk_ids)
        assert answer.tokens.get("prompt_tokens") == 12
        # Prompt contains selected chunk text only, never unselected or other case.
        body = json.dumps(transport.calls[0]["body"])
        assert "demand of 125000" in body
        assert "UNSELECTED SECRET" not in body
        assert "OTHER MATTER SECRET" not in body
        # Audit persisted without API key.
        rows = store.list_ai_audit(case_uid=CASE, draft_id=draft["id"])
        assert len(rows) == 1
        row = rows[0]
        assert row["provider"] == "openai_compatible"
        assert row["model"] == "sample-model"
        assert row["chunk_ids"] and all(x.startswith("doc-1:")
                                        for x in row["chunk_ids"])
        assert row["citations"] and row["citations"][0]["page"] == 1
        entry = row["meta"]["audit_entry"]
        assert entry["consent"] is False and entry["offline"] is False
        assert "doc-1" in entry["document_ids"]
        assert SECRET not in json.dumps(rows)
        assert answer.audit_entry.get("provider") == "openai_compatible"
    finally:
        store.close()


def test_refusal_fabricated_and_wrong_document_citations(tmp_path):
    store = DraftStore(tmp_path / "drafting.db")
    try:
        docs = _docs(tmp_path)
        profile = _local_profile()
        # Model refusal.
        t_refuse = FakeTransport(REFUSAL_TEXT)
        svc = GroundedChatService(FakeManager(profile), store, case_uid=CASE,
                                  documents=docs, transport=t_refuse)
        ans = svc.ask("What is the penalty?", profile=profile,
                      selected_doc_ids={"doc-1"})
        assert ans.status == "not_found" and ans.answer_text == REFUSAL_TEXT
        assert ans.citations == [] and ans.is_refusal

        # Model cites an unselected document chunk id -> rejected -> refusal.
        t_unselected = FakeTransport(
            "Demand: 999999 [[chunk:doc-3:p1:para0|quote:UNSELECTED SECRET TEXT]].")
        svc2 = GroundedChatService(FakeManager(profile), store, case_uid=CASE,
                                   documents=docs, transport=t_unselected)
        ans2 = svc2.ask("What is the demand?", profile=profile,
                        selected_doc_ids={"doc-1"})
        assert ans2.status == "not_found" and ans2.answer_text == REFUSAL_TEXT
        assert ans2.rejected_citations
        assert any(r.get("reason") == "unknown_chunk_id"
                   for r in ans2.rejected_citations)

        # Fabricated quote for a real chunk -> rejected -> refusal.
        t_bad_quote = FakeTransport(
            "Demand was 125000 [[chunk:doc-1:p1:para1|quote:not in document]].")
        svc3 = GroundedChatService(FakeManager(profile), store, case_uid=CASE,
                                   documents=docs, transport=t_bad_quote)
        ans3 = svc3.ask("What is the demand?", profile=profile,
                        selected_doc_ids={"doc-1"})
        assert ans3.status == "not_found"
        assert ans3.rejected_citations
        assert any(r.get("reason") == "quote_not_found"
                   for r in ans3.rejected_citations)

        # Valid citation but fabricated number in claim -> unsupported stripped.
        t_fake_claim = FakeTransport(
            "The demand was 125000 but penalty was 777777 "
            "[[chunk:doc-1:p1:para1|quote:Demand: 125000]].")
        svc4 = GroundedChatService(FakeManager(profile), store, case_uid=CASE,
                                   documents=docs, transport=t_fake_claim)
        ans4 = svc4.ask("What is the demand?", profile=profile,
                        selected_doc_ids={"doc-1"})
        assert ans4.status == "not_found"
        assert ans4.unsupported_claims or ans4.validation.get("reasons")

        # No selected docs -> refusal without any HTTP call.
        t_empty = FakeTransport("should not be called")
        svc5 = GroundedChatService(FakeManager(profile), store, case_uid=CASE,
                                   documents=docs, transport=t_empty)
        ans5 = svc5.ask("Any question", profile=profile,
                        selected_doc_ids=set())
        assert ans5.status == "not_found" and ans5.answer_text == REFUSAL_TEXT
        assert t_empty.calls == []
    finally:
        store.close()


def test_conflict_surfacing_between_documents(tmp_path):
    store = DraftStore(tmp_path / "drafting.db")
    try:
        docs = _docs(tmp_path)
        profile = _local_profile()
        transport = FakeTransport(
            "Demand: 125000 [[chunk:doc-1:p1:para1|quote:Demand: 125000]].")
        svc = GroundedChatService(FakeManager(profile), store, case_uid=CASE,
                                  documents=docs, transport=transport)
        ans = svc.ask("What is the demand?", profile=profile,
                      selected_doc_ids={"doc-1", "doc-2"})
        assert ans.status == "conflict"
        assert ans.ok
        assert ans.unaddressed_conflicts
        assert ans.conflicts
        assert "125000" in ans.answer_text
        assert len(ans.citations) == 1
    finally:
        store.close()


def test_remote_consent_offline_local_and_error_redaction(tmp_path):
    store = DraftStore(tmp_path / "drafting.db")
    try:
        docs = _docs(tmp_path)
        remote = _remote_profile()
        good_text = (
            "Demand: 125000 [[chunk:doc-1:p1:para1|quote:Demand: 125000]].")
        transport = FakeTransport(good_text)
        manager = FakeManager(remote)
        svc = GroundedChatService(manager, store, case_uid=CASE,
                                  documents=docs, transport=transport)
        # Remote without consent: refused before any HTTP call.
        ans = svc.ask("What is the demand?", profile=remote,
                      selected_doc_ids={"doc-1"})
        assert ans.status == "consent_required" and ans.error == "consent_required"
        assert transport.calls == []
        # Grant consent -> call allowed and recorded.
        grant_matter_consent(store, CASE, remote)
        assert has_matter_consent(store, CASE, remote) is True
        ans2 = svc.ask("What is the demand?", profile=remote,
                       selected_doc_ids={"doc-1"})
        assert ans2.status == "answered" and ans2.consent is True
        assert len(transport.calls) == 1
        # Revoke -> blocked again.
        revoke_matter_consent(store, CASE, remote)
        assert has_matter_consent(store, CASE, remote) is False
        ans3 = svc.ask("What is the demand?", profile=remote,
                       selected_doc_ids={"doc-1"})
        assert ans3.status == "consent_required"
        assert len(transport.calls) == 1

        # Offline mode hard-blocks remote calls even with consent=True.
        manager.offline = True
        ans4 = svc.ask("What is the demand?", profile=remote,
                       selected_doc_ids={"doc-1"}, consent=True)
        assert ans4.status == "offline_refused"
        assert len(transport.calls) == 1
        # Local Ollama still works in offline mode.
        local = ProviderProfile(
            id="local-ollama", name="Local Ollama", kind="ollama",
            base_url="http://127.0.0.1:11434", model="sample-local-model",
            timeout=5, retries=0)
        local_transport = FakeTransport(
            "Demand: 125000 [[chunk:doc-1:p1:para1|quote:Demand: 125000]].",
            kind="ollama")
        local_svc = GroundedChatService(
            FakeManager(local, offline=True), store, case_uid=CASE,
            documents=docs, transport=local_transport)
        ans5 = local_svc.ask("What is the demand?", profile=local,
                             selected_doc_ids={"doc-1"})
        assert ans5.status == "answered"
        assert len(local_transport.calls) == 1

        # Provider error redacts the API key and records an audit row.
        def boom(method, url, **kwargs):
            raise RuntimeError("provider failure with key " + SECRET)

        err_svc = GroundedChatService(
            FakeManager(remote), store, case_uid=CASE, documents=docs,
            transport=boom)
        ans6 = err_svc.ask("What is the demand?", profile=remote,
                           selected_doc_ids={"doc-1"}, consent=True)
        assert ans6.status == "error"
        assert SECRET not in ans6.error and SECRET not in ans6.answer_text
        rows = store.list_ai_audit(case_uid=CASE)
        assert rows and SECRET not in json.dumps(rows)
        assert any(r["status"] == "error" for r in rows)
        assert any(r["status"] == "consent_required" for r in rows)
    finally:
        store.close()


def test_marker_parser_and_no_profile_handling(tmp_path):
    markers = extract_marker_citations(
        "A [[chunk:c1|quote:hello world]] and "
        "[[chunk:c2|quote:second]].")
    assert [c.chunk_id for c in markers] == ["c1", "c2"]
    assert markers[0].quote == "hello world"
    store = DraftStore(tmp_path / "drafting.db")
    try:
        svc = GroundedChatService(None, store, case_uid=CASE, documents=[])
        ans = svc.ask("Question", profile=None)
        assert ans.status == "error" and ans.error == "no_profile"
        assert "No AI provider profile" in ans.answer_text
    finally:
        store.close()
