#!/usr/bin/env python3
# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Check and record dependency licences for AayDocCapio (F-74).

Allowed licences are AGPL-3.0-or-later compatible (permissive, weak-copyleft
MPL/LGPL already shipped by the desktop app, and GPL/AGPL family). Run:

    python scripts/check_licenses.py            # check only (CI)
    python scripts/check_licenses.py --update   # regenerate the inventory
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = ROOT / "requirements.txt"
PACKAGE_LOCK = ROOT / "web" / "package-lock.json"
WEB_NODE_MODULES = ROOT / "web" / "node_modules"
INVENTORY_JSON = ROOT / "Documentation" / "THIRD_PARTY_LICENSES.json"
INVENTORY_MD = ROOT / "Documentation" / "THIRD_PARTY_LICENSES.md"

# SPDX identifiers accepted for dependencies (AGPL-3.0-or-later compatible).
# MPL-2.0 / LGPL-3.0 are weak-copyleft licences already present in the desktop
# app; they are compatible with AGPLv3 when their notice obligations are kept.
ALLOWED_LICENSES = {
    "0BSD",
    "AGPL-3.0-only",
    "AGPL-3.0-or-later",
    "Apache-2.0",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "BlueOak-1.0.0",
    "CC0-1.0",
    "CC-BY-4.0",
    "GPL-3.0-only",
    "GPL-3.0-or-later",
    "ISC",
    "LGPL-2.1-only",
    "LGPL-2.1-or-later",
    "LGPL-3.0-only",
    "LGPL-3.0-or-later",
    "MIT",
    "MIT-0",
    "MIT-CMU",
    "MPL-2.0",
    "PSF-2.0",
    "Python-2.0",
    "Unlicense",
    "Zlib",
}


def _normalize_token(raw: str) -> str:
    token = raw.strip().strip("()").strip()
    if not token:
        return ""
    if token in ALLOWED_LICENSES:
        return token
    lower = token.lower()
    exact = {
        "mit": "MIT",
        "mit license": "MIT",
        "mit-0": "MIT-0",
        "mit-cmu": "MIT-CMU",
        "isc": "ISC",
        "0bsd": "0BSD",
        "apache 2.0": "Apache-2.0",
        "apache-2.0": "Apache-2.0",
        "apache license 2.0": "Apache-2.0",
        "apache license, version 2.0": "Apache-2.0",
        "bsd-2-clause": "BSD-2-Clause",
        "bsd-3-clause": "BSD-3-Clause",
        "bsd 3-clause": "BSD-3-Clause",
        "bsd 2-clause": "BSD-2-Clause",
        "mpl-2.0": "MPL-2.0",
        "mpl 2.0": "MPL-2.0",
        "mozilla public license 2.0 (mpl 2.0)": "MPL-2.0",
        "psf-2.0": "PSF-2.0",
        "python-2.0": "Python-2.0",
        "cc0-1.0": "CC0-1.0",
        "cc-by-4.0": "CC-BY-4.0",
        "blueoak-1.0.0": "BlueOak-1.0.0",
        "unlicense": "Unlicense",
        "zlib": "Zlib",
        "gpl-3.0-only": "GPL-3.0-only",
        "gpl-3.0-or-later": "GPL-3.0-or-later",
        "agpl-3.0-only": "AGPL-3.0-only",
        "agpl-3.0-or-later": "AGPL-3.0-or-later",
        "lgpl-3.0-only": "LGPL-3.0-only",
        "lgpl-3.0-or-later": "LGPL-3.0-or-later",
    }
    if lower in exact:
        return exact[lower]
    if "lgpl" in lower and "3" in lower:
        return "LGPL-3.0-only"
    if "lgpl" in lower and "2.1" in lower:
        return "LGPL-2.1-or-later"
    if "agpl" in lower and "3" in lower:
        return "AGPL-3.0-or-later"
    if "gpl" in lower and "3" in lower:
        return "GPL-3.0-only"
    if "mpl" in lower and "2" in lower:
        return "MPL-2.0"
    if "apache" in lower and "2" in lower:
        return "Apache-2.0"
    if "bsd" in lower and "2" in lower:
        return "BSD-2-Clause"
    if "bsd" in lower and "3" in lower:
        return "BSD-3-Clause"
    if lower == "bsd license":
        return "BSD-3-Clause"
    if "mit-cmu" in lower:
        return "MIT-CMU"
    if lower.startswith("the mit license") or "mit license" in lower:
        return "MIT"
    if "python software foundation" in lower or lower.startswith("psf"):
        return "PSF-2.0"
    if lower.startswith("python-2.0") or "python license" in lower:
        return "Python-2.0"
    if "cc0" in lower:
        return "CC0-1.0"
    if "cc-by-4.0" in lower:
        return "CC-BY-4.0"
    if "blueoak" in lower:
        return "BlueOak-1.0.0"
    if lower in ("unlicense", "the unlicense"):
        return "Unlicense"
    if lower == "zlib":
        return "Zlib"
    return token


