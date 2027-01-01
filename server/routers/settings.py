# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Application settings API for the web interface (F-74).

Exposes every desktop Settings section through session-gated endpoints so the
web Settings page can manage them. Secrets and absolute server paths are never
returned; write-only fields keep the stored value when left blank.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

import re

from automation.eproc_scheduler import compute_next_run, normalise_config
from backup.settings import (
    FREQUENCIES,
    MIB,
    BackupSettings,
)
from backup.paths import UnsafePathError, safe_rel_path
from backup.store import load_settings as load_backup_settings
from backup.store import save_settings as save_backup_settings
from config import _bundled_dir
from core.litigation.caldav_service import status_text
from core.years import ay_json_path, load_ay_list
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
    return {
        "destination_configured": bool(destination),
        "destination_label": destination_label,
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
    for client in vault.get_all_assessees():
        if not client.get("credential_invalid"):
            continue
        pan = str(client.get("pan") or "").strip().upper()
        if pan:
            vault.set_client_credential_invalid(pan, False)
        gst_user = str(client.get("gst_username") or "").strip().upper()
        if gst_user:
            vault.set_client_credential_invalid(f"GST:{gst_user}", False)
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
