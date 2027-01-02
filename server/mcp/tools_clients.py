# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Client, document, drafting, job and audit tools for the MCP server (F-75).

Only Qt-free services are used. Every helper from the web routers is called in
read-only fashion or through the same persistence functions the desktop uses.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import HTTPException

from core.client_delete import delete_clients, result_message
from core.files import FileAccessError, list_files, list_folders
from core.log_history import log_store_for
from server.routers import clients as clients_router
from server.routers import drafting as drafting_router
from server.routers import jobs as jobs_router
from server.routers._deps import download_root

from .redaction import mask_pan, redact_text, safe_file_entries
from .registry import (
    INVALID_ARGUMENTS,
    NOT_FOUND,
    UNAVAILABLE,
    ToolError,
    ToolRegistry,
    ToolSpec,
    object_schema,
)

DEFAULT_LIMITS = {"list": 200}


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _from_http(exc: HTTPException) -> ToolError:
    detail = getattr(exc, "detail", None)
    if isinstance(detail, dict):
        detail = detail.get("message") or detail.get("detail") or str(detail)
    message = str(detail or "The request could not be completed.")
    status = int(getattr(exc, "status_code", 400) or 400)
    if status == 404:
        return ToolError(NOT_FOUND, message)
    if status == 403:
        return ToolError("permission_denied", message)
    if status >= 500:
        return ToolError(UNAVAILABLE, message)
    return ToolError(INVALID_ARGUMENTS, message)


def _call(fn, *args, **kwargs):
    """Run a web-router helper and translate its HTTP errors."""
    try:
        return fn(*args, **kwargs)
    except ToolError:
        raise
    except HTTPException as exc:
        raise _from_http(exc) from None
    except FileAccessError as exc:
        raise ToolError(INVALID_ARGUMENTS, str(exc) or "That file is not allowed.") from None
    except ValueError as exc:
        raise ToolError(INVALID_ARGUMENTS, str(exc) or "The arguments are not valid.") from None


def require_client(vault, client_id: str) -> dict[str, Any]:
    client = clients_router._find_client(vault, str(client_id or "").strip())
    if client is None:
        raise ToolError(NOT_FOUND, "Client not found.")
    return client


def _public_client(record: dict[str, Any], *, full: bool = False) -> dict[str, Any]:
    data = clients_router._public_client(record)
    data["pan_masked"] = mask_pan(data.get("pan"))
    if full:
        # Trusted-agent full-data mode: expose raw credentials/DOB as stored.
        for key in (
            "dob", "password", "gst_password", "tds_password",
            "traces_password",
        ):
            data[key] = str(record.get(key) or "")
    return data


def _client_summary(record: dict[str, Any], *, full: bool = False) -> dict[str, Any]:
    data = _public_client(record, full=full)
    summary = {
        "id": data["id"],
        "name": data["name"],
        "pan": data["pan"],
        "pan_masked": data["pan_masked"],
        "id_type": data["id_type"],
        "email": data["email"],
        "group": data["group"],
        "enable_income_tax": data["enable_income_tax"],
        "enable_gst": data["enable_gst"],
        "enable_tds": data["enable_tds"],
        "has_it_credential": data["has_it_credential"],
        "has_gst_credential": data["has_gst_credential"],
        "has_tds_credential": data["has_tds_credential"],
        "has_traces_credential": data["has_traces_credential"],
        "has_birth_date": data["has_birth_date"],
        "credential_invalid": data["credential_invalid"],
    }
    if full:
        for key in (
            "dob", "password", "cc", "gst_username", "gst_password",
            "tds_username", "tds_password", "traces_username",
            "traces_password",
        ):
            summary[key] = data[key]
    return summary


def _job_public(
    record: dict[str, Any] | None,
    *,
    include_logs: bool = False,
    full: bool = False,
) -> dict[str, Any]:
    if not isinstance(record, dict):
        return {}
    data = dict(record)
    if not full:
        data.pop("output_dir", None)
    if not include_logs:
        data.pop("logs", None)
    return data


def _jobs_available(ctx) -> bool:
    return bool(ctx.has_jobs())


def _require_jobs(ctx):
    if not _jobs_available(ctx):
        raise ToolError(
            UNAVAILABLE,
            "The job queue is only started when a job is created or in the desktop app.",
        )
    queue = ctx.jobs_queue()
    if queue is None:
        raise ToolError(UNAVAILABLE, "The job service is not available.")
    return queue


