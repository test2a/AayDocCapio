# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Assessment / tax year list loading and resolution (F-74 Phase 1).

Extracted from the desktop app so both the desktop and the web backend read
and resolve the same years the same way.
"""

from __future__ import annotations

import json
import os
import shutil


def ay_json_path(app_dir: str, bundled_dir: str) -> str:
    """Path of the writable assessment_years.json, merged with bundled years.

    The bundled copy lists the years shipped with the release; the writable
    copy holds the user's enable/disable choices and any years they added.
    Both are merged so years introduced by a new release show up for existing
    installs while their edits survive.
    """
    writable = os.path.join(app_dir, "assessment_years.json")
    bundled = os.path.join(bundled_dir, "assessment_years.json")

    if os.path.abspath(writable) == os.path.abspath(bundled):
        return writable

    try:
        with open(bundled, "r", encoding="utf-8") as f:
            bundled_entries = json.load(f)
    except Exception:
        return writable

    if not os.path.exists(writable):
        try:
            shutil.copy2(bundled, writable)
        except Exception:
            pass
        return writable

    try:
        with open(writable, "r", encoding="utf-8") as f:
            loaded = json.load(f)
        user_entries = [e for e in loaded if isinstance(e, dict)] if isinstance(loaded, list) else []
        known = {e.get("label") for e in user_entries}
        missing = [
            e for e in bundled_entries
            if isinstance(e, dict) and e.get("label") not in known
        ]
        if missing:
            user_entries.extend(missing)
            with open(writable, "w", encoding="utf-8") as f:
                json.dump(user_entries, f, indent=2)
    except Exception:
        # Never block startup over a bad merge; the user keeps their list.
        pass

    return writable


def load_ay_list(path: str) -> list[dict]:
    """Load and clean the year list, sorted disabled/future first then by year."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            loaded = json.load(f)
        entries = []
        for entry in loaded if isinstance(loaded, list) else []:
            if not isinstance(entry, dict):
                continue
            label = entry.get("label")
            if not isinstance(label, str) or not label.strip():
                # Recover a missing label from the year it describes; drop
                # entries that do not even carry a year.
                year = entry.get("year")
                if not isinstance(year, dict):
                    continue
                value = year.get("AY") or year.get("TY") or year.get("FY") or ""
                kind = "TY" if year.get("TY") else ("AY" if year.get("AY") else "FY")
                if not value:
                    continue
                label = f"{kind} {value}"
                if kind != "FY" and year.get("FY"):
                    label += f" (FY {year['FY']})"
                entry = {**entry, "label": label}
            if not isinstance(entry.get("year"), dict):
                entry = {**entry, "year": {}}
            entries.append(entry)

        def _sort_key(e):
            y = e.get("year", {})
            label_year = (y.get("AY") or y.get("TY") or y.get("FY") or "0000-00")
            try:
                return (0 if not e.get("enabled", True) else 1, -int(str(label_year)[:4]))
            except ValueError:
                return (1, 0)

        return sorted(entries, key=_sort_key)
    except Exception:
        return [
            {"label": "AY 2025-26 (FY 2024-25)", "enabled": True,
             "year": {"AY": "2025-26", "FY": "2024-25"}},
            {"label": "AY 2024-25 (FY 2023-24)", "enabled": True,
             "year": {"AY": "2024-25", "FY": "2023-24"}},
        ]


def resolve_ay_fy(entries: list[dict], label: str) -> tuple:
    """Return (value, fy, year_type, form_type) for a year label.

    ``year_type`` is 'AY' or 'TY'. The form is derived from the year type, not
    read from the year entry, so an installed copy of assessment_years.json
    written by an older release cannot disagree with the code.
    """
    from forms import DEFAULT_FORM, form_for

    for entry in entries or []:
        if entry.get("label") == label:
            year = entry.get("year") or {}
            if year.get("AY"):
                return year["AY"], year.get("FY"), "AY", form_for("AY", year["AY"])
            if year.get("TY"):
                return year["TY"], year.get("FY"), "TY", form_for("TY", year["TY"])
    return None, None, "AY", DEFAULT_FORM


def enabled_year_labels(entries: list[dict]) -> list[str]:
    return [e["label"] for e in entries if e.get("enabled", True) and e.get("label")]


def resolve_year_specs(entries: list[dict], labels: list[str]) -> tuple[list[dict], list[str]]:
    """Resolve labels to year_specs dicts; also returns unresolvable labels."""
    specs = []
    skipped = []
    for label in labels or []:
        ay, fy, year_type, form_type = resolve_ay_fy(entries, label)
        if not ay:
            skipped.append(label)
            continue
        specs.append({
            "ay_label": label,
            "value": ay,
            "fy": fy,
            "year_type": year_type,
            "form_type": form_type,
        })
    return specs, skipped
