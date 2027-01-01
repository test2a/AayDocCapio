# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Navigation and dashboard widget registry for the web interface (F-74).

Built-in entries are registered first. Phase 4 adds discovery of local plugin
packages under ``plugins/``: each enabled plugin module exposes
``register(api)`` and can add nav entries, dashboard widgets and API routers
without editing any core frontend file. A broken plugin is logged and skipped.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

NAV_ITEMS = [
    {
        "id": "dashboard",
        "label": "Dashboard",
        "path": "/",
        "icon": "layout-dashboard",
        "available": True,
    },
    {
        "id": "clients",
        "label": "Clients",
        "path": "/clients",
        "icon": "users",
        "available": True,
    },
    {
        "id": "downloads",
        "label": "Downloads",
        "path": "/downloads",
        "icon": "download",
        "available": True,
    },
    {
        "id": "documents",
        "label": "Documents",
        "path": "/documents",
        "icon": "files",
        "available": True,
    },
    {
        "id": "income-tax",
        "label": "Income Tax",
        "path": "/income-tax",
        "icon": "landmark",
        "available": True,
    },
    {
        "id": "gst",
        "label": "GST",
        "path": "/gst",
        "icon": "receipt",
        "available": True,
    },
    {
        "id": "tds",
        "label": "TDS",
        "path": "/tds",
        "icon": "percent",
        "available": True,
    },
    {
        "id": "litigation",
        "label": "Litigation",
        "path": "/litigation",
        "icon": "scale",
        "available": True,
    },
    {
        "id": "mail",
        "label": "Mail Docs",
        "path": "/mail",
        "icon": "mail",
        "available": True,
    },
    {
        "id": "activity",
        "label": "Activity Log",
        "path": "/activity",
        "icon": "activity",
        "available": True,
    },
    {
        "id": "help",
        "label": "Help",
        "path": "/help",
        "icon": "help",
        "available": True,
    },
    {
        "id": "settings",
        "label": "Settings",
        "path": "/settings",
        "icon": "settings",
        "available": True,
    },
]

WIDGETS = [
    {
        "id": "client-count",
        "title": "Clients",
        "description": "Number of clients saved in the vault.",
        "kind": "stat",
        "defaultSize": {"w": 3, "h": 2},
        "minSize": {"w": 2, "h": 2},
        "order": 10,
    },
    {
        "id": "queue-status",
        "title": "Download queue",
        "description": "Active and queued download jobs.",
        "kind": "stat",
        "defaultSize": {"w": 3, "h": 2},
        "minSize": {"w": 2, "h": 2},
        "order": 20,
    },
    {
        "id": "recent-jobs",
        "title": "Recent downloads",
        "description": "The latest download jobs and their progress.",
        "kind": "list",
        "defaultSize": {"w": 3, "h": 2},
        "minSize": {"w": 2, "h": 2},
        "order": 25,
    },
    {
        "id": "server-status",
        "title": "Server",
        "description": "Web server status and reachable addresses.",
        "kind": "stat",
        "defaultSize": {"w": 3, "h": 2},
        "minSize": {"w": 2, "h": 2},
        "order": 30,
    },
    {
        "id": "sample-notice",
        "title": "Welcome",
        "description": "Getting-started note for this workspace.",
        "kind": "markdown",
        "defaultSize": {"w": 3, "h": 2},
        "minSize": {"w": 2, "h": 2},
        "order": 40,
    },
]

PLUGINS_DIR = Path(__file__).resolve().parents[1] / "plugins"


def normalize_enabled_plugins(value) -> list[str]:
    if not value:
        return []
    if isinstance(value, str):
        items = value.split(",")
    elif isinstance(value, (list, tuple, set)):
        items = list(value)
    else:
        return []
    out = []
    for item in items:
        name = str(item or "").strip()
        if name and name not in out:
            out.append(name)
    return out


