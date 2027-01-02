# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Application settings API for the web interface (F-74).

Exposes every desktop Settings section through session-gated endpoints so the
web Settings page can manage them. Secrets and absolute server paths are never
returned; write-only fields keep the stored value when left blank.
"""

from __future__ import annotations

import base64 as _b64
import datetime as _dt
import json
import os
import re
import tempfile
import threading
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from automation.eproc_scheduler import compute_next_run, normalise_config
from backup.catalog import CatalogError
from backup.engine import BackupEngine, BackupError, BackupJob
from backup.paths import UnsafePathError, safe_rel_path
from backup.repository import Repository, RepositoryError
from backup.restore import RestoreError, RestoreOptions, build_plan, restore
from backup.retention import plan_purge
from backup.scheduler import record_result
from backup.settings import (
    FREQUENCIES,
    MIB,
    BackupSettings,
)
from backup.store import (
    known_client_folders,
    load_settings as load_backup_settings,
    resolve_documents_root,
    save_settings as save_backup_settings,
)
from config import _bundled_dir, _default_download_dir
from core.litigation.caldav_service import status_text
from core.years import ay_json_path, load_ay_list
from version import __version__
from server.auth import (
    Session,
    ensure_access_token,
    get_access_token,
    normalize_access_mode,
)
from server.net import normalize_bind_mode, validate_port
from server.routers._deps import get_ctx, require_auth_dep

router = APIRouter(prefix="/api/settings", tags=["settings"])

SMTP_ENCRYPTIONS = ("STARTTLS", "SSL/TLS", "None")
NTFY_PRIORITIES = ("min", "low", "default", "high", "max")
WEEKDAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
EPROC_SCOPES = ("all", "group", "pan")
EPROC_DISTRIBUTIONS = ("every_day", "distribute")
EPROC_SPLIT_BOUNDARIES = ("client_count", "group")
EPROC_BACKOFF_ACTIONS = ("resume_same_evening", "next_day")

EMAIL_DOC_LABELS: list[tuple[str, str]] = [
    ("26as_pdf", "26AS PDF"),
    ("26as_xlsx", "26AS Excel"),
    ("168_pdf", "Form 168 PDF"),
    ("168_xlsx", "Form 168 Excel"),
    ("ais_pdf", "AIS PDF"),
    ("ais_xlsx", "AIS Excel"),
    ("tis_pdf", "TIS PDF"),
    ("itr_form", "ITR form"),
    ("itr_receipt", "ITR receipt"),
    ("itr_v", "ITR-V"),
    ("intimation", "Intimation order"),
]

CALENDAR_PROVIDERS = [
    {"key": "icloud", "name": "iCloud", "server": "https://caldav.icloud.com"},
    {
        "key": "fastmail",
        "name": "Fastmail",
        "server": "https://caldav.fastmail.com/dav/",
    },
    {"key": "yandex", "name": "Yandex", "server": "https://caldav.yandex.ru"},
    {"key": "nextcloud", "name": "Nextcloud", "server": ""},
    {"key": "custom", "name": "Custom CalDAV", "server": ""},
]


# ---------------------------------------------------------------------------
# Input models
# ---------------------------------------------------------------------------

class GeneralUpdate(BaseModel):
    headless: bool | None = None
    auto_minimise: bool | None = None
    show_splash: bool | None = None
    output_folder: str | None = None
    reset_output_folder: bool = False


class YearEntryInput(BaseModel):
    label: str = ""
    enabled: bool = True
    year: dict[str, Any] = Field(default_factory=dict)


class YearsUpdate(BaseModel):
    entries: list[YearEntryInput] = Field(default_factory=list)


class GroupNameInput(BaseModel):
    name: str = ""


class GroupRenameInput(BaseModel):
    old_name: str = ""
    new_name: str = ""


class WebUpdate(BaseModel):
    enabled: bool | None = None
    port: int | None = None
    bind_mode: str | None = None
    access_mode: str | None = None
    plugins: list[str] | None = None


class McpUpdate(BaseModel):
    enabled: bool | None = None
    port: int | None = None
    write_enabled: bool | None = None
    full_data_enabled: bool | None = None
    allow_credentials: bool | None = None


class EmailTemplateInput(BaseModel):
    name: str = ""
    subject: str = ""
    body: str = ""
    docs: dict[str, bool] = Field(default_factory=dict)


class EmailUpdate(BaseModel):
    smtp_host: str | None = None
    smtp_port: int | None = None
    smtp_user: str | None = None
    smtp_from: str | None = None
    smtp_encryption: str | None = None
    smtp_password: str | None = None
    clear_password: bool = False
    firm_name: str | None = None
    bcc_addresses: str | None = None
    templates: list[EmailTemplateInput] | None = None
    active_template: str | None = None


class EprocUpdate(BaseModel):
    enabled: bool | None = None
    run_time: str | None = None
    active_days: list[int] | None = None
    scope: str | None = None
    scope_groups: list[str] | None = None
    scope_pans: list[str] | None = None
    distribution: str | None = None
    distribute_days: int | None = None
    split_boundary: str | None = None
    alternate_cases: bool | None = None
    clients_per_day: int | None = None
    client_cooldown_sec: int | None = None
    doc_cooldown_sec: int | None = None
    jitter_sec: int | None = None
    run_budget_min: int | None = None
    backoff_min: int | None = None
    on_backoff_action: str | None = None
    timeout_retries: int | None = None
    stop_keeps_remainder: bool | None = None
    fetch_income_tax: bool | None = None
    fetch_gst: bool | None = None
    fetch_itat: bool | None = None
    fetch_gstat: bool | None = None
    fetch_cestat: bool | None = None


class CalendarUpdate(BaseModel):
    caldav: dict[str, Any] | None = None
    ntfy: dict[str, Any] | None = None
    google: dict[str, Any] | None = None


class BackupUpdate(BaseModel):
    destination: str | None = None
    clear_destination: bool = False
    enabled: bool | None = None
    frequency: str | None = None
    run_time: str | None = None
    weekdays: list[int] | None = None
    every_n_days: int | None = None
    every_n_hours: int | None = None
    full_every_n: int | None = None
    full_every_days: int | None = None
    max_size_mb: float | None = None
    keep_chains: int | None = None
    max_age_days: int | None = None
    include_documents: bool | None = None
    include_logs: bool | None = None
    include_deleted_clients: bool | None = None
    extra_includes: list[str] | None = None
    extra_excludes: list[str] | None = None
    encryption_enabled: bool | None = None
    notify: bool | None = None
    catch_up_missed: bool | None = None


class EmailTestUpdate(BaseModel):
    smtp_host: str | None = None
    smtp_port: int | None = None
    smtp_user: str | None = None
    smtp_from: str | None = None
    smtp_encryption: str | None = None
    smtp_password: str | None = None
    firm_name: str | None = None
    bcc_addresses: str | None = None


class EmailImportBody(BaseModel):
    data: dict[str, Any] = Field(default_factory=dict)
    import_smtp: bool = True
    import_templates: bool = True
    templates: list[str] | None = None


class CalendarTestUpdate(BaseModel):
    caldav: dict[str, Any] | None = None
    ntfy: dict[str, Any] | None = None
    google: dict[str, Any] | None = None


class CalendarSyncBody(BaseModel):
    caldav: bool = True
    google: bool = True
    ntfy: bool = True


class GoogleConnectStart(BaseModel):
    client_id: str = ""
    client_secret: str = ""


class GoogleConnectComplete(BaseModel):
    redirect_url: str = ""


class GoogleEnsureBody(BaseModel):
    force_new: bool = False


class BackupRunBody(BaseModel):
    forced_full: bool = False


class BackupPlanBody(BaseModel):
    snapshot_id: str = ""
    scope: str = "all"
    destination: str = ""


class BackupRestoreBody(BaseModel):
    snapshot_id: str = ""
    scope: str = "all"
    destination: str = ""
    remove_extra_files: bool = False


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        low = value.strip().lower()
        if low in ("1", "true", "yes", "on"):
            return True
        if low in ("0", "false", "no", "off"):
            return False
    return default


def _clean_text(value: Any, max_len: int = 500) -> str:
    text = str(value or "").strip()
    if "\x00" in text:
        raise HTTPException(status_code=400, detail="That text contains invalid characters.")
    if len(text) > max_len:
        raise HTTPException(status_code=400, detail="That text is too long.")
    return text


def _vault_app_dir(ctx) -> Path:
    vault_file = getattr(ctx.vault, "vault_file", "") or ""
    if vault_file:
        return Path(vault_file).resolve().parent
    return Path.cwd()


def _years_path(ctx) -> Path:
    return Path(ay_json_path(str(_vault_app_dir(ctx)), str(_bundled_dir())))


def _sort_year_entries(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    def key(entry: dict[str, Any]):
        year = entry.get("year") if isinstance(entry.get("year"), dict) else {}
        label_year = year.get("AY") or year.get("TY") or year.get("FY") or "0000-00"
        try:
            return (0 if not entry.get("enabled", True) else 1, -int(str(label_year)[:4]))
        except ValueError:
            return (1, 0)

    return sorted(entries, key=key)


def _public_general(ctx) -> dict[str, Any]:
    vault = ctx.vault
    configured = str(vault.get_setting("download_root_dir", "") or "").strip()
    return {
        "headless": _bool(vault.get_setting("headless", True), True),
        "auto_minimise": _bool(vault.get_setting("auto_minimise", False), False),
        "show_splash": _bool(vault.get_setting("show_splash", True), True),
        "output_folder_configured": bool(configured),
    }


def _public_years(ctx) -> list[dict[str, Any]]:
    entries = load_ay_list(str(_years_path(ctx)))
    out: list[dict[str, Any]] = []
    for entry in entries:
        year = entry.get("year") if isinstance(entry.get("year"), dict) else {}
        out.append({
            "label": str(entry.get("label") or ""),
            "enabled": _bool(entry.get("enabled", True), True),
            "year": {str(k): str(v) for k, v in year.items() if k in ("AY", "TY", "FY")},
        })
    return out


def _public_groups(ctx) -> list[dict[str, Any]]:
    counts: dict[str, int] = {}
    for client in ctx.vault.get_all_assessees():
        name = str(client.get("group") or "").strip()
        if name:
            counts[name] = counts.get(name, 0) + 1
    try:
        names = list(ctx.vault.get_all_groups())
    except Exception:
        names = sorted(counts)
    return [
        {"name": name, "client_count": counts.get(name, 0)}
        for name in names
    ]


def _public_web(ctx) -> dict[str, Any]:
    vault = ctx.vault
    enabled_setting = vault.get_setting("web_enabled", True)
    enabled = _bool(enabled_setting, True)
    try:
        port = validate_port(vault.get_setting("web_port", 8765))
    except ValueError:
        port = 8765
    try:
        bind_mode = normalize_bind_mode(vault.get_setting("web_bind_mode", "lan"))
    except ValueError:
        bind_mode = "lan"
    access_mode = normalize_access_mode(vault.get_setting("web_access_mode", "open"))
    raw_plugins = vault.get_setting("web_plugins", [])
    if isinstance(raw_plugins, str):
        plugins = [item.strip() for item in raw_plugins.split(",") if item.strip()]
    elif isinstance(raw_plugins, (list, tuple, set)):
        plugins = [str(item).strip() for item in raw_plugins if str(item).strip()]
    else:
        plugins = []
    return {
        "enabled": enabled,
        "port": port,
        "bind_mode": bind_mode,
        "access_mode": access_mode,
        "plugins": plugins,
        "sample_plugin_enabled": "sample_notice" in plugins,
        "token_configured": bool(get_access_token(vault)),
        "current": {
            "url": ctx.bind.primary_url,
            "bind_mode": ctx.bind.mode,
            "lan": bool(ctx.bind.lan),
            "port": ctx.bind.port,
            "auth_mode": ctx.auth.auth_mode,
        },
        "restart_required": True,
    }


def _public_mcp(ctx) -> dict[str, Any]:
    """Public MCP server status for Settings.

    Never returns the access token; only a ready-made configuration snippet
    with a placeholder token is included.
    """
    vault = ctx.vault
    enabled = _bool(vault.get_setting("mcp_enabled", False), False)
    try:
        port = validate_port(vault.get_setting("mcp_port", 8766))
    except ValueError:
        port = 8766
    write_enabled = _bool(vault.get_setting("mcp_write_enabled", False), False)
    full_data_enabled = _bool(
        vault.get_setting("mcp_allow_full_data", False), False
    )
    allow_credentials = _bool(
        vault.get_setting("mcp_allow_credentials", False), False
    )
    controller = getattr(ctx, "mcp_controller", None)
    state = None
    if controller is not None:
        try:
            state = controller.state
        except Exception:
            state = None
    try:
        from server.mcp.http import get_mcp_token
        token_configured = bool(get_mcp_token(vault))
    except Exception:
        token_configured = bool(vault.get_setting("mcp_access_token_enc", ""))
    running = bool(state is not None and state.running)
    effective_full_data = (
        bool(state.full_data_enabled) if running else full_data_enabled
    )
    effective_credentials = (
        bool(state.credentials_enabled) if running else allow_credentials
    )
    http_config: dict[str, Any] = {}
    stdio_config: dict[str, Any] = {}
    try:
        from server.mcp.runtime import client_config
        http_config = client_config(
            port,
            transport="http",
            full_data=effective_full_data,
            credentials=effective_credentials,
        )
        stdio_config = client_config(
            port,
            transport="stdio",
            full_data=effective_full_data,
            credentials=effective_credentials,
        )
    except Exception:
        http_config = {
            "url": f"http://127.0.0.1:{port}/mcp",
            "snippet": "",
            "token_placeholder": "<your MCP access token>",
        }
    url = state.url if (state is not None and state.url) else http_config.get("url", "")
    return {
        "enabled": enabled,
        "port": port,
        "write_enabled": write_enabled,
        "full_data_enabled": full_data_enabled,
        "allow_credentials": allow_credentials,
        "running": running,
        "host": "127.0.0.1",
        "url": url or f"http://127.0.0.1:{port}/mcp",
        "connected_clients": int(state.connected_clients) if running else 0,
        "effective_write_enabled": (
            bool(state.write_enabled) if running else write_enabled
        ),
        "effective_full_data_enabled": effective_full_data,
        "effective_credentials_enabled": effective_credentials,
        "token_configured": token_configured,
        "managed": controller is not None,
        "error": str(state.error) if state is not None else "",
        "client_config": {"http": http_config, "stdio": stdio_config},
        "snippet": http_config.get("snippet", ""),
        "restart_required": controller is None,
    }


def _public_email(ctx) -> dict[str, Any]:
    vault = ctx.vault
    cfg = vault.get_email_settings()
    try:
        templates_raw = vault.get_email_templates()
    except Exception:
        templates_raw = []
    templates: list[dict[str, Any]] = []
    for item in templates_raw:
        if not isinstance(item, dict):
            continue
        docs_raw = item.get("docs") if isinstance(item.get("docs"), dict) else {}
        docs = {
            key: _bool(docs_raw.get(key, False), False)
            for key, _label in EMAIL_DOC_LABELS
        }
        templates.append({
            "name": str(item.get("name") or ""),
            "subject": str(item.get("subject") or ""),
            "body": str(item.get("body") or ""),
            "docs": docs,
        })
    try:
        port = int(str(cfg.get("smtp_port", "587")).strip())
    except (TypeError, ValueError):
        port = 587
    encryption = str(cfg.get("smtp_encryption") or "STARTTLS")
    if encryption not in SMTP_ENCRYPTIONS:
        encryption = "STARTTLS"
    return {
        "smtp_host": str(cfg.get("smtp_host") or ""),
        "smtp_port": port,
        "smtp_user": str(cfg.get("smtp_user") or ""),
        "smtp_from": str(cfg.get("smtp_from") or ""),
        "smtp_encryption": encryption,
        "firm_name": str(cfg.get("firm_name") or ""),
        "bcc_addresses": str(cfg.get("bcc_addresses") or ""),
        "has_password": bool(cfg.get("smtp_password")),
        "templates": templates,
        "active_template": str(vault.get_active_template_name() or ""),
        "document_options": [
            {"id": key, "label": label} for key, label in EMAIL_DOC_LABELS
        ],
    }


def _public_eproc(ctx) -> dict[str, Any]:
    return ctx.vault.get_eproc_autofetch_config()


def _public_calendar(ctx) -> dict[str, Any]:
    vault = ctx.vault
    caldav_raw = vault.get_calendar_settings()
    ntfy_raw = vault.get_ntfy_settings()
    google_raw = vault.get_google_calendar_settings()
    try:
        status = status_text(caldav_raw, ntfy_raw, google_raw)
    except Exception:
        status = "Calendar sync status is unavailable."
    caldav = {
        "enabled": _bool(caldav_raw.get("calendar_sync_enabled", False), False),
        "provider": str(caldav_raw.get("calendar_provider") or "custom"),
        "server_url": str(caldav_raw.get("calendar_server_url") or ""),
        "username": str(caldav_raw.get("calendar_username") or ""),
        "has_password": bool(caldav_raw.get("calendar_password")),
        "url": str(caldav_raw.get("calendar_url") or ""),
        "name": str(caldav_raw.get("calendar_name") or ""),
        "hide_details": _bool(caldav_raw.get("calendar_hide_details", False), False),
        "include_pan": _bool(caldav_raw.get("calendar_include_pan", False), False),
        "auto_sync": _bool(caldav_raw.get("calendar_auto_sync", False), False),
        "last_sync": str(caldav_raw.get("calendar_last_sync") or ""),
        "last_status": str(caldav_raw.get("calendar_last_status") or ""),
    }
    ntfy = {
        "enabled": _bool(ntfy_raw.get("ntfy_enabled", False), False),
        "url": str(ntfy_raw.get("ntfy_url") or "https://ntfy.sh"),
        "topic": str(ntfy_raw.get("ntfy_topic") or ""),
        "secret_mode": str(ntfy_raw.get("ntfy_secret_mode") or ""),
        "has_secret": bool(ntfy_raw.get("ntfy_secret")),
        "priority": str(ntfy_raw.get("ntfy_priority") or "default"),
        "notify_days": sorted(
            [int(d) for d in (ntfy_raw.get("ntfy_notify_days") or []) if isinstance(d, (int, float))],
            reverse=True,
        ),
        "notify_morning": _bool(ntfy_raw.get("ntfy_notify_morning", True), True),
        "last_status": str(ntfy_raw.get("ntfy_last_status") or ""),
    }
    google = {
        "enabled": _bool(google_raw.get("google_sync_enabled", False), False),
        "client_id": str(google_raw.get("google_client_id") or ""),
        "has_client_secret": bool(google_raw.get("google_client_secret")),
        "has_refresh_token": bool(google_raw.get("google_refresh_token")),
        "has_access_token": bool(google_raw.get("google_access_token")),
        "email": str(google_raw.get("google_email") or ""),
        "calendar_id": str(google_raw.get("google_calendar_id") or ""),
        "calendar_name": str(google_raw.get("google_calendar_name") or ""),
        "hide_details": _bool(google_raw.get("google_hide_details", False), False),
        "include_pan": _bool(google_raw.get("google_include_pan", False), False),
        "auto_sync": _bool(google_raw.get("google_auto_sync", False), False),
        "last_sync": str(google_raw.get("google_last_sync") or ""),
        "last_status": str(google_raw.get("google_last_status") or ""),
    }
    return {
        "status": status,
        "caldav": caldav,
        "ntfy": ntfy,
        "google": google,
        "providers": CALENDAR_PROVIDERS,
        "ntfy_priorities": list(NTFY_PRIORITIES),
    }


def _public_backup(ctx) -> dict[str, Any]:
    settings = load_backup_settings(ctx.vault)
    destination = (settings.destination or "").strip()
    destination_label = ""
    if destination:
        try:
            destination_label = Path(destination).name
        except Exception:
            destination_label = ""
    repository_exists = False
    used_bytes = 0
    snapshot_count = 0
    chain_count = 0
    problems: list[str] = []
    if destination:
        try:
            repo = Repository(Path(destination).expanduser())
            repository_exists = bool(repo.exists)
            if repository_exists:
                info = repo.info()
                used_bytes = int(info.used_bytes)
                snapshot_count = int(info.snapshot_count)
                chain_count = int(info.chain_count)
                problems = list(info.problems)
        except Exception:
            repository_exists = False
    return {
        "destination_configured": bool(destination),
        "destination_label": destination_label,
        "repository_exists": repository_exists,
        "used_bytes": used_bytes,
        "snapshot_count": snapshot_count,
        "chain_count": chain_count,
        "problems": problems,
        "enabled": settings.enabled,
        "frequency": settings.frequency,
        "run_time": settings.run_time,
        "weekdays": list(settings.weekdays),
        "every_n_days": settings.every_n_days,
        "every_n_hours": settings.every_n_hours,
        "full_every_n": settings.full_every_n,
        "full_every_days": settings.full_every_days,
        "max_size_mb": round(settings.max_size_bytes / MIB, 2),
        "keep_chains": settings.keep_chains,
        "max_age_days": settings.max_age_days,
        "include_documents": settings.include_documents,
        "include_logs": settings.include_logs,
        "include_deleted_clients": settings.include_deleted_clients,
        "extra_includes_count": len(settings.extra_includes or []),
        "extra_excludes_count": len(settings.extra_excludes or []),
        "encryption_enabled": settings.encryption_enabled,
        "notify": settings.notify,
        "catch_up_missed": settings.catch_up_missed,
        "last_run_at": settings.last_run_at,
        "last_result": settings.last_result,
        "next_run_at": settings.next_run_at,
        "warnings": settings.warnings(),
        "frequencies": list(FREQUENCIES),
        "weekday_labels": WEEKDAY_LABELS,
    }


def _payload(ctx) -> dict[str, Any]:
    return {
        "general": _public_general(ctx),
        "assessment_years": _public_years(ctx),
        "groups": _public_groups(ctx),
        "web": _public_web(ctx),
        "mcp": _public_mcp(ctx),
        "email": _public_email(ctx),
        "eproc_autofetch": _public_eproc(ctx),
        "calendar": _public_calendar(ctx),
        "backup": _public_backup(ctx),
    }


def _write_years(path: Path, entries: list[dict[str, Any]]) -> None:
    directory = path.parent
    directory.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".years-", suffix=".tmp", dir=str(directory))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(entries, fh, indent=2, ensure_ascii=False)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------------------
# Settings action helpers
# ---------------------------------------------------------------------------


def _portable_key():
    from cryptography.fernet import Fernet
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"AayDocCapio-export-v1",
        iterations=100000,
    )
    return Fernet(_b64.urlsafe_b64encode(kdf.derive(b"AayDocCapio-portable-export-key")))


def _portable_encrypt(value: str) -> str:
    if not value:
        return ""
    try:
        return _portable_key().encrypt(value.encode("utf-8")).decode("ascii")
    except Exception:
        return ""


def _portable_decrypt(value: str) -> str:
    if not value:
        return ""
    try:
        return _portable_key().decrypt(value.encode("ascii")).decode("utf-8")
    except Exception:
        return ""


def _safe_server_text(ctx, text: str) -> str:
    """Replace known absolute server paths before showing error text."""
    value = str(text or "")
    path = Path(getattr(ctx.vault, "vault_file", "") or "")
    candidates = []
    if str(path):
        candidates.extend([str(path), str(path.parent)])
    settings = load_backup_settings(ctx.vault)
    if settings.destination:
        candidates.append(settings.destination)
        try:
            candidates.append(str(Repository(Path(settings.destination).expanduser()).path))
        except Exception:
            pass
    try:
        candidates.append(str(resolve_documents_root(ctx.vault, Path(_default_download_dir())) or ""))
    except Exception:
        pass
    candidates.extend([str(_vault_app_dir(ctx)), str(_bundled_dir())])
    for item in sorted({c for c in candidates if c}, key=len, reverse=True):
        value = value.replace(item, "the server folder")
        value = value.replace(item.replace("\\", "/"), "the server folder")
    value = re.sub(r"(?i)[A-Z]:\\[^\s'\"<>|]+", "the server folder", value)
    return value.strip()


def _email_config_for_test(ctx, body: EmailTestUpdate) -> dict[str, Any]:
    cfg = dict(ctx.vault.get_email_settings())
    for key in ("smtp_host", "smtp_user", "smtp_from", "firm_name", "bcc_addresses"):
        value = getattr(body, key)
        if value is not None:
            cfg[key] = _clean_text(value, 500)
    if body.smtp_port is not None:
        if body.smtp_port < 1 or body.smtp_port > 65535:
            raise HTTPException(status_code=400, detail="SMTP port must be between 1 and 65535.")
        cfg["smtp_port"] = str(body.smtp_port)
    if body.smtp_encryption is not None:
        encryption = body.smtp_encryption.strip()
        if encryption not in SMTP_ENCRYPTIONS:
            raise HTTPException(status_code=400, detail="Choose STARTTLS, SSL/TLS or None.")
        cfg["smtp_encryption"] = encryption
        cfg["smtp_use_tls"] = encryption == "STARTTLS"
    if body.smtp_password:
        cfg["smtp_password"] = body.smtp_password
    return cfg


def _validate_email_templates(raw_templates: list[Any]) -> list[dict[str, Any]]:
    if not isinstance(raw_templates, list) or not raw_templates:
        raise HTTPException(status_code=400, detail="Keep at least one email template.")
    if len(raw_templates) > 50:
        raise HTTPException(status_code=400, detail="Keep the template list under 50 templates.")
    templates: list[dict[str, Any]] = []
    names: set[str] = set()
    for raw in raw_templates:
        if not isinstance(raw, dict):
            raise HTTPException(status_code=400, detail="One of the templates is not valid.")
        name = _clean_text(raw.get("name", ""), 100)
        subject = _clean_text(raw.get("subject", ""), 500)
        body_text = str(raw.get("body", "") or "")
        docs_raw = raw.get("docs") if isinstance(raw.get("docs"), dict) else {}
        if not name:
            raise HTTPException(status_code=400, detail="Each email template needs a name.")
        if name in names:
            raise HTTPException(status_code=400, detail="Each email template must have a unique name.")
        names.add(name)
        if "\x00" in body_text:
            raise HTTPException(status_code=400, detail="That text contains invalid characters.")
        if len(body_text) > 100000:
            raise HTTPException(status_code=400, detail="An email template body is too long.")
        docs = {key: bool(docs_raw.get(key, False)) for key, _label in EMAIL_DOC_LABELS}
        templates.append({"name": name, "subject": subject, "body": body_text, "docs": docs})
    return templates


def _backup_context(ctx) -> tuple[Any, Path, Path | None, list[str]]:
    settings = load_backup_settings(ctx.vault)
    app_dir = _vault_app_dir(ctx)
    documents_root = resolve_documents_root(ctx.vault, Path(_default_download_dir()))
    folders = known_client_folders(ctx.vault)
    return settings, app_dir, documents_root, folders


def _backup_job(ctx, forced_full: bool):
    settings, app_dir, documents_root, folders = _backup_context(ctx)
    return settings, BackupJob(
        settings=settings,
        app_dir=Path(app_dir),
        documents_root=Path(documents_root) if documents_root else None,
        known_client_folders=folders,
        app_version=__version__,
        forced_full=forced_full,
    )


def _backup_engine_guard(ctx) -> None:
    jobs = getattr(ctx, "jobs", None)
    if jobs is None:
        return
    try:
        active, queued = jobs.counts()
    except Exception:
        return
    if active or queued:
        raise HTTPException(
            status_code=409,
            detail="Wait for active download or auto-fetch jobs to finish before running backup or restore.",
        )


def _backup_destination(ctx, override: str = "", *, require_exists: bool = True) -> tuple[str, Path]:
    settings = load_backup_settings(ctx.vault)
    text = (override or settings.destination or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="Choose a backup folder first.")
    candidate = Path(text).expanduser()
    if not candidate.is_absolute():
        raise HTTPException(
            status_code=400,
            detail="Enter a full backup folder path on the computer that runs AayDocCapio.",
        )
    if require_exists and not candidate.exists():
        raise HTTPException(status_code=404, detail="That backup folder was not found on the server.")
    if candidate.exists() and not candidate.is_dir():
        raise HTTPException(status_code=400, detail="The backup folder path points to a file. Choose a folder.")
    return text, candidate


def _backup_result_public(result) -> dict[str, Any]:
    purge = result.purge
    return {
        "ok": bool(result.ok),
        "cancelled": bool(result.cancelled),
        "skipped": bool(result.skipped),
        "snapshot_id": result.snapshot_id,
        "filename": result.filename,
        "backup_type": result.backup_type,
        "size_bytes": int(result.size_bytes),
        "file_count": int(result.file_count),
        "changed_files": int(result.changed_files),
        "deleted_files": int(result.deleted_files),
        "total_files": int(result.total_files),
        "document_count": int(result.document_count),
        "client_count": int(result.client_count),
        "duration_s": float(result.duration_s),
        "message": result.label,
        "warnings": list(result.warnings),
        "purge": {
            "summary": purge.summary() if purge is not None else "",
            "freed_bytes": int(purge.freed_bytes) if purge is not None else 0,
            "deleted_snapshots": len(purge.delete_snapshot_ids) if purge is not None else 0,
            "deleted_chains": len(purge.delete_chain_ids) if purge is not None else 0,
            "warnings": list(purge.warnings) if purge is not None else [],
        },
    }


def _backup_repository_public(ctx, override: str = "") -> dict[str, Any]:
    _text, candidate = _backup_destination(ctx, override, require_exists=True)
    repo = Repository(candidate)
    if not repo.exists:
        raise HTTPException(status_code=404, detail="There is no backup repository in that folder yet.")
    try:
        catalog = repo.load_catalog()
        info = repo.info()
        snapshots = [
            {
                "snapshot_id": record.snapshot_id,
                "backup_type": record.backup_type,
                "created_at": record.created_at,
                "size_bytes": int(record.size_bytes),
                "file_count": int(record.file_count),
                "client_count": int(record.client_count),
                "document_count": int(record.document_count),
                "chain_id": record.chain_id,
                "sequence": int(record.sequence),
                "encryption": record.encryption,
            }
            for record in reversed(catalog.sorted_snapshots())
        ]
    except (RepositoryError, CatalogError) as exc:
        raise HTTPException(status_code=400, detail=_safe_server_text(ctx, str(exc))) from None
    return {
        "exists": True,
        "used_bytes": int(info.used_bytes),
        "snapshot_count": int(info.snapshot_count),
        "chain_count": int(info.chain_count),
        "problems": list(info.problems),
        "free_bytes": int(repo.free_space()),
        "snapshots": snapshots,
    }


def _restore_options(ctx, body: BackupPlanBody | BackupRestoreBody, directory: Path) -> RestoreOptions:
    scope = str(body.scope or "all").strip().lower()
    if scope not in ("all", "settings", "documents"):
        raise HTTPException(status_code=400, detail="Choose what to restore: all, settings or documents.")
    snapshot_id = str(body.snapshot_id or "").strip()
    if snapshot_id and (not re.match(r"^[A-Za-z0-9_.-]+$", snapshot_id)):
        raise HTTPException(status_code=400, detail="Choose a valid snapshot.")
    return RestoreOptions(
        snapshot_id=snapshot_id,
        scope=scope,
        app_dir=directory,
        documents_root=resolve_documents_root(ctx.vault, Path(_default_download_dir())),
        remove_extra_files=bool(getattr(body, "remove_extra_files", False)),
    )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("")
def get_settings(
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    return _payload(get_ctx(request))


@router.put("/general")
def update_general(
    body: GeneralUpdate,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    vault = ctx.vault
    if body.headless is not None:
        vault.update_setting("headless", bool(body.headless))
    if body.auto_minimise is not None:
        vault.update_setting("auto_minimise", bool(body.auto_minimise))
    if body.show_splash is not None:
        vault.update_setting("show_splash", bool(body.show_splash))
    if body.reset_output_folder:
        vault.update_setting("download_root_dir", "")
    elif body.output_folder is not None and body.output_folder.strip():
        text = _clean_text(body.output_folder, 1000)
        candidate = Path(text).expanduser()
        if not candidate.is_absolute() or not candidate.is_dir():
            raise HTTPException(
                status_code=400,
                detail="Choose an existing folder on the computer that runs AayDocCapio.",
            )
        vault.update_setting("download_root_dir", str(candidate))
    return _payload(ctx)


@router.put("/assessment-years")
def update_assessment_years(
    body: YearsUpdate,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    if len(body.entries) > 200:
        raise HTTPException(status_code=400, detail="Keep the year list under 200 entries.")
    cleaned: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in body.entries:
        label = _clean_text(raw.label, 120)
        if not label:
            raise HTTPException(status_code=400, detail="Each year needs a label.")
        if label in seen:
            raise HTTPException(status_code=400, detail="That year label is already in the list.")
        seen.add(label)
        year: dict[str, str] = {}
        for key in ("AY", "TY", "FY"):
            value = raw.year.get(key)
            if value is not None and str(value).strip():
                clean_value = _clean_text(value, 30)
                if len(clean_value) > 20:
                    raise HTTPException(status_code=400, detail="A year value is too long.")
                year[key] = clean_value
        if not year.get("AY") and not year.get("TY"):
            raise HTTPException(
                status_code=400,
                detail="Each year needs an AY or TY value.",
            )
        cleaned.append({
            "label": label,
            "enabled": bool(raw.enabled),
            "year": year,
        })
    cleaned = _sort_year_entries(cleaned)
    try:
        _write_years(_years_path(ctx), cleaned)
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Could not save the year list.",
        ) from None
    return _payload(ctx)


@router.post("/groups", status_code=201)
def add_group(
    body: GroupNameInput,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    name = _clean_text(body.name, 100)
    if not name:
        raise HTTPException(status_code=400, detail="Enter a group name.")
    if not ctx.vault.add_group(name):
        raise HTTPException(status_code=400, detail="That group already exists.")
    return _payload(ctx)


@router.post("/groups/rename")
def rename_group(
    body: GroupRenameInput,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    old_name = _clean_text(body.old_name, 100)
    new_name = _clean_text(body.new_name, 100)
    if not old_name:
        raise HTTPException(status_code=400, detail="Choose a group to rename.")
    if not new_name:
        raise HTTPException(status_code=400, detail="Enter the new group name.")
    groups = set(ctx.vault.get_all_groups() or [])
    if old_name not in groups:
        raise HTTPException(status_code=404, detail="That group was not found.")
    if new_name != old_name and new_name in groups:
        raise HTTPException(status_code=400, detail="That group already exists.")
    ctx.vault.rename_group(old_name, new_name)
    return _payload(ctx)


@router.post("/groups/delete")
def delete_group(
    body: GroupNameInput,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    name = _clean_text(body.name, 100)
    if not name or name not in set(ctx.vault.get_all_groups() or []):
        raise HTTPException(status_code=404, detail="That group was not found.")
    ctx.vault.clear_group(name)
    return _payload(ctx)


@router.put("/web")
def update_web_settings(
    body: WebUpdate,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    vault = ctx.vault
    if body.port is not None:
        try:
            port = validate_port(body.port)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        vault.update_setting("web_port", port)
    if body.bind_mode is not None:
        try:
            bind_mode = normalize_bind_mode(body.bind_mode)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        vault.update_setting("web_bind_mode", bind_mode)
    if body.access_mode is not None:
        access_mode = normalize_access_mode(body.access_mode)
        vault.update_setting("web_access_mode", access_mode)
        if access_mode == "token":
            ensure_access_token(vault)
    if body.enabled is not None:
        vault.update_setting("web_enabled", bool(body.enabled))
    if body.plugins is not None:
        clean_plugins: list[str] = []
        for item in body.plugins:
            text = _clean_text(item, 64)
            if text and text not in clean_plugins:
                clean_plugins.append(text)
        if len(clean_plugins) > 50:
            raise HTTPException(status_code=400, detail="Too many plugins were selected.")
        vault.update_setting("web_plugins", clean_plugins)
    return _payload(ctx)


@router.put("/mcp")
def update_mcp_settings(
    body: McpUpdate,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    vault = ctx.vault
    if body.port is not None:
        try:
            port = validate_port(body.port)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        try:
            web_port = validate_port(vault.get_setting("web_port", 8765))
        except ValueError:
            web_port = 8765
        if port == web_port:
            raise HTTPException(
                status_code=400,
                detail=(
                    "The MCP port must be different from the web interface port."
                ),
            )
        vault.update_setting("mcp_port", port)
    if body.write_enabled is not None:
        vault.update_setting("mcp_write_enabled", bool(body.write_enabled))
    if body.full_data_enabled is not None:
        vault.update_setting(
            "mcp_allow_full_data", bool(body.full_data_enabled)
        )
    if body.allow_credentials is not None:
        vault.update_setting(
            "mcp_allow_credentials", bool(body.allow_credentials)
        )
    if body.enabled is not None:
        vault.update_setting("mcp_enabled", bool(body.enabled))
        if body.enabled:
            try:
                from server.mcp.http import ensure_mcp_token
                ensure_mcp_token(vault)
            except Exception:
                pass
    callback = getattr(ctx, "mcp_restart_callback", None)
    if callback is not None:
        try:
            callback()
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=f"The MCP server could not be restarted: {exc}",
            ) from None
    return _payload(ctx)


@router.post("/mcp/rotate-token")
def rotate_mcp_access_token(
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    try:
        from server.mcp.http import rotate_mcp_token
        rotate_mcp_token(ctx.vault)
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Could not regenerate the MCP access token.",
        ) from None
    return {
        "ok": True,
        "message": (
            "A new MCP access token was generated. Copy it from desktop Settings "
            "or run python -m server.mcp --show-token before connecting an AI "
            "assistant."
        ),
    }


@router.post("/mcp/restart")
def restart_mcp_server(
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    callback = getattr(ctx, "mcp_restart_callback", None)
    if callback is None:
        raise HTTPException(
            status_code=503,
            detail=(
                "Restarting the MCP server from the browser is not available "
                "for this server. Start or restart it from desktop Settings or "
                "run python -m server.mcp --transport http."
            ),
        )
    try:
        callback()
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"The MCP server could not be restarted: {exc}",
        ) from None
    return {
        "ok": True,
        "message": "MCP server settings applied from Settings.",
        "mcp": _public_mcp(ctx),
    }


@router.put("/email")
def update_email_settings(
    body: EmailUpdate,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    vault = ctx.vault
    cfg = vault.get_email_settings()
    if body.smtp_host is not None:
        cfg["smtp_host"] = _clean_text(body.smtp_host, 255)
    if body.smtp_port is not None:
        if body.smtp_port < 1 or body.smtp_port > 65535:
            raise HTTPException(status_code=400, detail="SMTP port must be between 1 and 65535.")
        cfg["smtp_port"] = str(body.smtp_port)
    if body.smtp_user is not None:
        cfg["smtp_user"] = _clean_text(body.smtp_user, 255)
    if body.smtp_from is not None:
        cfg["smtp_from"] = _clean_text(body.smtp_from, 255)
    if body.smtp_encryption is not None:
        encryption = body.smtp_encryption.strip()
        if encryption not in SMTP_ENCRYPTIONS:
            raise HTTPException(status_code=400, detail="Choose STARTTLS, SSL/TLS or None.")
        cfg["smtp_encryption"] = encryption
        cfg["smtp_use_tls"] = encryption == "STARTTLS"
    if body.firm_name is not None:
        cfg["firm_name"] = _clean_text(body.firm_name, 200)
    if body.bcc_addresses is not None:
        cfg["bcc_addresses"] = _clean_text(body.bcc_addresses, 1000)

    if not str(cfg.get("smtp_host") or "").strip() or not str(cfg.get("smtp_user") or "").strip():
        raise HTTPException(
            status_code=400,
            detail="Enter the SMTP server and username before saving email settings.",
        )

    templates: list[dict[str, Any]] | None = None
    if body.templates is not None:
        if not body.templates:
            raise HTTPException(status_code=400, detail="Keep at least one email template.")
        if len(body.templates) > 50:
            raise HTTPException(status_code=400, detail="Keep the template list under 50 templates.")
        templates = []
        names: set[str] = set()
        for raw in body.templates:
            name = _clean_text(raw.name, 100)
            if not name:
                raise HTTPException(status_code=400, detail="Each email template needs a name.")
            if name in names:
                raise HTTPException(
                    status_code=400,
                    detail="Each email template must have a unique name.",
                )
            names.add(name)
            subject = _clean_text(raw.subject, 500)
            body_text = str(raw.body or "")
            if "\x00" in body_text:
                raise HTTPException(
                    status_code=400,
                    detail="That text contains invalid characters.",
                )
            if len(body_text) > 100000:
                raise HTTPException(status_code=400, detail="An email template body is too long.")
            docs = {
                key: bool(raw.docs.get(key, False))
                for key, _label in EMAIL_DOC_LABELS
            }
            templates.append({
                "name": name,
                "subject": subject,
                "body": body_text,
                "docs": docs,
            })

    existing_active = str(vault.get_active_template_name() or "")
    active_name = (
        _clean_text(body.active_template, 100)
        if body.active_template is not None
        else existing_active
    )
    if templates is not None:
        if not active_name:
            active_name = templates[0]["name"]
        if not any(item["name"] == active_name for item in templates):
            raise HTTPException(status_code=400, detail="Choose an active template from the list.")
        active = next(item for item in templates if item["name"] == active_name)
    else:
        active = vault.get_active_template() or {}
        if body.active_template is not None:
            known_templates = {
                str(item.get("name") or "")
                for item in (vault.get_email_templates() or [])
                if isinstance(item, dict)
            }
            if active_name not in known_templates:
                raise HTTPException(
                    status_code=400,
                    detail="Choose an active template from the list.",
                )
        if not active_name:
            active_name = str(active.get("name") or "")

    if body.clear_password:
        cfg["smtp_password"] = ""
    elif body.smtp_password:
        cfg["smtp_password"] = body.smtp_password
    else:
        # Blank means "keep the saved password"; remove the decrypted copy so
        # save_email_settings leaves the encrypted value untouched.
        cfg.pop("smtp_password", None)

    cfg["email_subject_tpl"] = str(active.get("subject") or cfg.get("email_subject_tpl") or "")
    cfg["email_body_tpl"] = str(active.get("body") or cfg.get("email_body_tpl") or "")

    try:
        vault.save_email_settings(cfg)
        if templates is not None:
            vault.save_email_templates(templates)
        if active_name:
            vault.set_active_template(active_name)
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Could not save email settings.",
        ) from None
    return _payload(ctx)


@router.put("/eproc-autofetch")
def update_eproc_autofetch(
    body: EprocUpdate,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    vault = ctx.vault
    current = vault.get_eproc_autofetch_config()
    update = body.model_dump(exclude_unset=True)
    for key, value in update.items():
        if value is not None:
            current[key] = value
    if "run_time" in update and not TIME_RE.match(str(current.get("run_time") or "").strip()):
        raise HTTPException(status_code=400, detail="Run time must be a time of day in HH:MM (00:00-23:59).")
    raw_days = current.get("active_days") or []
    clean_days: list[int] = []
    for item in raw_days:
        try:
            day = int(item)
        except (TypeError, ValueError):
            continue
        if 0 <= day <= 6 and day not in clean_days:
            clean_days.append(day)
    if not clean_days:
        raise HTTPException(status_code=400, detail="Choose at least one active day.")
    current["active_days"] = sorted(clean_days)
    scope = str(current.get("scope") or "all")
    if scope not in EPROC_SCOPES:
        raise HTTPException(status_code=400, detail="Choose all clients, a client group or selected clients.")
    if scope == "group" and not current.get("scope_groups"):
        raise HTTPException(status_code=400, detail="Choose a client group to sync.")
    if scope == "pan" and not current.get("scope_pans"):
        raise HTTPException(status_code=400, detail="Choose at least one client.")
    if str(current.get("distribution") or "every_day") not in EPROC_DISTRIBUTIONS:
        raise HTTPException(status_code=400, detail="Choose every day or distribute across days.")
    if str(current.get("split_boundary") or "client_count") not in EPROC_SPLIT_BOUNDARIES:
        raise HTTPException(status_code=400, detail="Choose how the client list is split between days.")
    if str(current.get("on_backoff_action") or "") not in EPROC_BACKOFF_ACTIONS:
        raise HTTPException(status_code=400, detail="Choose what happens after a cooldown.")
    cfg = normalise_config(current)
    if cfg["enabled"] and not cfg["active_days"]:
        raise HTTPException(status_code=400, detail="Choose at least one active day.")
    if cfg["enabled"]:
        try:
            next_run = compute_next_run(_dt.datetime.now(), cfg)
            cfg["next_run_at"] = next_run.isoformat(timespec="seconds") if next_run else ""
        except Exception:
            cfg["next_run_at"] = ""
    else:
        cfg["next_run_at"] = ""
    try:
        vault.save_eproc_autofetch_config(cfg)
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Could not save auto-fetch settings.",
        ) from None
    return _payload(ctx)


@router.post("/eproc-autofetch/clear-warnings")
def clear_eproc_warnings(
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    vault = ctx.vault
    from core.credential_health import clear_credential_flags
    for client in vault.get_all_assessees():
        if not client.get("credential_invalid"):
            continue
        try:
            clear_credential_flags(vault, client)
        except Exception:
            pass
    return _payload(ctx)


@router.put("/calendar")
def update_calendar_settings(
    body: CalendarUpdate,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    vault = ctx.vault

    if body.caldav is not None:
        current = vault.get_calendar_settings()
        cfg = dict(current)
        cfg.pop("calendar_password", None)
        allowed = {
            "calendar_sync_enabled",
            "calendar_provider",
            "calendar_server_url",
            "calendar_username",
            "calendar_url",
            "calendar_name",
            "calendar_hide_details",
            "calendar_include_pan",
            "calendar_auto_sync",
        }
        for key in allowed:
            if key in body.caldav:
                value = body.caldav[key]
                if isinstance(current.get(key), bool):
                    cfg[key] = _bool(value, bool(current.get(key)))
                else:
                    cfg[key] = _clean_text(value, 500)
        old_calendar_url = str(current.get("calendar_url") or "")
        new_calendar_url = str(cfg.get("calendar_url") or "")
        cfg["calendar_sync_enabled"] = bool(new_calendar_url.strip())
        if old_calendar_url != new_calendar_url:
            cfg["calendar_event_map"] = {}
            cfg["calendar_last_sync"] = ""
            cfg["calendar_last_status"] = ""
        password = body.caldav.get("calendar_password")
        if _bool(body.caldav.get("clear_password"), False):
            cfg["calendar_password"] = ""
        elif isinstance(password, str) and password:
            cfg["calendar_password"] = password
        try:
            vault.save_calendar_settings(cfg)
        except Exception:
            raise HTTPException(
                status_code=500,
                detail="Could not save calendar settings.",
            ) from None

    if body.ntfy is not None:
        current = vault.get_ntfy_settings()
        cfg = dict(current)
        cfg.pop("ntfy_secret", None)
        allowed = {
            "ntfy_enabled",
            "ntfy_url",
            "ntfy_topic",
            "ntfy_secret_mode",
            "ntfy_priority",
            "ntfy_notify_days",
            "ntfy_notify_morning",
        }
        for key in allowed:
            if key in body.ntfy:
                value = body.ntfy[key]
                if key == "ntfy_notify_days":
                    if not isinstance(value, list):
                        raise HTTPException(
                            status_code=400,
                            detail="Choose reminder days as a list.",
                        )
                    days: list[int] = []
                    for item in value:
                        try:
                            day = int(item)
                        except (TypeError, ValueError):
                            continue
                        if 0 <= day <= 365 and day not in days:
                            days.append(day)
                    cfg[key] = sorted(days, reverse=True)
                elif key == "ntfy_priority":
                    priority = str(value or "default").strip().lower()
                    if priority not in NTFY_PRIORITIES:
                        raise HTTPException(
                            status_code=400,
                            detail="Choose a valid notification priority.",
                        )
                    cfg[key] = priority
                elif isinstance(current.get(key), bool):
                    cfg[key] = _bool(value, bool(current.get(key)))
                else:
                    cfg[key] = _clean_text(value, 500)
        secret = body.ntfy.get("ntfy_secret")
        if _bool(body.ntfy.get("clear_secret"), False):
            cfg["ntfy_secret"] = ""
            cfg["ntfy_secret_mode"] = ""
        elif isinstance(secret, str) and secret:
            cfg["ntfy_secret"] = secret
            cfg["ntfy_secret_mode"] = str(body.ntfy.get("ntfy_secret_mode") or cfg.get("ntfy_secret_mode") or "token")
        else:
            # Keep any saved secret unless the caller explicitly sends one or
            # asks to clear it. Mode changes on their own are still saved.
            cfg.pop("ntfy_secret", None)
        try:
            vault.save_ntfy_settings(cfg)
        except Exception:
            raise HTTPException(
                status_code=500,
                detail="Could not save ntfy settings.",
            ) from None

    if body.google is not None:
        current = vault.get_google_calendar_settings()
        cfg = dict(current)
        for secret_key in (
            "google_client_secret",
            "google_refresh_token",
            "google_access_token",
        ):
            cfg.pop(secret_key, None)
        allowed = {
            "google_sync_enabled",
            "google_client_id",
            "google_email",
            "google_calendar_id",
            "google_calendar_name",
            "google_hide_details",
            "google_include_pan",
            "google_auto_sync",
        }
        old_calendar_id = str(current.get("google_calendar_id") or "")
        for key in allowed:
            if key in body.google:
                value = body.google[key]
                if isinstance(current.get(key), bool):
                    cfg[key] = _bool(value, bool(current.get(key)))
                else:
                    cfg[key] = _clean_text(value, 500)
        if old_calendar_id and old_calendar_id != str(cfg.get("google_calendar_id") or ""):
            cfg["google_event_map"] = {}
            cfg["google_last_sync"] = ""
            cfg["google_last_status"] = ""
        secret_keys = (
            "google_client_secret",
            "google_refresh_token",
            "google_access_token",
        )
        if _bool(body.google.get("clear_secrets"), False):
            for secret_key in secret_keys:
                cfg[secret_key] = ""
        else:
            for secret_key in secret_keys:
                value = body.google.get(secret_key)
                if isinstance(value, str) and value:
                    cfg[secret_key] = value
        try:
            vault.save_google_calendar_settings(cfg)
        except Exception:
            raise HTTPException(
                status_code=500,
                detail="Could not save Google Calendar settings.",
            ) from None

    return _payload(ctx)


@router.put("/backup")
def update_backup_settings(
    body: BackupUpdate,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    vault = ctx.vault
    current = load_backup_settings(vault)
    data = current.to_dict()

    if body.clear_destination:
        data["destination"] = ""
    elif body.destination is not None and body.destination.strip():
        text = _clean_text(body.destination, 1000)
        candidate = Path(text).expanduser()
        if not candidate.is_absolute():
            raise HTTPException(
                status_code=400,
                detail="Enter a full backup folder path on the computer that runs AayDocCapio.",
            )
        if candidate.exists() and not candidate.is_dir():
            raise HTTPException(
                status_code=400,
                detail="The backup folder path points to a file. Choose a folder.",
            )
        data["destination"] = str(candidate)

    scalar_fields = (
        "enabled",
        "frequency",
        "run_time",
        "weekdays",
        "every_n_days",
        "every_n_hours",
        "full_every_n",
        "full_every_days",
        "keep_chains",
        "max_age_days",
        "include_documents",
        "include_logs",
        "include_deleted_clients",
        "encryption_enabled",
        "notify",
        "catch_up_missed",
    )
    for key in scalar_fields:
        value = getattr(body, key)
        if value is not None:
            data[key] = value
    if body.max_size_mb is not None:
        try:
            mb = float(body.max_size_mb)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="Enter a valid maximum size in MB.") from None
        if mb < 100:
            raise HTTPException(status_code=400, detail="Maximum repository size must be at least 100 MB.")
        data["max_size_bytes"] = int(mb * MIB)
    for key in ("extra_includes", "extra_excludes"):
        value = getattr(body, key)
        if value is not None:
            if len(value) > 100:
                raise HTTPException(status_code=400, detail="Keep path lists under 100 entries.")
            clean_paths: list[str] = []
            for item in value:
                if not str(item or "").strip():
                    continue
                try:
                    clean_paths.append(safe_rel_path(_clean_text(item, 1000)))
                except UnsafePathError:
                    raise HTTPException(
                        status_code=400,
                        detail="Extra backup paths must be relative paths inside the app folder.",
                    ) from None
            data[key] = clean_paths

    try:
        candidate_settings = BackupSettings(**data)
    except Exception:
        raise HTTPException(status_code=400, detail="Backup settings are not valid.") from None
    problems = candidate_settings.validate()
    if problems:
        raise HTTPException(status_code=400, detail=problems[0])
    try:
        save_backup_settings(vault, candidate_settings)
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Could not save backup settings.",
        ) from None
    return _payload(ctx)

@router.post("/email/test")
def test_email_settings(
    body: EmailTestUpdate,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    cfg = _email_config_for_test(ctx, body)
    if not str(cfg.get("smtp_host") or "").strip() or not str(cfg.get("smtp_user") or "").strip():
        raise HTTPException(
            status_code=400,
            detail="Enter the SMTP server and username before sending a test.",
        )
    from automation import emailer

    to = str(cfg.get("smtp_user") or "").strip()
    try:
        emailer.send_email(
            cfg,
            to,
            subject="AayDocCapio - Test Email",
            body=(
                "This is a test email from AayDocCapio.\n\n"
                "If you received this, your SMTP settings are working correctly."
            ),
            attachments=[],
        )
    except Exception as exc:  # noqa: BLE001 - friendly SMTP error is shown
        detail = emailer.friendly_smtp_error(exc)
        raise HTTPException(status_code=400, detail=f"Test email failed: {detail}") from None
    return {"ok": True, "message": f"Test email sent to {to}. Check the inbox."}


@router.get("/email/export")
def export_email_settings(
    request: Request,
    include_smtp: bool = True,
    include_templates: bool = True,
    templates: list[str] | None = Query(default=None),
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    if not include_smtp and not include_templates:
        raise HTTPException(status_code=400, detail="Choose SMTP settings, templates or both to export.")
    data: dict[str, Any] = {}
    if include_smtp:
        cfg = dict(ctx.vault.get_email_settings())
        raw_password = str(cfg.get("smtp_password") or "")
        cfg.pop("smtp_password", None)
        if raw_password:
            encrypted = _portable_encrypt(raw_password)
            if encrypted:
                cfg["smtp_password_exported"] = encrypted
        data["smtp"] = {
            key: cfg.get(key, "")
            for key in (
                "smtp_host", "smtp_port", "smtp_user", "smtp_from",
                "smtp_encryption", "smtp_use_tls", "firm_name",
                "bcc_addresses", "smtp_password_exported",
            )
        }
    if include_templates:
        selected = {str(name) for name in (templates or []) if str(name).strip()}
        all_templates = [
            t for t in ctx.vault.get_email_templates() if isinstance(t, dict)
        ]
        if selected:
            chosen = [
                t for t in all_templates
                if str(t.get("name") or "") in selected
            ]
        else:
            chosen = all_templates
        data["templates"] = [
            {
                "name": str(t.get("name") or ""),
                "subject": str(t.get("subject") or ""),
                "body": str(t.get("body") or ""),
                "docs": dict(t.get("docs") or {}),
            }
            for t in chosen
        ]
        active = str(ctx.vault.get_active_template_name() or "")
        if active and any(item["name"] == active for item in data["templates"]):
            data["active_template"] = active
    body = json.dumps(data, ensure_ascii=False, indent=2)
    return Response(
        content=body,
        media_type="application/json",
        headers={
            "Content-Disposition": 'attachment; filename="AayDocCapio_EmailSettings.json"',
        },
    )


@router.post("/email/import")
def import_email_settings(
    body: EmailImportBody,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    data = body.data if isinstance(body.data, dict) else {}
    summary = {"smtp_imported": False, "templates_added": 0, "templates_updated": 0}
    if body.import_smtp and isinstance(data.get("smtp"), dict):
        incoming = data["smtp"]
        cfg = dict(ctx.vault.get_email_settings())
        for key in ("smtp_host", "smtp_user", "smtp_from", "firm_name", "bcc_addresses"):
            if key in incoming and incoming[key] is not None:
                limit = 255 if key in ("smtp_host", "smtp_user", "smtp_from") else (
                    200 if key == "firm_name" else 1000
                )
                cfg[key] = _clean_text(incoming[key], limit)
        if "smtp_port" in incoming and incoming["smtp_port"] not in (None, ""):
            try:
                port = int(incoming["smtp_port"])
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail="SMTP port must be between 1 and 65535.") from None
            if port < 1 or port > 65535:
                raise HTTPException(status_code=400, detail="SMTP port must be between 1 and 65535.")
            cfg["smtp_port"] = str(port)
        encryption = str(incoming.get("smtp_encryption") or "")
        if encryption in SMTP_ENCRYPTIONS:
            cfg["smtp_encryption"] = encryption
            cfg["smtp_use_tls"] = encryption == "STARTTLS"
        if incoming.get("smtp_password_exported"):
            password = _portable_decrypt(str(incoming["smtp_password_exported"]))
            if password:
                cfg["smtp_password"] = password
        if not str(cfg.get("smtp_host") or "").strip() or not str(cfg.get("smtp_user") or "").strip():
            raise HTTPException(
                status_code=400,
                detail="The imported SMTP settings need a server address and username.",
            )
        try:
            ctx.vault.save_email_settings(cfg)
        except Exception:
            raise HTTPException(status_code=500, detail="Could not save email settings.") from None
        summary["smtp_imported"] = True

    if body.import_templates and isinstance(data.get("templates"), list):
        incoming_templates = _validate_email_templates(data["templates"])
        selected = {str(name) for name in (body.templates or []) if str(name).strip()}
        if selected:
            incoming_templates = [t for t in incoming_templates if t["name"] in selected]
        existing = [
            dict(t) for t in ctx.vault.get_email_templates() if isinstance(t, dict)
        ]
        by_name = {str(t.get("name") or ""): index for index, t in enumerate(existing)}
        for template in incoming_templates:
            name = template["name"]
            if name in by_name:
                existing[by_name[name]] = template
                summary["templates_updated"] += 1
            else:
                existing.append(template)
                by_name[name] = len(existing) - 1
                summary["templates_added"] += 1
        if existing:
            try:
                ctx.vault.save_email_templates(existing)
            except Exception:
                raise HTTPException(status_code=500, detail="Could not save email templates.") from None
            if not ctx.vault.get_active_template_name():
                ctx.vault.set_active_template(existing[0]["name"])
            imported_active = str(data.get("active_template") or "")
            if imported_active and any(t["name"] == imported_active for t in existing):
                ctx.vault.set_active_template(imported_active)

    payload = _payload(ctx)
    payload["email_import"] = summary
    return payload


@router.post("/calendar/caldav/test")
def test_caldav_connection(
    body: CalendarTestUpdate,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    cfg = dict(ctx.vault.get_calendar_settings())
    if body.caldav is not None:
        incoming = body.caldav
        for key in (
            "calendar_provider", "calendar_server_url", "calendar_username",
            "calendar_url", "calendar_name",
        ):
            if key in incoming and incoming[key] is not None:
                cfg[key] = _clean_text(incoming[key], 500)
        if _bool(incoming.get("clear_password"), False):
            cfg["calendar_password"] = ""
        elif isinstance(incoming.get("calendar_password"), str) and incoming["calendar_password"]:
            cfg["calendar_password"] = incoming["calendar_password"]
    from core.litigation.caldav_service import test_connection

    try:
        calendars = test_connection(cfg)
    except Exception as exc:  # noqa: BLE001 - shown as a form error
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return {
        "calendars": [
            {"name": str(item.get("name") or ""), "url": str(item.get("url") or "")}
            for item in (calendars or [])
        ]
    }


@router.post("/calendar/caldav/create", status_code=201)
def create_caldav_calendar(
    body: CalendarTestUpdate,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    cfg = dict(ctx.vault.get_calendar_settings())
    if body.caldav is not None:
        incoming = body.caldav
        for key in (
            "calendar_provider", "calendar_server_url", "calendar_username",
            "calendar_url", "calendar_name",
        ):
            if key in incoming and incoming[key] is not None:
                cfg[key] = _clean_text(incoming[key], 500)
        if isinstance(incoming.get("calendar_password"), str) and incoming["calendar_password"]:
            cfg["calendar_password"] = incoming["calendar_password"]
    from core.litigation.caldav_service import create_app_calendar

    try:
        calendar = create_app_calendar(cfg)
    except Exception as exc:  # noqa: BLE001 - shown as a form error
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return {
        "calendar": {
            "name": str(calendar.get("name") or ""),
            "url": str(calendar.get("url") or ""),
        }
    }


@router.post("/calendar/ntfy/test")
def test_ntfy_settings(
    body: CalendarTestUpdate,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    cfg = dict(ctx.vault.get_ntfy_settings())
    if body.ntfy is not None:
        incoming = body.ntfy
        for key in ("ntfy_url", "ntfy_topic", "ntfy_secret_mode", "ntfy_priority"):
            if key in incoming and incoming[key] is not None:
                cfg[key] = _clean_text(incoming[key], 500)
        if isinstance(incoming.get("ntfy_secret"), str) and incoming["ntfy_secret"]:
            cfg["ntfy_secret"] = incoming["ntfy_secret"]
    if not str(cfg.get("ntfy_topic") or "").strip():
        raise HTTPException(status_code=400, detail="Enter an ntfy topic first.")
    from core.litigation import ntfy

    try:
        result = ntfy.test_settings(cfg)
    except Exception as exc:  # noqa: BLE001 - shown as a form error
        raise HTTPException(status_code=400, detail=str(exc)) from None
    status = str(result.get("status") or "Test notification sent.")
    save_cfg = dict(ctx.vault.get_ntfy_settings())
    save_cfg["ntfy_last_status"] = status
    try:
        ctx.vault.save_ntfy_settings(save_cfg)
    except Exception:
        pass
    return {"ok": True, "status": status}


@router.post("/calendar/sync")
def sync_calendars(
    body: CalendarSyncBody,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    caldav_cfg = dict(ctx.vault.get_calendar_settings())
    google_cfg = dict(ctx.vault.get_google_calendar_settings())
    ntfy_cfg = dict(ctx.vault.get_ntfy_settings())
    if not (
        (body.caldav and caldav_cfg.get("calendar_url"))
        or (body.google and google_cfg.get("google_refresh_token"))
        or (body.ntfy and ntfy_cfg.get("ntfy_enabled"))
    ):
        raise HTTPException(
            status_code=400,
            detail="Connect a calendar or enable ntfy reminders before syncing.",
        )
    from core.litigation.adapters import collect_all
    from core.litigation.store import LitigationStore
    from server.routers._deps import download_root as _download_root
    from datetime import date as _date

    store = LitigationStore(ctx.vault)
    try:
        cases, events = collect_all(
            _download_root(ctx.vault),
            ctx.vault.get_all_assessees() or [],
            store,
            today=_date.today(),
        )
    except Exception:
        cases, events = [], []
    cases = list(cases or [])
    events = list(events or [])
    matters = {m.id: m.title for m in store.matters()}
    result: dict[str, Any] = {
        "caldav": None,
        "caldav_error": "",
        "google": None,
        "google_error": "",
        "ntfy": None,
        "ntfy_error": "",
        "messages": [],
    }
    errors: list[str] = []
    if body.caldav and str(caldav_cfg.get("calendar_url") or "").strip():
        try:
            from core.litigation.caldav_service import sync_calendar as caldav_sync

            cal = caldav_sync(caldav_cfg, cases, events, matters)
            saved = dict(ctx.vault.get_calendar_settings())
            saved["calendar_event_map"] = cal.get("map") or {}
            saved["calendar_last_sync"] = cal.get("timestamp") or ""
            saved["calendar_last_status"] = cal.get("status") or ""
            ctx.vault.save_calendar_settings(saved)
            result["caldav"] = {
                "status": cal.get("status") or "",
                "timestamp": cal.get("timestamp") or "",
                "created": int(cal.get("created") or 0),
                "updated": int(cal.get("updated") or 0),
                "removed": int(cal.get("removed") or 0),
                "error_count": len(cal.get("errors") or []),
                "first_error": (cal.get("errors") or [""])[0],
            }
            result["messages"].append(f"CalDAV: {result['caldav']['status']} ({result['caldav']['timestamp']}).")
        except Exception as exc:  # noqa: BLE001
            result["caldav_error"] = str(exc)
            errors.append(str(exc))
            result["messages"].append(f"CalDAV sync failed: {exc}")
    if body.google and str(google_cfg.get("google_refresh_token") or "").strip():
        try:
            from core.litigation import gcal_auth, gcal_service

            provider = gcal_auth.GoogleTokenProvider(
                google_cfg.get("google_client_id") or "",
                google_cfg.get("google_client_secret") or "",
                google_cfg.get("google_refresh_token") or "",
                google_cfg.get("google_access_token") or "",
                int(google_cfg.get("google_token_expires") or 0),
            )
            sync_cfg = dict(google_cfg, access_token_provider=provider)
            google = gcal_service.sync_calendar(sync_cfg, cases, events, matters)
            state = provider.state()
            saved = dict(ctx.vault.get_google_calendar_settings())
            saved["google_event_map"] = google.get("map") or {}
            saved["google_calendar_id"] = google.get("calendar_id") or saved.get("google_calendar_id") or ""
            saved["google_last_sync"] = google.get("timestamp") or ""
            saved["google_last_status"] = google.get("status") or ""
            saved["google_access_token"] = state.get("google_access_token", saved.get("google_access_token", ""))
            saved["google_token_expires"] = state.get("google_token_expires", saved.get("google_token_expires", 0))
            ctx.vault.save_google_calendar_settings(saved)
            result["google"] = {
                "status": google.get("status") or "",
                "timestamp": google.get("timestamp") or "",
                "created": int(google.get("created") or 0),
                "updated": int(google.get("updated") or 0),
                "removed": int(google.get("removed") or 0),
                "error_count": len(google.get("errors") or []),
                "first_error": (google.get("errors") or [""])[0],
                "calendar_id": saved.get("google_calendar_id") or "",
            }
            result["messages"].append(f"Google: {result['google']['status']} ({result['google']['timestamp']}).")
        except Exception as exc:  # noqa: BLE001
            result["google_error"] = str(exc)
            errors.append(str(exc))
            result["messages"].append(f"Google sync failed: {exc}")
    if body.ntfy and ntfy_cfg.get("ntfy_enabled"):
        try:
            from core.litigation import ntfy

            sent = ntfy.send_reminders(ntfy_cfg, cases, events, matters)
            if errors and not sent.get("sent"):
                next_cfg = dict(ntfy_cfg, ntfy_last_sent=sent.get("state") or {})
                digest = ntfy.send_digest(next_cfg, cases, events, matters, force=True)
                if digest.get("state") is not None:
                    state = dict(digest["state"])
                    state["reminders"] = ((sent.get("state") or {}).get("reminders") or {})
                    sent["state"] = state
                sent["status"] = f"{sent.get('status', '')} - {digest.get('status', '')}"
            saved = dict(ctx.vault.get_ntfy_settings())
            if sent.get("state") is not None:
                saved["ntfy_last_sent"] = sent["state"]
            saved["ntfy_last_status"] = sent.get("status") or ""
            ctx.vault.save_ntfy_settings(saved)
            result["ntfy"] = {
                "sent": bool(sent.get("sent")),
                "status": sent.get("status") or "",
                "count": int(sent.get("count") or 0),
            }
            result["messages"].append(f"ntfy: {result['ntfy']['status']}")
        except Exception as exc:  # noqa: BLE001
            result["ntfy_error"] = str(exc)
            result["messages"].append(f"ntfy failed: {exc}")
    payload = _payload(ctx)
    payload["calendar_sync"] = result
    return payload


@router.post("/calendar/google/connect/start")
def start_google_connect(
    body: GoogleConnectStart,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    current = dict(ctx.vault.get_google_calendar_settings())
    client_id = _clean_text(body.client_id, 500) or str(current.get("google_client_id") or "").strip()
    client_secret = body.client_secret or str(current.get("google_client_secret") or "")
    if not client_id:
        raise HTTPException(
            status_code=400,
            detail="Enter the Google OAuth client ID first, or import the client JSON.",
        )
    from core.litigation import gcal_auth

    previous = getattr(ctx, "_google_oauth", None)
    if previous is not None:
        try:
            previous.close()
        except Exception:
            pass
    auth = gcal_auth.GoogleCalendarAuth(client_id, client_secret)
    try:
        info = auth.start()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"Could not start Google sign-in: {exc}") from None
    setattr(ctx, "_google_oauth", auth)
    setattr(ctx, "_google_oauth_meta", {
        "client_id": client_id,
        "client_secret": client_secret,
    })
    return {
        "auth_url": info["auth_url"],
        "redirect_uri": info["redirect_uri"],
        "expires_in": int(info.get("expires_in") or 180),
    }


def _save_google_tokens(ctx, tokens: dict[str, Any], email: str = "") -> dict[str, Any]:
    current = dict(ctx.vault.get_google_calendar_settings())
    meta = getattr(ctx, "_google_oauth_meta", {}) or {}
    if meta.get("client_id"):
        current["google_client_id"] = meta["client_id"]
    if meta.get("client_secret"):
        current["google_client_secret"] = meta["client_secret"]
    current["google_access_token"] = str(tokens.get("access_token") or current.get("google_access_token") or "")
    current["google_refresh_token"] = str(tokens.get("refresh_token") or current.get("google_refresh_token") or "")
    try:
        current["google_token_expires"] = int(tokens.get("expires_at") or 0)
    except (TypeError, ValueError):
        current["google_token_expires"] = 0
    if email:
        current["google_email"] = email
    ctx.vault.save_google_calendar_settings(current)
    return current


@router.get("/calendar/google/connect/status")
def poll_google_connect(
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    auth = getattr(ctx, "_google_oauth", None)
    if auth is None:
        return {"state": "idle", "message": ""}
    from core.litigation import gcal_auth

    try:
        tokens = auth.poll()
    except Exception as exc:  # noqa: BLE001
        try:
            auth.close()
        except Exception:
            pass
        setattr(ctx, "_google_oauth", None)
        return {"state": "failed", "message": str(exc)}
    if tokens is None:
        return {"state": "pending", "message": "Waiting for Google sign-in in the browser."}
    email = ""
    try:
        email = str(gcal_auth.fetch_userinfo(str(tokens.get("access_token") or "")).get("email") or "")
    except Exception:
        email = ""
    _save_google_tokens(ctx, tokens, email)
    setattr(ctx, "_google_oauth", None)
    return {"state": "connected", "message": "Google account connected.", "email": email}


@router.post("/calendar/google/connect/complete")
def complete_google_connect(
    body: GoogleConnectComplete,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    auth = getattr(ctx, "_google_oauth", None)
    if auth is None:
        raise HTTPException(status_code=400, detail="Start Google sign-in from this page first.")
    from urllib.parse import parse_qs, urlparse

    from core.litigation import gcal_auth

    text = str(body.redirect_url or "").strip()
    if not text:
        raise HTTPException(
            status_code=400,
            detail="Paste the full address from the browser after approving access.",
        )
    try:
        parsed = urlparse(text)
        query = {key: values[-1] for key, values in parse_qs(parsed.query).items()}
        code = gcal_auth.validate_callback(query, auth.state)
        tokens = gcal_auth.exchange_code(
            auth.client_id,
            auth.client_secret,
            code,
            auth.code_verifier,
            auth.redirect_uri,
        )
    except Exception as exc:  # noqa: BLE001
        try:
            auth.close()
        except Exception:
            pass
        setattr(ctx, "_google_oauth", None)
        raise HTTPException(status_code=400, detail=f"Google sign-in failed: {exc}") from None
    email = ""
    try:
        email = str(gcal_auth.fetch_userinfo(str(tokens.get("access_token") or "")).get("email") or "")
    except Exception:
        email = ""
    _save_google_tokens(ctx, tokens, email)
    try:
        auth.close()
    except Exception:
        pass
    setattr(ctx, "_google_oauth", None)
    payload = _payload(ctx)
    payload["google_connect"] = {
        "state": "connected",
        "message": "Google account connected.",
        "email": email,
    }
    return payload


@router.post("/calendar/google/connect/cancel")
def cancel_google_connect(
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    auth = getattr(ctx, "_google_oauth", None)
    if auth is not None:
        try:
            auth.close()
        except Exception:
            pass
        setattr(ctx, "_google_oauth", None)
    return {"ok": True, "message": "Google sign-in cancelled."}


@router.post("/calendar/google/disconnect")
def disconnect_google(
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    current = dict(ctx.vault.get_google_calendar_settings())
    token = str(current.get("google_refresh_token") or "")
    if token:
        try:
            from core.litigation import gcal_auth

            gcal_auth.revoke_token(token)
        except Exception:
            pass
    current["google_access_token"] = ""
    current["google_refresh_token"] = ""
    current["google_token_expires"] = 0
    ctx.vault.save_google_calendar_settings(current)
    payload = _payload(ctx)
    payload["google_connect"] = {
        "state": "disconnected",
        "message": "Google account disconnected. The app calendar and its events were left in place.",
        "email": "",
    }
    return payload


@router.post("/calendar/google/ensure-calendar")
def ensure_google_calendar(
    body: GoogleEnsureBody,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    current = dict(ctx.vault.get_google_calendar_settings())
    if not str(current.get("google_refresh_token") or "").strip():
        raise HTTPException(status_code=400, detail="Connect the Google account first.")
    from core.litigation.gcal_auth import GoogleTokenProvider
    from core.litigation.gcal_client import GoogleCalendarClient
    from core.litigation.gcal_service import DEFAULT_CALENDAR_NAME

    provider = GoogleTokenProvider(
        current.get("google_client_id") or "",
        current.get("google_client_secret") or "",
        current.get("google_refresh_token") or "",
        current.get("google_access_token") or "",
        int(current.get("google_token_expires") or 0),
    )
    existing = "" if body.force_new else str(current.get("google_calendar_id") or "")
    name = str(current.get("google_calendar_name") or DEFAULT_CALENDAR_NAME)
    try:
        client = GoogleCalendarClient(provider)
        if existing:
            try:
                client.get_calendar(existing)
                calendar_id, calendar_name = existing, name
            except Exception:
                created = client.create_calendar(DEFAULT_CALENDAR_NAME)
                calendar_id = str(created.get("id") or "").strip()
                calendar_name = str(created.get("summary") or DEFAULT_CALENDAR_NAME)
        else:
            created = client.create_calendar(DEFAULT_CALENDAR_NAME)
            calendar_id = str(created.get("id") or "").strip()
            calendar_name = str(created.get("summary") or DEFAULT_CALENDAR_NAME)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"Could not prepare the Google calendar: {exc}") from None
    if not calendar_id:
        raise HTTPException(status_code=400, detail="Google created the calendar but did not return its id.")
    state = provider.state()
    updated = dict(ctx.vault.get_google_calendar_settings())
    updated["google_calendar_id"] = calendar_id
    updated["google_calendar_name"] = calendar_name
    updated["google_access_token"] = state.get("google_access_token", updated.get("google_access_token", ""))
    updated["google_token_expires"] = state.get("google_token_expires", updated.get("google_token_expires", 0))
    ctx.vault.save_google_calendar_settings(updated)
    payload = _payload(ctx)
    payload["google_connect"] = {
        "state": "calendar_ready",
        "message": "Google calendar is ready.",
        "email": "",
        "calendar_id": calendar_id,
        "calendar_name": calendar_name,
    }
    return payload


@router.post("/web/restart")
def restart_web_server(
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    callback = getattr(ctx, "restart_callback", None)
    if callback is None:
        raise HTTPException(
            status_code=503,
            detail=(
                "Restarting from the browser is not available for this server. "
                "Restart the app or run python -m server again."
            ),
        )
    threading.Timer(0.5, callback).start()
    return {
        "ok": True,
        "message": (
            "The server is restarting. Reload the page after a moment; "
            "sign in again if token mode is on."
        ),
    }

@router.post("/backup/run")
def run_backup_now(
    body: BackupRunBody,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    _backup_engine_guard(ctx)
    settings, job = _backup_job(ctx, bool(body.forced_full))
    if not str(settings.destination or "").strip():
        raise HTTPException(status_code=400, detail="Choose a backup folder before running a backup.")
    if settings.encryption_enabled:
        raise HTTPException(
            status_code=400,
            detail=(
                "Encrypted backup repositories need the password on the desktop app "
                "and cannot be run from the browser."
            ),
        )
    try:
        result = BackupEngine(job).run()
    except BackupError as exc:
        message = _safe_server_text(ctx, str(exc))
        try:
            updated = record_result(settings, "failed", message)
            save_backup_settings(ctx.vault, updated)
        except Exception:
            pass
        raise HTTPException(status_code=400, detail=message) from None
    except Exception as exc:  # noqa: BLE001
        message = _safe_server_text(ctx, f"Backup failed unexpectedly: {exc}")
        try:
            updated = record_result(settings, "failed", message)
            save_backup_settings(ctx.vault, updated)
        except Exception:
            pass
        raise HTTPException(status_code=500, detail=message) from None
    public = _backup_result_public(result)
    if result.cancelled:
        state, message = "cancelled", public["message"]
    elif result.skipped:
        state, message = "skipped", public["message"]
    elif result.ok:
        state, message = "ok", public["message"]
    else:
        state, message = "failed", public["message"]
    try:
        updated = record_result(settings, state, message)
        save_backup_settings(ctx.vault, updated)
    except Exception:
        pass
    payload = _payload(ctx)
    payload["backup_result"] = public
    return payload


@router.get("/backup/repository")
def backup_repository(
    request: Request,
    destination: str = "",
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    return _backup_repository_public(ctx, destination)


@router.post("/backup/verify")
def verify_backup(
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    _text, candidate = _backup_destination(ctx, require_exists=True)
    repo = Repository(candidate)
    if not repo.exists:
        raise HTTPException(status_code=404, detail="There is no backup repository yet.")
    try:
        result = repo.verify(full=False)
    except (RepositoryError, CatalogError) as exc:
        raise HTTPException(status_code=400, detail=_safe_server_text(ctx, str(exc))) from None
    return {"ok": bool(result.ok), "summary": result.summary()}


@router.get("/backup/purge-preview")
def backup_purge_preview(
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    settings = load_backup_settings(ctx.vault)
    _text, candidate = _backup_destination(ctx, require_exists=True)
    repo = Repository(candidate)
    try:
        catalog = repo.load_catalog()
        plan = plan_purge(
            catalog,
            max_bytes=settings.max_size_bytes,
            keep_chains=settings.keep_chains,
            max_age_days=settings.max_age_days,
        )
    except (RepositoryError, CatalogError) as exc:
        raise HTTPException(status_code=400, detail=_safe_server_text(ctx, str(exc))) from None
    return {
        "is_empty": plan.is_empty,
        "summary": plan.summary(),
        "delete_chain_ids": list(plan.delete_chain_ids),
        "delete_snapshot_ids": list(plan.delete_snapshot_ids),
        "freed_bytes": int(plan.freed_bytes),
        "remaining_bytes": int(plan.remaining_bytes),
        "warnings": list(plan.warnings),
    }


@router.post("/backup/purge")
def apply_backup_purge(
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    _backup_engine_guard(ctx)
    settings = load_backup_settings(ctx.vault)
    _text, candidate = _backup_destination(ctx, require_exists=True)
    repo = Repository(candidate)
    try:
        catalog = repo.load_catalog()
        plan = plan_purge(
            catalog,
            max_bytes=settings.max_size_bytes,
            keep_chains=settings.keep_chains,
            max_age_days=settings.max_age_days,
        )
        deleted = repo.apply_purge(plan)
    except (RepositoryError, CatalogError) as exc:
        raise HTTPException(status_code=400, detail=_safe_server_text(ctx, str(exc))) from None
    return {
        "deleted_snapshots": len(deleted),
        "freed_bytes": int(plan.freed_bytes),
        "summary": plan.summary(),
    }


@router.post("/backup/restore-plan")
def backup_restore_plan(
    body: BackupPlanBody,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    _text, candidate = _backup_destination(ctx, body.destination, require_exists=True)
    repo = Repository(candidate)
    if not repo.exists:
        raise HTTPException(status_code=404, detail="There is no backup repository in that folder yet.")
    app_dir = _vault_app_dir(ctx)
    options = _restore_options(ctx, body, app_dir)
    try:
        plan = build_plan(repo, options)
    except RestoreError as exc:
        raise HTTPException(status_code=400, detail=_safe_server_text(ctx, str(exc))) from None
    return {
        "snapshot_id": plan.snapshot_id,
        "backup_type": plan.backup_type,
        "created_at": plan.created_at,
        "scope": plan.scope,
        "file_count": int(plan.file_count),
        "document_count": int(plan.document_count),
        "total_bytes": int(plan.total_bytes),
        "conflict_count": len(plan.conflicts),
        "deletion_count": len(plan.deletions),
        "needed_bytes": int(plan.needed_bytes),
        "warnings": list(plan.warnings),
        "summary": plan.summary,
    }


@router.post("/backup/restore")
def backup_restore(
    body: BackupRestoreBody,
    request: Request,
    session: Session = Depends(require_auth_dep),
):
    ctx = get_ctx(request)
    _backup_engine_guard(ctx)
    _text, candidate = _backup_destination(ctx, body.destination, require_exists=True)
    repo = Repository(candidate)
    if not repo.exists:
        raise HTTPException(status_code=404, detail="There is no backup repository in that folder yet.")
    app_dir = _vault_app_dir(ctx)
    options = _restore_options(ctx, body, app_dir)
    settings, _app_dir, _docs, _folders = _backup_context(ctx)

    def safety_backup():
        data = settings.to_dict()
        data["destination"] = str(candidate)
        job = BackupJob(
            settings=BackupSettings(**data),
            app_dir=Path(app_dir),
            documents_root=resolve_documents_root(ctx.vault, Path(_default_download_dir())),
            known_client_folders=known_client_folders(ctx.vault),
            app_version=__version__,
            forced_full=True,
        )
        result = BackupEngine(job).run()
        if not result.ok:
            raise BackupError(result.message or "The safety backup failed.")

    options.safety_backup = safety_backup
    try:
        result = restore(repo, options)
    except RestoreError as exc:
        raise HTTPException(status_code=400, detail=_safe_server_text(ctx, str(exc))) from None
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=500,
            detail=_safe_server_text(ctx, f"Restore failed unexpectedly: {exc}"),
        ) from None
    return {
        "ok": bool(result.ok),
        "cancelled": bool(result.cancelled),
        "snapshot_id": result.snapshot_id,
        "restored_files": int(result.restored_files),
        "restored_bytes": int(result.restored_bytes),
        "removed_files": int(result.removed_files),
        "documents_restored": int(result.documents_restored),
        "settings_restored": int(result.settings_restored),
        "warnings": list(result.warnings),
        "message": result.message,
        "restart_required": bool(result.restart_required),
    }