# ---------------------------------------------------------------------------
# Read tools: server and clients
# ---------------------------------------------------------------------------

def tool_system_info(ctx, args: dict[str, Any]) -> dict[str, Any]:
    return {
        "server": "AayDocCapio",
        "version": ctx.version,
        "transport": ctx.transport,
        "write_actions_enabled": bool(ctx.write_enabled),
        "full_data_enabled": bool(ctx.full_data_enabled),
        "capabilities": {
            "tools": True,
            "resources": True,
            "jobs": True,
            "desktop_independent": True,
        },
    }


def status_payload(ctx) -> dict[str, Any]:
    active = 0
    queued = 0
    if ctx.has_jobs():
        try:
            active, queued = ctx.jobs_queue().counts()
        except Exception:
            active, queued = 0, 0
    return {
        "server": "AayDocCapio",
        "version": ctx.version,
        "transport": ctx.transport,
        "connection": ctx.transport,
        "write_actions_enabled": bool(ctx.write_enabled),
        "full_data_enabled": bool(ctx.full_data_enabled),
        "jobs_active": active,
        "jobs_queued": queued,
    }


def tool_server_status(ctx, args: dict[str, Any]) -> dict[str, Any]:
    payload = status_payload(ctx)
    payload["tools"] = [spec.name for spec in build_registry(ctx).specs()]
    return payload


def tool_clients_list(ctx, args: dict[str, Any]) -> dict[str, Any]:
    query = str(args.get("query") or "").strip().lower()
    limit = int(args.get("limit") or 100)
    limit = max(1, min(limit, 500))
    full = bool(ctx.full_data_enabled)
    rows: list[dict[str, Any]] = []
    for record in ctx.vault.get_all_assessees():
        if not isinstance(record, dict):
            continue
        summary = _client_summary(record, full=full)
        if query:
            haystack = " ".join([
                summary["id"],
                summary["name"],
                summary["pan"],
                summary["group"],
                summary["email"],
            ]).lower()
            if query not in haystack:
                continue
        rows.append(summary)
    rows.sort(key=lambda item: (item["name"].lower(), item["id"]))
    total = len(rows)
    rows = rows[:limit]
    return {"clients": rows, "count": len(rows), "total": total}


def tool_clients_get(ctx, args: dict[str, Any]) -> dict[str, Any]:
    client_id = str(args.get("client_id") or "").strip()
    if not client_id:
        raise ToolError(INVALID_ARGUMENTS, "A client_id is required.")
    client = ctx.vault.get_all_assessees()
    found = None
    for record in client:
        if str(record.get("id") or "") == client_id:
            found = record
            break
    if found is None:
        raise ToolError(NOT_FOUND, "Client not found.")
    summary = _client_summary(found, full=bool(ctx.full_data_enabled))
    summary["has_gst_username"] = bool(str(found.get("gst_username") or ""))
    summary["has_tds_username"] = bool(str(found.get("tds_username") or ""))
    summary["has_traces_username"] = bool(str(found.get("traces_username") or ""))
    return {"client": summary}


# ---------------------------------------------------------------------------
# Read tools: documents
# ---------------------------------------------------------------------------

def _safe_folders(
    root: str,
    client: dict[str, Any],
    *,
    full: bool = False,
) -> list[dict[str, Any]]:
    """Folder rows with a safe, client-relative id instead of the disk path.

    The core API returns ids that include the client folder name (which
    contains the PAN). Those would be masked by redaction and unusable as
    input, so MCP exposes only the folder name relative to the client folder
    in sanitized mode. Full-data mode returns the raw disk id and client
    folder name instead.
    """
    rows: list[dict[str, Any]] = []
    used: dict[str, int] = {}
    for item in _call(list_folders, root, client):
        folder_name = str(item.get("folder_name") or "")
        client_folder = str(item.get("client_folder") or "")
        disk_id = str(item.get("id") or "")
        if full:
            public_id = disk_id
        else:
            direct = folder_name == client_folder
            base_id = "Other files" if direct else (folder_name or "folder")
            count = used.get(base_id, 0) + 1
            used[base_id] = count
            public_id = base_id if count == 1 else f"{base_id} ({count})"
        row = {
            "id": public_id,
            "label": str(item.get("label") or ""),
            "folder_name": folder_name,
            "file_count": int(item.get("file_count") or 0),
            "total_size": int(item.get("total_size") or 0),
            "total_size_label": str(item.get("total_size_label") or ""),
            "_disk_id": disk_id,
        }
        if full:
            row["client_folder"] = client_folder
        rows.append(row)
    return rows


