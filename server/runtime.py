# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Background runtime thread and web server lifecycle (F-74)."""

from __future__ import annotations

import asyncio
import concurrent.futures
import errno
import os
import socket
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import uvicorn

from .app import AppContext, create_app
from .auth import (
    AuthManager,
    ensure_access_token,
    normalize_access_mode,
)
from .net import (
    DEFAULT_PORT,
    BindPlan,
    normalize_bind_mode,
    resolve_bind,
    validate_port,
)
from .prefs import PreferencesStore

DEFAULT_BIND_MODE = "lan"
# F-74 decision: the user selected open-on-LAN as the default. Access can be
# switched to the shared token from the desktop Settings page at any time.
DEFAULT_ACCESS_MODE = "open"


@dataclass
class WebServerState:
    enabled: bool = False
    running: bool = False
    host: str = ""
    port: int = 0
    urls: list[str] = field(default_factory=list)
    lan_urls: list[str] = field(default_factory=list)
    local_urls: list[str] = field(default_factory=list)
    lan: bool = False
    bind_mode: str = DEFAULT_BIND_MODE
    auth_mode: str = DEFAULT_ACCESS_MODE
    frontend_built: bool = False
    error: str = ""

    @property
    def primary_url(self) -> str:
        return self.urls[0] if self.urls else ""


def _as_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("1", "true", "yes", "on"):
            return True
        if lowered in ("0", "false", "no", "off"):
            return False
    if value is None:
        return default
    return bool(value)


def read_web_settings(vault, overrides: dict | None = None) -> dict:
    """Read and validate the web settings stored in the vault.

    ``overrides`` lets the standalone server apply command-line choices
    without writing them back into the shared vault.
    """
    overrides = overrides or {}
    enabled = _as_bool(
        overrides.get("enabled", vault.get_setting("web_enabled", True)),
        True,
    )
    raw_port = overrides.get("port", vault.get_setting("web_port", DEFAULT_PORT))
    raw_mode = overrides.get(
        "bind_mode", vault.get_setting("web_bind_mode", DEFAULT_BIND_MODE)
    )
    raw_access = overrides.get(
        "access_mode", vault.get_setting("web_access_mode", DEFAULT_ACCESS_MODE)
    )
    return {
        "enabled": enabled,
        "port": validate_port(raw_port),
        "bind_mode": normalize_bind_mode(raw_mode),
        "access_mode": normalize_access_mode(raw_access),
    }


