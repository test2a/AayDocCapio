# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the drafting workspace API (synthetic data only)."""

from __future__ import annotations

from server import ai_assistant
from server.auth import ensure_access_token

REQUEST_HEADERS = {"X-Requested-With": "AayDocCapioWeb"}

PAN = "AABCP1234F"
CLIENT = "Sample Client"


def _add_client(vault):
    return vault.add_update_assessee(
        name=CLIENT,
        pan=PAN,
        dob="01-01-1990",
        password="testpass",
        enable_income_tax=True,
        enable_gst=False,
        enable_tds=False,
    )


def _create_matter(client):
    res = client.post(
        "/api/litigation/matters",
        json={
            "client_pan": PAN,
            "client_name": CLIENT,
            "title": "Sample Drafting Matter",
            "description": "Matter for drafting tests",
        },
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 201, res.text
    return res.json()["matter"]


def test_overview_lists_templates_standards_and_empty_drafts(build_client):
    client, _ = build_client()
    res = client.get("/api/drafting/overview")
    assert res.status_code == 200, res.text
    body = res.json()
    codes = {item["code"] for item in body["templates"]}
    assert {"reply_scn", "grounds_cit_a", "grounds_itat", "stay_application",
            "written_submissions", "synopsis_dates",
            "condonation_delay", "rectification"}.issubset(codes)
    for template in body["templates"]:
        assert template["title"]
        assert "{{client_name}}" in template["body"]
        assert template["fields"]
    assert len(body["standards"]) >= 4
    assert body["drafts"] == []


def test_draft_crud_templates_and_merge_fields(build_client, vault):
    _add_client(vault)
    client, _ = build_client()
    matter = _create_matter(client)

    created = client.post(
        "/api/drafting/drafts",
        json={
            "matter_id": matter["id"],
            "template_code": "reply_scn",
            "title": "",
        },
        headers=REQUEST_HEADERS,
    )
    assert created.status_code == 201, created.text
    draft = created.json()["draft"]
    assert draft["id"].startswith("d_")
    assert draft["title"] == "Reply to Show Cause Notice"
    assert CLIENT in draft["content"]
    assert PAN in draft["content"]
    assert "Sample Drafting Matter" not in draft["content"]
    assert "{{client_name}}" not in draft["content"]
    assert "{{case_ref}}" in draft["content"]  # no case selected yet
    assert draft["word_count"] > 10
    assert draft["snapshots"] == []

    overview = client.get("/api/drafting/overview").json()
    assert len(overview["drafts"]) == 1
    assert overview["drafts"][0]["id"] == draft["id"]
    assert "content" not in overview["drafts"][0]
    assert "preview" in overview["drafts"][0]

    updated = client.put(
        f"/api/drafting/drafts/{draft['id']}",
        json={
            "title": "Updated Reply Draft",
            "content": "# Updated\n\nReply body with sample words.",
        },
        headers=REQUEST_HEADERS,
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()["draft"]
    assert body["title"] == "Updated Reply Draft"
    assert "Reply body" in body["content"]
    assert body["word_count"] == 7

    fetched = client.get(f"/api/drafting/drafts/{draft['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["draft"]["title"] == "Updated Reply Draft"

    duplicated = client.post(
        f"/api/drafting/drafts/{draft['id']}/duplicate", headers=REQUEST_HEADERS
    )
    assert duplicated.status_code == 201
    copy = duplicated.json()["draft"]
    assert copy["id"] != draft["id"]
    assert copy["title"] == "Updated Reply Draft (copy)"

    deleted = client.delete(
        f"/api/drafting/drafts/{copy['id']}", headers=REQUEST_HEADERS
    )
    assert deleted.status_code == 200
    assert client.get("/api/drafting/overview").json()["drafts"][0]["id"] == draft["id"]

    missing = client.get("/api/drafting/drafts/missing")
    assert missing.status_code == 404


def test_snapshots_and_restore(build_client):
    client, _ = build_client()
    created = client.post(
        "/api/drafting/drafts",
        json={"title": "Snapshot Draft", "content": "First version"},
        headers=REQUEST_HEADERS,
    )
    assert created.status_code == 201
    draft_id = created.json()["draft"]["id"]

    snapped = client.post(
        f"/api/drafting/drafts/{draft_id}/snapshots",
        json={"label": "Before edits"},
        headers=REQUEST_HEADERS,
    )
    assert snapped.status_code == 200, snapped.text
    snaps = snapped.json()["draft"]["snapshots"]
    assert len(snaps) == 1
    assert snaps[0]["label"] == "Before edits"
    assert "content" not in snaps[0]
    snap_id = snaps[0]["id"]

    client.put(
        f"/api/drafting/drafts/{draft_id}",
        json={"content": "Second version with more words"},
        headers=REQUEST_HEADERS,
    )
    restored = client.post(
        f"/api/drafting/drafts/{draft_id}/restore",
        json={"snapshot_id": snap_id},
        headers=REQUEST_HEADERS,
    )
    assert restored.status_code == 200
    assert restored.json()["draft"]["content"] == "First version"

    missing = client.post(
        f"/api/drafting/drafts/{draft_id}/restore",
        json={"snapshot_id": "missing"},
        headers=REQUEST_HEADERS,
    )
    assert missing.status_code == 404
    no_choice = client.post(
        f"/api/drafting/drafts/{draft_id}/restore",
        json={"snapshot_id": ""},
        headers=REQUEST_HEADERS,
    )
    assert no_choice.status_code == 400


def test_draft_validation_and_csrf(build_client):
    client, _ = build_client()
    missing_header = client.post(
        "/api/drafting/drafts",
        json={"title": "No CSRF", "content": "x"},
    )
    assert missing_header.status_code == 400
    assert missing_header.json()["detail"] == "Missing or invalid request header."

    bad_template = client.post(
        "/api/drafting/drafts",
        json={"template_code": "missing-template"},
        headers=REQUEST_HEADERS,
    )
    assert bad_template.status_code == 400
    assert bad_template.json()["detail"] == "Choose a valid template."

    blank_title = client.post(
        "/api/drafting/drafts",
        json={"title": "Sample", "content": "x"},
        headers=REQUEST_HEADERS,
    ).json()["draft"]
    res = client.put(
        f"/api/drafting/drafts/{blank_title['id']}",
        json={"title": "   "},
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 400
    assert res.json()["detail"] == "Enter a draft title."

    bad_update = client.put(
        f"/api/drafting/drafts/{blank_title['id']}",
        json={"template_code": "missing-template"},
        headers=REQUEST_HEADERS,
    )
    assert bad_update.status_code == 400

    oversized = client.put(
        f"/api/drafting/drafts/{blank_title['id']}",
        json={"content": "x" * 500_001},
        headers=REQUEST_HEADERS,
    )
    assert oversized.status_code == 400


def _seed_client_document(vault, tmp_path):
    _add_client(vault)
    vault.update_setting("download_root_dir", str(tmp_path))
    folder = tmp_path / "AABCP1234F-Sample Client" / "AY_2025_26"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "notice-notes.txt").write_text(
        "Notice dated 01-Jan-2027. Reply deadline 31-Jan-2027. Sample facts only.",
        encoding="utf-8",
    )
    (folder / "notice.pdf").write_bytes(b"%PDF-1.4 sample")
    return folder


def _configure_ai(vault):
    vault.update_setting("ai_helper", {
        "enabled": True,
        "provider": "openai_compatible",
        "base_url": "https://ai.example.test/v1",
        "model": "sample-model",
        "instructions": "Use plain English and short paragraphs.",
        "api_key_enc": vault.encrypt_password("sample-ai-key"),
    })


def test_drafting_context_lists_linked_documents_without_server_paths(
    build_client, vault, tmp_path
):
    _seed_client_document(vault, tmp_path)
    client, _ = build_client()
    matter = _create_matter(client)

    res = client.get(
        "/api/drafting/context",
        params={"matter_id": matter["id"]},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["matter"]["title"] == "Sample Drafting Matter"
    assert body["document_count"] == 2
    names = {
        item["name"]
        for folder in body["documents"]
        for item in folder["files"]
    }
    assert names == {"notice-notes.txt", "notice.pdf"}
    assert str(tmp_path) not in res.text
    assert "Sample Client" in res.text
    assert "testpass" not in res.text
    assert "01-01-1990" not in res.text


def test_drafting_assist_uses_draft_matter_and_linked_documents(
    build_client, vault, tmp_path, monkeypatch
):
    _seed_client_document(vault, tmp_path)
    _configure_ai(vault)
    client, _ = build_client()
    matter = _create_matter(client)
    captured = {}

    def fake_completion(config, messages, **kwargs):
        captured["config"] = config
        captured["messages"] = messages
        return "Suggested paragraph [verify: date of hearing]."

    monkeypatch.setattr(ai_assistant, "chat_completion", fake_completion)

    res = client.post(
        "/api/drafting/assist",
        json={
            "title": "Sample Reply",
            "content": "Draft body for Sample Client.",
            "matter_id": matter["id"],
            "question": "Improve the first paragraph.",
            "selection": "Draft body",
        },
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["reply"].startswith("Suggested paragraph")
    assert body["model"] == "sample-model"
    assert body["used_context"] == {
        "draft": True,
        "case": False,
        "matter": True,
        "documents": 2,
    }
    assert "sample-ai-key" not in res.text
    prompt = "\n".join(item["content"] for item in captured["messages"])
    assert "Sample Drafting Matter" in prompt
    assert "notice-notes.txt" in prompt
    assert "Reply deadline 31-Jan-2027" in prompt
    assert "Use plain English and short paragraphs." in prompt
    assert "Improve the first paragraph." in prompt
    assert "Selected text:\nDraft body" in prompt


def test_drafting_assist_validation_and_disabled_helper(build_client, vault):
    client, _ = build_client()
    disabled = client.post(
        "/api/drafting/assist",
        json={"title": "Sample", "content": "Body", "question": "Summarise."},
        headers=REQUEST_HEADERS,
    )
    assert disabled.status_code == 400
    assert "not configured" in disabled.json()["detail"]
    missing_csrf = client.post(
        "/api/drafting/assist",
        json={"question": "Summarise."},
    )
    assert missing_csrf.status_code == 400
    assert missing_csrf.json()["detail"] == "Missing or invalid request header."

    _configure_ai(vault)
    empty_question = client.post(
        "/api/drafting/assist",
        json={"title": "Sample", "content": "Body", "question": "   "},
        headers=REQUEST_HEADERS,
    )
    assert empty_question.status_code == 400
    assert "Ask the AI helper" in empty_question.json()["detail"]


def test_drafting_auth_and_no_secrets(build_client, vault):
    _add_client(vault)
    token = ensure_access_token(vault)
    client, _ = build_client(auth_mode="token")
    assert client.get("/api/drafting/overview").status_code == 401
    assert (
        client.post(
            "/api/drafting/drafts",
            json={"title": "X", "content": "Y"},
            headers=REQUEST_HEADERS,
        ).status_code
        == 401
    )
    login = client.post(
        "/api/auth/login", json={"token": token}, headers=REQUEST_HEADERS
    )
    assert login.status_code == 200
    res = client.post(
        "/api/drafting/drafts",
        json={"title": "Sample", "content": "Body"},
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 201
    combined = res.text + client.get("/api/drafting/overview").text
    assert token not in combined
    for secret in ("testpass", "01-01-1990"):
        assert secret not in combined
    assert "password" not in combined.lower()
