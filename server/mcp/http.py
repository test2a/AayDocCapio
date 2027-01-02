# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Streamable HTTP transport, bearer-token auth and client tracking (F-75).

The server only ever listens on 127.0.0.1. Every request must carry the
vault-stored MCP access token as ``Authorization: Bearer <token>``. The MCP
SDK's DNS-rebinding protection additionally restricts the Host and Origin
headers to loopback addresses.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import secrets
import threading
import time
from typing import Any

from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings

from .context import MCP_TOKEN_KEY
from .server import build_mcp_server

logger = logging.getLogger(__name__)

MCP_PATH = "/mcp"
SESSION_TTL_SECONDS = 1800.0
_MAX_TRACKED_SESSIONS = 200


# ---------------------------------------------------------------------------
# Access token helpers (stored encrypted in the shared vault)
# ---------------------------------------------------------------------------

def generate_mcp_token() -> str:
    return secrets.token_urlsafe(32)


def get_mcp_token(vault) -> str:
    encrypted = ""
    try:
        encrypted = vault.get_setting(MCP_TOKEN_KEY, "") or ""
    except Exception:
        return ""
    if not encrypted:
        return ""
    try:
        return vault.decrypt_password(encrypted) or ""
    except Exception:
        return ""


def ensure_mcp_token(vault) -> str:
    token = get_mcp_token(vault)
    if token:
        return token
    token = generate_mcp_token()
    vault.update_setting(MCP_TOKEN_KEY, vault.encrypt_password(token))
    return token


def rotate_mcp_token(vault) -> str:
    token = generate_mcp_token()
    vault.update_setting(MCP_TOKEN_KEY, vault.encrypt_password(token))
    return token


# ---------------------------------------------------------------------------
# ASGI helpers
# ---------------------------------------------------------------------------

