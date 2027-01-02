# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Synthetic sample-vault seed script checks (no real identifiers)."""

from __future__ import annotations

import importlib.util
import sys
from datetime import date
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "seed_sample_vault.py"


def _load_seed_module():
    spec = importlib.util.spec_from_file_location("seed_sample_vault", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def seeded(tmp_path_factory):
    root = tmp_path_factory.mktemp("sample-vault")
    vault_path = root / "tax_vault.json"
    download_root = root / "Downloads-demo"
    app_dir = root / "app"
    module = _load_seed_module()
    args = [
        "--vault", str(vault_path),
        "--download-root", str(download_root),
        "--app-dir", str(app_dir),
    ]
    assert module.main(args) == 0
    return {
        "root": root,
        "vault_path": vault_path,
        "download_root": download_root,
        "app_dir": app_dir,
        "module": module,
        "args": args,
    }


def _overview(seeded):
    from core.litigation.adapters import collect_all
    from core.litigation.store import LitigationStore
    from ui.eproceedings_model import build_cases as build_eproc
    from ui.gst_proceedings_model import build_cases as build_gst
    from vault import VaultManager

    vault = VaultManager(str(seeded["vault_path"]))
    clients = vault.get_all_assessees()
    root = vault.get_setting("download_root_dir", "")
    store = LitigationStore(vault)
    eproc = build_eproc(root, clients, today=date.today())
    gst = build_gst(root, clients, today=date.today())
    cases, events = collect_all(root, clients, store, today=date.today())
    return vault, clients, store, eproc, gst, cases, events


def test_seed_populates_all_workspaces_with_synthetic_data(seeded):
    from core.gst_returns import query as gst_query
    from core.gst_returns import store as gst_store

    vault, clients, store, eproc, gst, cases, events = _overview(seeded)
    download_root = seeded["download_root"]

    assert len(clients) == 8
    assert vault.get_setting("download_root_dir") == str(download_root)
    assert vault.get_all_assessees()[0]["pan"] == "AABCP1234F"

    assert len(eproc) >= 10
    assert len(gst) >= 15
    modules = {case.module for case in cases}
    assert {"it", "gst", "itat", "gstat", "cestat"} <= modules
    assert len(events) > 0

    assert len(store.matters()) == 5
    assert len(store.fees()) == 8
    assert len(store.itat_cases()) == 2
    assert len(store.gstat_cases()) == 1
    assert len(store.cestat_cases()) == 1
    assert any(case.matter_id for case in cases)
    assert any(fee["status"] == "outstanding" for fee in store.get()["fee"])

    drafts = vault.get_setting("web_drafting", {}).get("drafts", [])
    assert len(drafts) == 3
    assert any(draft["snapshots"] for draft in drafts)
    assert all(draft["case_uid"] for draft in drafts)

    runs = vault.get_setting("proceedings_web_sync_history", {})
    assert len(runs.get("it", [])) == 2
    assert len(runs.get("gst", [])) == 1
    assert runs["it"][0]["updates"]

    enterprise = next(c for c in clients if c.get("pan") == "AABCP1234F")
    client_dir = gst_query.client_folder(str(download_root), enterprise)
    assert len(gst_store.find_returns(client_dir)) >= 36
    assert len(gst_store.find_ledger_windows(client_dir)) >= 2

    names = {path.name for path in download_root.rglob("*") if path.is_file()}
    assert any(name.endswith("-26AS-2025-26.pdf") for name in names)
    assert any("ITR-3-ITR-V" in name for name in names)
    assert any("Acknowledgement" in name for name in names)
    assert any("-168-2026-27.pdf" in name for name in names)
    assert any("TDS_TCS_Payable" in name for name in names)
    assert any(name == "_meta.json" for name in names)


def test_seed_script_is_idempotent_and_writes_activity_logs(seeded):
    module = seeded["module"]
    assert module.main(seeded["args"]) == 0

    vault, clients, store, eproc, gst, cases, events = _overview(seeded)
    assert len(vault.get_all_assessees()) == 8
    assert len(store.matters()) == 5
    assert len(store.fees()) == 8
    assert len(store.itat_cases()) == 2
    assert len(store.gstat_cases()) == 1
    assert len(store.cestat_cases()) == 1
    assert len(vault.get_setting("web_drafting", {}).get("drafts", [])) == 3
    runs = vault.get_setting("proceedings_web_sync_history", {})
    assert len(runs.get("it", [])) == 2
    assert len(runs.get("gst", [])) == 1

    app_dir = seeded["app_dir"]
    for name in ("app.log", "email_log.txt"):
        text = (app_dir / name).read_text(encoding="utf-8")
        lines = [line for line in text.splitlines() if "[seed-sample]" in line]
        assert len(lines) == 4
        assert "AABCP1234F" not in text