_CLASSIFIER_MAP = {
    "License :: OSI Approved :: MIT License": "MIT",
    "License :: OSI Approved :: Apache Software License": "Apache-2.0",
    "License :: OSI Approved :: BSD License": "BSD-3-Clause",
    "License :: OSI Approved :: ISC License (ISCL)": "ISC",
    "License :: OSI Approved :: Mozilla Public License 2.0 (MPL 2.0)": "MPL-2.0",
    "License :: OSI Approved :: GNU General Public License v3 (GPLv3)": "GPL-3.0-only",
    "License :: OSI Approved :: GNU Lesser General Public License v3 (LGPLv3)": "LGPL-3.0-only",
    "License :: OSI Approved :: Python Software Foundation License": "PSF-2.0",
}


def normalize_licenses(raw: str | None, classifiers: list[str] | None = None) -> list[str]:
    """Return normalised licence tokens for a declared licence string."""
    text = (raw or "").strip()
    if not text or len(text) > 200 or "\n" in text:
        if text and ("permission is hereby granted" in text.lower()
                     or "mit license" in text.lower()):
            return ["MIT"]
        if text and "apache license" in text.lower():
            return ["Apache-2.0"]
        text = ""
    if not text:
        mapped = []
        for classifier in classifiers or []:
            if classifier in _CLASSIFIER_MAP:
                mapped.append(_CLASSIFIER_MAP[classifier])
        return sorted(set(mapped)) or ["UNKNOWN"]

    cleaned = text.replace("(", " ").replace(")", " ")
    for separator in (" AND ", " OR ", " WITH "):
        cleaned = cleaned.replace(separator, "|")
    parts = [part.strip() for part in cleaned.split("|") if part.strip()]
    if not parts:
        parts = [text]
    tokens = []
    for part in parts:
        token = _normalize_token(part)
        if token:
            tokens.append(token)
    return sorted(set(tokens)) or ["UNKNOWN"]


def _runtime_requirements() -> list[str]:
    section = REQUIREMENTS.read_text(encoding="utf-8").split(
        "Build-only dependencies")[0]
    names = []
    for line in section.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        name = re.split(r"[<>=!~;\[]", line, maxsplit=1)[0].strip()
        if name:
            names.append(name)
    return names


def python_inventory() -> list[dict]:
    import importlib.metadata as metadata
    try:
        from packaging.markers import default_environment
        from packaging.requirements import Requirement
    except Exception as exc:  # pragma: no cover - missing dev dependency
        raise SystemExit(f"packaging is required to read dependency metadata: {exc}")

    environment = default_environment()
    seen: dict[str, dict] = {}
    pending = _runtime_requirements()
    while pending:
        raw_name = pending.pop()
        key = re.sub(r"[-_.]+", "-", raw_name).lower()
        if key in seen:
            continue
        try:
            dist = metadata.distribution(raw_name)
        except metadata.PackageNotFoundError:
            seen[key] = {
                "name": raw_name,
                "version": "",
                "licenses": ["MISSING"],
                "scope": "python",
                "error": "not installed",
            }
            continue
        meta = dist.metadata
        raw_license = meta.get("License-Expression") or meta.get("License") or ""
        classifiers = list(meta.get_all("Classifier") or [])
        licenses = normalize_licenses(raw_license, classifiers)
        seen[key] = {
            "name": dist.metadata.get("Name") or raw_name,
            "version": dist.version or "",
            "licenses": licenses,
            "scope": "python-runtime",
        }
        for requirement_text in dist.requires or []:
            try:
                req = Requirement(requirement_text)
            except Exception:
                continue
            if req.marker is not None:
                try:
                    if not req.marker.evaluate(environment):
                        continue
                except Exception:
                    continue
            pending.append(req.name)
    return sorted(seen.values(), key=lambda item: item["name"].lower())