def _header_map(scope: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for raw_key, raw_value in scope.get("headers") or []:
        key = bytes(raw_key).decode("latin-1").lower()
        if key not in out:
            out[key] = bytes(raw_value).decode("latin-1")
    return out


async def _send_json(
    send,
    status: int,
    payload: dict[str, Any],
    extra_headers: list[tuple[bytes, bytes]] | None = None,
) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers: list[tuple[bytes, bytes]] = [
        (b"content-type", b"application/json; charset=utf-8"),
        (b"content-length", str(len(body)).encode("ascii")),
        (b"cache-control", b"no-store"),
    ]
    headers.extend(extra_headers or [])
    await send({"type": "http.response.start", "status": int(status), "headers": headers})
    await send({"type": "http.response.body", "body": body})


class McpHttpApp:
    """ASGI application for the local MCP Streamable HTTP endpoint."""

    def __init__(
        self,
        ctx,
        token: str,
        *,
        port: int = 0,
        audit=None,
        session_ttl: float = SESSION_TTL_SECONDS,
    ):
        self.ctx = ctx
        self._token = str(token or "")
        self._audit = audit if audit is not None else getattr(ctx, "audit", None)
        self._session_ttl = float(session_ttl or SESSION_TTL_SECONDS)
        self._lock = threading.RLock()
        self._sessions: dict[str, dict[str, Any]] = {}

        if port:
            origins = [
                f"http://127.0.0.1:{port}",
                f"http://localhost:{port}",
            ]
        else:
            origins = []
        security = TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[
                "127.0.0.1",
                "localhost",
                "127.0.0.1:*",
                "localhost:*",
            ],
            allowed_origins=origins,
        )
        server = build_mcp_server(ctx)
        self._manager = StreamableHTTPSessionManager(
            app=server,
            security_settings=security,
            session_idle_timeout=self._session_ttl,
        )

    # -- auth ------------------------------------------------------------------

    def _expected_token(self) -> str:
        # Read live so rotating the token in Settings takes effect immediately.
        try:
            current = get_mcp_token(self.ctx.vault)
        except Exception:
            current = ""
        return current or self._token

    def _is_authorized(self, headers: dict[str, str]) -> bool:
        expected = self._expected_token()
        if not expected:
            return False
        header = (headers.get("authorization") or "").strip()
        scheme, _, candidate = header.partition(" ")
        if scheme.lower() != "bearer":
            return False
        candidate = candidate.strip()
        if not candidate:
            return False
        return hmac.compare_digest(
            candidate.encode("utf-8"), expected.encode("utf-8")
        )

    def _audit_auth_failure(self, scope: dict[str, Any], headers: dict[str, str]) -> None:
        if self._audit is None:
            return
        try:
            ua = (headers.get("user-agent") or "http")[:120]
            self._audit.record(
                action="http_request",
                transport="http",
                client=ua,
                tool="",
                tier="read",
                arguments={
                    "method": str(scope.get("method") or "").upper(),
                    "path": str(scope.get("path") or ""),
                },
                ok=False,
                error_code="unauthorized",
                error_message="Missing or invalid MCP access token.",
                duration_ms=0.0,
            )
        except Exception:
            pass

    # -- session tracking -----------------------------------------------------

    def _touch_session(self, session_id: str, label: str = "") -> None:
        if not session_id:
            return
        now = time.monotonic()
        with self._lock:
            entry = self._sessions.get(session_id)
            if entry is None:
                if len(self._sessions) >= _MAX_TRACKED_SESSIONS:
                    self._prune_locked(now)
                entry = {"first_seen": now, "label": label or "mcp-client"}
                self._sessions[session_id] = entry
            entry["last_seen"] = now
            if label:
                entry["label"] = label

    def _remove_session(self, session_id: str) -> None:
        if not session_id:
            return
        with self._lock:
            self._sessions.pop(session_id, None)

    def _prune_locked(self, now: float) -> None:
        cutoff = now - self._session_ttl
        stale = [
            sid for sid, entry in self._sessions.items()
            if float(entry.get("last_seen") or 0.0) < cutoff
        ]
        for sid in stale:
            self._sessions.pop(sid, None)

    def connected_count(self) -> int:
        now = time.monotonic()
        with self._lock:
            self._prune_locked(now)
            return len(self._sessions)

    def sessions(self) -> list[dict[str, Any]]:
        now = time.monotonic()
        with self._lock:
            self._prune_locked(now)
            return [
                {
                    "connected_for_s": round(max(0.0, now - float(entry.get("first_seen") or now)), 1),
                    "last_seen_s_ago": round(max(0.0, now - float(entry.get("last_seen") or now)), 1),
                    "client": str(entry.get("label") or "mcp-client"),
                }
                for entry in self._sessions.values()
            ]

    # -- lifespan -------------------------------------------------------------

    async def _lifespan(self, scope, receive, send) -> None:
        started = asyncio.Event()
        stop = asyncio.Event()
        failures: list[BaseException] = []

        async def _runner() -> None:
            try:
                async with self._manager.run():
                    started.set()
                    await stop.wait()
            except BaseException as exc:  # noqa: BLE001 - reported to uvicorn
                failures.append(exc)
                started.set()

        task = asyncio.create_task(_runner(), name="aaydoc-mcp-session-manager")
        try:
            message = await receive()
            if message.get("type") != "lifespan.startup":
                return
            await started.wait()
            if failures:
                await send({
                    "type": "lifespan.startup.failed",
                    "message": str(failures[0]),
                })
                return
            await send({"type": "lifespan.startup.complete"})
            message = await receive()
            if message.get("type") == "lifespan.shutdown":
                stop.set()
                try:
                    await asyncio.wait_for(task, timeout=5.0)
                except asyncio.TimeoutError:
                    task.cancel()
                await send({"type": "lifespan.shutdown.complete"})
        except Exception as exc:  # noqa: BLE001
            if not task.done():
                stop.set()
                task.cancel()
            try:
                await send({
                    "type": "lifespan.startup.failed",
                    "message": str(exc),
                })
            except Exception:
                pass

    # -- ASGI entry point -----------------------------------------------------

    async def __call__(self, scope, receive, send) -> None:
        scope_type = scope.get("type")
        if scope_type == "lifespan":
            await self._lifespan(scope, receive, send)
            return
        if scope_type != "http":
            return

        path = str(scope.get("path") or "")
        if path not in (MCP_PATH, MCP_PATH + "/"):
            await _send_json(
                send,
                404,
                {
                    "ok": False,
                    "error": {
                        "code": "not_found",
                        "message": f"The MCP endpoint is {MCP_PATH}.",
                    },
                },
            )
            return

        headers = _header_map(scope)
        if not self._is_authorized(headers):
            self._audit_auth_failure(scope, headers)
            await _send_json(
                send,
                401,
                {
                    "ok": False,
                    "error": {
                        "code": "unauthorized",
                        "message": (
                            "A valid MCP access token is required. Send "
                            "Authorization: Bearer <token>."
                        ),
                    },
                },
                extra_headers=[(b"www-authenticate", b"Bearer")],
            )
            return

        method = str(scope.get("method") or "GET").upper()
        incoming_sid = (headers.get("mcp-session-id") or "").strip()
        client_label = (headers.get("user-agent") or "").strip()[:120] or "mcp-client"
        captured = {"sid": "", "status": 0, "started": False}

        async def _wrapped_send(message: dict[str, Any]) -> None:
            if message.get("type") == "http.response.start":
                captured["status"] = int(message.get("status") or 0)
                captured["started"] = True
                for raw_key, raw_value in message.get("headers") or []:
                    if bytes(raw_key).lower() == b"mcp-session-id":
                        captured["sid"] = bytes(raw_value).decode("latin-1").strip()
            await send(message)

        try:
            await self._manager.handle_request(scope, receive, _wrapped_send)
        except Exception:  # noqa: BLE001 - never leak stack traces to clients
            logger.exception("MCP HTTP request failed")
            if not captured["started"]:
                try:
                    await _send_json(
                        send,
                        500,
                        {
                            "ok": False,
                            "error": {
                                "code": "internal_error",
                                "message": "The MCP request could not be completed.",
                            },
                        },
                    )
                except Exception:
                    pass
        finally:
            status = captured["status"]
            ok = 200 <= status < 300
            if method == "DELETE" and incoming_sid and ok:
                self._remove_session(incoming_sid)
            elif ok:
                session_id = captured["sid"] or incoming_sid
                if session_id:
                    self._touch_session(session_id, client_label)


def create_mcp_http_app(
    ctx,
    token: str,
    *,
    port: int = 0,
    audit=None,
    session_ttl: float = SESSION_TTL_SECONDS,
) -> McpHttpApp:
    """Build one ASGI app (and session manager) for a server start."""
    return McpHttpApp(
        ctx,
        token,
        port=port,
        audit=audit,
        session_ttl=session_ttl,
    )


__all__ = [
    "MCP_PATH",
    "McpHttpApp",
    "create_mcp_http_app",
    "ensure_mcp_token",
    "generate_mcp_token",
    "get_mcp_token",
    "rotate_mcp_token",
]