def tool_documents_folders(ctx, args: dict[str, Any]) -> dict[str, Any]:
    client = require_client(ctx.vault, args.get("client_id", ""))
    root = download_root(ctx.vault)
    rows = [
        {key: value for key, value in row.items() if not key.startswith("_")}
        for row in _safe_folders(root, client, full=bool(ctx.full_data_enabled))
    ]
    return {"folders": rows, "count": len(rows)}


def tool_documents_list(ctx, args: dict[str, Any]) -> dict[str, Any]:
    client = require_client(ctx.vault, args.get("client_id", ""))
    root = download_root(ctx.vault)
    folder = str(args.get("folder") or "").strip()
    rows = _safe_folders(root, client, full=bool(ctx.full_data_enabled))
    if not rows:
        raise ToolError(NOT_FOUND, "No download folder was found for this client.")
    if not folder:
        chosen = rows[0]
    else:
        chosen = next(
            (row for row in rows
             if folder in (row["id"], row["folder_name"], row["label"])),
            None,
        )
        if chosen is None:
            raise ToolError(
                INVALID_ARGUMENTS,
                "Unknown folder. Use a folder id from documents_folders.",
            )
    disk_folder = chosen["_disk_id"]
    public_folder = chosen["id"]
    result = _call(list_files, root, client, disk_folder)
    query = str(args.get("query") or "").strip().lower()
    limit = int(args.get("limit") or 200)
    limit = max(1, min(limit, 1000))

    entries: list[dict[str, Any]] = []
    for item in result.get("files") or []:
        name = str(item.get("name") or "")
        rel = str(item.get("relative_path") or "")
        ext = str(item.get("ext") or "")
        if query and query not in name.lower() and query not in rel.lower():
            continue
        entries.append({
            "name": name,
            "rel_path": rel,
            "format": ext,
            "size": int(item.get("size") or 0),
            "size_label": str(item.get("size_label") or ""),
            "modified": str(item.get("modified") or ""),
            "can_convert": bool(item.get("can_convert", False)),
        })
    total = len(entries)
    entries = entries[:limit]
    return {
        "folder": public_folder,
        "files": entries,
        "count": len(entries),
        "total": total,
    }


# ---------------------------------------------------------------------------
# Read tools: drafting, activity, jobs, audit
# ---------------------------------------------------------------------------

def _template_summary(template: dict[str, Any]) -> dict[str, Any]:
    return {
        "code": str(template.get("code") or ""),
        "title": str(template.get("title") or ""),
        "forum": str(template.get("forum") or ""),
        "description": str(template.get("description") or ""),
        "fields": list(template.get("fields") or []),
    }


def tool_drafting_overview(ctx, args: dict[str, Any]) -> dict[str, Any]:
    drafts = _call(drafting_router._load_drafts, ctx)
    drafts_sorted = sorted(
        drafts,
        key=lambda item: (item.get("updated") or "", item["id"]),
        reverse=True,
    )
    templates = [_template_summary(t) for t in drafting_router.TEMPLATES]
    standards = [
        {
            "id": str(s.get("id") or ""),
            "title": str(s.get("title") or ""),
            "kind": str(s.get("kind") or ""),
        }
        for s in drafting_router.STANDARDS
    ]
    summaries = [_call(drafting_router._summary, draft) for draft in drafts_sorted]
    return {
        "templates": templates,
        "standards": standards,
        "drafts": summaries,
        "count": len(summaries),
    }


def tool_draft_get(ctx, args: dict[str, Any]) -> dict[str, Any]:
    draft_id = str(args.get("draft_id") or "").strip()
    if not draft_id:
        raise ToolError(INVALID_ARGUMENTS, "A draft_id is required.")
    drafts = _call(drafting_router._load_drafts, ctx)
    draft = _call(drafting_router._find_draft, drafts, draft_id)
    return {"draft": _call(drafting_router._full, draft)}


