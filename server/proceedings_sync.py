# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Web sync runner and history for Income Tax and GST proceedings (F-74).

Runs the existing headless handlers through the shared job queue and keeps a
sanitised changelog of what changed after each sync. No credentials, local
paths or raw portal payloads are stored in the history.
"""

from __future__ import annotations

import asyncio
import datetime
import os
import re
from typing import Any

from automation.auth import login_itd, logout_itd
from automation.batch_handlers import (
    handle_e_proceedings,
    handle_gst_proceedings,
)
from automation.browser import BrowserManager
from automation.errors import _friendly_error
from automation.gst.login import login_gst
from core.batch_runner import mask_pan
from core.litigation.store import LitigationStore
from core.years import load_ay_list, resolve_year_specs
from config import _default_download_dir

def download_root(vault) -> str:
    configured = str(vault.get_setting("download_root_dir", "") or "").strip()
    return configured or _default_download_dir()

HISTORY_KEY = "proceedings_web_sync_history"
MAX_HISTORY = 25
MODULE_IT = "it"
MODULE_GST = "gst"

_SUCCESS_MARK = "\u2705"
_FAIL_MARK = "\u274c"
_PARTIAL_MARK = "\u26a0"
_EMPTY_MARK = "\u2b1c"


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _safe_log_line(message: str) -> str:
    text = str(message or "")
    text = re.sub(
        r"(?i)\b(password|dob|token|secret)\s*[:=]\s*[^\s,;]+",
        r"\1=[hidden]",
        text,
    )
    text = re.sub(
        r"\b[A-Z]{5}[0-9]{4}[A-Z]\b",
        lambda m: m.group(0)[:3] + "XXXXXXX",
        text,
        flags=re.IGNORECASE,
    )
    return text


def plain_status(value: Any) -> str:
    """Turn handler status text into plain words without symbols."""
    text = str(value or "").strip()
    if not text:
        return ""
    prefixes = (
        (_SUCCESS_MARK, "Synced"),
        (_FAIL_MARK, "Failed"),
        (_PARTIAL_MARK, "Partially completed"),
        (_EMPTY_MARK, "Nothing new"),
        ("\u23f3", "Working"),
        ("\U0001f550", "Queued"),
        ("\u23f9", "Stopped"),
    )
    for mark, label in prefixes:
        if text.startswith(mark):
            rest = text[len(mark):].lstrip(" -")
            return f"{label}: {rest}" if rest else label
    text = re.sub(r"^[^A-Za-z0-9]+", "", text).strip()
    return text


def outcome_from_statuses(statuses: list[str]) -> str:
    joined = " ".join(str(item or "") for item in statuses)
    if _FAIL_MARK in joined:
        return "failed"
    if _PARTIAL_MARK in joined:
        return "partial"
    if _EMPTY_MARK in joined:
        return "empty"
    if _SUCCESS_MARK in joined:
        return "success"
    return "success"


def _client_folder(output_dir: str, client: dict, spec: dict) -> str:
    ident = (
        str(client.get("pan") or "").strip().upper()
        or str(client.get("gst_username") or "").strip().upper()
    )
    name_safe = "".join(
        c for c in str(client.get("name") or "") if c.isalnum() or c in " _-"
    )
    return os.path.join(
        output_dir,
        f"{ident}-{name_safe}",
        f"{spec['year_type']}_{spec['value'].replace('-', '_')}",
    )


def _history(vault) -> dict[str, list[dict]]:
    raw = vault.get_setting(HISTORY_KEY, {}) or {}
    if not isinstance(raw, dict):
        raw = {}
    out: dict[str, list[dict]] = {MODULE_IT: [], MODULE_GST: []}
    for module in (MODULE_IT, MODULE_GST):
        items = raw.get(module)
        if isinstance(items, list):
            out[module] = [item for item in items if isinstance(item, dict)][:MAX_HISTORY]
    return out


def read_history(vault, module: str) -> list[dict]:
    return list(_history(vault).get(module) or [])


def record_history(vault, module: str, entry: dict) -> None:
    data = _history(vault)
    items = [item for item in data.get(module, []) if item.get("id") != entry.get("id")]
    items.insert(0, entry)
    data[module] = items[:MAX_HISTORY]
    vault.update_setting(HISTORY_KEY, data)


def active_job_id(jobs, module: str) -> str:
    if jobs is None:
        return ""
    wanted = "e_proceedings" if module == MODULE_IT else "gst_proceedings"
    try:
        for job in jobs.list_jobs(limit=20):
            if job.get("kind") != "proceedings_sync":
                continue
            if job.get("status") not in ("queued", "running"):
                continue
            docs = job.get("doc_types") or []
            if docs and str((docs[0] or {}).get("id") or "") == wanted:
                return str(job.get("id") or "")
    except Exception:
        return ""
    return ""


# ---------------------------------------------------------------------------
# Before/after case snapshots
# ---------------------------------------------------------------------------

def _eproc_cases(vault) -> list:
    from ui.eproceedings_model import build_cases

    root = download_root(vault)
    assessees = vault.get_all_assessees()
    state = vault.get_setting("eproc_case_state", {}) or {}
    overrides = LitigationStore(vault).doc_overrides()
    return build_cases(root, assessees, state, doc_overrides=overrides)


def _gst_cases(vault) -> list:
    from ui.gst_proceedings_model import build_cases

    root = download_root(vault)
    assessees = vault.get_all_assessees()
    state = vault.get_setting("gst_case_state", {}) or {}
    overrides = LitigationStore(vault).doc_overrides()
    return build_cases(
        root, assessees, case_state=state, doc_overrides=overrides,
    )


def _snapshot(vault, module: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    try:
        cases = _eproc_cases(vault) if module == MODULE_IT else _gst_cases(vault)
    except Exception:
        return out
    for case in cases:
        case_id = str(getattr(case, "id", "") or "")
        if not case_id:
            continue
        docs = []
        for doc in getattr(case, "docs", None) or []:
            docs.append((
                str(getattr(doc, "id", "") or ""),
                str(getattr(doc, "status", "") or ""),
                bool(getattr(doc, "responded", False)),
                tuple(str(x) for x in (getattr(doc, "files", None) or [])),
            ))
        if module == MODULE_IT:
            label = " - ".join(
                part for part in (
                    str(getattr(case, "name", "") or ""),
                    str(getattr(case, "proc_name", "") or ""),
                ) if part
            ) or case_id
            signature = (
                bool(getattr(case, "case_open", True)),
                tuple(docs),
                len(getattr(case, "appeals", None) or []),
                len(getattr(case, "hearings", None) or []),
            )
        else:
            label = (
                str(getattr(case, "title", "") or "")
                or str(getattr(case, "notice_type", "") or "")
                or case_id
            )
            history = tuple(
                (
                    str(getattr(row, "key", "") or ""),
                    str(getattr(row, "status", "") or ""),
                    tuple(str(x) for x in (getattr(row, "files", None) or [])),
                )
                for row in (getattr(case, "history", None) or [])
            )
            signature = (
                str(getattr(case, "status", "") or ""),
                bool(getattr(case, "responded", False)),
                bool(getattr(case, "case_open", True)),
                tuple(docs),
                history,
            )
        out[case_id] = {
            "label": label[:160],
            "signature": signature,
            "doc_count": len(docs),
            "status": str(getattr(case, "status", "") or ""),
            "responded": bool(getattr(case, "responded", False)),
        }
    return out


def diff_snapshots(
    before: dict[str, dict[str, Any]],
    after: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    updates: list[dict[str, Any]] = []
    for case_id, current in after.items():
        previous = before.get(case_id)
        if previous is None:
            updates.append({
                "id": case_id,
                "label": current.get("label") or case_id,
                "change": "new",
                "changes": ["New proceeding found"],
            })
            continue
        if previous.get("signature") == current.get("signature"):
            continue
        changes: list[str] = []
        delta = int(current.get("doc_count") or 0) - int(previous.get("doc_count") or 0)
        if delta > 0:
            changes.append(f"{delta} new document(s)")
        elif delta < 0:
            changes.append(f"{abs(delta)} document(s) removed")
        old_status = str(previous.get("status") or "")
        new_status = str(current.get("status") or "")
        if old_status != new_status and new_status:
            changes.append(f"Status changed to {new_status}")
        if bool(current.get("responded")) and not bool(previous.get("responded")):
            changes.append("Marked replied")
        if not changes:
            changes.append("Proceeding details updated")
        updates.append({
            "id": case_id,
            "label": current.get("label") or case_id,
            "change": "updated",
            "changes": changes,
        })
    return updates


# ---------------------------------------------------------------------------
# Job execution
# ---------------------------------------------------------------------------

def _fail_reason(text: str) -> str:
    low = str(text or "").lower()
    if any(marker in low for marker in (
        "authentication failed", "2fa", "otp", "account locked", "invalid",
    )):
        return "Password needs update"
    if any(marker in low for marker in ("timeout", "timed out")):
        return "Portal timed out"
    if "rate limit" in low or "too many" in low:
        return "Portal rate limit reached"
    return "Sign-in or download failed"


async def run_proceedings_sync_job(vault, queue, job_id: str) -> None:
    """Run one proceedings sync job through the shared queue."""
    params = queue.params(job_id)
    module = str(params.get("module") or "").strip().lower()
    if module not in (MODULE_IT, MODULE_GST):
        raise ValueError("Choose Income Tax or GST proceedings to sync.")
    year_label = str(params.get("year_label") or "").strip()
    client_ids = [str(x) for x in (params.get("client_ids") or []) if str(x)]

    from config import _app_dir, _bundled_dir
    from core.years import ay_json_path

    entries = load_ay_list(ay_json_path(_app_dir(), _bundled_dir()))
    if not year_label:
        year_label = next(
            (e["label"] for e in entries if e.get("enabled", True) and e.get("label")),
            "",
        )
    specs, _skipped = resolve_year_specs(entries, [year_label] if year_label else [])
    if not specs:
        raise ValueError("No valid year was selected.")
    spec = specs[0]
    ay_label = str(spec.get("ay_label") or "")
    output_dir = download_root(vault)
    all_clients = {str(c.get("id") or ""): c for c in vault.get_all_assessees()}
    targets = [all_clients[cid] for cid in client_ids if cid in all_clients]
    if not targets:
        raise ValueError("No selected clients were found.")

    def qlog(message: str) -> None:
        queue.add_log(job_id, _safe_log_line(message))

    def is_running() -> bool:
        return not queue.is_cancelled(job_id)

    module_label = "e-Proceedings" if module == MODULE_IT else "GST proceedings"
    started_at = _now()
    qlog(
        f"Starting {module_label} sync for {len(targets)} client(s) | {ay_label}."
    )

    before = _snapshot(vault, module)
    clients: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    successes: list[dict[str, Any]] = []
    manager = BrowserManager()
    context = None
    try:
        context = await manager.get_context(log_callback=qlog, interactive=False)

        for target in targets:
            if not is_running():
                break
            cid = str(target.get("id") or "")
            name = str(target.get("name") or "")
            pan = str(target.get("pan") or "").strip().upper()
            pan_masked = mask_pan(pan)
            message = ""
            outcome = "success"
            queue.update_message(job_id, f"Syncing {name or pan_masked}...")
            queue.set_row_status(
                job_id, cid, ay_label, "Syncing notices...", terminal=False,
            )
            try:
                if module == MODULE_IT:
                    page = None
                    last_status: dict[str, str] = {}
                    try:
                        page = await login_itd(
                            pan,
                            target.get("password"),
                            qlog,
                            context,
                            is_running=is_running,
                        )

                        def set_status(_ident, ay_key, text, _cid=cid):
                            last_status[str(ay_key)] = str(text)
                            queue.set_row_status(
                                job_id, _cid, ay_label,
                                plain_status(text)[:200] or "Working...",
                                terminal=False,
                            )

                        async def doc_delay():
                            return None

                        await handle_e_proceedings(
                            page,
                            pan,
                            str(target.get("dob") or ""),
                            [spec],
                            lambda year_type, value, _root=output_dir,
                            _pan=pan, _name=name: os.path.join(
                                _root,
                                f"{_pan}-{''.join(c for c in _name if c.isalnum() or c in ' _-')}",
                                f"{year_type}_{value.replace('-', '_')}",
                            ),
                            qlog,
                            set_status,
                            filing_scope="all",
                            is_running=is_running,
                            doc_delay=doc_delay,
                        )
                        outcome = outcome_from_statuses(list(last_status.values()))
                        message = plain_status(
                            next(reversed(last_status.values()))
                        ) if last_status else "Synced"
                    finally:
                        if page is not None:
                            try:
                                await logout_itd(page, qlog)
                            except Exception:
                                pass
                else:
                    page = None
                    last_status = {}
                    try:
                        page = await context.new_page()
                        login = await login_gst(
                            page,
                            str(target.get("gst_username") or ""),
                            str(target.get("gst_password") or ""),
                            qlog,
                        )
                        reason = str((login or {}).get("reason") or "")
                        ok = bool((login or {}).get("ok")) and reason not in (
                            "credentials", "otp", "locked", "exhausted",
                            "too-many-wrong", "error",
                        )
                        if not ok:
                            from core.credential_health import report_credential_failure
                            if reason == "otp":
                                message = "GST OTP required - sign in manually."
                            elif reason == "locked":
                                message = "GST account locked - reset the password on the portal."
                                report_credential_failure(
                                    vault, target, "gst",
                                    "GST account locked - reset the password on the portal.",
                                )
                            elif reason == "credentials":
                                message = "GST login failed - check credentials."
                                report_credential_failure(
                                    vault, target, "gst",
                                    "GST login failed - check credentials.",
                                )
                            else:
                                message = f"GST login not completed ({reason or 'unknown reason'})."
                            outcome = "failed"
                        else:
                            ident = (
                                pan
                                or f"GST:{str(target.get('gst_username') or '').strip().upper()}"
                            )
                            client_dir = os.path.dirname(
                                _client_folder(output_dir, target, spec)
                            )

                            def set_status(_ident, ay_key, text, _cid=cid):
                                last_status[str(ay_key)] = str(text)
                                queue.set_row_status(
                                    job_id, _cid, ay_label,
                                    plain_status(text)[:200] or "Working...",
                                    terminal=False,
                                )

                            async def doc_delay():
                                return None

                            await handle_gst_proceedings(
                                page,
                                ident,
                                str(target.get("dob") or ""),
                                [spec],
                                lambda year_type, value, _root=output_dir,
                                _ident=ident, _name=name: os.path.join(
                                    _root,
                                    f"{_ident}-{''.join(c for c in _name if c.isalnum() or c in ' _-')}",
                                    f"{year_type}_{value.replace('-', '_')}",
                                ),
                                qlog,
                                set_status,
                                filing_scope="all",
                                is_running=is_running,
                                doc_delay=doc_delay,
                                client_dir=client_dir,
                            )
                            outcome = outcome_from_statuses(list(last_status.values()))
                            message = plain_status(
                                next(reversed(last_status.values()))
                            ) if last_status else "Synced"
                    finally:
                        if page is not None:
                            try:
                                await page.close()
                            except Exception:
                                pass
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                outcome = "failed"
                friendly = _friendly_error(str(exc))
                reason = _fail_reason(str(exc))
                message = f"{reason}: {friendly}" if friendly else reason
                if module == MODULE_IT and pan and reason == "Password needs update":
                    try:
                        from core.credential_health import report_credential_failure
                        report_credential_failure(
                            vault, target, "income_tax",
                            "Income Tax login failed - check the password.",
                        )
                    except Exception:
                        pass
                qlog(f"{name or pan_masked} failed - {message}")

            if not is_running():
                break
            if outcome == "failed":
                plain = message or "Sync failed"
                queue.set_row_status(
                    job_id, cid, ay_label, f"Failed - {plain}"[:200], terminal=True,
                )
                errors.append({
                    "client_id": cid,
                    "name": name,
                    "message": plain[:240],
                })
            elif outcome in ("partial", "empty"):
                plain = message or ("Partially completed" if outcome == "partial" else "Nothing new")
                queue.set_row_status(
                    job_id, cid, ay_label, plain[:200], terminal=True,
                )
                successes.append({
                    "client_id": cid,
                    "name": name,
                    "message": plain[:240],
                })
            else:
                plain = message or "Synced"
                queue.set_row_status(
                    job_id, cid, ay_label, f"Synced - {plain}"[:200], terminal=True,
                )
                successes.append({
                    "client_id": cid,
                    "name": name,
                    "message": plain[:240],
                })
            clients.append({
                "client_id": cid,
                "name": name,
                "pan_masked": pan_masked,
                "outcome": outcome,
                "message": message[:240],
            })
            if is_running():
                await asyncio.sleep(0.05)
    finally:
        if context is not None:
            try:
                await manager.close()
            except Exception:
                pass
        else:
            try:
                await manager.close()
            except Exception:
                pass

    cancelled = queue.is_cancelled(job_id)
    if cancelled and clients:
        for client in clients:
            queue.finish_client(job_id, str(client.get("client_id") or ""), ay_label)
    after = _snapshot(vault, module)
    updates = diff_snapshots(before, after)
    counts = {
        "clients": len(clients),
        "success": sum(1 for c in clients if c.get("outcome") == "success"),
        "partial": sum(1 for c in clients if c.get("outcome") == "partial"),
        "empty": sum(1 for c in clients if c.get("outcome") == "empty"),
        "failed": sum(1 for c in clients if c.get("outcome") == "failed"),
        "updates": len(updates),
        "new_cases": sum(1 for item in updates if item.get("change") == "new"),
        "updated_cases": sum(1 for item in updates if item.get("change") == "updated"),
    }
    record = {
        "id": job_id,
        "job_id": job_id,
        "module": module,
        "started_at": started_at,
        "finished_at": _now(),
        "status": "stopped" if cancelled else "completed",
        "year_label": ay_label,
        "counts": counts,
        "clients": clients,
        "updates": updates,
        "errors": errors,
        "successes": successes,
    }
    record_history(vault, module, record)
    qlog(
        f"{module_label} sync finished: {counts['success']} synced, "
        f"{counts['failed']} failed, {counts['updates']} update(s)."
    )
    if cancelled:
        qlog("Notice sync stopped.")
    else:
        qlog("Notice sync finished.")
