# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Qt-free GST returns and ledger fetch planning and runner (F-74).

The desktop GST Returns page runs its own Qt worker; the web backend cannot
import that module because it pulls in PyQt6. This module carries the same
pure download plan plus an async runner that uses a Playwright page and the
existing portal helpers in ``automation.gst``.
"""

from __future__ import annotations

import asyncio
import re
from datetime import date, timedelta
from typing import Any, Callable

from automation.gst.login import login_gst
from automation.gst.returns import GstSession, download_ledger, download_return
from core.gst_returns.model import Period
from core.gst_returns.registry import get_report

#: Pause after a ledger miss before the next portal call (matches desktop).
LEDGER_PAUSE_SECONDS = 3.0

_LOGIN_FAILED_REASONS = {
    "credentials", "otp", "locked", "exhausted", "too-many-wrong", "error",
}

_PATH_RE = re.compile(
    r"(?:[A-Za-z]:\\[^\s,;]+|\\\\[^\s,;]+|/(?:Users|home|tmp|var|srv|mnt|opt)/[^\s,;]+)"
)


def period_kind(period_key: str, today: date | None = None) -> str:
    """Monthly or annual period kind, matching ``automation.gst.returns``.

    Annual return periods are ``03YYYY``. Between April and December a ``03``
    period can only be annual because the March monthly return of the running
    financial year is still in the future; after March it is a month.
    """
    key = str(period_key or "")
    today = today or date.today()
    if len(key) == 6 and key.startswith("03"):
        try:
            year = int(key[2:])
        except ValueError:
            return "month"
        if today < date(year, 4, 1):
            return "year"
    return "month"


def period_end(period_key: str, today: date | None = None) -> date:
    """Last day of a month period, clamped to today (as the desktop does)."""
    year, month = int(period_key[2:]), int(period_key[:2])
    if month == 12:
        last = date(year + 1, 1, 1) - timedelta(days=1)
    else:
        last = date(year, month + 1, 1) - timedelta(days=1)
    today = today or date.today()
    return min(last, today)


def _fy_start(fy: str, today: date | None = None) -> date:
    try:
        return date(int(str(fy)[:4]), 4, 1)
    except (TypeError, ValueError):
        return today or date.today()


def download_plan(codes: list[str], period_keys: list[str], *,
                  full_year: bool = False, fy: str = "",
                  today: date | None = None) -> list[dict]:
    """Ordered list of portal requests for the selected reports.

    A ledger is a date-range statement: in full-year mode one request covers the
    whole FY, so it appears once; otherwise it runs once per month. Returns are
    always fetched month by month. Keeping this plan pure is what makes the
    "one ledger request, not twelve" rule testable without a portal.
    """
    plan: list[dict] = []
    period_keys = [key for key in period_keys if key]
    if not period_keys:
        return plan

    def _entry(code: str, start: date, until: date, label: str,
               period=None) -> dict:
        return {"code": code, "definition": get_report(code), "start": start,
                "until": until, "label": label, "period": period}

    fy_start = _fy_start(fy, today) if (full_year and fy) else None
    if fy_start is not None:
        fy_end = period_end(period_keys[-1], today)
        for code in codes:
            if get_report(code).is_ledger:
                plan.append(_entry(code, fy_start, fy_end, f"FY {fy}"))
        for key in period_keys:
            period = Period.parse(key, kind=period_kind(key, today))
            month_start = date(int(key[2:]), int(key[:2]), 1)
            for code in codes:
                if not get_report(code).is_ledger:
                    plan.append(_entry(code, month_start,
                                       period_end(key, today), period.label,
                                       period))
        return plan

    for key in period_keys:
        period = Period.parse(key, kind=period_kind(key, today))
        month_start = date(int(key[2:]), int(key[:2]), 1)
        for code in codes:
            plan.append(_entry(code, month_start, period_end(key, today),
                               period.label, period))
    return plan


def _login_failure_message(reason: str) -> str:
    if reason == "credentials":
        return "GST login failed. Check the GST username and password."
    if reason == "otp":
        return "The GST portal asked for a one-time password. Sign in on the portal manually and try again."
    if reason == "locked":
        return "The GST account is locked. Reset the password on the GST portal."
    if reason in {"exhausted", "too-many-wrong"}:
        return "GST login could not be completed because the captcha was not accepted. Try again later."
    if reason == "error":
        return "GST login failed because the portal could not be reached."
    return f"GST login did not complete ({reason or 'unknown reason'})."


def flag_credential_invalid(vault, client: dict, reason: str) -> None:
    """Flag a client whose GST credentials were rejected (F-76).

    Records the wrong-credential metadata under the ``gst`` portal and emits a
    notification event through the shared helper.
    """
    if vault is None or reason != "credentials":
        return
    try:
        from core.credential_health import report_credential_failure
        report_credential_failure(
            vault,
            client,
            "gst",
            "GST login failed. Check the GST username and password.",
        )
    except Exception:
        pass


def _plain_exception_message(exc: Exception) -> str:
    text = str(exc or "").splitlines()[0].strip()
    if not text:
        return "The report could not be fetched."
    text = _PATH_RE.sub("[hidden]", text)
    return text[:160]


async def _default_login(page, client: dict, log: Callable[[str], None]) -> dict:
    return await login_gst(
        page,
        str(client.get("gst_username") or ""),
        str(client.get("gst_password") or ""),
        log,
    )


async def run_gst_fetch(
    *,
    client: dict,
    client_dir: str,
    codes: list[str],
    period_keys: list[str],
    full_year: bool = False,
    fy: str = "",
    page=None,
    context=None,
    login: Callable | None = None,
    logout: Callable | None = None,
    log: Callable[[str], None] | None = None,
    stop: Callable[[], bool] | None = None,
    vault=None,
    on_progress: Callable | None = None,
    on_result: Callable | None = None,
) -> dict[str, Any]:
    """Fetch GST returns and ledgers into ``client_dir``.

    ``login`` is an optional ``async (page, client, log) -> dict`` hook; without
    it the portal login helper is used. ``logout`` is an optional
    ``async (page, log)`` hook. When no logout hook is supplied the page is
    closed in the ``finally`` block. Results are safe status dictionaries (no
    credentials, DOB or local paths).
    """
    log = log or (lambda _message: None)
    stop = stop or (lambda: False)
    work_client = dict(client or {})
    results: list[dict] = []
    cancelled = False

    if page is None and context is None:
        raise ValueError("A browser page or context is required.")

    try:
        if page is None:
            page = await context.new_page()

        login_fn = login or _default_login
        log("Signing in to the GST portal...")
        try:
            login_result = await login_fn(page, work_client, log)
        except asyncio.CancelledError:
            raise
        except Exception:
            login_result = {"ok": False, "reason": "error"}
        if not isinstance(login_result, dict):
            login_result = {"ok": False, "reason": "error"}

        reason = str(login_result.get("reason") or "")
        if not login_result.get("ok") or reason in _LOGIN_FAILED_REASONS:
            message = _login_failure_message(reason)
            flag_credential_invalid(vault, work_client, reason)
            log(message)
            return {
                "ok": False,
                "login_failed": True,
                "reason": reason,
                "message": message,
                "results": [],
                "total": 0,
                "completed": 0,
                "cancelled": False,
                "gstin": str(work_client.get("gstin") or ""),
            }

        try:
            from urllib.parse import urlparse
            landed = urlparse(str(login_result.get("url") or "")).netloc or "unknown host"
        except Exception:
            landed = "unknown host"
        log(f"Signed in to GST ({landed}).")

        session = GstSession(page, log=log, stop=stop)

        try:
            snapshot = await session.get_json(
                "https://services.gst.gov.in/returns/auth/api/filingsnapshot")
        except asyncio.CancelledError:
            raise
        except Exception:
            snapshot = {}
        body = snapshot.get("body") if isinstance(snapshot, dict) else {}
        data = body.get("data") if isinstance(body, dict) else {}
        gstin = str((data or {}).get("gstin") or "")
        if gstin:
            work_client["gstin"] = gstin

        if stop():
            cancelled = True
            return {
                "ok": True,
                "login_failed": False,
                "reason": "",
                "message": "",
                "results": [],
                "total": 0,
                "completed": 0,
                "cancelled": True,
                "gstin": str(work_client.get("gstin") or ""),
            }

        plan = download_plan(codes, period_keys, full_year=full_year, fy=fy)
        needs_returns = any(
            task["definition"].host == "return.gst.gov.in" for task in plan)
        if needs_returns:
            try:
                opened_returns = await session.open_returns()
            except asyncio.CancelledError:
                raise
            except Exception:
                opened_returns = False
            if not opened_returns:
                log("Could not open the Returns dashboard. Will try each report on its own.")

        total = max(1, len(plan))
        meta_cache: dict = {}
        for index, task in enumerate(plan, start=1):
            if stop():
                cancelled = True
                break
            definition = task["definition"]
            log(f"Fetching {definition.display} for {task['label']} ({index}/{total})...")
            if on_progress is not None:
                try:
                    on_progress(task, index, total)
                except Exception:
                    pass

            result: dict | None = None
            try:
                if definition.is_ledger:
                    outcomes = await download_ledger(
                        session, client_dir, work_client, task["code"],
                        task["start"], task["until"])
                    ok = sum(1 for item in outcomes
                             if isinstance(item, dict) and item.get("status") == "ok")
                    first = outcomes[0] if outcomes and isinstance(outcomes[0], dict) else {}
                    status = "ok" if ok else (
                        str(first.get("status") or "failed") if outcomes else "failed")
                    message = "" if ok else str(first.get("message") or "")
                    result = {
                        "code": definition.code,
                        "report": definition.display,
                        "period": task["label"],
                        "period_key": task["period"].key if task.get("period") else "",
                        "status": status,
                        "message": message,
                        "files": ok,
                    }
                    if not ok and not stop() and LEDGER_PAUSE_SECONDS > 0:
                        await asyncio.sleep(LEDGER_PAUSE_SECONDS)
                else:
                    record = await download_return(
                        session, client_dir, work_client, task["code"],
                        task["period"],
                        client_name=str(work_client.get("name") or ""),
                        meta_cache=meta_cache)
                    result = {
                        "code": definition.code,
                        "report": definition.display,
                        "period": task["label"],
                        "period_key": task["period"].key if task.get("period") else "",
                        "status": str(getattr(record, "status", "") or "failed"),
                        "message": str(getattr(record, "error_message", "") or ""),
                        "files": len(getattr(record, "files", []) or []),
                    }
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                result = {
                    "code": definition.code,
                    "report": definition.display,
                    "period": task["label"],
                    "period_key": task["period"].key if task.get("period") else "",
                    "status": "failed",
                    "message": _plain_exception_message(exc),
                    "files": 0,
                }

            if stop():
                cancelled = True
                if result is not None:
                    results.append(result)
                    if on_result is not None:
                        try:
                            on_result(task, result)
                        except Exception:
                            pass
                break

            if result is not None:
                results.append(result)
                if on_result is not None:
                    try:
                        on_result(task, result)
                    except Exception:
                        pass

        return {
            "ok": True,
            "login_failed": False,
            "reason": "",
            "message": "",
            "results": results,
            "total": len(plan),
            "completed": len(results),
            "cancelled": cancelled,
            "gstin": str(work_client.get("gstin") or ""),
        }
    finally:
        if page is not None:
            if logout is not None:
                try:
                    await logout(page, log)
                except Exception:
                    pass
            else:
                try:
                    await page.close()
                except Exception:
                    pass
