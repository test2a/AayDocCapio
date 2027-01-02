# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shared fixtures for the F-75 local MCP server tests (synthetic data only)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.gst_returns import store as gst_store  # noqa: E402
from core.gst_returns.model import LedgerWindow  # noqa: E402
from core.litigation.store import LitigationStore  # noqa: E402
from tests.gst_report_fixtures import seed_complete_year  # noqa: E402
from tests.mcp.helpers import (  # noqa: E402
    CLIENT_NAME,
    DOB,
    EMAIL,
    FY,
    GST_PASSWORD,
    GST_USERNAME,
    GSTIN,
    PAN,
    PASSWORD,
    TDS_PASSWORD,
    TRACES_PASSWORD,
    TRACES_USERNAME,
    StubJobQueue,
    free_port,
)
from vault import VaultManager  # noqa: E402

pytest.importorskip("mcp", reason="The MCP SDK (mcp) is required for F-75 tests.")


@pytest.fixture
def vault(tmp_path):
    return VaultManager(vault_path=str(tmp_path / "tax_vault.json"))


def _seed_vault(vault, tmp_path: Path) -> SimpleNamespace:
    root = tmp_path / "downloads"
    root.mkdir(parents=True, exist_ok=True)
    vault.update_setting("download_root_dir", str(root))

    client_id = vault.add_update_assessee(
        name=CLIENT_NAME,
        pan=PAN,
        dob=DOB,
        password=PASSWORD,
        email=EMAIL,
        group="Sample Group",
        gst_username=GST_USERNAME,
        gst_password=GST_PASSWORD,
        tds_username="tdsuser01",
        tds_password=TDS_PASSWORD,
        traces_username=TRACES_USERNAME,
        traces_password=TRACES_PASSWORD,
        enable_income_tax=True,
        enable_gst=True,
        enable_tds=True,
    )

    client_dir = root / f"{PAN}-{CLIENT_NAME}"
    docs = client_dir / "AY 2025-26"
    (docs / "26AS").mkdir(parents=True, exist_ok=True)
    (docs / "AIS").mkdir(parents=True, exist_ok=True)
    (docs / "26AS" / "sample_26as.txt").write_text(
        "Synthetic 26AS sample for tests\n", encoding="utf-8")
    (docs / "AIS" / "sample_ais.json").write_text(
        json.dumps({"sample": True}), encoding="utf-8")
    (docs / "AIS" / "sample_notes.txt").write_text(
        "Synthetic notes\n", encoding="utf-8")

    # A full synthetic GST year so overview, preview and reconciliation
    # report tools all have data to read.
    seed_complete_year(str(client_dir))

    ledger_path = gst_store.ledger_path(
        str(client_dir), FY, "CREDIT", GSTIN, "2025-04-01", "2025-04-30",
        ext="json")
    os.makedirs(os.path.dirname(ledger_path), exist_ok=True)
    with open(ledger_path, "w", encoding="utf-8") as handle:
        json.dump({"ledger": []}, handle)
    window = LedgerWindow(
        ledger_code="CREDIT",
        gstin=GSTIN,
        start="2025-04-01",
        end="2025-04-30",
        status="ok",
        fetched_at="2026-01-01T10:00:00+00:00",
    )
    gst_store.attach_file(str(client_dir), window.files, ledger_path, format="json")
    gst_store.upsert_ledger_window(str(client_dir), window)

    store = LitigationStore(vault)
    matter = store.add_matter(
        PAN, CLIENT_NAME, "Sample Appeal Matter",
        "Synthetic matter for tests")
    store.add_fee(
        matter.id, "fee", "Professional fee", 25000, "outstanding",
        date="2026-01-10")

    return SimpleNamespace(
        vault=vault,
        client_id=str(client_id),
        root=root,
        client_dir=client_dir,
        vault_path=str(tmp_path / "tax_vault.json"),
        audit_path=str(tmp_path / "mcp_audit.jsonl"),
        matter_id=matter.id,
    )


@pytest.fixture
def seeded(tmp_path):
    return _seed_vault(VaultManager(vault_path=str(tmp_path / "tax_vault.json")), tmp_path)


@pytest.fixture
def ctx(seeded):
    from server.mcp.audit import AuditLog
    from server.mcp.context import McpContext

    return McpContext(
        vault=seeded.vault,
        version="0.0.0-test",
        transport="stdio",
        audit=AuditLog(seeded.audit_path),
        jobs=None,
    )


@pytest.fixture
def ctx_with_jobs(seeded):
    from server.mcp.audit import AuditLog
    from server.mcp.context import McpContext

    queue = StubJobQueue()
    mcp_ctx = McpContext(
        vault=seeded.vault,
        version="0.0.0-test",
        transport="http",
        audit=AuditLog(seeded.audit_path),
        jobs=queue,
    )
    return SimpleNamespace(ctx=mcp_ctx, jobs=queue)


@pytest.fixture
def audit(seeded):
    from server.mcp.audit import AuditLog

    return AuditLog(seeded.audit_path)


@pytest.fixture
def http_server(tmp_path):
    """A real local MCP HTTP server with a stub job queue and synthetic vault."""
    from server.mcp.audit import AuditLog
    from server.mcp.http import ensure_mcp_token
    from server.mcp.runtime import McpServerController

    vault = VaultManager(vault_path=str(tmp_path / "tax_vault.json"))
    seeded = _seed_vault(vault, tmp_path)
    port = free_port()
    jobs = StubJobQueue()
    logs: list[str] = []
    audit = AuditLog(seeded.audit_path)
    controller = McpServerController(
        vault=vault,
        version="0.0.0-test",
        log=logs.append,
        jobs=jobs,
        audit=audit,
        settings_override={"enabled": True, "port": port},
    )
    state = controller.start()
    assert state.running, state.error
    token = ensure_mcp_token(vault)
    server = SimpleNamespace(
        controller=controller,
        state=state,
        url=state.url,
        port=port,
        token=token,
        logs=logs,
        jobs=jobs,
        vault=vault,
        seeded=seeded,
        audit_path=seeded.audit_path,
        client_id=seeded.client_id,
        client_dir=seeded.client_dir,
    )
    try:
        yield server
    finally:
        controller.shutdown()


# ---------------------------------------------------------------------------
# Web settings API fixture (mirrors tests/web/conftest.py)
# ---------------------------------------------------------------------------

@pytest.fixture
def build_client(tmp_path, vault):
    from server.app import AppContext, create_app
    from server.auth import AuthManager
    from server.net import BindPlan
    from server.prefs import PreferencesStore

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(
        "<!doctype html><html><body><div id='root'>sample shell</div></body></html>",
        encoding="utf-8",
    )
    created = {"count": 0}

    def _build(*, auth_mode="open", mcp_controller=None):
        created["count"] += 1
        work = tmp_path / f"app-{created['count']}"
        work.mkdir(parents=True, exist_ok=True)
        prefs = PreferencesStore(str(work / "web_preferences.json"))
        auth = AuthManager(vault, auth_mode=auth_mode)
        plan = BindPlan(
            mode="localhost",
            host="127.0.0.1",
            port=8765,
            urls=["http://127.0.0.1:8765"],
            lan_urls=[],
            local_urls=["http://127.0.0.1:8765"],
            lan=False,
        )
        ctx = AppContext(
            vault=vault,
            prefs=prefs,
            auth=auth,
            version="0.0.0-test",
            static_dir=str(dist),
            bind=plan,
            allowed_hosts={"testserver"},
            mcp_controller=mcp_controller,
        )
        app = create_app(ctx)
        return TestClient(app), ctx

    return _build
