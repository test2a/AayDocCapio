"""Tests for the Google OAuth loopback sign-in (F-45).

The pure helpers are tested directly; the HTTP calls run against a fake
``requests`` module so no network is used. One test exercises the loopback
listener on 127.0.0.1 to prove a real callback finishes the wait.
"""

import json
import os
import sys
import threading
import urllib.request
from urllib.parse import parse_qs, urlparse

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core.litigation import gcal_auth


class _Response:
    def __init__(self, status=200, payload=None):
        self.status_code = status
        self._payload = payload if payload is not None else {}

    def json(self):
        return self._payload


class _FakeRequests:
    """Collects the posted form and answers from a scripted queue."""

    class RequestException(Exception):
        pass

    def __init__(self, responses=None, raise_error=False):
        self.responses = list(responses or [])
        self.raise_error = raise_error
        self.posts = []
        self.gets = []

    def post(self, url, data=None, params=None, timeout=None, headers=None):
        self.posts.append({"url": url, "data": data, "params": params})
        if self.raise_error:
            raise self.RequestException("boom")
        return self.responses.pop(0)

    def get(self, url, timeout=None, headers=None):
        self.gets.append({"url": url, "headers": headers})
        if self.raise_error:
            raise self.RequestException("boom")
        return self.responses.pop(0)


# -- scope and URL ------------------------------------------------------

def test_authorization_url_uses_pkce_offline_and_loopback():
    verifier, challenge = gcal_auth.make_pkce_pair()
    assert 43 <= len(verifier) <= 128
    redirect = gcal_auth.redirect_uri(51234)
    url = gcal_auth.build_authorization_url(
        "sample-client.apps.googleusercontent.com", redirect, "state-1",
        challenge)
    parsed = urlparse(url)
    query = {k: v[0] for k, v in parse_qs(parsed.query).items()}

    assert f"{parsed.scheme}://{parsed.netloc}{parsed.path}" == \
        gcal_auth.AUTH_ENDPOINT
    assert query["response_type"] == "code"
    assert query["redirect_uri"] == "http://127.0.0.1:51234/callback"
    assert query["access_type"] == "offline"
    assert query["prompt"] == "consent"
    assert query["state"] == "state-1"
    assert query["code_challenge"] == challenge
    assert query["code_challenge_method"] == "S256"
    scopes = query["scope"].split(" ")
    assert "https://www.googleapis.com/auth/calendar.app.created" in scopes
    assert "openid" in scopes
    # The full-calendar scope is never asked for.
    assert "https://www.googleapis.com/auth/calendar" not in scopes
    assert "https://www.googleapis.com/auth/calendar.events" not in scopes


def test_pkce_pairs_are_unique():
    first = gcal_auth.make_pkce_pair()
    second = gcal_auth.make_pkce_pair()
    assert first[0] != second[0]
    assert first[1] != second[1]
    assert "=" not in first[0] and "+" not in first[0] and "/" not in first[0]


# -- callback parsing ---------------------------------------------------

def test_callback_query_returns_the_code():
    code = gcal_auth.parse_callback_query("code=abc123&state=s-1", "s-1")
    assert code == "abc123"


def test_callback_rejects_a_mismatched_state():
    with pytest.raises(gcal_auth.GoogleAuthError):
        gcal_auth.parse_callback_query("code=abc&state=other", "s-1")


def test_callback_reports_a_user_cancel():
    with pytest.raises(gcal_auth.GoogleAuthDenied):
        gcal_auth.parse_callback_query("error=access_denied&state=s-1", "s-1")


def test_callback_reports_other_errors_and_missing_code():
    with pytest.raises(gcal_auth.GoogleAuthError):
        gcal_auth.parse_callback_query("error=server_error&state=s-1", "s-1")
    with pytest.raises(gcal_auth.GoogleAuthError):
        gcal_auth.parse_callback_query("state=s-1", "s-1")


def test_callback_path_only_accepts_the_callback_route():
    assert gcal_auth.parse_callback_path("/callback?code=x&state=y") == \
        "code=x&state=y"
    assert gcal_auth.parse_callback_path("/favicon.ico") == ""
    assert gcal_auth.parse_callback_path("/") == ""