def tool_activity_get(ctx, args: dict[str, Any]) -> dict[str, Any]:
    limit = int(args.get("limit") or 100)
    limit = max(1, min(limit, 500))

    full = bool(ctx.full_data_enabled)
    email_log: list[str] = []
    try:
        from automation import emailer

        path = emailer._email_log_path()
        with open(path, "r", encoding="utf-8", errors="ignore") as fh:
            lines = fh.read().splitlines()
        recent = lines[-limit:]
        email_log = recent if full else [redact_text(line) for line in recent]
    except Exception:
        email_log = []

    job_list: list[dict[str, Any]] = []
    if ctx.has_jobs():
        try:
            listed = ctx.jobs_queue().list_jobs(limit=min(limit, 50))
            job_list = [_job_public(item, full=full) for item in listed]
        except Exception:
            job_list = []
    return {"email_log": email_log, "jobs": job_list, "count": len(job_list)}


def tool_jobs_list(ctx, args: dict[str, Any]) -> dict[str, Any]:
    limit = int(args.get("limit") or 20)
    limit = max(1, min(limit, 50))
    if not ctx.has_jobs():
        return {"jobs": [], "count": 0, "queue_ready": False}
    queue = ctx.jobs_queue()
    listed = queue.list_jobs(limit=limit)
    full = bool(ctx.full_data_enabled)
    rows = [_job_public(item, full=full) for item in listed]
    return {"jobs": rows, "count": len(rows), "queue_ready": True}


def tool_jobs_get(ctx, args: dict[str, Any]) -> dict[str, Any]:
    job_id = str(args.get("job_id") or "").strip()
    if not job_id:
        raise ToolError(INVALID_ARGUMENTS, "A job_id is required.")
    if not ctx.has_jobs():
        raise ToolError(NOT_FOUND, "Job not found.")
    include_logs = bool(args.get("logs", False))
    record = ctx.jobs_queue().get(job_id, include_logs=include_logs)
    if record is None:
        raise ToolError(NOT_FOUND, "Job not found.")
    return {
        "job": _job_public(
            record,
            include_logs=include_logs,
            full=bool(ctx.full_data_enabled),
        )
    }


def tool_audit_list(ctx, args: dict[str, Any]) -> dict[str, Any]:
    limit = int(args.get("limit") or 50)
    rows = ctx.audit.recent(limit=limit)
    filters = {
        "tool": str(args.get("tool") or "").strip(),
        "ok": args.get("ok"),
    }
    if filters["tool"] or isinstance(filters["ok"], bool):
        filtered = []
        for row in rows:
            if filters["tool"] and str(row.get("tool") or "") != filters["tool"]:
                continue
            if isinstance(filters["ok"], bool) and bool(row.get("ok")) is not filters["ok"]:
                continue
            filtered.append(row)
        rows = filtered
    return {"entries": rows, "count": len(rows)}


# ---------------------------------------------------------------------------
# Write tools: jobs, drafts, clients
# ---------------------------------------------------------------------------

def tool_jobs_start(ctx, args: dict[str, Any]) -> dict[str, Any]:
    from server.routers.jobs import CreateJobBody

    body = CreateJobBody(
        client_ids=[str(x) for x in (args.get("client_ids") or [])],
        years=[str(x) for x in (args.get("years") or [])],
        doc_types=[str(x) for x in (args.get("doc_types") or [])],
    )
    clients, year_labels, selected_doc_types = _call(
        jobs_router._validate_job_request, ctx, body
    )
    queue = ctx.jobs_queue()
    output_dir = ""
    try:
        output_dir = jobs_router._output_dir(ctx.vault)
    except Exception:
        output_dir = ""
    full = bool(ctx.full_data_enabled)
    rows = []
    for client in clients:
        cid = str(client.get("id") or "")
        name = str(client.get("name") or "")
        pan = str(client.get("pan") or "")
        pan_masked = jobs_router._mask_pan(pan)
        for year_label in year_labels:
            row = {
                "id": f"{cid}::{year_label}",
                "client_id": cid,
                "name": name,
                "pan_masked": pan_masked,
                "year_label": year_label,
                "status": "Waiting",
                "terminal": False,
            }
            if full:
                row["pan"] = pan
            rows.append(row)
    job = queue.submit(
        kind="download",
        params={
            "client_ids": [str(c.get("id") or "") for c in clients],
            "year_labels": list(year_labels),
            "doc_types": [d["id"] for d in selected_doc_types],
        },
        rows=rows,
        year_labels=list(year_labels),
        doc_types=selected_doc_types,
        output_dir=output_dir,
        message="Waiting to start.",
    )
    return {"job": _job_public(job, full=full)}


