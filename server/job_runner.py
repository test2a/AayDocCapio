# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Web job runner for Phase 1 download jobs (F-74)."""

from __future__ import annotations

import asyncio
import os
import re
from typing import Any, Callable

from automation.auth import login_itd, logout_itd
from automation.batch_handlers import DOC_TYPE_LABELS, HANDLERS, ordered_doc_types
from automation.browser import BrowserManager
from automation.errors import _friendly_error
from config import _default_download_dir
from core.batch_runner import BatchHooks, mask_pan, run_batch
from core.log_history import log_store_for
from core.years import load_ay_list, resolve_year_specs
from vault import portal_login


def _redact_pan(value: str) -> str:
    def repl(match: re.Match[str]) -> str:
        token = match.group(0)
        return token[:3] + "XXXXXXX" if len(token) >= 10 else "XXXXXXX"
    return re.sub(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", repl, value or "", flags=re.IGNORECASE)


def _safe_log_line(message: str) -> str:
    text = str(message or "")
    # Drop obvious secret-like key=value pairs if they ever appear.
    text = re.sub(r"(?i)\b(password|dob|token|secret)\s*[:=]\s*[^\s,;]+", r"\1=[hidden]", text)
    return _redact_pan(text)


def _output_dir(vault) -> str:
    configured = str(vault.get_setting("download_root_dir", "") or "").strip()
    if configured:
        return configured
    return _default_download_dir()


def _year_options(vault) -> list[str]:
    from config import _app_dir, _bundled_dir
    from core.years import ay_json_path

    path = ay_json_path(_app_dir(), _bundled_dir())
    entries = load_ay_list(path)
    return [e["label"] for e in entries if e.get("enabled", True) and e.get("label")]


def _doc_type_options() -> list[dict[str, str]]:
    # Stable, user-facing order for the picker.
    order = [
        "26as", "request_ais", "ais_tis", "filed_returns", "filed_forms",
        "challans", "tds_challans", "e_proceedings", "gst_proceedings",
    ]
    items = []
    for key in order:
        label = DOC_TYPE_LABELS.get(key)
        if label:
            items.append({"id": key, "label": label})
    for key, label in DOC_TYPE_LABELS.items():
        if key not in {i["id"] for i in items}:
            items.append({"id": key, "label": label})
    return items


async def _run_return_status_job(vault, queue, job_id: str) -> None:
    """Live ITR processing-status check for the web queue (F-74)."""
    from automation.return_status import check_return_status

    params = queue.params(job_id)
    client_ids = [str(x) for x in (params.get("client_ids") or []) if str(x)]
    year = str(params.get("year") or "").strip()
    all_clients = {str(c.get("id") or ""): c for c in vault.get_all_assessees()}
    targets = [all_clients[cid] for cid in client_ids if cid in all_clients]

    def qlog(message: str) -> None:
        queue.add_log(job_id, _safe_log_line(message))

    def is_running() -> bool:
        return not queue.is_cancelled(job_id)

    qlog(
        f"Starting return status check for {len(targets)} client(s) | AY {year}."
    )
    manager = BrowserManager()
    context = None
    try:
        context = await manager.get_context(log_callback=qlog, interactive=False)
        for target in targets:
            if not is_running():
                break
            cid = str(target.get("id") or "")
            pan = str(target.get("pan") or "")
            dob = str(target.get("dob") or "")
            name = str(target.get("name") or "")
            row_key = year
            queue.update_message(job_id, f"Checking {name}...")
            queue.set_row_status(job_id, cid, row_key, "Logging in to ITD...", terminal=False)
            page = None
            try:
                page = await login_itd(
                    pan,
                    target.get("password"),
                    qlog,
                    context,
                    is_running=is_running,
                )
                queue.set_row_status(job_id, cid, row_key, "Checking status...", terminal=False)
                result = await check_return_status(
                    page, year, qlog, pan=pan, dob=dob
                )
                if result.get("ok"):
                    vault.record_return_status(
                        pan,
                        year,
                        str(result.get("status") or ""),
                        status_date=str(result.get("status_date") or ""),
                        filing_date=str(result.get("filing_date") or ""),
                        ack_no=str(result.get("ack_no") or ""),
                        filed=result.get("filed"),
                        section=str(result.get("section") or ""),
                        revised=result.get("revised"),
                        revised_section=str(result.get("revised_section") or ""),
                        rectified=result.get("rectified"),
                        e_verified=result.get("e_verified"),
                        processed=result.get("processed"),
                        refund_status=str(result.get("refund_status") or ""),
                        everify_pending=result.get("everify_pending"),
                    )
                    status_text = str(result.get("status") or "Checked")
                    if result.get("status_date"):
                        status_text += f" ({result['status_date']})"
                    queue.set_row_status(job_id, cid, row_key, status_text, terminal=True)
                    qlog(f"Checked {mask_pan(pan)}: {status_text}")
                else:
                    reason = str(result.get("reason") or "Could not check status.")
                    queue.set_row_status(
                        job_id, cid, row_key, f"Could not check - {reason}", terminal=True
                    )
                    qlog(f"Could not check {mask_pan(pan)}: {reason}")
            except Exception as exc:  # noqa: BLE001 - per-client failure is reported
                friendly = _friendly_error(str(exc))
                queue.set_row_status(
                    job_id, cid, row_key, f"Failed - {friendly}", terminal=True
                )
                qlog(f"Error checking {mask_pan(pan)}: {friendly}")
            finally:
                if page is not None:
                    try:
                        await logout_itd(page, qlog)
                    except Exception:
                        pass
            if is_running():
                await asyncio.sleep(1.0)
    finally:
        try:
            await manager.close()
        except Exception:
            pass
    if queue.is_cancelled(job_id):
        qlog("Return status check stopped.")
    else:
        qlog("Return status check finished.")


async def _run_gst_fetch_job(vault, queue, job_id: str) -> None:
    """Fetch GST returns and ledgers into the client folder (F-74)."""
    from core.gst_returns.query import client_folder
    from server.gst_fetch import run_gst_fetch

    params = queue.params(job_id)
    client_id = str(params.get("client_id") or "")
    fy = str(params.get("fy") or "")
    report_codes = [str(x) for x in (params.get("report_codes") or []) if str(x)]
    period_keys = [str(x) for x in (params.get("period_keys") or []) if str(x)]
    full_year = bool(params.get("full_year"))

    all_clients = {str(c.get("id") or ""): c for c in vault.get_all_assessees()}
    client = all_clients.get(client_id)
    if not client:
        raise ValueError("The selected client could not be found.")
    client_name = str(client.get("name") or "")
    client_dir = client_folder(_output_dir(vault), client)
    os.makedirs(client_dir, exist_ok=True)

    def qlog(message: str) -> None:
        queue.add_log(job_id, _safe_log_line(message))

    def is_running() -> bool:
        return not queue.is_cancelled(job_id)

    def row_label(display: str, label: str) -> str:
        return f"{display} - {label}"

    def row_key(task: dict) -> str:
        definition = task.get("definition")
        display = getattr(definition, "display", "") or str(task.get("code") or "")
        return row_label(display, str(task.get("label") or ""))

    def result_text(result: dict) -> str:
        status = str(result.get("status") or "failed")
        if status == "ok":
            files = int(result.get("files") or 0)
            return f"Saved ({files} file(s))" if files else "Saved"
        labels = {
            "pending": "Generating on portal",
            "not_filed": "Not filed",
            "not_applicable": "No records",
            "no_records": "No records",
            "partial": "Partial",
            "timeout": "Timed out",
            "failed": "Failed",
        }
        text = labels.get(status, status.replace("_", " ").title())
        message = str(result.get("message") or "").strip()
        if message:
            text = f"{text} - {message[:160]}"
        return _safe_log_line(text)[:200]

    def on_progress(task: dict, index: int, total: int) -> None:
        definition = task.get("definition")
        display = getattr(definition, "display", "") or str(task.get("code") or "")
        queue.update_message(
            job_id,
            f"Fetching {display} for {task.get('label') or ''} ({index}/{total})...",
        )
        queue.set_row_status(
            job_id, client_id, row_key(task), "Fetching...", terminal=False)

    def on_result(task: dict, result: dict) -> None:
        queue.update_message(
            job_id,
            f"{result.get('report') or ''} {result.get('period') or ''} finished.".strip(),
        )
        queue.set_row_status(
            job_id, client_id, row_key(task), result_text(result), terminal=True)

    qlog(
        f"Starting GST fetch for {client_name} | FY {fy} | "
        f"{len(report_codes)} report(s)."
    )
    manager = BrowserManager()
    try:
        context = await manager.get_context(log_callback=qlog, interactive=False)
        page = await context.new_page()
        result = await run_gst_fetch(
            client=client,
            client_dir=client_dir,
            codes=report_codes,
            period_keys=period_keys,
            full_year=full_year,
            fy=fy,
            page=page,
            log=qlog,
            stop=lambda: not is_running(),
            vault=vault,
            on_progress=on_progress,
            on_result=on_result,
        )
        if result.get("login_failed"):
            message = str(result.get("message") or "GST login failed.")
            public = queue.get(job_id, include_logs=False) or {}
            for row in public.get("rows") or []:
                queue.set_row_status(
                    job_id, client_id, str(row.get("year_label") or ""),
                    _safe_log_line(f"Could not sign in - {message}")[:200],
                    terminal=True,
                )
            qlog(message)
            raise RuntimeError(message)

        results = result.get("results") or []
        saved = sum(1 for item in results if item.get("status") == "ok")
        qlog(f"GST fetch saved {saved} of {len(results)} report(s).")
        for item in results:
            if item.get("status") != "ok":
                text = (
                    f"{item.get('report') or ''} {item.get('period') or ''}: "
                    f"{item.get('status') or 'failed'} "
                    f"{item.get('message') or ''}"
                ).strip()
                qlog(text)
        if result.get("cancelled") or queue.is_cancelled(job_id):
            qlog("GST fetch stopped.")
        else:
            qlog("GST fetch finished.")
    finally:
        try:
            await manager.close()
        except Exception:
            pass


def create_job_runner(vault, log: Callable[[str], None] | None = None):
    async def runner(queue, job_id: str):
        record = queue.get(job_id)
        if not record:
            return
        if record.get("kind") == "return_status":
            await _run_return_status_job(vault, queue, job_id)
            return
        if record.get("kind") == "gst_fetch":
            await _run_gst_fetch_job(vault, queue, job_id)
            return
        if record.get("kind") == "proceedings_sync":
            from server.proceedings_sync import run_proceedings_sync_job

            await run_proceedings_sync_job(vault, queue, job_id)
            return
        params = queue.params(job_id)
        client_ids = [str(x) for x in (params.get("client_ids") or []) if str(x)]
        year_labels = [str(x) for x in (params.get("year_labels") or []) if str(x)]
        doc_type_ids = [str(x) for x in (params.get("doc_types") or []) if str(x)]

        # Resolve options fresh.
        from config import _app_dir, _bundled_dir
        from core.years import ay_json_path

        entries = load_ay_list(ay_json_path(_app_dir(), _bundled_dir()))
        year_specs, skipped = resolve_year_specs(entries, year_labels)
        if skipped:
            queue.add_log(job_id, _safe_log_line(
                f"[Warning] Some selected years could not be used: {', '.join(skipped)}"))
        valid_doc_types = [d for d in doc_type_ids if d in HANDLERS]
        if not valid_doc_types:
            raise ValueError("No valid document types were selected.")
        if not year_specs:
            raise ValueError("No valid years were selected.")

        # Fresh targets from vault.
        all_clients = {str(c.get("id")): c for c in vault.get_all_assessees()}
        targets: list[dict[str, Any]] = []
        missing = 0
        for cid in client_ids:
            client = all_clients.get(cid)
            if not client:
                missing += 1
                continue
            targets.append(client)
        if missing:
            queue.add_log(job_id, "[Warning] Some selected clients were not found and were skipped.")
        if not targets:
            raise ValueError("No selected clients were found.")

        output_dir = _output_dir(vault)

        def qlog(message: str) -> None:
            line = _safe_log_line(message)
            queue.add_log(job_id, line)
            if log:
                try:
                    log(f"[WebJob {job_id}] {line}")
                except Exception:
                    pass

        # Stop requests set the queue's cancel flag; the batch runner checks it.
        def is_running() -> bool:
            return not queue.is_cancelled(job_id)

        def row_id(client_id: str, year_label: str) -> str:
            return f"{client_id}::{year_label}"

        def on_target_started(target: dict) -> None:
            cid = str(target.get("id") or "")
            for spec in year_specs:
                queue.set_row_status(job_id, cid, spec["ay_label"], "Starting...", terminal=False)

        def on_target_status(target: dict, pan: str, ay_label: str, text: str, doc_type: str | None = None) -> None:
            cid = str(target.get("id") or "")
            status = _redact_pan(str(text or ""))
            terminal = any(status.startswith(p) for p in ("\u2705", "\u274c", "\U0001f550", "\u23f9", "\u2b1c", "\u26a0"))
            # "Logged in to ITD" and "Queued for retry" are progress states,
            # not final row outcomes.
            if status.startswith("\U0001f550 Queued for retry") or \
                    status.startswith("\u2705 Logged in to ITD"):
                terminal = False
            queue.set_row_status(job_id, cid, ay_label, status, terminal=terminal)
            queue.update_message(job_id, status)

        def on_target_finished(target: dict, pan: str, ay_label: str) -> None:
            cid = str(target.get("id") or "")
            # Keep existing terminal status text when present.
            current = queue.row_status(job_id, cid, ay_label)
            queued_retry = current.startswith("\U0001f550 Queued for retry")
            if not current or current == "Waiting":
                queue.set_row_status(job_id, cid, ay_label, "Finished", terminal=True)
            else:
                queue.set_row_status(
                    job_id, cid, ay_label, current,
                    terminal=not queued_retry)

        def on_target_path(target: dict, pan: str, ay_label: str, out_path: str) -> None:
            # Do not expose local filesystem paths in job rows/events beyond fixed output dir.
            return None

        async def login_gst(target: dict, context, log_cb, is_running=None):
            from automation.gst.login import login_gst as portal_gst_login

            page = await context.new_page()
            try:
                result = await portal_gst_login(
                    page,
                    str(target.get("gst_username") or ""),
                    str(target.get("gst_password") or ""),
                    log_cb,
                )
            except Exception:
                try:
                    await page.close()
                except Exception:
                    pass
                raise
            reason = str((result or {}).get("reason") or "")
            ok = bool((result or {}).get("ok")) and reason not in (
                "credentials", "otp", "locked", "exhausted",
                "too-many-wrong", "error",
            )
            if not ok:
                if reason == "credentials":
                    try:
                        from core.credential_health import report_credential_failure
                        report_credential_failure(
                            vault,
                            target,
                            "gst",
                            "GST login failed - check credentials.",
                        )
                    except Exception:
                        pass
                try:
                    await page.close()
                except Exception:
                    pass
                if reason == "otp":
                    raise RuntimeError("GST OTP required - sign in manually.")
                if reason == "locked":
                    raise RuntimeError(
                        "GST account locked - reset the password on the portal."
                    )
                if reason == "credentials":
                    raise RuntimeError("GST login failed - check credentials.")
                raise RuntimeError(
                    f"GST login not completed ({reason or 'unknown reason'})."
                )
            if is_running is not None and not is_running():
                try:
                    await page.close()
                except Exception:
                    pass
                raise RuntimeError("Stopped by user")
            return page

        async def logout_gst(page, _log_cb):
            try:
                await page.close()
            except Exception:
                pass

        manager = BrowserManager()
        hooks = BatchHooks(
            vault=vault,
            log=qlog,
            log_store=log_store_for(vault),
            browser_manager=manager,
            login_itd=login_itd,
            logout_itd=logout_itd,
            handlers=HANDLERS,
            ordered_doc_types=ordered_doc_types,
            friendly_error=_friendly_error,
            portal_login=portal_login,
            login_gst=login_gst,
            logout_gst=logout_gst,
            is_running=is_running,
            skip_current=lambda: False,
            reset_skip=lambda: None,
            interactive=False,
            filing_scope=str(vault.get_setting("filed_returns_scope", "all") or "all"),
            warmup=True,
            client_pause_seconds=1.0,
            retry_pause_seconds=2.0,
            on_target_status=on_target_status,
            on_target_started=on_target_started,
            on_target_finished=on_target_finished,
            on_target_path=on_target_path,
        )

        qlog(f"Starting download for {len(targets)} client(s) and {len(year_specs)} year(s).")
        result = await run_batch(targets, year_specs, output_dir, valid_doc_types, hooks)

        # Best-effort 26AS conversion, same as desktop post-batch.
        if "26as" in valid_doc_types and result.batch_26as_txts:
            try:
                from automation.as26_converter import convert_26as_txt
                converted = 0
                for _pan, txt in result.batch_26as_txts:
                    if not txt or not os.path.exists(txt):
                        continue
                    try:
                        convert_26as_txt(txt, log_callback=qlog)
                        converted += 1
                    except Exception as exc:
                        qlog(f"[Warning] Could not convert a 26AS file: {_friendly_error(str(exc))}")
                if converted:
                    qlog(f"Converted {converted} 26AS file(s) to Excel/HTML.")
            except Exception as exc:
                qlog(f"[Warning] 26AS conversion could not run: {_friendly_error(str(exc))}")

        if queue.is_cancelled(job_id):
            qlog("Download stopped.")
        else:
            qlog("Download finished.")

    return runner