# -- token requests -----------------------------------------------------

def test_token_request_body_includes_verifier_and_optional_secret():
    body = gcal_auth.build_token_request(
        "sample-client-id", "", "code-1", "verifier-1",
        "http://127.0.0.1:5000/callback")
    assert body["grant_type"] == "authorization_code"
    assert body["code"] == "code-1"
    assert body["code_verifier"] == "verifier-1"
    assert body["redirect_uri"] == "http://127.0.0.1:5000/callback"
    assert "client_secret" not in body

    body = gcal_auth.build_token_request(
        "sample-client-id", "sample-secret", "code-1", "v",
        "http://127.0.0.1:5000/callback")
    assert body["client_secret"] == "sample-secret"


def test_refresh_request_body():
    body = gcal_auth.build_refresh_request(
        "sample-client-id", "", "refresh-sample")
    assert body == {
        "grant_type": "refresh_token",
        "refresh_token": "refresh-sample",
        "client_id": "sample-client-id",
    }


def test_parse_token_response_normalises_the_reply():
    result = gcal_auth.parse_token_response({
        "access_token": "access-sample", "expires_in": 3599,
        "refresh_token": "refresh-sample",
        "scope": "https://www.googleapis.com/auth/calendar.app.created openid",
    })
    assert result["access_token"] == "access-sample"
    assert result["refresh_token"] == "refresh-sample"
    assert result["expires_in"] == 3599
    assert result["expires_at"] > 0


def test_parse_token_response_drops_an_absent_refresh_token():
    result = gcal_auth.parse_token_response(
        {"access_token": "access-sample", "expires_in": 3599})
    assert "refresh_token" not in result


def test_parse_token_response_reports_errors_without_the_token():
    with pytest.raises(gcal_auth.GoogleAuthError) as raised:
        gcal_auth.parse_token_response(
            {"error": "invalid_grant", "error_description": "Bad Request"})
    assert "connect your google account again" in str(raised.value).lower()
    assert "access-sample" not in str(raised.value)


def test_parse_token_response_rejects_a_reply_without_a_token():
    with pytest.raises(gcal_auth.GoogleAuthError):
        gcal_auth.parse_token_response({"expires_in": 10})


# -- HTTP calls ---------------------------------------------------------

def test_exchange_code_posts_the_form(monkeypatch):
    fake = _FakeRequests([_Response(200, {
        "access_token": "access-sample", "expires_in": 3599,
        "refresh_token": "refresh-sample"})])
    monkeypatch.setattr(gcal_auth, "requests", fake)

    result = gcal_auth.exchange_code(
        "sample-client-id", "", "code-1", "verifier-1",
        "http://127.0.0.1:5000/callback")
    assert result["refresh_token"] == "refresh-sample"
    post = fake.posts[0]
    assert post["url"] == gcal_auth.TOKEN_ENDPOINT
    assert post["data"]["code_verifier"] == "verifier-1"


def test_exchange_code_reports_an_error_status(monkeypatch):
    fake = _FakeRequests([_Response(400, {"error": "invalid_request"})])
    monkeypatch.setattr(gcal_auth, "requests", fake)
    with pytest.raises(gcal_auth.GoogleAuthError):
        gcal_auth.exchange_code("sample-client-id", "", "code-1", "v", "r")


def test_refresh_access_token_requires_a_saved_token():
    with pytest.raises(gcal_auth.GoogleAuthError):
        gcal_auth.refresh_access_token("sample-client-id", "", "")


def test_refresh_access_token_posts_the_grant(monkeypatch):
    fake = _FakeRequests([_Response(200, {
        "access_token": "access-sample", "expires_in": 3599})])
    monkeypatch.setattr(gcal_auth, "requests", fake)

    result = gcal_auth.refresh_access_token(
        "sample-client-id", "", "refresh-sample")
    assert result["access_token"] == "access-sample"
    assert fake.posts[0]["data"]["grant_type"] == "refresh_token"


