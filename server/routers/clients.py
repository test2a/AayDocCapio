# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Client CRUD/import/export API for the web interface (F-74 Phase 1)."""

from __future__ import annotations

import os
import tempfile
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
from pydantic import BaseModel, Field

from config import _app_dir, _bundled_dir, _default_download_dir
from core.client_delete import delete_clients, result_message
from core.log_history import log_store_for
from core.years import ay_json_path, load_ay_list
from server.app import AppContext
from server.auth import SESSION_COOKIE, Session
from automation.batch_handlers import DOC_TYPE_LABELS

router = APIRouter(prefix="/api/clients", tags=["clients"])


class ClientInput(BaseModel):
    name: str = ""
    pan: str = ""
    dob: str | None = None
    password: str | None = None
    email: str = ""
    cc: str = ""
    group: str = ""
    gst_username: str = ""
    gst_password: str | None = None
    tds_username: str = ""
    tds_password: str | None = None
    enable_income_tax: bool = True
    enable_gst: bool = False
    enable_tds: bool = False


def _ctx(request: Request) -> AppContext:
    # The app stores context on state via dependency closure; easiest is to use
    # request.app.state.ctx set below? No. Use request.app.dependency_overrides not used.
    # We attach ctx on app.state in create_app patch? Simpler: read from app.extra.
    ctx = getattr(request.app.state, "ctx", None)
    if ctx is None:
        raise HTTPException(status_code=500, detail="Server context is not available.")
    return ctx


def require_auth_dep(request: Request, response: Response) -> Session:
    ctx = _ctx(request)
    # replicate app auth logic
    session = ctx.auth.get_session(request.cookies.get(SESSION_COOKIE))
    if session is None and ctx.auth.auth_mode == "open":
        session = ctx.auth.create_session()
        response.set_cookie(
            key=SESSION_COOKIE,
            value=ctx.auth.cookie_value(session.sid),
            max_age=7 * 24 * 60 * 60,
            httponly=True,
            samesite="strict",
            path="/",
        )
    if session is None:
        raise HTTPException(status_code=401, detail="Sign in required.")
    return session


def _clean_text(value: Any, max_len: int = 500) -> str:
    text = str(value or "").strip()
    return text[:max_len]


def _public_client(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(record.get("id") or ""),
        "name": str(record.get("name") or ""),
        "pan": str(record.get("pan") or ""),
        "id_type": str(record.get("id_type") or ""),
        "email": str(record.get("email") or ""),
        "cc": str(record.get("cc") or ""),
        "group": str(record.get("group") or ""),
        "gst_username": str(record.get("gst_username") or ""),
        "tds_username": str(record.get("tds_username") or ""),
        "enable_income_tax": bool(record.get("enable_income_tax", True)),
        "enable_gst": bool(record.get("enable_gst", False)),
        "enable_tds": bool(record.get("enable_tds", False)),
        "credential_invalid": bool(record.get("credential_invalid", False)),
        "has_it_credential": bool(record.get("password")),
        "has_birth_date": bool(str(record.get("dob") or "").strip()),
        "has_gst_credential": bool(record.get("gst_password")),
        "has_tds_credential": bool(record.get("tds_password")),
    }


def _find_client(vault, client_id: str) -> dict[str, Any] | None:
    for client in vault.get_all_assessees():
        if str(client.get("id") or "") == client_id:
            return client
    return None


def _meta(vault) -> dict[str, Any]:
    groups = []
    try:
        groups = list(vault.get_all_groups())
    except Exception:
        groups = []
    doc_types = []
    seen = set()
    order = ["26as", "request_ais", "ais_tis", "filed_returns", "filed_forms",
             "challans", "tds_challans", "e_proceedings", "gst_proceedings"]
    for key in order:
        label = DOC_TYPE_LABELS.get(key)
        if label:
            doc_types.append({"id": key, "label": label})
            seen.add(key)
    for key, label in DOC_TYPE_LABELS.items():
        if key not in seen:
            doc_types.append({"id": key, "label": label})
    entries = load_ay_list(ay_json_path(_app_dir(), _bundled_dir()))
    years = [e["label"] for e in entries if e.get("enabled", True) and e.get("label")]
    return {"groups": groups, "doc_types": doc_types, "years": years}


def _download_root(vault) -> str:
    configured = str(vault.get_setting("download_root_dir", "") or "").strip()
    return configured or _default_download_dir()


def _build_save_payload(body: ClientInput, existing: dict[str, Any] | None = None) -> dict[str, Any]:
    name = _clean_text(body.name, 200)
    pan = _clean_text(body.pan, 20).upper()
    email = _clean_text(body.email, 200)
    cc = _clean_text(body.cc, 500)
    group = _clean_text(body.group, 100)
    gst_username = _clean_text(body.gst_username, 100)
    tds_username = _clean_text(body.tds_username, 100)

    dob = _clean_text(body.dob, 20) if body.dob is not None else ""
    password = str(body.password) if body.password is not None else ""
    gst_password = str(body.gst_password) if body.gst_password is not None else ""
    tds_password = str(body.tds_password) if body.tds_password is not None else ""

    if existing is not None:
        if not dob:
            dob = str(existing.get("dob") or "")
        if not password:
            password = str(existing.get("password") or "")
        if not gst_password:
            gst_password = str(existing.get("gst_password") or "")
        if not tds_password:
            tds_password = str(existing.get("tds_password") or "")

    return {
        "name": name,
        "pan": pan,
        "dob": dob,
        "password": password,
        "email": email,
        "cc": cc,
        "group": group,
        "gst_username": gst_username,
        "gst_password": gst_password,
        "tds_username": tds_username,
        "tds_password": tds_password,
        "enable_income_tax": bool(body.enable_income_tax),
        "enable_gst": bool(body.enable_gst),
        "enable_tds": bool(body.enable_tds),
    }