def tool_jobs_stop(ctx, args: dict[str, Any]) -> dict[str, Any]:
    job_id = str(args.get("job_id") or "").strip()
    if not job_id:
        raise ToolError(INVALID_ARGUMENTS, "A job_id is required.")
    if not ctx.has_jobs():
        raise ToolError(NOT_FOUND, "Job not found.")
    job = ctx.jobs_queue().stop(job_id)
    if job is None:
        raise ToolError(NOT_FOUND, "Job not found.")
    return {"job": _job_public(job, full=bool(ctx.full_data_enabled))}


def tool_drafts_create(ctx, args: dict[str, Any]) -> dict[str, Any]:
    from server.routers.drafting import DraftCreate

    body = DraftCreate(
        title=str(args.get("title") or ""),
        case_uid=str(args.get("case_uid") or ""),
        matter_id=str(args.get("matter_id") or ""),
        template_code=str(args.get("template_code") or ""),
        content=str(args.get("content") or ""),
    )
    drafts = _call(drafting_router._load_drafts, ctx)
    if len(drafts) >= drafting_router.MAX_DRAFTS:
        raise ToolError(
            INVALID_ARGUMENTS,
            "Too many saved drafts. Delete an old draft first.",
        )
    template_code = (body.template_code or "").strip()
    template = drafting_router._template(template_code) if template_code else None
    if template_code and template is None:
        raise ToolError(INVALID_ARGUMENTS, "Choose a valid template.")
    content = _call(drafting_router._clean_content, body.content)
    case_uid = (body.case_uid or "").strip()
    matter_id = (body.matter_id or "").strip()
    if template is not None and not content:
        values = _call(drafting_router._merge_context, ctx, case_uid, matter_id)
        content = _call(
            drafting_router._clean_content,
            drafting_router._apply_merge_fields(template["body"], values),
        )
    title = _call(
        drafting_router._clean_title,
        body.title,
        fallback=(template["title"] if template is not None else "Untitled draft"),
    )
    stamp = drafting_router._now_label()
    draft = {
        "id": f"d_{uuid.uuid4().hex[:10]}",
        "title": title,
        "case_uid": case_uid,
        "matter_id": matter_id,
        "template_code": template["code"] if template is not None else "",
        "content": content,
        "created": stamp,
        "updated": stamp,
        "snapshots": [],
    }
    drafts.insert(0, draft)
    _call(drafting_router._save_drafts, ctx, drafts)
    return {"draft": drafting_router._full(draft)}


def tool_drafts_delete(ctx, args: dict[str, Any]) -> dict[str, Any]:
    draft_id = str(args.get("draft_id") or "").strip()
    if not draft_id:
        raise ToolError(INVALID_ARGUMENTS, "A draft_id is required.")
    drafts = _call(drafting_router._load_drafts, ctx)
    _call(drafting_router._find_draft, drafts, draft_id)
    remaining = [draft for draft in drafts if draft["id"] != draft_id]
    _call(drafting_router._save_drafts, ctx, remaining)
    return {"ok": True, "draft_id": draft_id, "deleted": 1}


def tool_clients_upsert(ctx, args: dict[str, Any]) -> dict[str, Any]:
    from server.routers.clients import ClientInput

    client_id = str(args.get("id") or "").strip()
    existing = _call(clients_router._find_client, ctx.vault, client_id) if client_id else None
    if client_id and existing is None:
        raise ToolError(NOT_FOUND, "Client not found.")

    field_names = [
        "name", "pan", "dob", "password", "email", "cc", "group",
        "gst_username", "gst_password", "tds_username", "tds_password",
        "traces_username", "traces_password",
        "enable_income_tax", "enable_gst", "enable_tds",
    ]
    values: dict[str, Any] = {}
    for name in field_names:
        if name in args:
            values[name] = args[name]
        elif existing is not None:
            values[name] = existing.get(name)
    if existing is None:
        values.setdefault("enable_income_tax", True)
        values.setdefault("enable_gst", False)
        values.setdefault("enable_tds", False)
    body = ClientInput(**values)
    payload = _call(clients_router._build_save_payload, body, existing)
    try:
        if existing is not None:
            saved_id = ctx.vault.add_update_assessee(
                assessee_id=client_id, **payload
            )
        else:
            saved_id = ctx.vault.add_update_assessee(**payload)
    except ValueError as exc:
        raise ToolError(INVALID_ARGUMENTS, str(exc) or "Could not save the client.") from None
    except HTTPException as exc:
        raise _from_http(exc) from None
    saved = _call(clients_router._find_client, ctx.vault, str(saved_id))
    if saved is None:
        raise ToolError(UNAVAILABLE, "Client was saved but could not be loaded.")
    action = "updated" if existing is not None else "created"
    return {
        "client": _client_summary(saved, full=bool(ctx.full_data_enabled)),
        "action": action,
    }


