# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""AI drafting helper settings and provider client (F-74).

The AI helper is optional and off by default. It connects only to the endpoint
configured in Settings; the API key is stored encrypted in the vault and is
never returned by the web API. This module has no dependency on any specific
vendor SDK: OpenAI-compatible chat completion endpoints and Anthropic's
Messages API are called over HTTPS/HTTP using ``requests``.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

import requests

SETTINGS_KEY = "ai_helper"
MAX_INSTRUCTIONS = 4000

PROVIDERS: list[dict[str, str]] = [
    {
        "id": "openai_compatible",
        "name": "OpenAI-compatible API",
        "default_base_url": "https://api.openai.com/v1",
        "description": (
            "Works with any OpenAI-compatible chat completions endpoint, "
            "including local model servers."
        ),
    },
    {
        "id": "anthropic",
        "name": "Anthropic API",
        "default_base_url": "https://api.anthropic.com/v1",
        "description": "Uses the Anthropic Messages API.",
    },
]
PROVIDER_IDS = tuple(item["id"] for item in PROVIDERS)
DEFAULT_BASE_URLS = {item["id"]: item["default_base_url"] for item in PROVIDERS}


class AIHelperError(Exception):
    """A user-facing error from the configured AI provider."""


def normalise_provider(value: Any) -> str:
    provider = str(value or "").strip().lower()
    if provider not in PROVIDER_IDS:
        raise ValueError("Choose a supported AI provider.")
    return provider


def normalise_base_url(value: Any, provider: str = "openai_compatible") -> str:
    """Validate an http(s) base URL and return it without a trailing slash."""
    text = str(value or "").strip()
    if not text:
        raise ValueError("Enter the AI endpoint base URL.")
    if any(ch.isspace() for ch in text):
        raise ValueError("The AI endpoint base URL cannot contain spaces.")
    parsed = urlparse(text)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Enter a full http:// or https:// AI endpoint URL.")
    if parsed.username or parsed.password:
        raise ValueError("Put credentials in the API key field, not in the URL.")
    base = text.rstrip("/")
    if not base:
        raise ValueError("Enter the AI endpoint base URL.")
    return base


def get_ai_config(ctx) -> dict[str, Any]:
    """Return the saved AI helper configuration with the key decrypted."""
    raw = {}
    try:
        stored = ctx.vault.get_setting(SETTINGS_KEY, {}) or {}
        if isinstance(stored, dict):
            raw = stored
    except Exception:
        raw = {}
    provider = str(raw.get("provider") or "openai_compatible").strip().lower()
    if provider not in PROVIDER_IDS:
        provider = "openai_compatible"
    base_url = str(raw.get("base_url") or "").strip()
    if not base_url:
        base_url = DEFAULT_BASE_URLS[provider]
    encrypted = str(raw.get("api_key_enc") or "")
    api_key = ""
    if encrypted:
        try:
            api_key = ctx.vault.decrypt_password(encrypted) or ""
        except Exception:
            api_key = ""
    return {
        "enabled": bool(raw.get("enabled", False)),
        "provider": provider,
        "base_url": base_url,
        "model": str(raw.get("model") or "").strip(),
        "instructions": str(raw.get("instructions") or "").strip(),
        "api_key": api_key,
        "has_api_key": bool(encrypted),
    }


def is_ready(config: dict[str, Any]) -> bool:
    return bool(
        config.get("enabled")
        and str(config.get("model") or "").strip()
        and str(config.get("base_url") or "").strip()
    )


def public_ai_config(ctx) -> dict[str, Any]:
    """Settings-safe view of the AI helper; never includes the API key."""
    config = get_ai_config(ctx)
    return {
        "enabled": bool(config["enabled"]),
        "provider": config["provider"],
        "base_url": config["base_url"],
        "model": config["model"],
        "instructions": config["instructions"],
        "has_api_key": bool(config["has_api_key"]),
        "ready": is_ready(config),
        "providers": [dict(item) for item in PROVIDERS],
    }


def save_ai_config(
    ctx,
    *,
    enabled: bool,
    provider: str,
    base_url: str,
    model: str,
    instructions: str = "",
    api_key: str | None = None,
    clear_api_key: bool = False,
) -> dict[str, Any]:
    """Persist the AI helper settings, encrypting a supplied API key."""
    existing = {}
    try:
        raw = ctx.vault.get_setting(SETTINGS_KEY, {}) or {}
        if isinstance(raw, dict):
            existing = raw
    except Exception:
        existing = {}
    existing_enc = str(existing.get("api_key_enc") or "")
    if clear_api_key:
        api_key_enc = ""
    elif api_key:
        api_key_enc = ctx.vault.encrypt_password(str(api_key))
    else:
        api_key_enc = existing_enc
    stored = {
        "enabled": bool(enabled),
        "provider": provider,
        "base_url": base_url,
        "model": model,
        "instructions": instructions,
        "api_key_enc": api_key_enc,
    }
    ctx.vault.update_setting(SETTINGS_KEY, stored)
    return stored


