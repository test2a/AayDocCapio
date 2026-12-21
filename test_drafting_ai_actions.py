"""F-131 Phase 5 — grounded AI drafting actions and consistency checks."""

from __future__ import annotations

import json

import pytest

from core.drafting.ai.actions import (
    DraftingActionsService,
    _extract_draft_chunks,
    consistency_report,
)
from core.drafting.ai.chat import grant_matter_consent, load_case_chunks
from core.drafting.ai.providers import ProviderProfile
from core.drafting.document import Block, DraftDocument, Section
from core.drafting.store import DraftStore

SECRET = "test-secret-key-do-not-leak-555"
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
    def __init__(self, content):
        self.content = content
        self.calls = []

    def __call__(self, method, url, **kwargs):
        self.calls.append({"url": url, "body": kwargs.get("json")})
        return FakeResponse(200, {
            "model": "sample-model",
            "choices": [{"message": {"content": self.content},
                         "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 20, "completion_tokens": 10,
                      "total_tokens": 30},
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
        "The order raised a demand of 125000 for Sample Client.\n", encoding="utf-8")
    doc2 = tmp_path / "doc2.txt"
    doc2.write_text(
        "Demand: 150000\n"
        "Appeal order dated: 02-Oct-2026\n", encoding="utf-8")
    doc3 = tmp_path / "doc3.txt"
    doc3.write_text("UNSELECTED SECRET TEXT\n", encoding="utf-8")
    return [
        {"id": "doc-1", "case_uid": CASE, "path": str(doc1), "exists": True,
         "format": "text", "filename": "doc1.txt", "title": "Notice note",
         "sha256": "aa" * 32},
        {"id": "doc-2", "case_uid": CASE, "path": str(doc2), "exists": True,
         "format": "text", "filename": "doc2.txt", "title": "Appeal note",
         "sha256": "bb" * 32},
        {"id": "doc-3", "case_uid": CASE, "path": str(doc3), "exists": True,
         "format": "text", "filename": "doc3.txt", "title": "Unselected note",
         "sha256": "cc" * 32},
    ]


def _profile(**overrides):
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


def _doc():
    return DraftDocument(title="Sample Draft", sections=[
        Section(title="Case Details", blocks=[], meta={"section_key": "case_details"}),
        Section(title="Facts", blocks=[
            Block.paragraph("Sample Client received a notice dated 01-Oct-2026."),
            Block.paragraph("The notice proposed a demand of 125000."),
        ], meta={"section_key": "facts", "included": True}),
        Section(title="Grounds of Appeal", blocks=[
            Block.numbered("The notice is without jurisdiction."),
        ], meta={"section_key": "grounds", "included": True}),
        Section(title="Submissions", blocks=[
            Block.paragraph("No opportunity of hearing was given."),
        ], meta={"section_key": "submissions", "included": True}),
    ])


def test_fill_case_details_proposals_citations_and_rejections(tmp_path):
    store = DraftStore(tmp_path / "drafting.db")
    try:
        docs = _docs(tmp_path)
        profile = _profile()
        draft = store.create_draft(CASE, "it", "AI Draft")
        response = json.dumps({
            "fields": [
                {"key": "order_date", "value": "01-Oct-2026",
                 "chunk_id": "doc-1:p1:para0",
                 "quote": "Order dated: 01-Oct-2026"},
                {"key": "demand_amount", "value": "125000",
                 "chunk_id": "doc-1:p1:para1", "quote": "Demand: 125000"},
                {"key": "client_name", "value": "Sample Client",
                 "chunk_id": "doc-1:p1:para2",
                 "quote": "demand of 125000 for Sample Client"},
                {"key": "pan", "value": "AABCP1234F",
                 "chunk_id": "doc-1:p1:para0", "quote": "fabricated quote"},
            ]})
        transport = FakeTransport(response)
        service = DraftingActionsService(
            FakeManager(profile), store, case_uid=CASE, draft_id=draft["id"],
            documents=docs, transport=transport)
        fields = [
            {"key": "order_date", "label": "Order date"},
            {"key": "demand_amount", "label": "Demand"},
            {"key": "client_name", "label": "Client"},
            {"key": "pan", "label": "PAN"},
        ]
        result = service.fill_case_details(
            fields, profile=profile, selected_doc_ids={"doc-1"})
        assert result.status == "ok" and result.ok
        assert len(result.items) == 3
        by_key = {i["key"]: i for i in result.items}
        assert by_key["order_date"]["value"] == "01-Oct-2026"
        assert by_key["order_date"]["page"] == 1
        assert by_key["order_date"]["paragraph"] == 0
        assert by_key["order_date"]["doc_title"] == "Notice note"
        assert by_key["order_date"]["quote"] == "Order dated: 01-Oct-2026"
        assert by_key["demand_amount"]["value"] == "125000"
        assert len(result.rejected) == 1
        assert result.rejected[0]["key"] == "pan"
        assert result.rejected[0]["reason"] == "quote_not_found"
        assert len(result.citations) == 3
        # Prompt contains selected doc text only, not unselected.
        body = json.dumps(transport.calls[0]["body"])
        assert "Order dated: 01-Oct-2026" in body
        assert "UNSELECTED SECRET" not in body
        rows = store.list_ai_audit(case_uid=CASE, draft_id=draft["id"])
        assert len(rows) == 1 and rows[0]["purpose"] == "fill_case_details"
        assert rows[0]["status"] == "ok"
        assert SECRET not in json.dumps(rows)

        # Invalid JSON -> error status, no crash.
        bad = FakeTransport("not json at all")
        service2 = DraftingActionsService(
            FakeManager(profile), store, case_uid=CASE, documents=docs,
            transport=bad)
        result2 = service2.fill_case_details(fields, profile=profile,
                                             selected_doc_ids={"doc-1"})
        assert result2.status == "error" and result2.error == "invalid_json"

        # No valid proposals -> not_found refusal.
        empty = FakeTransport(json.dumps({"fields": []}))
        service3 = DraftingActionsService(
            FakeManager(profile), store, case_uid=CASE, documents=docs,
            transport=empty)
        result3 = service3.fill_case_details(fields, profile=profile,
                                             selected_doc_ids={"doc-1"})
        assert result3.status == "not_found" and result3.text
    finally:
        store.close()


def test_write_synopsis_from_draft_sections_with_citations(tmp_path):
    store = DraftStore(tmp_path / "drafting.db")
    try:
        profile = _profile()
        doc = _doc()
        draft_chunks = _extract_draft_chunks(doc)
        assert draft_chunks
        chunk0 = draft_chunks[0]
        quote = chunk0.text[:30]
        answer = (f"Synopsis: Sample Client received notice dated 01-Oct-2026. "
                  f"[[chunk:{chunk0.chunk_id}|quote:{quote}]]")
        transport = FakeTransport(answer)
        service = DraftingActionsService(
            FakeManager(profile), store, case_uid=CASE, documents=[],
            transport=transport)
        result = service.write_synopsis(doc, profile=profile)
        assert result.status == "ok"
        assert "Sample Client received notice" in result.text
        assert result.citations
        assert result.citations[0]["doc_id"] == "draft_sections"
        assert result.citations[0]["page"] == 1
        # No citations -> refusal.
        t2 = FakeTransport("Synopsis without any citation.")
        service2 = DraftingActionsService(
            FakeManager(profile), store, case_uid=CASE, documents=[],
            transport=t2)
        result2 = service2.write_synopsis(doc, profile=profile)
        assert result2.status == "not_found"
        # Document without selected sections -> no chunks -> refusal/no call.
        empty_doc = DraftDocument(title="Empty", sections=[])
        t3 = FakeTransport(answer)
        service3 = DraftingActionsService(
            FakeManager(profile), store, case_uid=CASE, documents=[],
            transport=t3)
        result3 = service3.write_synopsis(empty_doc, profile=profile)
        assert result3.status == "not_found" and t3.calls == []
    finally:
        store.close()


def test_suggest_grounds_with_library_and_citations(tmp_path):
    store = DraftStore(tmp_path / "drafting.db")
    try:
        docs = _docs(tmp_path)
        profile = _profile()
        library_items = [
            {"id": "prec-1", "kind": "ground", "title": "Jurisdiction ground",
             "text": "The notice dated {{order_date}} is without jurisdiction."},
            {"id": "prec-2", "kind": "ground", "title": "Limitation ground",
             "text": "The order is barred by limitation."},
        ]
        response = json.dumps({"suggestions": [
            {"title": "Validity of notice", "text": "The notice ignores the statutory conditions.",
             "reason": "Notice dated 01-Oct-2026 lacks particulars.",
             "library_item_id": "prec-1", "chunk_id": "doc-1:p1:para0",
             "quote": "Order dated: 01-Oct-2026"},
            {"title": "Library-only ground", "text": "Limitation bars the demand.",
             "reason": "From precedent library.", "library_item_id": "prec-2",
             "chunk_id": "", "quote": ""},
            {"title": "Unsupported ground", "text": "Fabricated assertion.",
             "reason": "No source", "chunk_id": "doc-1:p1:para0",
             "quote": "not in document"},
        ]})
        transport = FakeTransport(response)
        service = DraftingActionsService(
            FakeManager(profile), store, case_uid=CASE, documents=docs,
            transport=transport)
        result = service.suggest_grounds(
            library_items, profile=profile, selected_doc_ids={"doc-1"})
        assert result.status == "ok"
        assert len(result.items) == 2
        first = result.items[0]
        assert first["library_item_id"] == "prec-1"
        assert first["library_item"]["title"] == "Jurisdiction ground"
        assert first["citations"]
        assert 0.0 <= first["confidence"] <= 1.0
        assert "01-Oct-2026" in first["reason"]
        assert result.items[1]["library_item_id"] == "prec-2"
        assert result.items[1]["citations"] == []
        assert len(result.rejected) == 1
        assert result.rejected[0]["title"] == "Unsupported ground"
        assert "PRECEDENT LIBRARY" in json.dumps(transport.calls[0]["body"])
    finally:
        store.close()


def test_summarise_chronology_and_offline_consent_gates(tmp_path):
    store = DraftStore(tmp_path / "drafting.db")
    try:
        docs = _docs(tmp_path)
        profile = _profile()
        # Summary with valid citation.
        summary = FakeTransport(
            "Demand: 125000 [[chunk:doc-1:p1:para1|quote:Demand: 125000]].")
        svc = DraftingActionsService(
            FakeManager(profile), store, case_uid=CASE, documents=docs,
            transport=summary)
        res = svc.summarise(profile=profile, selected_doc_ids={"doc-1"})
        assert res.status == "ok" and "125000" in res.text
        assert res.citations and res.citations[0]["paragraph"] == 1

        chronology = FakeTransport(json.dumps({"events": [
            {"date": "05-Nov-2026", "description": "Appeal order",
             "chunk_id": "doc-2:p1:para1",
             "quote": "Appeal order dated: 02-Oct-2026"},
            {"date": "01-Oct-2026", "description": "Notice issued",
             "chunk_id": "doc-1:p1:para0",
             "quote": "Order dated: 01-Oct-2026"},
            {"date": "10-Oct-2026", "description": "Bad event",
             "chunk_id": "doc-1:p1:para0", "quote": "wrong quote"},
        ]}))
        svc2 = DraftingActionsService(
            FakeManager(profile), store, case_uid=CASE, documents=docs,
            transport=chronology)
        res2 = svc2.extract_chronology(profile=profile,
                                       selected_doc_ids={"doc-1", "doc-2"})
        assert res2.status == "ok"
        assert len(res2.items) == 2
        assert res2.items[0]["date"] == "01-Oct-2026"  # sorted
        assert res2.items[1]["date"] == "05-Nov-2026"
        assert res2.citations
        assert len(res2.rejected) == 1

        # Remote consent gate and offline mode for actions.
        remote = _remote_profile()
        t_remote = FakeTransport(
            "Demand: 125000 [[chunk:doc-1:p1:para1|quote:Demand: 125000]].")
        mgr = FakeManager(remote)
        svc3 = DraftingActionsService(mgr, store, case_uid=CASE,
                                      documents=docs, transport=t_remote)
        blocked = svc3.summarise(profile=remote, selected_doc_ids={"doc-1"})
        assert blocked.status == "consent_required" and t_remote.calls == []
        grant_matter_consent(store, CASE, remote)
        allowed = svc3.summarise(profile=remote, selected_doc_ids={"doc-1"})
        assert allowed.status == "ok" and len(t_remote.calls) == 1
        mgr.offline = True
        offline = svc3.summarise(profile=remote, selected_doc_ids={"doc-1"},
                                 consent=True)
        assert offline.status == "offline_refused"
        assert len(t_remote.calls) == 1
        # Error redaction.
        def boom(method, url, **kwargs):
            raise RuntimeError("boom " + SECRET)
        svc4 = DraftingActionsService(FakeManager(profile), store, case_uid=CASE,
                                      documents=docs, transport=boom)
        err = svc4.summarise(profile=profile, selected_doc_ids={"doc-1"})
        assert err.status == "error"
        assert SECRET not in err.error and SECRET not in err.text
        rows = store.list_ai_audit(case_uid=CASE)
        assert SECRET not in json.dumps(rows)
        assert any(r["purpose"] == "summarise" for r in rows)
    finally:
        store.close()


def test_consistency_report_detects_conflicts_and_draft_mismatch(tmp_path):
    store = DraftStore(tmp_path / "drafting.db")
    try:
        docs = _docs(tmp_path)
        chunks = load_case_chunks(store, CASE, docs, {"doc-1", "doc-2"})
        doc = _doc()
        doc.meta["case_details"] = {
            "values": {"client_name": "Sample Client", "demand_amount": "125000",
                       "order_date": "01-Oct-2026"},
            "locked": [], "approved": []}
        report = consistency_report(doc, chunks, docs)
        assert report["ok"] is False
        fields = {i["field"] for i in report["issues"]}
        assert "demand_amount" in fields
        assert "order_date" in fields
        assert any(i["kind"] == "conflict" for i in report["issues"])
        assert "demand_amount" in report["ledger"]

        # Single matching document + matching draft passes.
        chunks1 = load_case_chunks(store, CASE, docs, {"doc-1"})
        doc_ok = _doc()
        doc_ok.meta["case_details"] = {
            "values": {"client_name": "Sample Client", "demand_amount": "125000",
                       "order_date": "01-Oct-2026"},
            "locked": [], "approved": []}
        report2 = consistency_report(doc_ok, chunks1, docs)
        assert report2["ok"] is True and report2["issues"] == []

        # Draft mismatch against labelled doc demand.
        doc_bad = _doc()
        doc_bad.meta["case_details"] = {
            "values": {"demand_amount": "999999"}, "locked": [], "approved": []}
        report3 = consistency_report(doc_bad, chunks1, docs)
        assert any(i["kind"] == "draft_mismatch" and i["field"] == "demand_amount"
                   for i in report3["issues"])
    finally:
        store.close()
