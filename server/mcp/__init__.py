# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Local MCP server for AayDocCapio (F-75).

A Qt-free service layer exposing read-first MCP tools, gated writes, an audit
log, a standalone stdio entry point and a localhost Streamable HTTP endpoint.
"""

from .audit import AuditLog, audit_path_for
from .context import (
    DEFAULT_MCP_PORT,
    MCP_CREDENTIALS_KEY,
    MCP_ENABLED_KEY,
    MCP_FULL_DATA_KEY,
    MCP_PORT_KEY,
    MCP_TOKEN_KEY,
    MCP_WRITE_KEY,
    McpContext,
    read_mcp_credentials_enabled,
    read_mcp_full_data_enabled,
    read_mcp_settings,
    read_mcp_write_enabled,
)
from .runtime import McpServerController, McpServerState, client_config
from .server import build_mcp_server, tool_catalogue

__all__ = [
    "AuditLog",
    "DEFAULT_MCP_PORT",
    "MCP_CREDENTIALS_KEY",
    "MCP_ENABLED_KEY",
    "MCP_FULL_DATA_KEY",
    "MCP_PORT_KEY",
    "MCP_TOKEN_KEY",
    "MCP_WRITE_KEY",
    "McpContext",
    "McpServerController",
    "McpServerState",
    "audit_path_for",
    "build_mcp_server",
    "client_config",
    "read_mcp_credentials_enabled",
    "read_mcp_full_data_enabled",
    "read_mcp_settings",
    "read_mcp_write_enabled",
    "tool_catalogue",
]