def _endpoint_url(config: dict[str, Any]) -> str:
    base = str(config.get("base_url") or "").rstrip("/")
    provider = config.get("provider") or "openai_compatible"
    if provider == "anthropic":
        if base.endswith("/messages"):
            return base
        if base.endswith("/v1"):
            return base + "/messages"
        return base + "/v1/messages"
    if base.endswith("/chat/completions"):
        return base
    return base + "/chat/completions"


def _extract_openai_content(data: Any) -> str:
    try:
        choices = data.get("choices") or []
        message = choices[0].get("message") or {}
        content = message.get("content")
    except Exception:
        return ""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "\n".join(parts).strip()
    return ""


def _extract_anthropic_content(data: Any) -> str:
    blocks = data.get("content") if isinstance(data, dict) else None
    if not isinstance(blocks, list):
        return ""
    parts = []
    for block in blocks:
        if isinstance(block, dict) and block.get("type") == "text":
            text = block.get("text")
            if isinstance(text, str):
                parts.append(text)
    return "\n".join(parts).strip()


def _error_message(status: int) -> str:
    if status in (401, 403):
        return "The AI provider rejected the credentials. Check the API key in Settings."
    if status == 404:
        return "The AI provider could not find that endpoint or model. Check the base URL and model in Settings."
    if status == 429:
        return "The AI provider is busy or rate limited. Try again shortly."
    if 500 <= status < 600:
        return "The AI provider had a server error. Try again shortly."
    return "The AI provider rejected the request. Check the AI helper settings."


def chat_completion(
    config: dict[str, Any],
    messages: list[dict[str, str]],
    *,
    max_tokens: int = 1400,
    timeout: int = 60,
) -> str:
    """Send a chat request to the configured provider and return plain text."""
    if not is_ready(config):
        raise AIHelperError(
            "The AI drafting helper is not configured. Open Settings, then AI helper, "
            "to connect an agent."
        )
    provider = config.get("provider") or "openai_compatible"
    base_url = str(config.get("base_url") or "").strip()
    model = str(config.get("model") or "").strip()
    api_key = str(config.get("api_key") or "").strip()
    try:
        url = _endpoint_url({"provider": provider, "base_url": base_url})
    except Exception:
        raise AIHelperError("The AI endpoint URL is not valid.") from None
    if provider == "anthropic":
        system_parts = [
            item.get("content", "")
            for item in messages
            if item.get("role") == "system" and item.get("content")
        ]
        turns = [
            {
                "role": "assistant" if item.get("role") == "assistant" else "user",
                "content": str(item.get("content") or ""),
            }
            for item in messages
            if item.get("role") in ("user", "assistant")
        ]
        payload: dict[str, Any] = {
            "model": model,
            "max_tokens": int(max_tokens),
            "messages": turns,
        }
        if system_parts:
            payload["system"] = "\n\n".join(system_parts)
        headers = {
            "content-type": "application/json",
            "anthropic-version": "2023-06-01",
        }
        if api_key:
            headers["x-api-key"] = api_key
    else:
        payload = {
            "model": model,
            "messages": messages,
            "max_tokens": int(max_tokens),
        }
        headers = {"content-type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

    try:
        response = requests.post(
            url,
            headers=headers,
            json=payload,
            timeout=timeout,
        )
    except requests.Timeout:
        raise AIHelperError(
            "The AI provider did not respond in time. Try again or use a shorter request."
        ) from None
    except requests.RequestException:
        raise AIHelperError(
            "Could not reach the AI provider. Check the endpoint and network in Settings."
        ) from None

    status = int(getattr(response, "status_code", 0) or 0)
    if status >= 400:
        raise AIHelperError(_error_message(status))
    try:
        data = response.json()
    except Exception:
        raise AIHelperError("The AI provider returned a response that could not be read.") from None
    text = (
        _extract_anthropic_content(data)
        if provider == "anthropic"
        else _extract_openai_content(data)
    )
    if not text:
        raise AIHelperError("The AI provider returned an empty response. Try again.")
    return text


def test_connection(config: dict[str, Any]) -> str:
    """Send a tiny prompt to confirm the configured agent responds."""
    reply = chat_completion(
        {**config, "enabled": True},
        [
            {
                "role": "system",
                "content": "You are a connection check. Reply with OK.",
            },
            {"role": "user", "content": "Reply with OK."},
        ],
        max_tokens=16,
        timeout=30,
    )
    return reply