class BackendRuntime:
    """Dedicated background thread with one asyncio event loop."""

    def __init__(self, name: str = "aaydoc-backend-runtime"):
        self._name = name
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._ready = threading.Event()

    @property
    def running(self) -> bool:
        thread = self._thread
        return bool(thread and thread.is_alive() and self._loop is not None)

    @property
    def loop(self) -> asyncio.AbstractEventLoop | None:
        return self._loop

    def start(self, timeout: float = 5.0) -> asyncio.AbstractEventLoop:
        with self._lock:
            if self._thread and self._thread.is_alive() and self._loop:
                return self._loop
            self._ready.clear()
            self._loop = None
            self._thread = threading.Thread(
                target=self._run, name=self._name, daemon=True)
            self._thread.start()
        if not self._ready.wait(timeout):
            raise RuntimeError("The background service did not start in time.")
        loop = self._loop
        if loop is None:
            raise RuntimeError("The background service did not start.")
        return loop

    def _run(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        self._ready.set()
        try:
            loop.run_forever()
        finally:
            pending = [task for task in asyncio.all_tasks(loop) if not task.done()]
            for task in pending:
                task.cancel()
            if pending:
                loop.run_until_complete(
                    asyncio.gather(*pending, return_exceptions=True))
            loop.close()
            self._loop = None

    def stop(self, timeout: float = 5.0) -> None:
        with self._lock:
            loop = self._loop
            thread = self._thread
            if loop is None or thread is None:
                return
        try:
            loop.call_soon_threadsafe(loop.stop)
        except RuntimeError:
            pass
        thread.join(timeout)
        with self._lock:
            if not thread.is_alive():
                self._thread = None
                self._loop = None


class _QuietServer(uvicorn.Server):
    def install_signal_handlers(self) -> None:  # pragma: no cover - thread only
        return


class WebServerController:
    """Starts, stops and reports the in-process web server."""

    def __init__(
        self,
        *,
        vault,
        runtime: BackendRuntime,
        static_dir: str,
        version: str,
        prefs_path: str | None = None,
        log: Callable[[str], None] | None = None,
        settings_override: dict | None = None,
        mcp_controller: Any = None,
    ):
        self.vault = vault
        self.runtime = runtime
        self.static_dir = static_dir
        self.version = version
        self.prefs_path = prefs_path
        self.log = log
        self.settings_override = dict(settings_override or {})
        self.mcp_controller = mcp_controller
        self._lock = threading.RLock()
        self._server: _QuietServer | None = None
        self._serve_future: concurrent.futures.Future | None = None
        self._sock: socket.socket | None = None
        self._ctx: AppContext | None = None
        self._jobs = None
        self._state = WebServerState()

    def _emit(self, message: str) -> None:
        if self.log:
            try:
                self.log(message)
            except Exception:
                pass

    @property
    def state(self) -> WebServerState:
        with self._lock:
            state = self._state
            return WebServerState(
                enabled=state.enabled,
                running=state.running,
                host=state.host,
                port=state.port,
                urls=list(state.urls),
                lan_urls=list(state.lan_urls),
                local_urls=list(state.local_urls),
                lan=state.lan,
                bind_mode=state.bind_mode,
                auth_mode=state.auth_mode,
                frontend_built=state.frontend_built,
                error=state.error,
            )

    def _stop_locked(self) -> None:
        server = self._server
        future = self._serve_future
        sock = self._sock
        ctx = self._ctx
        jobs = self._jobs
        self._server = None
        self._serve_future = None
        self._sock = None
        self._ctx = None
        self._jobs = None
        if jobs is not None:
            try:
                jobs.shutdown()
            except Exception:
                pass
        if ctx is not None:
            ctx.auth.clear_sessions()
        if server is not None:
            server.should_exit = True
        if future is not None:
            try:
                future.result(timeout=5)
            except concurrent.futures.TimeoutError:
                try:
                    future.cancel()
                except Exception:
                    pass
            except Exception:
                pass
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

    def start(self) -> WebServerState:
        with self._lock:
            self._stop_locked()
            state = WebServerState()

            try:
                settings = read_web_settings(self.vault, self.settings_override)
            except ValueError as exc:
                state.enabled = True
                state.error = str(exc)
                self._state = state
                self._emit(f"[Web] Could not start the web interface: {exc}")
                return self.state

            state.auth_mode = settings["access_mode"]
            state.bind_mode = settings["bind_mode"]
            static_dir = os.path.abspath(self.static_dir)
            state.frontend_built = os.path.isfile(
                os.path.join(static_dir, "index.html"))

            if not settings["enabled"]:
                state.enabled = False
                self._state = state
                self._emit("[Web] Web interface is disabled in Settings.")
                return self.state

            state.enabled = True
            try:
                bind: BindPlan = resolve_bind(
                    settings["bind_mode"], settings["port"])
            except ValueError as exc:
                state.error = str(exc)
                self._state = state
                self._emit(f"[Web] Could not start the web interface: {exc}")
                return self.state

            state.host = bind.host
            state.port = bind.port
            state.urls = list(bind.urls)
            state.lan_urls = list(bind.lan_urls)
            state.local_urls = list(bind.local_urls)
            state.lan = bind.lan

            sock = None
            try:
                if state.auth_mode == "token":
                    ensure_access_token(self.vault)

                try:
                    self.runtime.start()
                except Exception as exc:
                    state.error = "The background service could not start."
                    self._state = state
                    self._emit(f"[Web] Could not start: {exc}")
                    return self.state

                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                if os.name != "nt":
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind((bind.host, bind.port))
                sock.listen(2048)
                sock.setblocking(False)

                prefs_path = self.prefs_path or os.path.join(
                    os.path.dirname(os.path.abspath(self.vault.vault_file)),
                    "web_preferences.json",
                )
                prefs = PreferencesStore(prefs_path)
                auth = AuthManager(self.vault, auth_mode=state.auth_mode)
                jobs = None
                try:
                    from core.jobs import JobQueue
                    from .job_runner import create_job_runner
                    jobs = JobQueue(
                        runner=create_job_runner(self.vault, log=self.log),
                        loop=self.runtime.loop,
                        history_path=os.path.join(
                            os.path.dirname(os.path.abspath(self.vault.vault_file)),
                            "web_jobs.json"),
                    )
                    jobs.start()
                except Exception as exc:
                    jobs = None
                    self._emit(f"[Web] Job queue could not start: {exc}")
                ctx = AppContext(
                    vault=self.vault,
                    prefs=prefs,
                    auth=auth,
                    version=self.version,
                    static_dir=static_dir,
                    bind=bind,
                    log=self.log,
                    jobs=jobs,
                )
                ctx.restart_callback = self.restart
                if self.mcp_controller is not None:
                    ctx.mcp_controller = self.mcp_controller
                    ctx.mcp_restart_callback = self.mcp_controller.restart
                self._jobs = jobs
                app = create_app(ctx)
                config = uvicorn.Config(
                    app,
                    host=bind.host,
                    port=bind.port,
                    log_config=None,
                    access_log=False,
                    server_header=False,
                    proxy_headers=False,
                    lifespan="on",
                )
                server = _QuietServer(config)
                loop = self.runtime.loop
                if loop is None:
                    raise RuntimeError("The background service is not running.")
                future = asyncio.run_coroutine_threadsafe(
                    server.serve(sockets=[sock]), loop)

                deadline = time.monotonic() + 5.0
                while not server.started and time.monotonic() < deadline:
                    if future.done():
                        break
                    time.sleep(0.02)

                if not server.started:
                    detail = ""
                    if future.done():
                        try:
                            future.result(timeout=0.1)
                        except Exception as exc:
                            detail = str(exc)
                    server.should_exit = True
                    try:
                        sock.close()
                    except OSError:
                        pass
                    state.error = "The web server did not start in time."
                    if detail:
                        state.error = f"{state.error} {detail}".strip()
                    self._state = state
                    self._emit(f"[Web] Could not start the web server: {state.error}")
                    return self.state

                state.running = True
                self._server = server
                self._serve_future = future
                self._sock = sock
                self._ctx = ctx
                self._state = state
                self._log_started(state)

                # Reflect a late server failure in a future state read.
                def _watch(fut: concurrent.futures.Future) -> None:
                    try:
                        fut.result()
                    except Exception:
                        pass

                future.add_done_callback(_watch)
                return self.state
            except OSError as exc:
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass
                if exc.errno in (errno.EADDRINUSE, 10048):
                    state.error = (
                        f"Port {bind.port} is already in use. Choose another port "
                        "in Settings > Web Interface.")
                elif exc.errno == errno.EADDRNOTAVAIL or getattr(exc, "winerror", None) == 10049:
                    state.error = (
                        f"Address {bind.host} is not available on this computer. "
                        "Your network address may have changed; reopen Settings to refresh it.")
                else:
                    state.error = f"Could not listen on {bind.host}:{bind.port}: {exc}"
                self._state = state
                self._emit(f"[Web] {state.error}")
                return self.state
            except Exception as exc:
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass
                state.error = f"The web server could not start: {exc}"
                self._state = state
                self._emit(f"[Web] {state.error}")
                return self.state

    def _log_started(self, state: WebServerState) -> None:
        primary = state.primary_url
        self._emit(f"[Web] Web interface running at {primary}")
        if state.lan:
            for url in state.lan_urls:
                self._emit(
                    f"[Web] Reachable on your local network at {url}")
            if state.auth_mode == "open":
                self._emit(
                    "[Web] Warning: access is open on the local network. Anyone "
                    "who can reach this address can open AayDocCapio. Turn on "
                    "the access token or choose This device only in Settings > Web Interface.")
        else:
            self._emit(
                "[Web] Bound to this device only (127.0.0.1); other devices cannot connect.")
        if state.auth_mode == "token":
            self._emit("[Web] Access token is required to sign in.")
        if not state.frontend_built:
            self._emit(
                "[Web] Web interface files are not built yet. Run npm run build in the web folder.")

    def stop(self) -> WebServerState:
        with self._lock:
            self._stop_locked()
            self._state = WebServerState(enabled=self._state.enabled)
            return self.state

    def restart(self) -> WebServerState:
        """Stop and start the server in-process so saved web settings apply."""
        with self._lock:
            self._stop_locked()
            self._state = WebServerState(enabled=self._state.enabled)
        return self.start()

    def shutdown(self) -> None:
        with self._lock:
            self._stop_locked()
            self._state = WebServerState()
        self.runtime.stop()