class PluginAPI:
    """Small API handed to each plugin's ``register(api)`` function."""

    def __init__(self, registry: "Registry", plugin_id: str, vault=None, log=None):
        self.registry = registry
        self.vault = vault
        self.log = log
        self.plugin_id = plugin_id

    def add_nav(self, item: dict, **extra) -> None:
        entry = {**dict(item or {}), **extra}
        entry.setdefault("plugin", self.plugin_id)
        self.registry.add_nav(entry)

    def add_widget(self, widget: dict, **extra) -> None:
        entry = {**dict(widget or {}), **extra}
        entry["plugin"] = self.plugin_id
        self.registry.add_widget(entry)

    def add_router(self, router) -> None:
        self.registry.add_router(router, self.plugin_id)

    # Short aliases for plugin authors.
    def nav(self, item: dict, **extra) -> None:
        self.add_nav(item, **extra)

    def widget(self, widget: dict, **extra) -> None:
        self.add_widget(widget, **extra)

    def router(self, router) -> None:
        self.add_router(router)

    def log_message(self, message: str) -> None:
        if self.log:
            try:
                self.log(f"[WebPlugin:{self.plugin_id}] {message}")
            except Exception:
                pass


class Registry:
    def __init__(self, *, vault=None, log=None):
        self.vault = vault
        self.log = log
        self._nav: list[dict] = [dict(item) for item in NAV_ITEMS]
        self._widgets: list[dict] = [dict(item) for item in WIDGETS]
        self._routers: list[tuple[object, str]] = []
        self.plugins: list[dict] = []

    def _log(self, message: str) -> None:
        if self.log:
            try:
                self.log(message)
            except Exception:
                pass

    def add_nav(self, item: dict) -> None:
        if not isinstance(item, dict):
            return
        item_id = str(item.get("id") or "").strip()
        path = str(item.get("path") or "").strip()
        label = str(item.get("label") or "").strip()
        if not item_id or not path or not label:
            return
        entry = {
            "id": item_id,
            "label": label,
            "path": path,
            "icon": str(item.get("icon") or "circle"),
            "available": bool(item.get("available", True)),
        }
        if item.get("dataEndpoint"):
            entry["dataEndpoint"] = str(item["dataEndpoint"])
        if item.get("plugin"):
            entry["plugin"] = str(item["plugin"])
        self._nav = [n for n in self._nav if n.get("id") != item_id and n.get("path") != path]
        self._nav.append(entry)

    def add_widget(self, widget: dict) -> None:
        if not isinstance(widget, dict):
            return
        widget_id = str(widget.get("id") or "").strip()
        title = str(widget.get("title") or "").strip()
        if not widget_id or not title:
            return
        default_size = widget.get("defaultSize") or {"w": 3, "h": 2}
        min_size = widget.get("minSize") or {"w": 2, "h": 2}
        try:
            w = max(1, min(3, int(default_size.get("w", 3))))
            h = max(1, min(4, int(default_size.get("h", 2))))
            min_w = max(1, min(w, int(min_size.get("w", 1))))
            min_h = max(1, min(h, int(min_size.get("h", 1))))
        except (TypeError, ValueError, AttributeError):
            w, h, min_w, min_h = 3, 2, 2, 2
        entry = {
            "id": widget_id,
            "title": title,
            "description": str(widget.get("description") or ""),
            "kind": str(widget.get("kind") or "stat"),
            "defaultSize": {"w": w, "h": h},
            "minSize": {"w": min_w, "h": min_h},
            "order": int(widget.get("order") or 100),
        }
        if widget.get("dataEndpoint"):
            entry["dataEndpoint"] = str(widget["dataEndpoint"])
        if widget.get("configSchema"):
            entry["configSchema"] = widget["configSchema"]
        if widget.get("permissions"):
            entry["permissions"] = widget["permissions"]
        if widget.get("plugin"):
            entry["plugin"] = str(widget["plugin"])
        self._widgets = [w for w in self._widgets if w.get("id") != widget_id]
        self._widgets.append(entry)

    def add_router(self, router, plugin_id: str = "") -> None:
        if router is not None:
            self._routers.append((router, plugin_id))

    @property
    def routers(self) -> list:
        return [(router, plugin_id) for router, plugin_id in self._routers]

    def nav_items(self) -> list[dict]:
        return [dict(item) for item in self._nav]

    def widgets(self) -> list[dict]:
        return [dict(item) for item in self._widgets]

    def get_registry(self) -> dict:
        return {
            "version": 1,
            "widgets": sorted(self.widgets(), key=lambda item: item.get("order", 0)),
            "plugins": list(self.plugins),
        }