def tool_clients_delete(ctx, args: dict[str, Any]) -> dict[str, Any]:
    client_id = str(args.get("client_id") or "").strip()
    if not client_id:
        raise ToolError(INVALID_ARGUMENTS, "A client_id is required.")
    existing = _call(clients_router._find_client, ctx.vault, client_id)
    if existing is None:
        raise ToolError(NOT_FOUND, "Client not found.")
    root = download_root(ctx.vault)
    try:
        reports = delete_clients(
            ctx.vault,
            [client_id],
            root=root,
            permanent=False,
            quarantine=True,
            log_store=log_store_for(ctx.vault),
        )
    except HTTPException as exc:
        raise _from_http(exc) from None
    except ValueError as exc:
        raise ToolError(INVALID_ARGUMENTS, str(exc)) from None
    if not reports:
        raise ToolError(NOT_FOUND, "Client not found.")
    title, body, _warnings = result_message(reports)
    message = f"{title}. {body}".strip() if title else body
    return {
        "ok": True,
        "client_id": client_id,
        "deleted": len(reports),
        "message": message or "Client deleted.",
    }


# ---------------------------------------------------------------------------
# Resource helpers
# ---------------------------------------------------------------------------

def clients_resource(ctx) -> dict[str, Any]:
    return tool_clients_list(ctx, {"limit": 500})


def jobs_resource(ctx) -> dict[str, Any]:
    return tool_jobs_list(ctx, {"limit": 20})


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

_CLIENT_ID = {"type": "string", "minLength": 1, "maxLength": 120}


