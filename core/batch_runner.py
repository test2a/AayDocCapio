# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Qt-free download batch runner shared by desktop and web jobs (F-74).

Extracted from ``AayDocCapioApp._execute_batch``. The sequence of portal
logins, document-type handlers, transient retry pass, status persistence and
log-history recording is intentionally kept identical to the desktop
implementation; callers supply the UI/status callbacks and browser manager.

Callbacks come in two flavours: the original desktop callbacks keyed by PAN
(``on_status``, ``on_client_started``, ``on_client_finished``,
``on_client_path``) and target-aware callbacks for the web job runner, which
needs the whole target dict because several GST-only clients can share an
empty PAN.
"""

from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass, field
from typing import Any, Callable

TERMINAL_MARKERS = ("\u2705", "\u274c", "\U0001f550", "\u23f9", "\u2b1c", "\u26a0")
QUEUED_FOR_RETRY_PREFIX = "\U0001f550 Queued for retry"
_TRANSIENT_PARTS = (
    "timeout", "assessmentyear", "could not find asses",
    "ais failed", "tis failed", "navigation", "net::",
)


def mask_pan(pan: str) -> str:
    return pan[:3] + "XXXXXXX" if pan and len(pan) >= 3 else "UNKNOWN"


def is_transient_error(err: str) -> bool:
    lowered = str(err).lower()
    return any(part in lowered for part in _TRANSIENT_PARTS)


@dataclass
class BatchHooks:
    vault: Any
    log: Callable[[str], None]
    log_store: Any
    browser_manager: Any
    login_itd: Callable
    logout_itd: Callable
    handlers: dict
    ordered_doc_types: Callable
    friendly_error: Callable
    portal_login: Callable
    is_running: Callable[[], bool]
    skip_current: Callable[[], bool] = lambda: False
    reset_skip: Callable[[], None] = lambda: None
    interactive: bool = False
    filing_scope: str = "all"
    warmup: bool = True
    client_pause_seconds: float = 3.0
    retry_pause_seconds: float = 3.0
    on_status: Callable[[str, str, str, str | None], None] | None = None
    on_client_started: Callable[[], None] | None = None
    on_client_finished: Callable[[str, str], None] | None = None
    on_client_path: Callable[[str, str, str], None] | None = None
    on_target_status: Callable[[dict, str, str, str, str | None], None] | None = None
    on_target_started: Callable[[dict], None] | None = None
    on_target_finished: Callable[[dict, str, str], None] | None = None
    on_target_path: Callable[[dict, str, str, str], None] | None = None
    login_gst: Callable | None = None
    logout_gst: Callable | None = None


@dataclass
class BatchResult:
    ais_results: dict = field(default_factory=dict)
    last_errors: dict = field(default_factory=dict)
    batch_26as_txts: list = field(default_factory=list)


async def run_batch(
    targets: list[dict],
    year_specs: list[dict],
    root_dir: str,
    selected_docs: set[str] | list[str],
    hooks: BatchHooks,
) -> BatchResult:
    result = BatchResult()
    selected_docs = set(selected_docs)
    tds_only_run = selected_docs == {"tds_challans"}
    gst_only_run = selected_docs == {"gst_proceedings"}
    years_desc = ", ".join(spec["ay_label"] for spec in year_specs)
    hooks.log(
        f"[System] Batch: {len(targets)} client(s) | Year(s): {years_desc} | "
        f"Docs: {', '.join(sorted(selected_docs))}"
    )

    client_out: dict = {}
    last_terminal: dict = {}
    retried: dict = {}
    retry_queue: list = []
    active: dict = {"target": {}}

    def _notify_started(target: dict) -> None:
        try:
            if hooks.on_target_started:
                hooks.on_target_started(target)
            elif hooks.on_client_started:
                hooks.on_client_started()
        except Exception:
            pass

    def _notify_status(target: dict, pan: str, ay_label: str, text: str,
                       doc_type: str | None = None) -> None:
        try:
            if hooks.on_target_status:
                hooks.on_target_status(target, pan, ay_label, text, doc_type)
            elif hooks.on_status:
                hooks.on_status(pan, ay_label, text, doc_type)
        except Exception:
            pass

    def _notify_finished(target: dict, pan: str, ay_label: str) -> None:
        try:
            if hooks.on_target_finished:
                hooks.on_target_finished(target, pan, ay_label)
            elif hooks.on_client_finished:
                hooks.on_client_finished(pan, ay_label)
        except Exception:
            pass

    def _notify_path(target: dict, pan: str, ay_label: str, out_path: str) -> None:
        try:
            if hooks.on_target_path:
                hooks.on_target_path(target, pan, ay_label, out_path)
            elif hooks.on_client_path:
                hooks.on_client_path(pan, ay_label, out_path)
        except Exception:
            pass

    def set_status(pan: str, ay_label: str, text: str,
                   doc_type: str | None = None) -> None:
        _notify_status(active["target"], pan, ay_label, text, doc_type)
        if ay_label and any(text.startswith(prefix) for prefix in TERMINAL_MARKERS):
            key = (pan, ay_label)
            last_terminal[key] = text
            if doc_type:
                try:
                    hooks.vault.record_download(
                        pan, ay_label, doc_type, text, client_out.get(key, ""))
                except Exception:
                    pass

    try:
        context = await hooks.browser_manager.get_context(
            log_callback=hooks.log, interactive=hooks.interactive)
    except Exception as exc:
        hooks.log(f"[System Error] Browser init failed: {exc}")
        return result

    async def _open_portal_page(target: dict, pan: str, retry: bool = False):
        if gst_only_run:
            if hooks.login_gst is None:
                raise RuntimeError("GST portal login is not available.")
            label = "Logging in to GST portal" + (" (retry)..." if retry else "...")
            for spec in year_specs:
                set_status(pan, spec["ay_label"], f"\u23f3 {label}")
            page = await hooks.login_gst(
                target, context, hooks.log,
                is_running=lambda: hooks.is_running() and not hooks.skip_current(),
            )
            for spec in year_specs:
                set_status(pan, spec["ay_label"], "\u2705 Logged in to GST portal")
            return page
        if retry:
            for spec in year_specs:
                set_status(
                    pan, spec["ay_label"],
                    "\u23f3 Logging in to ITD (retry)...")
            if tds_only_run:
                login_user, login_pwd = hooks.portal_login(target, "tds")
                if not (login_user and login_pwd):
                    raise RuntimeError(
                        "No TDS ITD login is saved for this client. Edit the "
                        "client and enter the TDS ITD username and password.")
            else:
                login_user, login_pwd = pan, target.get("password")
            return await hooks.login_itd(
                login_user, login_pwd, hooks.log, context,
                is_running=lambda: hooks.is_running())
        for spec in year_specs:
            set_status(pan, spec["ay_label"], "\u23f3 Logging in to ITD...")
        if tds_only_run:
            login_user, login_pwd = hooks.portal_login(target, "tds")
            if not (login_user and login_pwd):
                raise RuntimeError(
                    "No TDS ITD login is saved for this client. Edit the "
                    "client and enter the TDS ITD username and password.")
        else:
            login_user, login_pwd = hooks.portal_login(target)
        page = await hooks.login_itd(
            login_user, login_pwd, hooks.log, context,
            is_running=lambda: hooks.is_running() and not hooks.skip_current())
        for spec in year_specs:
            set_status(pan, spec["ay_label"], "\u2705 Logged in to ITD")
        return page

    async def _close_portal_page(page, target: dict) -> None:
        try:
            if gst_only_run:
                if hooks.logout_gst is not None:
                    await hooks.logout_gst(page, hooks.log)
                else:
                    await page.close()
            else:
                await hooks.logout_itd(page, hooks.log)
        except Exception:
            pass

    if hooks.warmup and not gst_only_run:
        try:
            hooks.log("[System] Warming up ITD portal...")
            warmup_page = await context.new_page()
            await warmup_page.goto(
                "https://eportal.incometax.gov.in/iec/foservices/#/login",
                wait_until="domcontentloaded", timeout=60000)
            await asyncio.sleep(5)
            await warmup_page.close()
            hooks.log("[System] Portal warm-up done.")
        except Exception as exc:
            hooks.log(f"[System] Portal warm-up skipped: {exc}")

    try:
        for index, target in enumerate(targets):
            if not hooks.is_running():
                hooks.log("[System] Aborted.")
                break

            active["target"] = target
            pan = target.get("pan", "")
            name = target.get("name", "")
            dob = target.get("dob", "")
            hooks.reset_skip()
            _notify_started(target)
            hooks.log("\u2500" * 50)
            hooks.log(f"[{index + 1}/{len(targets)}] {name}")

            name_safe = "".join(c if c.isalnum() or c in " _-" else "" for c in name)

            out_ident = pan
            if gst_only_run:
                out_ident = (
                    str(target.get("pan") or "").strip().upper()
                    or str(target.get("gst_username") or "").strip().upper()
                )

            def out_for_year(year_type, value, _root=root_dir, _pan=out_ident,
                             _name_safe=name_safe):
                return os.path.join(
                    _root, f"{_pan}-{_name_safe}",
                    f"{year_type}_{value.replace('-', '_')}")

            for spec in year_specs:
                out_path = out_for_year(spec["year_type"], spec["value"])
                client_out[(pan, spec["ay_label"])] = out_path
                _notify_path(target, pan, spec["ay_label"], out_path)

            page = None
            try:
                page = await _open_portal_page(target, pan)

                if hooks.skip_current():
                    for spec in year_specs:
                        _notify_status(target, pan, spec["ay_label"],
                                       "\u2b1c Skipped", None)
                        _notify_finished(target, pan, spec["ay_label"])
                    hooks.log(f"[Skip] {pan[:3]}XXXXXXX skipped by user.")
                    if page:
                        await _close_portal_page(page, target)
                    page = None
                    await asyncio.sleep(1)
                    continue

                for doc_type in hooks.ordered_doc_types(selected_docs):
                    if not hooks.is_running():
                        break
                    handler = hooks.handlers.get(doc_type)
                    if handler is None:
                        continue
                    doc_set_status = (
                        lambda p, yl, t, _dt=doc_type: set_status(p, yl, t, _dt))
                    handler_kwargs = {
                        "filing_scope": hooks.filing_scope,
                        "is_running": lambda: hooks.is_running(),
                    }
                    if doc_type == "gst_proceedings":
                        client_dir = os.path.dirname(
                            out_for_year(year_specs[0]["year_type"], year_specs[0]["value"])
                        ) if year_specs else root_dir
                        ident = (
                            str(target.get("pan") or "").strip().upper()
                            or str(target.get("gst_username") or "").strip().upper()
                        )
                        if ident:
                            name_safe = "".join(
                                c if c.isalnum() or c in " _-" else ""
                                for c in str(target.get("name") or "")
                            )
                            client_dir = os.path.join(
                                root_dir, f"{ident}-{name_safe}")
                        handler_kwargs["client_dir"] = client_dir
                    handler_result = await handler(
                        page, pan, dob, year_specs, out_for_year, hooks.log,
                        doc_set_status, **handler_kwargs,
                    ) or {}

                    if doc_type == "26as":
                        for txt_path in (handler_result.get("txt_paths") or {}).values():
                            result.batch_26as_txts.append((pan, txt_path))
                    elif doc_type == "filed_returns":
                        for ay_value, status_info in (handler_result.get("return_statuses") or {}).items():
                            try:
                                hooks.vault.record_return_status(
                                    pan, ay_value, status_info.get("status", ""),
                                    status_date=status_info.get("status_date", ""),
                                    filing_date=status_info.get("filing_date", ""),
                                    ack_no=status_info.get("ack_no", ""),
                                    filed=status_info.get("filed"),
                                    section=status_info.get("section", ""),
                                    revised=status_info.get("revised"),
                                    revised_section=status_info.get("revised_section", ""),
                                    rectified=status_info.get("rectified"),
                                    e_verified=status_info.get("e_verified"),
                                    processed=status_info.get("processed"),
                                    refund_status=status_info.get("refund_status", ""),
                                    everify_pending=status_info.get("everify_pending"))
                            except Exception as exc:
                                hooks.log(
                                    f"[Warning] Could not save processing status for "
                                    f"AY {ay_value}: {exc}")
                    elif doc_type == "request_ais":
                        for ay_label, ais_status in (handler_result.get("ais_statuses") or {}).items():
                            key = (pan, ay_label)
                            if ais_status == "downloaded":
                                result.ais_results[key] = "instant"
                            elif ais_status == "requested":
                                result.ais_results[key] = "queued"
                            elif ais_status == "skipped":
                                result.ais_results[key] = "skipped"
                            else:
                                result.ais_results[key] = "failed"

                if hooks.is_running():
                    await _close_portal_page(page, target)
                    page = None

                hooks.log(f"[Victory] {mask_pan(pan)} done.")

            except Exception as exc:
                pan_masked = mask_pan(pan)
                hooks.log(f"[Error] {pan_masked}: {exc}")
                if is_transient_error(str(exc)) and not retried.get(pan) and hooks.is_running():
                    retried[pan] = True
                    hooks.log(
                        f"[Retry] Transient error detected \u2014 will retry "
                        f"{pan_masked} after batch.")
                    for spec in year_specs:
                        set_status(
                            pan, spec["ay_label"],
                            f"{QUEUED_FOR_RETRY_PREFIX} \u2014 "
                            f"{hooks.friendly_error(str(exc))}")
                    if page:
                        await _close_portal_page(page, target)
                    retry_queue.append(target)
                else:
                    friendly = hooks.friendly_error(str(exc))
                    for spec in year_specs:
                        key = (pan, spec["ay_label"])
                        result.ais_results[key] = "failed"
                        result.last_errors[key] = str(exc)
                        if (not hooks.is_running()) or friendly == "Stopped by user":
                            _notify_status(target, pan, spec["ay_label"],
                                           "\u23f9 Stopped", None)
                        else:
                            set_status(pan, spec["ay_label"],
                                       f"\u274c Failed \u2014 {friendly}")
                    if page:
                        await _close_portal_page(page, target)

            for spec in year_specs:
                key = (pan, spec["ay_label"])
                if key in last_terminal:
                    if hooks.log_store is not None:
                        try:
                            hooks.log_store.record(
                                pan, spec["ay_label"], last_terminal.pop(key))
                        except Exception:
                            pass
                    else:
                        last_terminal.pop(key, None)

            for spec in year_specs:
                _notify_finished(target, pan, spec["ay_label"])

            if hooks.client_pause_seconds:
                await asyncio.sleep(hooks.client_pause_seconds)

        # Retry pass: one attempt per transient-failed client.
        if retry_queue and hooks.is_running():
            hooks.log(
                f"[Retry] Retrying {len(retry_queue)} client(s) that had "
                f"transient errors...")
            for target in retry_queue:
                if not hooks.is_running():
                    break
                active["target"] = target
                pan = target.get("pan", "")
                name = target.get("name", "")
                dob = target.get("dob", "")
                pan_masked = mask_pan(pan)
                hooks.log("\u2500" * 50)
                hooks.log(f"[Retry] {name}")
                name_safe = "".join(c if c.isalnum() or c in " _-" else "" for c in name)

                out_ident = pan
                if gst_only_run:
                    out_ident = (
                        str(target.get("pan") or "").strip().upper()
                        or str(target.get("gst_username") or "").strip().upper()
                    )

                def out_for_year(year_type, value, _root=root_dir, _pan=out_ident,
                                 _name_safe=name_safe):
                    return os.path.join(
                        _root, f"{_pan}-{_name_safe}",
                        f"{year_type}_{value.replace('-', '_')}")

                page = None
                try:
                    page = await _open_portal_page(target, pan, retry=True)

                    for doc_type in hooks.ordered_doc_types(selected_docs):
                        if not hooks.is_running():
                            break
                        handler = hooks.handlers.get(doc_type)
                        if handler is None:
                            continue
                        doc_set_status = (
                            lambda p, yl, t, _dt=doc_type: set_status(p, yl, t, _dt))
                        handler_kwargs = {
                            "filing_scope": hooks.filing_scope,
                            "is_running": lambda: hooks.is_running(),
                        }
                        if doc_type == "gst_proceedings":
                            ident = (
                                str(target.get("pan") or "").strip().upper()
                                or str(target.get("gst_username") or "").strip().upper()
                            )
                            name_safe = "".join(
                                c if c.isalnum() or c in " _-" else ""
                                for c in str(target.get("name") or "")
                            )
                            handler_kwargs["client_dir"] = os.path.join(
                                root_dir,
                                f"{ident}-{name_safe}" if ident else f"-{name_safe}",
                            )
                        handler_result = await handler(
                            page, pan, dob, year_specs, out_for_year, hooks.log,
                            doc_set_status, **handler_kwargs,
                        ) or {}
                        if doc_type == "26as":
                            for txt_path in (handler_result.get("txt_paths") or {}).values():
                                result.batch_26as_txts.append((pan, txt_path))
                        elif doc_type == "filed_returns":
                            for ay_value, status_info in (handler_result.get("return_statuses") or {}).items():
                                try:
                                    hooks.vault.record_return_status(
                                        pan, ay_value, status_info.get("status", ""),
                                        status_date=status_info.get("status_date", ""),
                                        filing_date=status_info.get("filing_date", ""),
                                        ack_no=status_info.get("ack_no", ""),
                                        filed=status_info.get("filed"),
                                        section=status_info.get("section", ""),
                                        revised=status_info.get("revised"),
                                        revised_section=status_info.get("revised_section", ""),
                                        rectified=status_info.get("rectified"),
                                        e_verified=status_info.get("e_verified"),
                                        processed=status_info.get("processed"),
                                        refund_status=status_info.get("refund_status", ""),
                                        everify_pending=status_info.get("everify_pending"))
                                except Exception as exc:
                                    hooks.log(
                                        f"[Warning] Could not save processing status "
                                        f"for AY {ay_value}: {exc}")
                        elif doc_type == "request_ais":
                            for ay_label, ais_status in (handler_result.get("ais_statuses") or {}).items():
                                result.ais_results[(pan, ay_label)] = (
                                    "instant" if ais_status == "downloaded"
                                    else "queued" if ais_status == "requested"
                                    else "skipped" if ais_status == "skipped"
                                    else "failed")

                    if hooks.is_running():
                        await _close_portal_page(page, target)
                    hooks.log(f"[Retry] {pan_masked} done.")
                except Exception as exc:
                    hooks.log(f"[Retry Error] {pan_masked}: {exc}")
                    for spec in year_specs:
                        key = (pan, spec["ay_label"])
                        result.ais_results[key] = "failed"
                        result.last_errors[key] = str(exc)
                        set_status(
                            pan, spec["ay_label"],
                            f"\u274c Failed \u2014 {hooks.friendly_error(str(exc))}")
                    if page:
                        await _close_portal_page(page, target)

                for spec in year_specs:
                    key = (pan, spec["ay_label"])
                    if key in last_terminal:
                        if hooks.log_store is not None:
                            try:
                                hooks.log_store.record(
                                    pan, spec["ay_label"], last_terminal.pop(key))
                            except Exception:
                                pass
                        else:
                            last_terminal.pop(key, None)
                    if hooks.on_target_finished:
                        _notify_finished(target, pan, spec["ay_label"])
                if hooks.retry_pause_seconds:
                    await asyncio.sleep(hooks.retry_pause_seconds)
    finally:
        try:
            await hooks.browser_manager.close()
        except Exception:
            pass
    hooks.log("[System] Batch finished.")
    return result
