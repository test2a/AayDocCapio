# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tool registry, JSON-schema validation, tier gating and auditing (F-75)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable

from .audit import Timer
from .redaction import redact

TIERS = ("read", "write", "destructive")

# Structured error codes returned to MCP clients.
INVALID_ARGUMENTS = "invalid_arguments"
NOT_FOUND = "not_found"
PERMISSION_DENIED = "permission_denied"
CONFIRMATION_REQUIRED = "confirmation_required"
WRITE_MODE_DISABLED = "write_mode_disabled"
CREDENTIALS_DISABLED = "credentials_disabled"
UNAVAILABLE = "unavailable"
INTERNAL_ERROR = "internal_error"


class ToolError(Exception):
    """A structured, user-facing tool error (never a stack trace)."""

    def __init__(self, code: str, message: str, details: Any = None):
        super().__init__(message)
        self.code = str(code or INTERNAL_ERROR)
        self.message = str(message or "The action could not be completed.")
        self.details = details

    def to_dict(self, *, redact_details: bool = True) -> dict[str, Any]:
        out: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.details is not None:
            out["details"] = (
                redact(self.details) if redact_details else self.details
            )
        return out


@dataclass
class ToolSpec:
    name: str
    title: str
    description: str
    tier: str
    input_schema: dict[str, Any]
    handler: Callable[[Any, dict[str, Any]], Any]
    #: Dedicated credential tool (F-76): requires the separate, default-off
    #: ``mcp_allow_credentials`` setting and may return raw credential fields.
    #: Every other tool stays sanitized unless full-data mode is enabled.
    expose_credentials: bool = False

    def annotations(self) -> dict[str, bool]:
        return {
            "readOnlyHint": self.tier == "read",
            "destructiveHint": self.tier == "destructive",
            "idempotentHint": self.tier != "write",
            "openWorldHint": False,
        }


@dataclass
class ToolOutcome:
    payload: dict[str, Any]
    is_error: bool = False


# ---------------------------------------------------------------------------
# JSON schema helpers
# ---------------------------------------------------------------------------

def _type_matches(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "null":
        return value is None
    return True


def validate_value(value: Any, schema: dict[str, Any], path: str = "$") -> list[str]:
    """Validate a JSON value against the small schema subset we publish."""
    errors: list[str] = []
    if not isinstance(schema, dict):
        return errors

    expected = schema.get("type")
    if isinstance(expected, list):
        types = [str(item) for item in expected]
        if not any(_type_matches(value, item) for item in types):
            return [f"{path} must be of type {' or '.join(types)}."]
    elif isinstance(expected, str) and expected:
        if not _type_matches(value, expected):
            return [f"{path} must be of type {expected}."]

    if "enum" in schema and isinstance(schema["enum"], list):
        if value not in schema["enum"]:
            allowed = ", ".join(str(item) for item in schema["enum"])
            errors.append(f"{path} must be one of: {allowed}.")

    if isinstance(value, str):
        if isinstance(schema.get("minLength"), int) and len(value) < schema["minLength"]:
            errors.append(f"{path} is too short.")
        if isinstance(schema.get("maxLength"), int) and len(value) > schema["maxLength"]:
            errors.append(f"{path} is too long.")

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path} must be at least {schema['minimum']}.")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path} must be at most {schema['maximum']}.")

    if isinstance(value, dict):
        properties = schema.get("properties") or {}
        for key in schema.get("required") or []:
            if key not in value:
                errors.append(f"{path}.{key} is required.")
        additional = schema.get("additionalProperties", True)
        for key, item in value.items():
            if key in properties:
                errors.extend(validate_value(item, properties[key], f"{path}.{key}"))
            elif additional is False:
                errors.append(f"{path}.{key} is not allowed.")

    if isinstance(value, list):
        items = schema.get("items")
        if isinstance(items, dict):
            for index, item in enumerate(value):
                errors.extend(validate_value(item, items, f"{path}[{index}]"))
        if isinstance(schema.get("minItems"), int) and len(value) < schema["minItems"]:
            errors.append(f"{path} needs at least {schema['minItems']} item(s).")
        if isinstance(schema.get("maxItems"), int) and len(value) > schema["maxItems"]:
            errors.append(f"{path} has too many items.")

    return errors


