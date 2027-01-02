# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Low-level MCP server wiring tools and resources for AayDocCapio (F-75).

Only the Python MCP SDK is used here; no Qt imports and no portal/browser
automation live in this module.
"""

from __future__ import annotations

import json
from typing import Any

from mcp import types
from mcp.server.lowlevel.server import ReadResourceContents, Server

from .registry import ToolRegistry, ToolSpec
from .redaction import redact

SERVER_NAME = "AayDocCapio"

RESOURCE_URIS = (
    (
        "aaydoc://capabilities",
        "AayDocCapio capabilities",
        "Server version, write-mode and full-data state and the available "
        "tools with tiers.",
    ),
    (
        "aaydoc://clients",
        "Client list",
        "Client records stored in the local vault (masked unless trusted-agent "
        "full data access is enabled).",
    ),
    (
        "aaydoc://jobs",
        "Download jobs",
        "Recent download and return-status jobs with progress and status.",
    ),
    (
        "aaydoc://status",
        "Server status",
        "MCP server transport, version, write mode, full-data mode and "
        "running state.",
    ),
)

INSTRUCTIONS = (
    "Local AayDocCapio MCP server. Read-only tools are always available and "
    "return masked personal identifiers by default. When the user enables "
    "trusted-agent full data access in Settings > MCP Server (or starts the "
    "CLI with --full-data), tool results return raw data without sanitization. "
    "Write and destructive tools need write mode turned on in Settings > MCP "
    "Server and must be called with confirm: true after the user has agreed. "
    "Stored portal passwords are returned only by the dedicated credentials_get, "
    "credentials_wrong_list and credentials_upsert tools, and only while the "
    "separate 'Allow credential tools' setting is explicitly enabled; every "
    "other tool stays sanitized unless full data access is on. Error details "
    "and the audit log never contain passwords. Errors are returned as "
    "structured JSON with an error code. Long downloads run as jobs that can "
    "be monitored with jobs_get and stopped with jobs_stop."
)


def _json_text(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, default=str)


def _jsonrpc_tool(spec: ToolSpec) -> types.Tool:
    annotations = spec.annotations()
    return types.Tool(
        name=spec.name,
        title=spec.title,
        description=spec.description,
        inputSchema=spec.input_schema,
        annotations=types.ToolAnnotations(
            title=spec.title,
            readOnlyHint=bool(annotations["readOnlyHint"]),
            destructiveHint=bool(annotations["destructiveHint"]),
            idempotentHint=bool(annotations["idempotentHint"]),
            openWorldHint=bool(annotations["openWorldHint"]),
        ),
    )


def _error_result(payload: dict[str, Any]) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=_json_text(payload))],
        structuredContent=payload,
        isError=True,
    )


def build_mcp_server(ctx) -> Server:
    """Create a low-level MCP Server bound to ``ctx``."""
    from .tools_clients import build_registry, clients_resource, jobs_resource, status_payload

    registry = build_registry(ctx)
    server: Server = Server(SERVER_NAME, version=ctx.version, instructions=INSTRUCTIONS)

    @server.list_tools()
    async def _list_tools(_request=None) -> types.ListToolsResult:
        return types.ListToolsResult(
            tools=[_jsonrpc_tool(spec) for spec in registry.specs()]
        )

    @server.call_tool(validate_input=False)
    async def _call_tool(name: str, arguments: dict[str, Any] | None):
        outcome = registry.call(name, arguments if arguments is not None else {})
        payload = outcome.payload
        if outcome.is_error:
            return _error_result(payload)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=_json_text(payload))],
            structuredContent=payload,
            isError=False,
        )

    @server.list_resources()
    async def _list_resources(_request=None) -> types.ListResourcesResult:
        return types.ListResourcesResult(
            resources=[
                types.Resource(
                    uri=uri,
                    name=title,
                    title=title,
                    description=description,
                    mimeType="application/json",
                )
                for uri, title, description in RESOURCE_URIS
            ]
        )

    @server.read_resource()
    async def _read_resource(uri) -> list[ReadResourceContents]:
        from .audit import Timer

        timer = Timer()
        uri_text = str(uri)
        known = {item[0] for item in RESOURCE_URIS}
        try:
            if uri_text == "aaydoc://capabilities":
                payload = {
                    "server": SERVER_NAME,
                    "version": ctx.version,
                    "write_actions_enabled": bool(ctx.write_enabled),
                    "full_data_enabled": bool(ctx.full_data_enabled),
                    "credentials_enabled": bool(ctx.credentials_enabled),
                    "tools": [
                        {
                            "name": spec.name,
                            "title": spec.title,
                            "tier": spec.tier,
                            "description": spec.description,
                        }
                        for spec in registry.specs()
                    ],
                }
            elif uri_text == "aaydoc://clients":
                payload = clients_resource(ctx)
            elif uri_text == "aaydoc://jobs":
                payload = jobs_resource(ctx)
            elif uri_text == "aaydoc://status":
                payload = status_payload(ctx)
            else:
                raise ValueError(f"Unknown resource: {uri_text}")
        except Exception as exc:
            try:
                ctx.audit.record(
                    action="resource_read",
                    transport=ctx.transport,
                    client=getattr(ctx, "client_label", "") or ctx.transport,
                    tool=uri_text,
                    tier="read",
                    ok=False,
                    error_code="not_found" if uri_text not in known else "internal_error",
                    error_message=str(exc) if uri_text not in known else "The resource could not be read.",
                    duration_ms=timer.elapsed_ms(),
                )
            except Exception:
                pass
            raise ValueError(f"Unknown resource: {uri_text}") from None

        safe = payload if ctx.full_data_enabled else redact(payload)
        try:
            ctx.audit.record(
                action="resource_read",
                transport=ctx.transport,
                client=getattr(ctx, "client_label", "") or ctx.transport,
                tool=uri_text,
                tier="read",
                ok=True,
                duration_ms=timer.elapsed_ms(),
                result_summary="ok",
            )
        except Exception:
            pass
        return [ReadResourceContents(content=_json_text(safe), mime_type="application/json")]

    # Expose the registry for callers that need the catalogue without a session.
    setattr(server, "_aaydoc_registry", registry)
    return server


def tool_catalogue(ctx) -> list[ToolSpec]:
    """Return tool specs for docs/tests without starting a transport."""
    from .tools_clients import build_registry

    return build_registry(ctx).specs()