def node_inventory() -> list[dict]:
    if not PACKAGE_LOCK.is_file():
        return []
    lock = json.loads(PACKAGE_LOCK.read_text(encoding="utf-8"))
    packages = lock.get("packages") or {}
    inventory: dict[str, dict] = {}
    for path, info in packages.items():
        if not path or not isinstance(info, dict):
            continue
        if info.get("link"):
            continue
        if "node_modules/" in path:
            name = path.rsplit("node_modules/", 1)[1]
        else:
            name = path
        if not name:
            continue
        version = str(info.get("version") or "")
        raw_license = info.get("license")
        if isinstance(raw_license, list):
            raw_license = " OR ".join(str(x) for x in raw_license)
        if not raw_license:
            manifest = WEB_NODE_MODULES / path / "package.json"
            try:
                manifest_data = json.loads(manifest.read_text(encoding="utf-8"))
                raw_license = manifest_data.get("license")
                if isinstance(raw_license, dict):
                    raw_license = raw_license.get("type")
            except (OSError, ValueError):
                raw_license = None
        licenses = normalize_licenses(
            raw_license if isinstance(raw_license, str) else None)
        scope = "development" if info.get("dev") else "runtime"
        key = f"{name}@{version}"
        inventory[key] = {
            "name": name,
            "version": version,
            "licenses": licenses,
            "scope": f"node-{scope}",
        }
    return sorted(inventory.values(), key=lambda item: (item["name"].lower(), item["version"]))


def build_inventory() -> list[dict]:
    entries = python_inventory() + node_inventory()
    return entries


def check_entries(entries: list[dict]) -> list[str]:
    problems = []
    for entry in entries:
        for license_name in entry["licenses"]:
            if license_name not in ALLOWED_LICENSES:
                problems.append(
                    f"{entry['scope']} {entry['name']} {entry['version']}: "
                    f"licence {license_name!r} is not in the allowlist")
    return problems


def render_markdown(entries: list[dict]) -> str:
    lines = [
        "# Third-Party Licence Inventory",
        "",
        "Generated by `scripts/check_licenses.py --update` (F-74).",
        "Do not edit by hand; re-run the script after dependency changes.",
        "",
        "All listed licences are accepted as AGPL-3.0-or-later compatible by the",
        "decision recorded in `Documentation/ADR-web-frontend.md`.",
        "",
        f"Total packages: {len(entries)}",
        "",
        "| Scope | Package | Version | Licence |",
        "|---|---|---|---|",
    ]
    for entry in sorted(entries, key=lambda e: (e["scope"], e["name"].lower(), e["version"])):
        lines.append(
            f"| {entry['scope']} | {entry['name']} | {entry['version']} | "
            f"{', '.join(entry['licenses'])} |")
    lines.append("")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--update", action="store_true",
                        help="rewrite Documentation/THIRD_PARTY_LICENSES.{json,md}")
    args = parser.parse_args(argv)

    entries = build_inventory()
    rendered_json = json.dumps(entries, indent=2, sort_keys=True) + "\n"
    rendered_md = render_markdown(entries)

    if args.update:
        INVENTORY_JSON.write_text(rendered_json, encoding="utf-8")
        INVENTORY_MD.write_text(rendered_md, encoding="utf-8")
        print(f"Wrote {INVENTORY_JSON.relative_to(ROOT)} and "
              f"{INVENTORY_MD.relative_to(ROOT)} ({len(entries)} packages).")

    problems = check_entries(entries)
    if problems:
        for problem in problems:
            print("ERROR:", problem)
        return 1

    if not args.update:
        if not INVENTORY_JSON.is_file() or not INVENTORY_MD.is_file():
            print("Licence inventory is missing. Run "
                  "`python scripts/check_licenses.py --update`.")
            return 1
        if INVENTORY_JSON.read_text(encoding="utf-8") != rendered_json:
            print("Licence inventory is out of date. Run "
                  "`python scripts/check_licenses.py --update`.")
            return 1
        if INVENTORY_MD.read_text(encoding="utf-8") != rendered_md:
            print("Licence inventory markdown is out of date. Run "
                  "`python scripts/check_licenses.py --update`.")
            return 1

    print(f"Checked {len(entries)} packages: all licences allowed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
