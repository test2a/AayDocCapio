"""core/litigation/gcal_auth.py — Google OAuth 2.0 sign-in for Calendar (F-45).

OAuth consent uses the narrow ``calendar.app.created`` scope with the email
field optional; the openid / email tests are requested only so the account
email can be shown in settings, and a failure there never blocks the sync.

Sign-in follows the supported desktop pattern, not the TV device flow: the TV
device flow does not allow Calendar scopes at all.

1. ``build_authorization_url`` builds a PKCE authorization-code request with
   ``redirect_uri=http://127.0.0.1:<port>/callback``, ``access_type=offline``
   and ``prompt=consent`` so Google returns a refresh token.
2. ``LoopbackReceiver`` listens once on 127.0.0.1 for the browser callback,
   checks the ``state`` value, answers with a small page and stops.
3. ``exchange_code`` / ``refresh_access_token`` / ``revoke`` talk to
   ``oauth2.googleapis.com`` with plain ``requests``.

The pure helpers (URL building, callback parsing, token request bodies,
response parsing, PKCE) are separated from the socket work so they can be
tested without a browser or a network. Tokens are never logged, never put in
an exception message and never written anywhere by this module; the caller
stores them (encrypted) in the vault.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

import requests

AUTH_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
REVOKE_ENDPOINT = "https://oauth2.googleapis.com/revoke"
USERINFO_ENDPOINT = "https://www.googleapis.com/oauth2/v3/userinfo"

CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.app.created"
OPENID_SCOPE = "openid"
EMAIL_SCOPE = "email"
SCOPES = (CALENDAR_SCOPE, OPENID_SCOPE, EMAIL_SCOPE)

CALLBACK_PATH = "/callback"
DEFAULT_TIMEOUT = 25
DEFAULT_LOGIN_TIMEOUT = 300  # seconds a user may take in the browser

_USER_AGENT = "AayDocCapio-Calendar/1.0"


class GoogleAuthError(Exception):
    """Sign-in failed; the message is safe to show to the user."""


class GoogleAuthDenied(GoogleAuthError):
    """The user cancelled on the consent screen (``access_denied``)."""


class GoogleAuthTimeout(GoogleAuthError):
    """The browser callback did not arrive in time."""


# -- pure helpers -------------------------------------------------------


def new_state() -> str:
    return secrets.token_urlsafe(32)


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def make_pkce_pair() -> tuple[str, str]:
    """Return ``(code_verifier, code_challenge)`` for S256 PKCE."""
    verifier = _b64url(secrets.token_bytes(64))
    challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())
    return verifier, challenge


def redirect_uri(port: int) -> str:
    return f"http://127.0.0.1:{int(port)}{CALLBACK_PATH}"


def build_authorization_url(client_id: str, redirect: str, state: str,
                            code_challenge: str,
                            scopes=SCOPES) -> str:
    params = {
        "response_type": "code",
        "client_id": (client_id or "").strip(),
        "redirect_uri": redirect,
        "scope": " ".join(scopes),
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    return AUTH_ENDPOINT + "?" + urlencode(params)


def parse_callback_query(raw_query: str, expected_state: str) -> str:
    """Validate the browser callback and return the authorization code.

    Raises ``GoogleAuthDenied`` when the user cancelled, ``GoogleAuthError``
    for a mismatched ``state`` (a forged or stale callback) or any other
    failure Google reported.
    """
    params = parse_qs(raw_query or "", keep_blank_values=True)

    def _first(name: str) -> str:
        values = params.get(name) or [""]
        return (values[0] or "").strip()

    error = _first("error")
    if error:
        if error == "access_denied":
            raise GoogleAuthDenied("Google sign-in was cancelled.")
        raise GoogleAuthError(f"Google sign-in failed ({error}).")
    if _first("state") != (expected_state or ""):
        raise GoogleAuthError(
            "The Google sign-in reply did not match this request. Try again.")
    code = _first("code")
    if not code:
        raise GoogleAuthError("Google did not return a sign-in code. Try again.")
    return code


def parse_callback_path(path: str) -> str:
    """Return the query string of a callback URL path, or ``""``."""
    parsed = urlparse(path or "")
    return parsed.query if parsed.path.rstrip("/") == CALLBACK_PATH.rstrip("/") \
        else ""


def build_token_request(client_id: str, client_secret: str, code: str,
                        code_verifier: str, redirect: str) -> dict:
    """Form body for the authorization-code exchange."""
    body = {
        "grant_type": "authorization_code",
        "code": code,
        "code_verifier": code_verifier,
        "client_id": (client_id or "").strip(),
        "redirect_uri": redirect,
    }
    secret = (client_secret or "").strip()
    if secret:
        body["client_secret"] = secret
    return body


def build_refresh_request(client_id: str, client_secret: str,
                          refresh_token: str) -> dict:
    """Form body for a refresh-token exchange."""
    body = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": (client_id or "").strip(),
    }
    secret = (client_secret or "").strip()
    if secret:
        body["client_secret"] = secret
    return body


def parse_token_response(payload) -> dict:
    """Normalise a token endpoint reply to ``{access_token, expires_in, ...}``."""
    if not isinstance(payload, dict):
        raise GoogleAuthError("Google returned an unexpected sign-in reply.")
    error = str(payload.get("error") or "").strip()
    if error:
        description = str(payload.get("error_description") or "").strip()
        hint = f" ({description})" if description else ""
        if error == "invalid_grant":
            raise GoogleAuthError(
                "Google sign-in is no longer valid. Connect your Google "
                "account again." + hint)
        raise GoogleAuthError(f"Google sign-in failed ({error}){hint}.")
    access = str(payload.get("access_token") or "").strip()
    if not access:
        raise GoogleAuthError("Google did not return an access token.")
    try:
        expires_in = int(payload.get("expires_in") or 0)
    except (TypeError, ValueError):
        expires_in = 0
    refresh = payload.get("refresh_token")
    refresh = str(refresh).strip() if refresh else ""
    scope = str(payload.get("scope") or "").strip()
    result = {
        "access_token": access,
        "expires_in": max(0, expires_in),
        "expires_at": int(time.time()) + max(0, expires_in) if expires_in else 0,
        "scope": scope,
    }
    if refresh:
        result["refresh_token"] = refresh
    return result


def parse_userinfo(payload) -> str:
    """The account email from a userinfo reply, or ``""``."""
    if not isinstance(payload, dict):
        return ""
    return str(payload.get("email") or "").strip()


def parse_client_json(text: str) -> dict:
    """Read an installed-app client file ("Desktop app" client type).

    Accepts both the downloaded ``{"installed": {...}}`` form and a bare
    ``{"client_id": ..., "client_secret": ...}`` object. Only the client id
    and secret are kept.
    """
    try:
        data = json.loads(text or "")
    except ValueError:
        raise GoogleAuthError(
            "That does not look like a Google client JSON file.") from None
    if not isinstance(data, dict):
        raise GoogleAuthError(
            "That does not look like a Google client JSON file.")
    block = data.get("installed") or data.get("web") or data
    if not isinstance(block, dict):
        block = data
    client_id = str(block.get("client_id") or "").strip()
    client_secret = str(block.get("client_secret") or "").strip()
    if not client_id:
        raise GoogleAuthError(
            "The client JSON has no client id. Download it again from Google "
            "Cloud Console (Desktop app client).")
    return {"client_id": client_id, "client_secret": client_secret}


# -- HTTP calls ---------------------------------------------------------


def _post_form(url: str, body: dict, timeout: int = DEFAULT_TIMEOUT) -> dict:
    try:
        response = requests.post(
            url, data=body, timeout=timeout,
            headers={"User-Agent": _USER_AGENT,
                     "Content-Type": "application/x-www-form-urlencoded"})
    except requests.RequestException:
        raise GoogleAuthError(
            "Could not reach Google. Check your internet connection.") from None
    try:
        payload = response.json()
    except ValueError:
        payload = {}
    if response.status_code >= 400 and not (payload.get("error")):
        raise GoogleAuthError(
            f"Google sign-in failed ({response.status_code}).")
    return parse_token_response(payload)


def exchange_code(client_id: str, client_secret: str, code: str,
                  code_verifier: str, redirect: str) -> dict:
    body = build_token_request(
        client_id, client_secret, code, code_verifier, redirect)
    return _post_form(TOKEN_ENDPOINT, body)


def refresh_access_token(client_id: str, client_secret: str,
                         refresh_token: str) -> dict:
    if not (refresh_token or "").strip():
        raise GoogleAuthError(
            "There is no saved Google sign-in. Connect your Google account.")
    body = build_refresh_request(client_id, client_secret, refresh_token)
    return _post_form(TOKEN_ENDPOINT, body)


def fetch_userinfo(access_token: str) -> str:
    """Best effort: the signed-in account's email, or ``""``.

    Requesting openid / email is optional, so a refusal here is ignored — the
    calendar sync does not depend on it.
    """
    token = (access_token or "").strip()
    if not token:
        return ""
    try:
        response = requests.get(
            USERINFO_ENDPOINT, timeout=DEFAULT_TIMEOUT,
            headers={"Authorization": f"Bearer {token}",
                     "User-Agent": _USER_AGENT})
        if response.status_code != 200:
            return ""
        return parse_userinfo(response.json())
    except (requests.RequestException, ValueError):
        return ""


def revoke(refresh_token: str, timeout: int = DEFAULT_TIMEOUT) -> bool:
    """Revoke the refresh token at Google. ``True`` when Google accepted it."""
    token = (refresh_token or "").strip()
    if not token:
        return False
    try:
        response = requests.post(
            REVOKE_ENDPOINT, params={"token": token}, timeout=timeout,
            headers={"User-Agent": _USER_AGENT})
    except requests.RequestException:
        raise GoogleAuthError(
            "Could not reach Google to sign out. Check your internet "
            "connection.") from None
    # Google answers 200 for a successful revoke and 400 for a token that is
    # already invalid — both mean the app no longer holds a working token.
    return response.status_code in (200, 400)


# -- loopback listener --------------------------------------------------


_PAGE_OK = (
    "<!DOCTYPE html><html><head><meta charset='utf-8'>"
    "<title>AayDocCapio</title></head><body "
    "style='font-family:sans-serif;margin:3rem;color:#222'>"
    "<h2>You can close this window.</h2>"
    "<p>AayDocCapio received the Google sign-in. Go back to the app.</p>"
    "</body></html>"
)

_PAGE_FAIL = (
    "<!DOCTYPE html><html><head><meta charset='utf-8'>"
    "<title>AayDocCapio</title></head><body "
    "style='font-family:sans-serif;margin:3rem;color:#222'>"
    "<h2>Sign-in did not finish.</h2>"
    "<p>Go back to AayDocCapio and try again.</p>"
    "</body></html>"
)


class LoopbackReceiver:
    """One-shot HTTP listener on 127.0.0.1 for the OAuth callback.

    Usage::

        receiver = LoopbackReceiver(expected_state)
        receiver.start()             # binds 127.0.0.1 on a free port
        open(build_authorization_url(..., receiver.redirect_uri, ...))
        code = receiver.wait(300)    # raises on cancel / timeout
        receiver.stop()

    Only ``127.0.0.1`` is bound, and only the single ``/callback`` path is
    answered; anything else gets a 404 so a stray local page request cannot
    end the wait.
    """

    def __init__(self, expected_state: str, port: int = 0):
        self.expected_state = expected_state or ""
        self._port = int(port)
        self._server: HTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._code = ""
        self._error: BaseException | None = None
        self._done = threading.Event()

    @property
    def port(self) -> int:
        if self._server is not None:
            return int(self._server.server_address[1])
        return self._port

    @property
    def redirect_uri(self) -> str:
        return redirect_uri(self.port)

    def start(self) -> str:
        receiver = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # silence stderr noise
                pass

            def do_GET(self):
                query = parse_callback_path(self.path)
                if not query:
                    self.send_response(404)
                    self.end_headers()
                    return
                try:
                    receiver._code = parse_callback_query(
                        query, receiver.expected_state)
                    page, status = _PAGE_OK, 200
                except BaseException as exc:  # recorded, raised by wait()
                    receiver._error = exc
                    page, status = _PAGE_FAIL, 200
                body = page.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)
                receiver._done.set()

        self._server = HTTPServer(("127.0.0.1", self._port), _Handler)
        self._thread = threading.Thread(
            target=self._server.serve_forever, daemon=True,
            name="gcal-oauth-loopback")
        self._thread.start()
        return self.redirect_uri

    def wait(self, timeout: float = DEFAULT_LOGIN_TIMEOUT) -> str:
        if not self._done.wait(timeout):
            raise GoogleAuthTimeout(
                "Google sign-in timed out. Try connecting again.")
        if self._error is not None:
            raise self._error
        if not self._code:
            raise GoogleAuthError("Google sign-in did not finish. Try again.")
        return self._code

    def stop(self) -> None:
        if self._server is not None:
            try:
                self._server.shutdown()
            except Exception:
                pass
            try:
                self._server.server_close()
            except Exception:
                pass
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc_info):
        self.stop()
        return False


__all__ = [
    "AUTH_ENDPOINT",
    "CALENDAR_SCOPE",
    "CALLBACK_PATH",
    "EMAIL_SCOPE",
    "GoogleAuthDenied",
    "GoogleAuthError",
    "GoogleAuthTimeout",
    "LoopbackReceiver",
    "OPENID_SCOPE",
    "REVOKE_ENDPOINT",
    "SCOPES",
    "TOKEN_ENDPOINT",
    "USERINFO_ENDPOINT",
    "build_authorization_url",
    "build_refresh_request",
    "build_token_request",
    "exchange_code",
    "fetch_userinfo",
    "make_pkce_pair",
    "new_state",
    "parse_callback_path",
    "parse_callback_query",
    "parse_client_json",
    "parse_token_response",
    "parse_userinfo",
    "redirect_uri",
    "refresh_access_token",
    "revoke",
]