def test_network_failure_is_reported_plainly(monkeypatch):
    monkeypatch.setattr(gcal_auth, "requests", _FakeRequests(raise_error=True))
    with pytest.raises(gcal_auth.GoogleAuthError) as raised:
        gcal_auth.refresh_access_token(
            "sample-client-id", "", "refresh-sample")
    assert "internet" in str(raised.value).lower()


def test_revoke_posts_the_refresh_token(monkeypatch):
    fake = _FakeRequests([_Response(200, {})])
    monkeypatch.setattr(gcal_auth, "requests", fake)

    assert gcal_auth.revoke("refresh-sample") is True
    post = fake.posts[0]
    assert post["url"] == gcal_auth.REVOKE_ENDPOINT
    assert post["params"]["token"] == "refresh-sample"


def test_revoke_of_an_already_invalid_token_counts_as_signed_out(monkeypatch):
    monkeypatch.setattr(gcal_auth, "requests", _FakeRequests([_Response(400)]))
    assert gcal_auth.revoke("refresh-sample") is True
    assert gcal_auth.revoke("") is False


# -- optional identity --------------------------------------------------

def test_userinfo_returns_the_email(monkeypatch):
    fake = _FakeRequests([_Response(200, {"email": "client@example.com"})])
    monkeypatch.setattr(gcal_auth, "requests", fake)
    assert gcal_auth.fetch_userinfo("access-sample") == "client@example.com"


def test_userinfo_failure_is_ignored(monkeypatch):
    monkeypatch.setattr(gcal_auth, "requests", _FakeRequests([_Response(403)]))
    assert gcal_auth.fetch_userinfo("access-sample") == ""
    monkeypatch.setattr(gcal_auth, "requests", _FakeRequests(raise_error=True))
    assert gcal_auth.fetch_userinfo("access-sample") == ""
    assert gcal_auth.fetch_userinfo("") == ""


# -- client JSON --------------------------------------------------------

def test_client_json_reads_a_desktop_app_file():
    text = json.dumps({"installed": {
        "client_id": "sample-client.apps.googleusercontent.com",
        "client_secret": "sample-secret",
        "redirect_uris": ["http://localhost"],
    }})
    found = gcal_auth.parse_client_json(text)
    assert found["client_id"] == "sample-client.apps.googleusercontent.com"
    assert found["client_secret"] == "sample-secret"


def test_client_json_rejects_junk():
    with pytest.raises(gcal_auth.GoogleAuthError):
        gcal_auth.parse_client_json("not json")
    with pytest.raises(gcal_auth.GoogleAuthError):
        gcal_auth.parse_client_json(json.dumps({"installed": {}}))


# -- loopback listener --------------------------------------------------

def test_loopback_listener_receives_the_callback():
    state = gcal_auth.new_state()
    seen = {}

    with gcal_auth.LoopbackReceiver(state) as receiver:
        assert receiver.port > 0
        assert receiver.redirect_uri.startswith("http://127.0.0.1:")

        def _browse():
            try:
                urllib.request.urlopen(
                    receiver.redirect_uri + "?code=code-1&state=" + state,
                    timeout=5).read()
            except Exception as exc:  # recorded for the assertion below
                seen["error"] = exc

        thread = threading.Thread(target=_browse, daemon=True)
        thread.start()
        code = receiver.wait(timeout=10)
        thread.join(timeout=5)

    assert code == "code-1"
    assert "error" not in seen


def test_loopback_listener_rejects_a_foreign_state():
    with gcal_auth.LoopbackReceiver("state-1") as receiver:
        def _browse():
            urllib.request.urlopen(
                receiver.redirect_uri + "?code=code-1&state=forged",
                timeout=5).read()

        threading.Thread(target=_browse, daemon=True).start()
        with pytest.raises(gcal_auth.GoogleAuthError):
            receiver.wait(timeout=10)


def test_loopback_listener_times_out_without_a_callback():
    with gcal_auth.LoopbackReceiver("state-1") as receiver:
        with pytest.raises(gcal_auth.GoogleAuthTimeout):
            receiver.wait(timeout=0.2)