def object_schema(
    properties: dict[str, Any] | None = None,
    *,
    required: list[str] | None = None,
    confirm: bool = False,
) -> dict[str, Any]:
    """Build a strict object schema, optionally with the write confirm flag."""
    props = dict(properties or {})
    req = list(required or [])
    if confirm:
        props["confirm"] = {
            "type": "boolean",
            "description": (
                "Must be true to carry out this write action. The user has "
                "to ask for it explicitly."
            ),
        }
    return {
        "type": "object",
        "properties": props,
        "required": req,
        "additionalProperties": False,
    }


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

class ToolRegistry:
    def __init__(self, ctx):
        self.ctx = ctx
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        if spec.tier not in TIERS:
            raise ValueError(f"Unknown tool tier: {spec.tier}")
        if spec.name in self._tools:
            raise ValueError(f"Duplicate tool name: {spec.name}")
        self._tools[spec.name] = spec

    def specs(self) -> list[ToolSpec]:
        return list(self._tools.values())

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def _audit(
        self,
        *,
        tool: str,
        tier: str,
        arguments: Any,
        ok: bool,
        error_code: str = "",
        error_message: str = "",
        duration_ms: int = 0,
        result_summary: str = "",
        client_ids: list[str] | None = None,
    ) -> None:
        try:
            self.ctx.audit.record(
                action="tool_call",
                transport=self.ctx.transport,
                client=self.ctx.client_label or self.ctx.transport,
                tool=tool,
                tier=tier,
                arguments=arguments,
                ok=ok,
                error_code=error_code,
                error_message=error_message,
                duration_ms=duration_ms,
                result_summary=result_summary,
                client_ids=client_ids,
            )
        except Exception:
            pass

    @staticmethod
    def _credential_client_ids(
        arguments: Any, result: Any = None
    ) -> list[str]:
        """Client ids touched by a credential tool call (for audit only)."""
        found: list[str] = []

        def _add(value: Any) -> None:
            text = str(value or "").strip()
            if text and text not in found and len(text) <= 120:
                found.append(text)

        def _walk(value: Any, depth: int = 0) -> None:
            if depth > 4 or not isinstance(value, (dict, list)):
                return
            if isinstance(value, dict):
                for key in ("client_id", "id"):
                    if isinstance(value.get(key), str):
                        _add(value.get(key))
                if isinstance(value.get("client"), dict):
                    _walk(value["client"], depth + 1)
                for key in ("clients", "items", "updated"):
                    if isinstance(value.get(key), list):
                        _walk(value[key], depth + 1)
                return
            for item in value:
                if isinstance(item, dict):
                    _add(item.get("client_id"))
                    _add(item.get("id"))

        _walk(arguments)
        _walk(result)
        return found

    def _run(self, spec: ToolSpec, arguments: dict[str, Any]) -> ToolOutcome:
        timer = Timer()
        tool = spec.name
        tier = spec.tier

        def _fail(error: ToolError) -> ToolOutcome:
            # Credential tools always keep error details redacted (MCP-3).
            error_payload = error.to_dict(
                redact_details=(
                    False
                    if (self.ctx.full_data_enabled
                        and not spec.expose_credentials)
                    else True
                ),
            )
            self._audit(
                tool=tool,
                tier=tier,
                arguments=arguments,
                ok=False,
                error_code=error.code,
                error_message=error.message,
                duration_ms=timer.elapsed_ms(),
                client_ids=(
                    self._credential_client_ids(arguments)
                    if spec.expose_credentials else None
                ),
            )
            return ToolOutcome(
                payload={"ok": False, "tool": tool, "error": error_payload},
                is_error=True,
            )

        if not isinstance(arguments, dict):
            return _fail(ToolError(
                INVALID_ARGUMENTS, "Tool arguments must be a JSON object."))

        # Dedicated credential tools need the separate, default-off opt-in.
        if spec.expose_credentials and not self.ctx.credentials_enabled:
            return _fail(ToolError(
                CREDENTIALS_DISABLED,
                "Credential tools are turned off. Turn on 'Allow credential "
                "tools' in Settings > MCP Server, or start the CLI with "
                "--allow-credentials.",
            ))

        # Gating for write and destructive tools: Settings toggle first.
        if tier in ("write", "destructive") and not self.ctx.write_enabled:
            return _fail(ToolError(
                WRITE_MODE_DISABLED,
                "Write actions are turned off. Turn on 'Allow write actions' "
                "in Settings > MCP Server, or start the CLI with --write.",
            ))

        errors = validate_value(arguments, spec.input_schema)
        if errors:
            return _fail(ToolError(
                INVALID_ARGUMENTS,
                "The arguments are not valid for this tool.",
                details=errors[:20],
            ))

        if tier in ("write", "destructive") and arguments.get("confirm") is not True:
            return _fail(ToolError(
                CONFIRMATION_REQUIRED,
                "This action changes data. Ask the user, then call it again "
                "with confirm: true.",
            ))

        try:
            result = spec.handler(self.ctx, arguments)
        except ToolError as exc:
            return _fail(exc)
        except Exception as exc:  # never leak a stack trace to the client
            try:
                if self.ctx.log:
                    self.ctx.log(
                        f"[MCP] Tool {tool} failed: {type(exc).__name__}")
            except Exception:
                pass
            return _fail(ToolError(
                INTERNAL_ERROR,
                "The tool could not complete because of an unexpected error.",
            ))

        try:
            # Full-data mode is an explicit, default-off trusted-agent setting.
            # Dedicated credential tools are the only narrower exception: they
            # may return raw credential fields while credentials are enabled.
            # The audit log always redacts at its own boundary.
            if spec.expose_credentials and self.ctx.credentials_enabled:
                safe = result
            elif self.ctx.full_data_enabled:
                safe = result
            else:
                safe = redact(result)
            # Ensure the structured payload is always JSON-serialisable.
            json.dumps(safe, ensure_ascii=False, default=str)
        except Exception:
            return _fail(ToolError(
                INTERNAL_ERROR,
                "The tool returned data that could not be serialised.",
            ))

        summary = "ok"
        if isinstance(safe, dict):
            if isinstance(safe.get("count"), int):
                summary = f"ok ({safe['count']})"
            elif isinstance(safe.get("items"), list):
                summary = f"ok ({len(safe['items'])})"
        self._audit(
            tool=tool,
            tier=tier,
            arguments=arguments,
            ok=True,
            duration_ms=timer.elapsed_ms(),
            result_summary=summary,
            client_ids=(
                self._credential_client_ids(arguments, safe)
                if spec.expose_credentials else None
            ),
        )
        return ToolOutcome(payload={"ok": True, "tool": tool, "result": safe})

    def call(self, name: str, arguments: Any = None) -> ToolOutcome:
        spec = self._tools.get(str(name or ""))
        if spec is None:
            timer = Timer()
            message = f"Unknown tool: {name}"
            self._audit(
                tool=str(name or ""),
                tier="",
                arguments=arguments,
                ok=False,
                error_code=NOT_FOUND,
                error_message=message,
                duration_ms=timer.elapsed_ms(),
            )
            return ToolOutcome(
                payload={
                    "ok": False,
                    "tool": str(name or ""),
                    "error": {"code": NOT_FOUND, "message": message},
                },
                is_error=True,
            )
        if arguments is None:
            arguments = {}
        return self._run(spec, arguments)
