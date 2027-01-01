# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for web auth secrets, sessions and preferences (F-74)."""

from __future__ import annotations

import json

from server.auth import (
    MAX_FAILURES,
    TOKEN_SETTING_ENCRYPTED,
    AuthManager,
    ensure_access_token,
    generate_access_token,
    get_access_token,
    normalize_access_mode,
    rotate_access_token,
)
from server.prefs import PreferencesStore


def test_generated_token_is_encrypted_in_vault(vault):
    token = ensure_access_token(vault)
    assert len(token) >= 24
    raw = vault._get_raw()
    stored = raw["settings"][TOKEN_SETTING_ENCRYPTED]
    assert stored != token
    assert token not in json.dumps(raw)
    assert get_access_token(vault) == token
    assert ensure_access_token(vault) == token


def test_rotate_access_token_changes_and_invalidates_old(vault):
    first = ensure_access_token(vault)
    second = rotate_access_token(vault)
    assert second != first
    assert get_access_token(vault) == second
    assert len(generate_access_token()) >= 24


def test_normalize_access_mode_defaults_open():
    assert normalize_access_mode("token") == "token"
    assert normalize_access_mode("login") == "token"
    assert normalize_access_mode("open") == "open"
    assert normalize_access_mode("") == "open"
    assert normalize_access_mode(None) == "open"
    assert normalize_access_mode("weird") == "open"


def test_session_cookie_is_signed_and_expires(vault):
    auth = AuthManager(vault, auth_mode="token")
    session = auth.create_session()
    cookie = auth.cookie_value(session.sid)
    assert auth.get_session(cookie).sid == session.sid
    assert auth.get_session(cookie + "x") is None
    assert auth.get_session("tampered") is None
    session.expires = 0
    assert auth.get_session(cookie) is None
    auth.drop_session(auth.cookie_value(auth.create_session().sid))


def test_token_verify_uses_decrypted_value(vault):
    token = ensure_access_token(vault)
    auth = AuthManager(vault, auth_mode="token")
    assert auth.verify_token(token) is True
    assert auth.verify_token("wrong") is False
    assert AuthManager(vault, auth_mode="open").verify_token("") is True


def test_rate_limit_locks_after_failures(vault):
    auth = AuthManager(vault, auth_mode="token")
    ip = "192.168.1.50"
    for _ in range(MAX_FAILURES):
        assert auth.rate_limited(ip) == 0
        auth.record_failure(ip)
    assert auth.rate_limited(ip) > 0
    auth.reset_rate(ip)
    assert auth.rate_limited(ip) == 0


def test_preferences_profile_crud_and_persistence(tmp_path):
    path = str(tmp_path / "prefs.json")
    store = PreferencesStore(path)
    assert store.get_profile("missing") is None
    profile = store.create_profile("  Sample User  ")
    assert profile["name"] == "Sample User"
    assert profile["theme"] == "system"
    assert profile["default_page"] == "/"

    updated = store.update_profile(
        profile["id"], name="Sample User Two", theme="dark", default_page="/settings")
    assert updated["name"] == "Sample User Two"
    assert updated["theme"] == "dark"
    assert updated["default_page"] == "/settings"

    reloaded = PreferencesStore(path)
    assert reloaded.get_profile(profile["id"])["theme"] == "dark"


def test_preferences_reject_invalid_values(tmp_path):
    store = PreferencesStore(str(tmp_path / "prefs.json"))
    for name in ("", "   ", "x" * 61):
        try:
            store.create_profile(name)
            raise AssertionError("expected ValueError")
        except ValueError:
            pass
    profile = store.create_profile("Sample User")
    for field, value in (("theme", "neon"), ("default_page", "/admin")):
        try:
            store.update_profile(profile["id"], **{field: value})
            raise AssertionError("expected ValueError")
        except ValueError:
            pass


def test_preferences_corrupt_file_recovers(tmp_path):
    path = tmp_path / "prefs.json"
    path.write_text("{not json", encoding="utf-8")
    store = PreferencesStore(str(path))
    assert store.get_profile("anything") is None
    profile = store.create_profile("Sample User")
    assert store.get_profile(profile["id"])["name"] == "Sample User"