@router.get("")
def list_clients(request: Request, response: Response, _session: Session = Depends(require_auth_dep)):
    ctx = _ctx(request)
    clients = [_public_client(c) for c in ctx.vault.get_all_assessees()]
    return {"clients": clients}


@router.get("/meta")
def clients_meta(request: Request, response: Response, _session: Session = Depends(require_auth_dep)):
    ctx = _ctx(request)
    return _meta(ctx.vault)


@router.post("", status_code=201)
def create_client(body: ClientInput, request: Request, response: Response,
                  _session: Session = Depends(require_auth_dep)):
    ctx = _ctx(request)
    payload = _build_save_payload(body, existing=None)
    try:
        new_id = ctx.vault.add_update_assessee(**payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Could not save the client.") from exc
    created = _find_client(ctx.vault, str(new_id))
    if created is None:
        raise HTTPException(status_code=500, detail="Client was saved but could not be loaded.")
    return {"client": _public_client(created)}


@router.put("/{client_id}")
def update_client(client_id: str, body: ClientInput, request: Request, response: Response,
                  _session: Session = Depends(require_auth_dep)):
    ctx = _ctx(request)
    existing = _find_client(ctx.vault, client_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Client not found.")
    payload = _build_save_payload(body, existing=existing)
    try:
        saved_id = ctx.vault.add_update_assessee(assessee_id=client_id, **payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Could not save the client.") from exc
    saved = _find_client(ctx.vault, str(saved_id))
    if saved is None:
        raise HTTPException(status_code=500, detail="Client was saved but could not be loaded.")
    return {"client": _public_client(saved)}


@router.delete("/{client_id}")
def delete_client(client_id: str, request: Request, response: Response,
                  _session: Session = Depends(require_auth_dep)):
    ctx = _ctx(request)
    existing = _find_client(ctx.vault, client_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Client not found.")
    root = _download_root(ctx.vault)
    reports = delete_clients(
        ctx.vault, [client_id], root=root, permanent=False, quarantine=True,
        log_store=log_store_for(ctx.vault))
    if not reports:
        raise HTTPException(status_code=404, detail="Client not found.")
    title, body, _warnings = result_message(reports)
    message = f"{title}. {body}".strip() if title else body
    return {"ok": True, "deleted": len(reports), "message": message or "Client deleted."}


@router.get("/export")
def export_clients(request: Request, response: Response, _session: Session = Depends(require_auth_dep)):
    ctx = _ctx(request)
    fd, path = tempfile.mkstemp(prefix="aaydoc-clients-", suffix=".xlsx")
    os.close(fd)
    try:
        ctx.vault.export_data(path)
        return FileResponse(
            path,
            filename="AayDocCapio-clients.xlsx",
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            background=BackgroundTask(_CleanupFile(path)),
        )
    except Exception:
        try:
            os.unlink(path)
        except OSError:
            pass
        raise HTTPException(status_code=500, detail="Could not export clients.")


@router.get("/template")
def export_template(request: Request, response: Response, _session: Session = Depends(require_auth_dep)):
    ctx = _ctx(request)
    fd, path = tempfile.mkstemp(prefix="aaydoc-template-", suffix=".xlsx")
    os.close(fd)
    try:
        ctx.vault.generate_template(path)
        return FileResponse(
            path,
            filename="AayDocCapio-client-template.xlsx",
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            background=BackgroundTask(_CleanupFile(path)),
        )
    except Exception:
        try:
            os.unlink(path)
        except OSError:
            pass
        raise HTTPException(status_code=500, detail="Could not create the template.")


@router.post("/import")
async def import_clients(request: Request, response: Response,
                         file: UploadFile = File(...),
                         _session: Session = Depends(require_auth_dep)):
    ctx = _ctx(request)
    filename = (file.filename or "").lower()
    if not (filename.endswith(".xlsx") or filename.endswith(".csv")):
        raise HTTPException(status_code=400, detail="Choose an .xlsx or .csv file.")
    suffix = ".xlsx" if filename.endswith(".xlsx") else ".csv"
    fd, path = tempfile.mkstemp(prefix="aaydoc-import-", suffix=suffix)
    try:
        with os.fdopen(fd, "wb") as fh:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                fh.write(chunk)
        added, updated, errors = ctx.vault.import_bulk(path)
        return {
            "added": int(added or 0),
            "updated": int(updated or 0),
            "errors": [str(e) for e in (errors or [])],
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Could not import that file.") from exc
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


class _CleanupFile:
    def __init__(self, path: str):
        self.path = path

    async def __call__(self) -> None:
        try:
            os.unlink(self.path)
        except OSError:
            pass
