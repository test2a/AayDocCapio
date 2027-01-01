# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shared fixtures for the F-74 web backend tests (synthetic data only)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server.app import AppContext, create_app  # noqa: E402
from server.auth import AuthManager  # noqa: E402
from server.net import BindPlan  # noqa: E402
from server.prefs import PreferencesStore  # noqa: E402
from vault import VaultManager  # noqa: E402

REQUEST_HEADERS = {"X-Requested-With": "AayDocCapioWeb"}


@pytest.fixture
def vault(tmp_path):
    return VaultManager(vault_path=str(tmp_path / "tax_vault.json"))


@pytest.fixture
def static_dist(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(
        "<!doctype html><html><body><div id='root'>sample shell</div>"
        "<script type='module' src='/assets/app.js'></script></body></html>",
        encoding="utf-8",
    )
    (dist / "assets" / "app.js").write_text(
        "console.log('sample');", encoding="utf-8")
    return dist


@pytest.fixture
def build_client(tmp_path, vault, static_dist):
    created = {"count": 0}

    def _build(*, auth_mode="open", static_dir=None, bind=None,
               allowed_hosts=None, version="0.0.0-test", with_dist=True):
        created["count"] += 1
        work = tmp_path / f"app-{created['count']}"
        work.mkdir(parents=True, exist_ok=True)
        prefs = PreferencesStore(str(work / "web_preferences.json"))
        auth = AuthManager(vault, auth_mode=auth_mode)
        plan = bind or BindPlan(
            mode="localhost",
            host="127.0.0.1",
            port=8765,
            urls=["http://127.0.0.1:8765"],
            lan_urls=[],
            local_urls=["http://127.0.0.1:8765"],
            lan=False,
        )
        target = static_dir if static_dir is not None else (
            static_dist if with_dist else work / "missing")
        ctx = AppContext(
            vault=vault,
            prefs=prefs,
            auth=auth,
            version=version,
            static_dir=str(target),
            bind=plan,
            allowed_hosts=allowed_hosts or {"testserver"},
        )
        app = create_app(ctx)
        return TestClient(app), ctx

    return _build
