# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Access token, cookies and login rate limiting for the web interface (F-74)."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from dataclasses import dataclass

SESSION_COOKIE = "adc_session"
PROFILE_COOKIE = "adc_profile"
TOKEN_SETTING_ENCRYPTED = "web_access_token_enc"
SESSION_TTL_SECONDS = 7 * 24 * 60 * 60
MAX_FAILURES = 5
BASE_LOCKOUT_SECONDS = 30.0
MAX_LOCKOUT_SECONDS = 300.0

ACCESS_MODES = ("open", "token")


def normalize_access_mode(value) -> str:
    mode = str(value or "").strip().lower()
    if mode in ("token", "token_required", "login"):
        return "token"
    return "open"


def generate_access_token() -> str:
    return secrets.token_urlsafe(24)


def get_access_token(vault) -> str:
    encrypted = vault.get_setting(TOKEN_SETTING_ENCRYPTED, "")
    if not encrypted:
        return ""
    return vault.decrypt_password(encrypted) or ""


def ensure_access_token(vault) -> str:
    token = get_access_token(vault)
    if not token:
        token = generate_access_token()
        vault.update_setting(
            TOKEN_SETTING_ENCRYPTED, vault.encrypt_password(token))
    return token


def rotate_access_token(vault) -> str:
    token = generate_access_token()
    vault.update_setting(TOKEN_SETTING_ENCRYPTED, vault.encrypt_password(token))
    return token


@dataclass
class Session:
    sid: str
    created: float
    expires: float


@dataclass
class _RateState:
    failures: int = 0
    locked_until: float = 0.0
    lock_count: int = 0


class AuthManager:
    def __init__(self, vault, auth_mode: str = "open"):
        self.vault = vault
        self.auth_mode = normalize_access_mode(auth_mode)
        self._sessions: dict[str, Session] = {}
        self._rate: dict[str, _RateState] = {}
        self._lock = threading.RLock()
        self._secret = secrets.token_bytes(32)

    # -- token -----------------------------------------------------------------

    def verify_token(self, candidate: str) -> bool:
        if self.auth_mode == "open":
            return True
        expected = get_access_token(self.vault)
        if not expected:
            return False
        return hmac.compare_digest(
            (candidate or "").encode("utf-8"), expected.encode("utf-8"))

    # -- sessions --------------------------------------------------------------

    def _sign(self, sid: str) -> str:
        return hmac.new(
            self._secret, sid.encode("utf-8"), hashlib.sha256).hexdigest()[:32]

    def cookie_value(self, sid: str) -> str:
        return f"{sid}.{self._sign(sid)}"

    def _parse_cookie(self, value: str | None) -> str | None:
        if not value or "." not in value:
            return None
        sid, sig = value.rsplit(".", 1)
        if not sid or not sig:
            return None
        if not hmac.compare_digest(sig, self._sign(sid)):
            return None
        return sid

    def create_session(self) -> Session:
        now = time.time()
        sid = secrets.token_urlsafe(32)
        session = Session(sid=sid, created=now, expires=now + SESSION_TTL_SECONDS)
        with self._lock:
            self._sessions[sid] = session
        return session

    def get_session(self, cookie: str | None) -> Session | None:
        sid = self._parse_cookie(cookie)
        if not sid:
            return None
        now = time.time()
        with self._lock:
            session = self._sessions.get(sid)
            if not session:
                return None
            if session.expires <= now:
                self._sessions.pop(sid, None)
                return None
            return session

    def drop_session(self, cookie: str | None) -> None:
        sid = self._parse_cookie(cookie)
        if not sid:
            return
        with self._lock:
            self._sessions.pop(sid, None)

    def clear_sessions(self) -> None:
        with self._lock:
            self._sessions.clear()

    # -- login rate limiting ---------------------------------------------------

    def rate_limited(self, ip: str) -> float:
        """Seconds until this IP may try again, or 0 when allowed."""
        now = time.time()
        with self._lock:
            state = self._rate.get(ip)
            if not state:
                return 0.0
            return max(0.0, state.locked_until - now)

    def record_failure(self, ip: str) -> None:
        now = time.time()
        with self._lock:
            state = self._rate.setdefault(ip, _RateState())
            if now < state.locked_until:
                return
            state.failures += 1
            if state.failures >= MAX_FAILURES:
                delay = min(
                    MAX_LOCKOUT_SECONDS,
                    BASE_LOCKOUT_SECONDS * (2 ** min(state.lock_count, 4)),
                )
                state.locked_until = now + delay
                state.failures = 0
                state.lock_count += 1

    def reset_rate(self, ip: str) -> None:
        with self._lock:
            self._rate.pop(ip, None)