def _looks_like_package(path: Path) -> bool:
    return path.is_dir() and not path.name.startswith(("_", ".")) and (
        (path / "__init__.py").is_file() or (path / "plugin.py").is_file())


def discover_plugins(plugins_dir: Path | None = None) -> list[Path]:
    directory = Path(plugins_dir) if plugins_dir is not None else PLUGINS_DIR
    if not directory.is_dir():
        return []
    return sorted(p for p in directory.iterdir() if _looks_like_package(p))


def _load_plugin(module_path: Path, plugin_id: str):
    entry = module_path / "__init__.py"
    if not entry.is_file():
        entry = module_path / "plugin.py"
    mod_name = f"aaydoc_plugin_{plugin_id}"
    spec = importlib.util.spec_from_file_location(
        mod_name, str(entry), submodule_search_locations=[str(module_path)])
    if spec is None or spec.loader is None:
        raise ImportError("plugin entry point could not be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(mod_name, None)
        raise
    return module


def load_plugins(registry: Registry, enabled: list[str] | None = None,
                 plugins_dir: Path | None = None) -> None:
    """Load enabled local plugins into ``registry``; broken plugins are skipped."""
    directory = Path(plugins_dir) if plugins_dir is not None else PLUGINS_DIR
    enabled_ids = normalize_enabled_plugins(enabled)
    if not enabled_ids:
        return
    available = {path.name: path for path in discover_plugins(directory)}
    for plugin_id in enabled_ids:
        path = available.get(plugin_id)
        if path is None:
            registry._log(f"[Web] Plugin '{plugin_id}' is not installed; skipped.")
            continue
        try:
            module = _load_plugin(path, plugin_id)
            api = PluginAPI(registry, plugin_id, vault=registry.vault, log=registry.log)
            register = getattr(module, "register", None)
            if callable(register):
                register(api)
            elif hasattr(module, "router"):
                api.add_router(module.router)
                for item in getattr(module, "NAV", []) or []:
                    api.add_nav(item)
                for widget in getattr(module, "WIDGETS", []) or []:
                    api.add_widget(widget)
            else:
                raise RuntimeError("plugin does not define register(api)")
            meta = getattr(module, "PLUGIN", {}) or {}
            registry.plugins.append({
                "id": plugin_id,
                "name": str(meta.get("name") or plugin_id),
                "description": str(meta.get("description") or ""),
            })
            registry._log(f"[Web] Plugin loaded: {plugin_id}")
        except Exception as exc:  # noqa: BLE001 - a broken plugin must not take the app down
            registry._log(f"[Web] Plugin '{plugin_id}' failed to load: {exc}")


def build_registry(vault=None, log=None, *, plugins_dir: Path | None = None,
                   enabled_plugins: list[str] | str | None = None) -> Registry:
    registry = Registry(vault=vault, log=log)
    if enabled_plugins is None and vault is not None:
        try:
            enabled_plugins = vault.get_setting("web_plugins", [])
        except Exception:
            enabled_plugins = []
    if enabled_plugins:
        load_plugins(registry, enabled_plugins, plugins_dir=plugins_dir)
    return registry


def get_nav_items() -> list[dict]:
    return [dict(item) for item in NAV_ITEMS]


def get_widgets() -> list[dict]:
    return [dict(item) for item in WIDGETS]


def get_registry() -> dict:
    return {"version": 1, "widgets": get_widgets(), "plugins": []}
