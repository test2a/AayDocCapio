# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""FastAPI application for the local AayDocCapio web interface (F-74)."""

from __future__ import annotations

import socket
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel

from .auth import (
    PROFILE_COOKIE,
    SESSION_COOKIE,
    SESSION_TTL_SECONDS,
    AuthManager,
    Session,
)
from .net import BindPlan
from .prefs import VALID_DEFAULT_PAGES, VALID_THEMES, PreferencesStore
from .registry import build_registry, get_nav_items, get_registry

REQUEST_HEADER_NAME = "X-Requested-With"
REQUEST_HEADER_VALUE = "AayDocCapioWeb"

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; "
        "style-src 'self' 'unsafe-inline'; font-src 'self'; "
        "connect-src 'self'; base-uri 'self'; form-action 'self'; "
        "frame-ancestors 'none'"
    ),
}

NOT_BUILT_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>AayDocCapio web interface</title>
  <style>
    body { font-family: Arial, sans-serif; margin: 0; background: #111827; color: #f9fafb; }
    main { max-width: 640px; margin: 12vh auto; padding: 32px; line-height: 1.6; }
    code { background: #1f2937; padding: 2px 6px; border-radius: 4px; }
  </style>
</head>
<body>
  <main>
    <h1>AayDocCapio web interface</h1>
    <p>The web interface files are not built yet.</p>
    <p>If you run from source, build the frontend once:</p>
    <p><code>cd web</code><br><code>npm install</code><br><code>npm run build</code></p>
    <p>Then restart AayDocCapio. The desktop app keeps working normally.</p>
  </main>
</body>
</html>
"""


@dataclass
class AppContext:
    vault: Any
    prefs: PreferencesStore
    auth: AuthManager
    version: str
    static_dir: str
    bind: BindPlan
    allowed_hosts: set[str] = field(default_factory=set)
    log: Callable[[str], None] | None = None
    jobs: Any = None
    registry: Any = None
    restart_callback: Callable[[], None] | None = None
    # F-75: optional local MCP server controller owned by the desktop app.
    mcp_controller: Any = None
    mcp_restart_callback: Callable[[], None] | None = None

    @property
    def index_path(self) -> Path:
        return Path(self.static_dir) / "index.html"

    @property
    def frontend_built(self) -> bool:
        return self.index_path.is_file()


class LoginBody(BaseModel):
    token: str = ""


class ProfileBody(BaseModel):
    name: str = ""


class PreferencesBody(BaseModel):
    theme: str | None = None
    default_page: str | None = None
    dashboard: dict[str, Any] | None = None


def _host_only(value: str | None) -> str:
    if not value:
        return ""
    text = value.strip().lower()
    if text.startswith("["):
        end = text.find("]")
        return text[1:end] if end != -1 else text
    if text.count(":") == 1:
        return text.split(":", 1)[0]
    return text


def _allowed_hostnames(ctx: AppContext) -> set[str]:
    names = {"127.0.0.1", "localhost", _host_only(ctx.bind.host)}
    names.add(socket.gethostname().lower())
    try:
        names.add(socket.getfqdn().lower())
    except OSError:
        pass
    names.update(_host_only(h) for h in ctx.allowed_hosts)
    return {name for name in names if name}


def _public_profile(profile: dict | None) -> dict | None:
    if not profile:
        return None
    return {"id": profile["id"], "name": profile.get("name", "")}


def _clean_origin(origin: str) -> tuple[str, str] | None:
    try:
        parsed = urlparse(origin.strip())
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None
    return parsed.scheme, parsed.hostname.lower()


def create_app(ctx: AppContext) -> FastAPI:
    app = FastAPI(
        title="AayDocCapio Web",
        version=ctx.version,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.ctx = ctx
    if ctx.registry is None:
        ctx.registry = build_registry(vault=ctx.vault, log=ctx.log)
    allowed_hosts = _allowed_hostnames(ctx)

    @app.middleware("http")
    async def security_middleware(request: Request, call_next):
        host = _host_only(request.headers.get("host"))
        if host not in allowed_hosts:
            return JSONResponse(
                status_code=400,
                content={"detail": "This address is not allowed to open AayDocCapio."},
            )

        path = request.url.path or "/"
        if path.startswith("/api/") and request.method not in ("GET", "HEAD", "OPTIONS"):
            if request.headers.get(REQUEST_HEADER_NAME) != REQUEST_HEADER_VALUE:
                return JSONResponse(
                    status_code=400,
                    content={"detail": "Missing or invalid request header."},
                )
            origin = request.headers.get("origin")
            if origin:
                parsed = _clean_origin(origin)
                if parsed is None or parsed[1] not in allowed_hosts:
                    return JSONResponse(
                        status_code=403,
                        content={"detail": "Request origin not allowed."},
                    )

        response = await call_next(request)
        for key, value in SECURITY_HEADERS.items():
            response.headers.setdefault(key, value)
        if path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    def _session_cookie(response: Response, session: Session) -> None:
        response.set_cookie(
            key=SESSION_COOKIE,
            value=ctx.auth.cookie_value(session.sid),
            max_age=SESSION_TTL_SECONDS,
            httponly=True,
            samesite="strict",
            path="/",
        )

    def resolve_session(request: Request, response: Response) -> Session | None:
        session = ctx.auth.get_session(request.cookies.get(SESSION_COOKIE))
        if session is None and ctx.auth.auth_mode == "open":
            session = ctx.auth.create_session()
            _session_cookie(response, session)
        return session

    def require_auth(request: Request, response: Response) -> Session:
        session = resolve_session(request, response)
        if session is None:
            raise HTTPException(status_code=401, detail="Sign in required.")
        return session

    def session_profile(request: Request) -> dict | None:
        return ctx.prefs.get_profile(request.cookies.get(PROFILE_COOKIE))

    # -- plugin routers (Phase 4) -------------------------------------------
    for plugin_router, plugin_id in ctx.registry.routers:
        try:
            app.include_router(plugin_router, dependencies=[Depends(require_auth)])
        except Exception as exc:
            if ctx.log:
                ctx.log(f"[Web] Plugin '{plugin_id}' router could not load: {exc}")

    # -- public -----------------------------------------------------------------

    @app.get("/api/health")
    def health():
        return {
            "status": "ok",
            "app": "AayDocCapio",
            "version": ctx.version,
            "frontend_built": ctx.frontend_built,
            "auth_mode": ctx.auth.auth_mode,
            "lan": ctx.bind.lan,
        }

    @app.get("/api/auth/session")
    def auth_session(request: Request, response: Response):
        session = resolve_session(request, response)
        profile = session_profile(request)
        return {
            "authenticated": session is not None,
            "auth_required": ctx.auth.auth_mode == "token",
            "auth_mode": ctx.auth.auth_mode,
            "profile": _public_profile(profile),
        }

    @app.post("/api/auth/login")
    def auth_login(body: LoginBody, request: Request, response: Response):
        if ctx.auth.auth_mode == "open":
            return {"ok": True}

        ip = request.client.host if request.client else "unknown"
        retry_after = ctx.auth.rate_limited(ip)
        if retry_after > 0:
            raise HTTPException(
                status_code=429,
                detail="Too many tries. Wait a moment and try again.",
                headers={"Retry-After": str(max(1, int(retry_after) + 1))},
            )
        if not ctx.auth.verify_token(body.token.strip()):
            ctx.auth.record_failure(ip)
            raise HTTPException(status_code=401, detail="Incorrect access token.")
        ctx.auth.reset_rate(ip)
        session = ctx.auth.create_session()
        _session_cookie(response, session)
        return {"ok": True}

    @app.post("/api/auth/logout")
    def auth_logout(request: Request, response: Response):
        ctx.auth.drop_session(request.cookies.get(SESSION_COOKIE))
        response.delete_cookie(SESSION_COOKIE, path="/")
        return {"ok": True}

    # -- authenticated ----------------------------------------------------------

    @app.get("/api/me")
    def me(request: Request, session: Session = Depends(require_auth)):
        return {
            "authenticated": True,
            "auth_mode": ctx.auth.auth_mode,
            "is_open": ctx.auth.auth_mode == "open",
            "profile": _public_profile(session_profile(request)),
        }

    @app.post("/api/profile")
    def save_profile(body: ProfileBody, request: Request, response: Response,
                     session: Session = Depends(require_auth)):
        name = body.name.strip()
        if not name or len(name) > 60:
            raise HTTPException(
                status_code=400, detail="Enter a name up to 60 characters.")
        existing = session_profile(request)
        try:
            if existing:
                profile = ctx.prefs.update_profile(existing["id"], name=name)
            else:
                profile = ctx.prefs.create_profile(name)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        response.set_cookie(
            key=PROFILE_COOKIE,
            value=profile["id"],
            max_age=365 * 24 * 60 * 60,
            httponly=True,
            samesite="strict",
            path="/",
        )
        return {"profile": _public_profile(profile)}

    @app.get("/api/nav")
    def nav(session: Session = Depends(require_auth)):
        return {"items": ctx.registry.nav_items()}

    @app.get("/api/registry")
    def registry(session: Session = Depends(require_auth)):
        return ctx.registry.get_registry()

    @app.get("/api/branding")
    def branding(session: Session = Depends(require_auth)):
        firm_name = ""
        try:
            firm_name = str(ctx.vault.get_setting("firm_name", "") or "")
        except Exception:
            firm_name = ""
        return {
            "app_name": "AayDocCapio",
            "firm_name": firm_name,
            "logo_url": None,
        }

    @app.get("/api/overview")
    def overview(session: Session = Depends(require_auth)):
        try:
            client_count = len(ctx.vault.get_all_assessees())
        except Exception:
            client_count = 0
        active_jobs = 0
        queued_jobs = 0
        recent_jobs = []
        jobs = ctx.jobs
        if jobs is not None:
            try:
                active_jobs, queued_jobs = jobs.counts()
                recent_jobs = jobs.list_jobs(limit=5)
            except Exception:
                pass
        return {
            "client_count": client_count,
            "active_jobs": active_jobs,
            "queued_jobs": queued_jobs,
            "recent_jobs": recent_jobs,
            "app_version": ctx.version,
            "auth_mode": ctx.auth.auth_mode,
            "lan_urls": list(ctx.bind.lan_urls),
            "local_urls": list(ctx.bind.local_urls),
        }

    @app.get("/api/preferences")
    def get_preferences(request: Request, session: Session = Depends(require_auth)):
        profile = session_profile(request)
        if not profile:
            return {
                "profile": None,
                "theme": "system",
                "default_page": "/",
                "dashboard": None,
            }
        return {
            "profile": _public_profile(profile),
            "theme": profile.get("theme", "system"),
            "default_page": profile.get("default_page", "/"),
            "dashboard": profile.get("dashboard"),
        }

    @app.put("/api/preferences")
    def put_preferences(body: PreferencesBody, request: Request,
                        session: Session = Depends(require_auth)):
        profile = session_profile(request)
        if not profile:
            raise HTTPException(
                status_code=409, detail="Set a display name first.")
        theme = body.theme
        default_page = body.default_page
        if theme is not None and theme not in VALID_THEMES:
            raise HTTPException(
                status_code=400, detail="Theme must be system, light or dark.")
        if default_page is not None and default_page not in VALID_DEFAULT_PAGES:
            raise HTTPException(
                status_code=400, detail="Choose a valid default page.")
        try:
            updated = ctx.prefs.update_profile(
                profile["id"], theme=theme, default_page=default_page,
                dashboard=body.dashboard)
        except KeyError:
            raise HTTPException(
                status_code=409, detail="Set a display name first.") from None
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        return {
            "profile": _public_profile(updated),
            "theme": updated.get("theme", "system"),
            "default_page": updated.get("default_page", "/"),
            "dashboard": updated.get("dashboard"),
        }

    # -- domain routers (Phase 1+) ------------------------------------------
    try:
        from .routers.clients import router as clients_router
        app.include_router(clients_router)
    except Exception as exc:
        if ctx.log:
            ctx.log(f"[Web] Clients router could not load: {exc}")
    try:
        from .routers.credentials import router as credentials_router
        app.include_router(credentials_router)
    except Exception as exc:
        if ctx.log:
            ctx.log(f"[Web] Credentials router could not load: {exc}")
    try:
        from .routers.jobs import router as jobs_router
        app.include_router(jobs_router)
    except Exception as exc:
        if ctx.log:
            ctx.log(f"[Web] Jobs router could not load: {exc}")
    try:
        from .routers.files import router as files_router
        app.include_router(files_router)
    except Exception as exc:
        if ctx.log:
            ctx.log(f"[Web] Files router could not load: {exc}")
    for _mod_name, _label in (
        ("tax", "Income Tax/TDS"),
        ("gst", "GST"),
        ("litigation", "Litigation"),
        ("mail", "Mail"),
        ("activity", "Activity"),
        ("proceedings", "Proceedings"),
        ("computation", "Computation"),
        ("drafting", "Drafting"),
        ("settings", "Settings"),
        ("system_help", "Help/System"),
    ):
        try:
            _mod = __import__(f"server.routers.{_mod_name}", fromlist=["router"])
            app.include_router(_mod.router)
        except Exception as exc:
            if ctx.log:
                ctx.log(f"[Web] {_label} router could not load: {exc}")

    # -- static frontend --------------------------------------------------------

    @app.get("/{full_path:path}", include_in_schema=False)
    def frontend(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found.")

        root = Path(ctx.static_dir).resolve()
        if not ctx.frontend_built:
            return HTMLResponse(NOT_BUILT_HTML, status_code=200)

        if full_path:
            candidate = (root / full_path).resolve()
            try:
                candidate.relative_to(root)
            except ValueError:
                raise HTTPException(status_code=404, detail="Not found.") from None
            if candidate.is_file():
                headers = {"Cache-Control": "no-cache"}
                if full_path.startswith("assets/"):
                    headers = {"Cache-Control": "public, max-age=31536000, immutable"}
                return FileResponse(candidate, headers=headers)

        return FileResponse(ctx.index_path, headers={"Cache-Control": "no-cache"})

    return app
