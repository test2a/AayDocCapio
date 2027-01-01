# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Per-profile web preferences stored in an atomic JSON file (F-74)."""

from __future__ import annotations

import datetime
import json
import os
import tempfile
import threading
import uuid

VALID_THEMES = ("system", "light", "dark")
VALID_DEFAULT_PAGES = (
    "/", "/clients", "/downloads", "/documents", "/income-tax",
    "/income-tax/proceedings", "/income-tax/computation", "/gst",
    "/gst/proceedings", "/tds", "/litigation", "/litigation/drafting",
    "/mail", "/activity", "/help", "/settings",
)


def clean_dashboard_layout(value) -> dict:
    """Validate and trim a saved dashboard layout from a profile."""
    if value is None:
        return {"widgets": []}
    if not isinstance(value, dict):
        raise ValueError("Dashboard layout is not valid.")
    widgets = value.get("widgets")
    if not isinstance(widgets, list) or len(widgets) > 60:
        raise ValueError("Dashboard layout is not valid.")
    cleaned = []
    seen = set()
    for item in widgets:
        if not isinstance(item, dict):
            raise ValueError("Dashboard layout is not valid.")
        widget_id = str(item.get("id") or "").strip()[:100]
        if not widget_id or widget_id in seen:
            continue
        seen.add(widget_id)
        try:
            w = int(item.get("w", 3))
            h = int(item.get("h", 2))
            order = int(item.get("order", len(cleaned)))
        except (TypeError, ValueError):
            raise ValueError("Dashboard layout is not valid.") from None
        cleaned.append({
            "id": widget_id,
            "w": max(1, min(3, w)),
            "h": max(1, min(4, h)),
            "order": max(0, min(9999, order)),
            "hidden": bool(item.get("hidden", False)),
        })
    return {"widgets": cleaned}


class PreferencesStore:
    def __init__(self, path: str):
        self.path = path
        self._lock = threading.RLock()
        self._data = self._load()

    def _load(self) -> dict:
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if not isinstance(data, dict):
                raise ValueError("preferences root must be an object")
            profiles = data.get("profiles")
            if not isinstance(profiles, dict):
                profiles = {}
            data["profiles"] = profiles
            return data
        except FileNotFoundError:
            return {"profiles": {}}
        except (OSError, ValueError, json.JSONDecodeError):
            return {"profiles": {}}

    def _save(self) -> None:
        directory = os.path.dirname(os.path.abspath(self.path)) or "."
        os.makedirs(directory, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".web_prefs-", suffix=".tmp", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self._data, fh, indent=2)
            os.replace(tmp_name, self.path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def _now(self) -> str:
        return datetime.datetime.now(datetime.timezone.utc).isoformat()

    def get_profile(self, profile_id: str | None) -> dict | None:
        if not profile_id:
            return None
        with self._lock:
            profile = self._data["profiles"].get(profile_id)
            if not isinstance(profile, dict):
                return None
            return {"id": profile_id, **profile}

    def create_profile(self, name: str) -> dict:
        clean = (name or "").strip()
        if not clean or len(clean) > 60:
            raise ValueError("Enter a name up to 60 characters.")
        profile_id = uuid.uuid4().hex
        with self._lock:
            record = {
                "name": clean,
                "theme": "system",
                "default_page": "/",
                "dashboard": None,
                "updated_at": self._now(),
            }
            self._data["profiles"][profile_id] = record
            self._save()
            return {"id": profile_id, **record}

    def update_profile(self, profile_id: str, *, name: str | None = None,
                       theme: str | None = None,
                       default_page: str | None = None,
                       dashboard: dict | None = None) -> dict:
        with self._lock:
            record = self._data["profiles"].get(profile_id)
            if not isinstance(record, dict):
                raise KeyError(profile_id)
            if name is not None:
                clean = name.strip()
                if not clean or len(clean) > 60:
                    raise ValueError("Enter a name up to 60 characters.")
                record["name"] = clean
            if theme is not None:
                if theme not in VALID_THEMES:
                    raise ValueError("Theme must be system, light or dark.")
                record["theme"] = theme
            if default_page is not None:
                if default_page not in VALID_DEFAULT_PAGES:
                    raise ValueError("Choose a valid default page.")
                record["default_page"] = default_page
            if dashboard is not None:
                record["dashboard"] = clean_dashboard_layout(dashboard)
            record["updated_at"] = self._now()
            self._data["profiles"][profile_id] = record
            self._save()
            return {"id": profile_id, **record}