def _register_client_tools(registry: ToolRegistry) -> None:
    registry.register(ToolSpec(
        name="system_info",
        title="System info",
        description=(
            "Return the MCP server name, version, transport, write-mode and "
            "full-data state."
        ),
        tier="read",
        input_schema=object_schema({}),
        handler=tool_system_info,
    ))
    registry.register(ToolSpec(
        name="server_status",
        title="Server status",
        description=(
            "Return the live MCP status: version, transport, write-mode and "
            "full-data state, job counts and the names of available tools."
        ),
        tier="read",
        input_schema=object_schema({}),
        handler=tool_server_status,
    ))
    registry.register(ToolSpec(
        name="clients_list",
        title="List clients",
        description=(
            "List clients from the local vault. Sanitized by default (masked PAN "
            "and email; passwords and birth dates omitted). When trusted-agent "
            "full data access is enabled, raw identifiers and credentials are "
            "returned. Search by name, PAN, group or id."
        ),
        tier="read",
        input_schema=object_schema({
            "query": {
                "type": "string",
                "description": "Optional text to search for in name, PAN, group or id.",
                "maxLength": 200,
            },
            "limit": {
                "type": "integer",
                "description": "Maximum clients to return (1-500).",
                "minimum": 1,
                "maximum": 500,
            },
        }),
        handler=tool_clients_list,
    ))
    registry.register(ToolSpec(
        name="clients_get",
        title="Get client",
        description=(
            "Return one client by id. Masked identifiers by default; raw "
            "identifiers and credentials when trusted-agent full data access "
            "is enabled."
        ),
        tier="read",
        input_schema=object_schema(
            {"client_id": {**_CLIENT_ID, "description": "Client id from clients_list."}},
            required=["client_id"],
        ),
        handler=tool_clients_get,
    ))
    registry.register(ToolSpec(
        name="documents_folders",
        title="List document folders",
        description="List year and extra download folders stored for a client.",
        tier="read",
        input_schema=object_schema(
            {"client_id": {**_CLIENT_ID, "description": "Client id."}},
            required=["client_id"],
        ),
        handler=tool_documents_folders,
    ))
    registry.register(ToolSpec(
        name="documents_list",
        title="List documents",
        description=(
            "List files in one client folder. Only relative paths are returned, "
            "never local absolute paths. If folder is omitted the first folder is used."
        ),
        tier="read",
        input_schema=object_schema({
            "client_id": {**_CLIENT_ID, "description": "Client id."},
            "folder": {
                "type": "string",
                "description": "Folder id from documents_folders.",
                "maxLength": 400,
            },
            "query": {
                "type": "string",
                "description": "Optional text to search for in file names.",
                "maxLength": 200,
            },
            "limit": {
                "type": "integer",
                "description": "Maximum files to return (1-1000).",
                "minimum": 1,
                "maximum": 1000,
            },
        }, required=["client_id"]),
        handler=tool_documents_list,
    ))
    registry.register(ToolSpec(
        name="drafting_overview",
        title="Drafting overview",
        description=(
            "List built-in draft templates, standard clauses/prayers and saved "
            "draft summaries."
        ),
        tier="read",
        input_schema=object_schema({}),
        handler=tool_drafting_overview,
    ))
    registry.register(ToolSpec(
        name="draft_get",
        title="Get draft",
        description="Return one saved draft with its full content.",
        tier="read",
        input_schema=object_schema(
            {"draft_id": {"type": "string", "minLength": 1, "maxLength": 120,
                          "description": "Draft id from drafting_overview."}},
            required=["draft_id"],
        ),
        handler=tool_draft_get,
    ))
    registry.register(ToolSpec(
        name="activity_get",
        title="Activity log",
        description=(
            "Return the recent email log lines and recent download jobs. "
            "Identifiers and secrets are redacted unless trusted-agent full "
            "data access is enabled."
        ),
        tier="read",
        input_schema=object_schema({
            "limit": {
                "type": "integer",
                "description": "Maximum lines/jobs to return (1-500).",
                "minimum": 1,
                "maximum": 500,
            },
        }),
        handler=tool_activity_get,
    ))
    registry.register(ToolSpec(
        name="jobs_list",
        title="List jobs",
        description="List recent download/return-status jobs with progress and status.",
        tier="read",
        input_schema=object_schema({
            "limit": {
                "type": "integer",
                "description": "Maximum jobs to return (1-50).",
                "minimum": 1,
                "maximum": 50,
            },
        }),
        handler=tool_jobs_list,
    ))
    registry.register(ToolSpec(
        name="jobs_get",
        title="Get job",
        description=(
            "Return one job with progress, per-row status and optionally logs "
            "(redacted unless trusted-agent full data access is enabled). "
            "Use this to monitor a long download started with jobs_start."
        ),
        tier="read",
        input_schema=object_schema({
            "job_id": {"type": "string", "minLength": 1, "maxLength": 120,
                       "description": "Job id returned by jobs_start or jobs_list."},
            "logs": {
                "type": "boolean",
                "description": (
                    "Include recent job log lines (redacted unless full data "
                    "access is enabled)."
                ),
            },
        }, required=["job_id"]),
        handler=tool_jobs_get,
    ))
    registry.register(ToolSpec(
        name="audit_list",
        title="Audit log",
        description="List recent MCP audit entries, newest first, with arguments redacted.",
        tier="read",
        input_schema=object_schema({
            "limit": {
                "type": "integer",
                "description": "Maximum entries to return (1-500).",
                "minimum": 1,
                "maximum": 500,
            },
            "tool": {
                "type": "string",
                "description": "Optional tool/resource name filter.",
                "maxLength": 120,
            },
            "ok": {
                "type": "boolean",
                "description": "Optional filter for successful or failed calls.",
            },
        }),
        handler=tool_audit_list,
    ))

    # -- write tools ---------------------------------------------------------

    registry.register(ToolSpec(
        name="jobs_start",
        title="Start download job",
        description=(
            "Start a background download job for clients, years and document types. "
            "Requires write mode in Settings and confirm: true. Monitor with jobs_get "
            "and stop with jobs_stop. The job runs outside the desktop window."
        ),
        tier="write",
        input_schema=object_schema({
            "client_ids": {
                "type": "array",
                "items": {"type": "string", "minLength": 1},
                "minItems": 1,
                "maxItems": 50,
                "description": "Client ids to download for.",
            },
            "years": {
                "type": "array",
                "items": {"type": "string", "minLength": 1},
                "minItems": 1,
                "maxItems": 20,
                "description": "Year labels, for example 'AY 2025-26'.",
            },
            "doc_types": {
                "type": "array",
                "items": {
                    "type": "string",
                    "enum": [
                        "26as", "request_ais", "ais_tis", "filed_returns",
                        "filed_forms", "challans", "tds_challans",
                        "e_proceedings", "gst_proceedings",
                    ],
                },
                "minItems": 1,
                "maxItems": 10,
                "description": "Document type ids to download.",
            },
        }, required=["client_ids", "years", "doc_types"], confirm=True),
        handler=tool_jobs_start,
    ))
    registry.register(ToolSpec(
        name="jobs_stop",
        title="Stop job",
        description=(
            "Cancel a queued or running job. Safe to repeat on a finished job. "
            "Requires write mode and confirm: true."
        ),
        tier="write",
        input_schema=object_schema({
            "job_id": {"type": "string", "minLength": 1, "maxLength": 120,
                       "description": "Job id to stop."},
        }, required=["job_id"], confirm=True),
        handler=tool_jobs_stop,
    ))
    registry.register(ToolSpec(
        name="drafts_create",
        title="Create draft",
        description=(
            "Save a new drafting document, optionally from a built-in template "
            "(drafting_overview lists template codes). Requires write mode and confirm: true."
        ),
        tier="write",
        input_schema=object_schema({
            "title": {"type": "string", "maxLength": 200,
                      "description": "Draft title."},
            "template_code": {"type": "string", "maxLength": 80,
                              "description": "Template code from drafting_overview."},
            "content": {"type": "string", "maxLength": 500000,
                        "description": "Draft body in markdown. Optional when template_code is given."},
            "case_uid": {"type": "string", "maxLength": 200,
                         "description": "Optional litigation case uid to merge fields from."},
            "matter_id": {"type": "string", "maxLength": 120,
                          "description": "Optional matter id to merge fields from."},
        }, confirm=True),
        handler=tool_drafts_create,
    ))
    registry.register(ToolSpec(
        name="clients_upsert",
        title="Add or update client",
        description=(
            "Create a client when id is omitted, or update the client with the given id. "
            "Omitted fields keep their saved values on update. Credentials are stored "
            "only in the local vault and are never logged. Requires write mode and confirm: true."
        ),
        tier="write",
        input_schema=object_schema({
            "id": {"type": "string", "maxLength": 120,
                   "description": "Existing client id to update. Omit to create."},
            "name": {"type": "string", "maxLength": 200},
            "pan": {"type": "string", "maxLength": 20},
            "dob": {"type": "string", "maxLength": 20,
                    "description": "Date of birth, used only for portal login."},
            "password": {"type": "string", "maxLength": 200,
                         "description": "Income Tax portal password (write-only)."},
            "email": {"type": "string", "maxLength": 200},
            "cc": {"type": "string", "maxLength": 500},
            "group": {"type": "string", "maxLength": 100},
            "gst_username": {"type": "string", "maxLength": 100},
            "gst_password": {"type": "string", "maxLength": 200},
            "tds_username": {"type": "string", "maxLength": 100},
            "tds_password": {"type": "string", "maxLength": 200},
            "traces_username": {"type": "string", "maxLength": 100},
            "traces_password": {"type": "string", "maxLength": 200},
            "enable_income_tax": {"type": "boolean"},
            "enable_gst": {"type": "boolean"},
            "enable_tds": {"type": "boolean"},
        }, confirm=True),
        handler=tool_clients_upsert,
    ))

    # -- destructive tools ---------------------------------------------------

    registry.register(ToolSpec(
        name="clients_delete",
        title="Delete client",
        description=(
            "Delete a client from the vault and move its downloaded files to quarantine. "
            "This is destructive: requires write mode and confirm: true."
        ),
        tier="destructive",
        input_schema=object_schema(
            {"client_id": {**_CLIENT_ID, "description": "Client id to delete."}},
            required=["client_id"],
            confirm=True,
        ),
        handler=tool_clients_delete,
    ))
    registry.register(ToolSpec(
        name="drafts_delete",
        title="Delete draft",
        description=(
            "Permanently delete a saved draft. This is destructive: requires "
            "write mode and confirm: true."
        ),
        tier="destructive",
        input_schema=object_schema(
            {"draft_id": {"type": "string", "minLength": 1, "maxLength": 120,
                          "description": "Draft id to delete."}},
            required=["draft_id"],
            confirm=True,
        ),
        handler=tool_drafts_delete,
    ))


def build_registry(ctx) -> ToolRegistry:
    registry = ToolRegistry(ctx)
    _register_client_tools(registry)
    from .tools_workspaces import register_workspace_tools

    register_workspace_tools(registry)
    return registry


__all__ = [
    "build_registry",
    "clients_resource",
    "jobs_resource",
    "status_payload",
    "safe_file_entries",
]
