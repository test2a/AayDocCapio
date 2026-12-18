"""Qt-free AI provider abstraction for the Drafting workspace (F-131 Phase 0).

Plain HTTP through :mod:`requests` (no vendor SDK). Supports:

* ``ollama`` - native ``/api/chat`` (NDJSON streaming) or its OpenAI-compatible
  ``/v1/chat/completions`` endpoint when ``base_url`` ends in ``/v1`` or
  ``api_mode="openai"``.
* ``openai`` / ``deepseek`` / ``openai_compatible`` / ``custom`` -
  ``/v1/chat/completions`` (SSE streaming).
* ``anthropic`` - Messages API ``/v1/messages`` (SSE streaming).
* ``google`` - Gemini ``generateContent`` / ``streamGenerateContent?alt=sse``
  (SSE streaming).

Security and secrets
--------------------
``ProviderProfile.api_key`` is held in memory only for the duration of a call
and is excluded from ``repr()``/comparison. It is never logged, never put in a
URL (Gemini uses the ``x-goog-api-key`` header instead of ``?key=``), and is
redacted from every error message. Callers should persist keys only through the
encrypted vault (``vault.py``); ``core`` stays pure and does not import the
vault. Helpers :func:`profile_to_vault_dict` and
:func:`profile_from_vault_dict` accept caller-supplied ``encrypt``/``decrypt``
callables (for example wrappers around the vault's Fernet cipher) so plaintext
keys never hit the settings JSON. ``profile_to_public_dict`` returns a
sanitised UI dictionary with ``has_api_key`` instead of the key.

Offline mode
------------
``offline=True`` (runtime) or ``profile.offline`` hard-refuses calls to remote
endpoints *before* any HTTP transport is created or invoked. Loopback providers
(``localhost`` / ``127.0.0.0/8`` / ``::1``, e.g. local Ollama) remain usable in
offline mode. A refused call raises :class:`OfflineModeError` (a structured
:class:`ProviderError` with ``code="offline_refused"``).
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field, fields, replace
from typing import Any, Callable, Iterable, Iterator, Mapping, Optional, Sequence
from urllib.parse import quote as urlquote
from urllib.parse import urlparse

import requests

PROVIDER_KINDS = (
    "ollama",
    "openai_compatible",
    "openai",
    "anthropic",
    "google",
    "deepseek",
    "custom",
)

_DEFAULT_BASE_URLS = {
    "ollama": "http://127.0.0.1:11434",
    "openai": "https://api.openai.com/v1",
    "deepseek": "https://api.deepseek.com/v1",
    "anthropic": "https://api.anthropic.com",
    "google": "https://generativelanguage.googleapis.com",
    "openai_compatible": "",
    "custom": "",
}

TRANSIENT_STATUSES = frozenset({408, 425, 429, 500, 502, 503, 504})
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "0.0.0.0"})


def redact_secret_text(text: Any, secrets: Iterable[Optional[str]] = ()) -> str:
    """Return *text* with known secrets and common credential patterns redacted."""
    value = "" if text is None else str(text)
    for secret in secrets:
        if not secret:
            continue
        secret_str = str(secret)
        if secret_str and secret_str in value:
            value = value.replace(secret_str, "[REDACTED]")
        encoded = urlquote(secret_str, safe="")
        if encoded != secret_str and encoded in value:
            value = value.replace(encoded, "[REDACTED]")
    value = re.sub(
        r"(?i)(authorization\s*[:=]\s*bearer\s+)[^\s,;]+",
        r"\1[REDACTED]",
        value,
    )
    value = re.sub(
        r"(?i)(x-api-key\s*[:=]\s*)[^\s,;]+",
        r"\1[REDACTED]",
        value,
    )
    value = re.sub(
        r"(?i)([?&](?:key|api_key|apikey)=)[^&\s]+",
        r"\1[REDACTED]",
        value,
    )
    return value


class ProviderError(RuntimeError):
    """Structured provider failure with no secret material in its message."""

    def __init__(
        self,
        message: Any,
        *,
        code: str = "provider_error",
        status: Optional[int] = None,
        provider_id: str = "",
        kind: str = "",
        model: str = "",
        transient: bool = False,
        secrets: Iterable[Optional[str]] = (),
    ) -> None:
        self.message = redact_secret_text(message, secrets)
        super().__init__(self.message)
        self.code = code
        self.status = status
        self.provider_id = provider_id
        self.kind = kind
        self.model = model
        self.transient = bool(transient)

    def to_dict(self) -> dict:
        return {
            "code": self.code,
            "message": self.message,
            "status": self.status,
            "provider_id": self.provider_id,
            "kind": self.kind,
            "model": self.model,
            "transient": self.transient,
        }


class OfflineModeError(ProviderError):
    """Raised before any HTTP request when offline mode blocks a remote call."""

    def __init__(
        self,
        message: str = "Offline mode is enabled; remote provider calls are disabled.",
        **kwargs: Any,
    ) -> None:
        kwargs.setdefault("code", "offline_refused")
        kwargs.setdefault("transient", False)
        super().__init__(message, **kwargs)


@dataclass
class ProviderProfile:
    """One provider configuration. ``api_key`` is never shown in repr()."""

    id: str = ""
    name: str = ""
    kind: str = "ollama"
    base_url: str = ""
    model: str = ""
    api_key: Optional[str] = field(default=None, repr=False, compare=False)
    context_limit: int = 8192
    output_limit: int = 2048
    temperature: float = 0.0
    timeout: float = 60.0
    retries: int = 2
    stream: bool = False
    fallback_model: Optional[str] = None
    offline: bool = False
    retry_backoff: float = 0.2
    input_cost_per_million: Optional[float] = None
    output_cost_per_million: Optional[float] = None
    currency: str = "USD"
    api_mode: Optional[str] = None
    anthropic_version: str = "2023-06-01"
    extra_headers: dict = field(default_factory=dict, repr=False)
    extra_body: dict = field(default_factory=dict, repr=False)
    capabilities: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.kind = str(self.kind or "").strip().lower()
        if self.kind == "gemini":
            self.kind = "google"
        if self.kind not in PROVIDER_KINDS:
            raise ValueError(
                f"Unknown provider kind {self.kind!r}; expected one of {', '.join(PROVIDER_KINDS)}"
            )
        if self.base_url is None:
            self.base_url = ""
        self.base_url = str(self.base_url).strip().rstrip("/")
        if self.api_key is not None:
            self.api_key = str(self.api_key).strip() or None
        if not self.id:
            self.id = f"{self.kind}:{self.model or 'default'}"
        if not self.name:
            self.name = self.id
        if self.api_mode is not None:
            self.api_mode = str(self.api_mode).strip().lower() or None
            if self.api_mode not in ("native", "openai"):
                raise ValueError("api_mode must be 'native', 'openai' or None")


@dataclass
class PreparedRequest:
    """Request ready to send. ``headers`` is excluded from repr to protect keys."""

    url: str
    headers: dict = field(repr=False)
    body: dict
    family: str

    def redacted_headers(self) -> dict:
        out = {}
        for key, value in self.headers.items():
            if str(key).lower() in ("authorization", "x-api-key", "x-goog-api-key"):
                out[key] = "[REDACTED]"
            else:
                out[key] = value
        return out


@dataclass
class ChatResponse:
    """Normalised chat result across provider families."""

    text: str
    model: str = ""
    provider_id: str = ""
    kind: str = ""
    usage: dict = field(default_factory=dict)
    raw_usage: dict = field(default_factory=dict)
    finish_reason: Optional[str] = None
    streamed: bool = False
    fallback_used: bool = False
    requested_model: str = ""
    cost_estimate: Optional[float] = None
    currency: str = "USD"
    latency_ms: float = 0.0


@dataclass
class ConnectionTestResult:
    ok: bool
    model: str = ""
    provider_id: str = ""
    kind: str = ""
    latency_ms: float = 0.0
    error: Optional[str] = None
    offline_refused: bool = False

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "model": self.model,
            "provider_id": self.provider_id,
            "kind": self.kind,
            "latency_ms": self.latency_ms,
            "error": self.error,
            "offline_refused": self.offline_refused,
        }


def _base_for(profile: ProviderProfile) -> str:
    base = (profile.base_url or _DEFAULT_BASE_URLS.get(profile.kind, "") or "").strip()
    if base and "://" not in base:
        base = "http://" + base
    return base.rstrip("/")


def is_local_profile(profile: ProviderProfile) -> bool:
    """True when the profile points at a loopback/local endpoint."""
    base = _base_for(profile)
    if not base:
        return False
    try:
        host = (urlparse(base).hostname or "").lower()
    except ValueError:
        return False
    return host in _LOCAL_HOSTS or host.startswith("127.")


def _family_for(profile: ProviderProfile) -> str:
    if profile.kind == "ollama":
        mode = profile.api_mode
        if mode == "openai" or (mode is None and _base_for(profile).rstrip("/").endswith("/v1")):
            return "openai"
        return "ollama"
    if profile.kind in ("openai", "deepseek", "openai_compatible", "custom"):
        return "openai"
    if profile.kind == "anthropic":
        return "anthropic"
    if profile.kind == "google":
        return "google"
    raise ProviderError(f"Unsupported provider kind {profile.kind!r}", code="configuration_error")


def _openai_url(base: str) -> str:
    if base.endswith("/chat/completions"):
        return base
    if base.endswith("/v1"):
        return base + "/chat/completions"
    return base + "/v1/chat/completions"


def _ollama_url(base: str) -> str:
    if base.endswith("/api/chat"):
        return base
    if base.endswith("/api"):
        return base + "/chat"
    return base + "/api/chat"


def _anthropic_url(base: str) -> str:
    if base.endswith("/v1/messages"):
        return base
    if base.endswith("/v1"):
        return base + "/messages"
    return base + "/v1/messages"


def _google_url(base: str, model: str, stream: bool) -> str:
    model_path = model[7:] if model.startswith("models/") else model
    quoted = urlquote(model_path, safe="")
    if base.endswith("/v1beta") or base.endswith("/v1"):
        root = base
    else:
        root = base + "/v1beta"
    if stream:
        return f"{root}/models/{quoted}:streamGenerateContent?alt=sse"
    return f"{root}/models/{quoted}:generateContent"


def _normalise_messages(messages: Sequence[Mapping[str, Any]]) -> list[dict]:
    if not messages:
        raise ValueError("messages must not be empty")
    out: list[dict] = []
    for index, message in enumerate(messages):
        if not isinstance(message, Mapping):
            raise ValueError(f"message {index} must be a mapping")
        role = str(message.get("role", "user") or "user").strip().lower()
        if role == "developer":
            role = "system"
        if role not in ("system", "user", "assistant"):
            raise ValueError(f"unsupported message role {role!r}")
        content = message.get("content", "")
        if isinstance(content, (list, tuple)):
            parts: list[str] = []
            for part in content:
                if isinstance(part, Mapping):
                    parts.append(str(part.get("text", "")))
                else:
                    parts.append(str(part))
            content = "".join(parts)
        elif content is None:
            content = ""
        else:
            content = str(content)
        out.append({"role": role, "content": content})
    return out


def prepare_request(
    profile: ProviderProfile,
    messages: Sequence[Mapping[str, Any]],
    *,
    stream: Optional[bool] = None,
) -> PreparedRequest:
    """Build the URL, headers and JSON body for *profile* without sending it."""
    if not isinstance(profile, ProviderProfile):
        raise TypeError("profile must be a ProviderProfile")
    model = str(profile.model or "").strip()
    if not model:
        raise ProviderError(
            "No model configured for this provider profile.",
            code="configuration_error",
            provider_id=profile.id,
            kind=profile.kind,
            model=model,
            secrets=[profile.api_key],
        )
    base = _base_for(profile)
    if not base:
        raise ProviderError(
            f"base_url is required for provider kind {profile.kind!r}.",
            code="configuration_error",
            provider_id=profile.id,
            kind=profile.kind,
            model=model,
            secrets=[profile.api_key],
        )
    family = _family_for(profile)
    use_stream = bool(profile.stream if stream is None else stream)
    norm_messages = _normalise_messages(messages)

    headers: dict[str, str] = {
        "Content-Type": "application/json",
        "Accept": "text/event-stream" if use_stream else "application/json",
    }
    key = profile.api_key

    if family == "openai":
        url = _openai_url(base)
        if key:
            headers["Authorization"] = f"Bearer {key}"
        body: dict[str, Any] = {
            "model": model,
            "messages": norm_messages,
            "temperature": float(profile.temperature),
            "stream": use_stream,
        }
        if profile.output_limit and int(profile.output_limit) > 0:
            body["max_tokens"] = int(profile.output_limit)
    elif family == "ollama":
        url = _ollama_url(base)
        if key:
            headers["Authorization"] = f"Bearer {key}"
        options: dict[str, Any] = {"temperature": float(profile.temperature)}
        if profile.output_limit and int(profile.output_limit) > 0:
            options["num_predict"] = int(profile.output_limit)
        body = {
            "model": model,
            "messages": norm_messages,
            "stream": use_stream,
            "options": options,
        }
    elif family == "anthropic":
        url = _anthropic_url(base)
        if key:
            headers["x-api-key"] = key
        headers["anthropic-version"] = profile.anthropic_version or "2023-06-01"
        system_parts = [m["content"] for m in norm_messages if m["role"] == "system"]
        chat_messages = [
            {"role": m["role"], "content": m["content"]}
            for m in norm_messages
            if m["role"] in ("user", "assistant")
        ]
        if not chat_messages:
            raise ValueError("Anthropic requests require at least one user or assistant message")
        body = {
            "model": model,
            "max_tokens": int(profile.output_limit) if profile.output_limit else 1024,
            "temperature": float(profile.temperature),
            "messages": chat_messages,
            "stream": use_stream,
        }
        if system_parts:
            body["system"] = "\n\n".join(system_parts)
    elif family == "google":
        url = _google_url(base, model, use_stream)
        if key:
            headers["x-goog-api-key"] = key
        system_parts = [m["content"] for m in norm_messages if m["role"] == "system"]
        contents: list[dict] = []
        for m in norm_messages:
            if m["role"] == "system":
                continue
            gemini_role = "model" if m["role"] == "assistant" else "user"
            contents.append({"role": gemini_role, "parts": [{"text": m["content"]}]})
        if not contents:
            raise ValueError("Gemini requests require at least one user or assistant message")
        gen_config: dict[str, Any] = {"temperature": float(profile.temperature)}
        if profile.output_limit and int(profile.output_limit) > 0:
            gen_config["maxOutputTokens"] = int(profile.output_limit)
        body = {"contents": contents, "generationConfig": gen_config}
        if system_parts:
            body["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
    else:  # pragma: no cover - guarded by _family_for
        raise ProviderError(f"Unsupported provider family {family!r}", code="configuration_error")

    if profile.extra_headers:
        for header_name, header_value in profile.extra_headers.items():
            headers[str(header_name)] = str(header_value)
    if profile.extra_body:
        body.update(profile.extra_body)

    return PreparedRequest(url=url, headers=headers, body=body, family=family)


def _empty_usage() -> dict:
    return {"prompt_tokens": None, "completion_tokens": None, "total_tokens": None}


def _as_int(value: Any) -> Optional[int]:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _finalize_usage(usage: Mapping[str, Any]) -> dict:
    out = _empty_usage()
    for key in out:
        out[key] = _as_int(usage.get(key))
    if out["total_tokens"] is None and out["prompt_tokens"] is not None and out["completion_tokens"] is not None:
        out["total_tokens"] = out["prompt_tokens"] + out["completion_tokens"]
    return out


def _merge_usage(target: dict, update: Mapping[str, Any]) -> None:
    explicit_total = _as_int(update.get("total_tokens"))
    for key in ("prompt_tokens", "completion_tokens"):
        value = _as_int(update.get(key))
        if value is not None:
            target[key] = value
    if explicit_total is not None:
        target["total_tokens"] = explicit_total
    elif target.get("prompt_tokens") is not None and target.get("completion_tokens") is not None:
        target["total_tokens"] = target["prompt_tokens"] + target["completion_tokens"]


def _openai_usage(raw: Any) -> dict:
    if not isinstance(raw, Mapping):
        return _empty_usage()
    return _finalize_usage(
        {
            "prompt_tokens": raw.get("prompt_tokens", raw.get("input_tokens")),
            "completion_tokens": raw.get("completion_tokens", raw.get("output_tokens")),
            "total_tokens": raw.get("total_tokens"),
        }
    )


def _anthropic_usage(raw: Any) -> dict:
    if not isinstance(raw, Mapping):
        return _empty_usage()
    return _finalize_usage(
        {
            "prompt_tokens": raw.get("input_tokens"),
            "completion_tokens": raw.get("output_tokens"),
            "total_tokens": raw.get("total_tokens"),
        }
    )


def _ollama_usage(obj: Mapping[str, Any]) -> dict:
    return _finalize_usage(
        {
            "prompt_tokens": obj.get("prompt_eval_count"),
            "completion_tokens": obj.get("eval_count"),
            "total_tokens": obj.get("total_tokens"),
        }
    )


def _google_usage(raw: Any) -> dict:
    if not isinstance(raw, Mapping):
        return _empty_usage()
    return _finalize_usage(
        {
            "prompt_tokens": raw.get("promptTokenCount"),
            "completion_tokens": raw.get("candidatesTokenCount"),
            "total_tokens": raw.get("totalTokenCount"),
        }
    )


def _content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, (list, tuple)):
        parts: list[str] = []
        for block in content:
            if isinstance(block, Mapping):
                if block.get("type") in (None, "text", "output_text", "input_text"):
                    parts.append(str(block.get("text", "")))
            else:
                parts.append(str(block))
        return "".join(parts)
    if content is None:
        return ""
    return str(content)


def _error_from_payload(obj: Mapping[str, Any], profile: ProviderProfile) -> Optional[ProviderError]:
    err = obj.get("error")
    if not err:
        return None
    if isinstance(err, Mapping):
        detail = err.get("message") or err.get("detail") or json.dumps(err)
    else:
        detail = str(err)
    return ProviderError(
        f"Provider reported an error: {detail}",
        code="provider_response_error",
        provider_id=profile.id,
        kind=profile.kind,
        model=profile.model,
        secrets=[profile.api_key],
    )


def _parse_openai_payload(obj: Mapping[str, Any], profile: ProviderProfile) -> dict:
    choices = obj.get("choices") or []
    text = ""
    finish = None
    if choices and isinstance(choices[0], Mapping):
        choice = choices[0]
        message = choice.get("message") or {}
        if isinstance(message, Mapping) and message.get("content") is not None:
            text = _content_text(message.get("content"))
        elif choice.get("text") is not None:
            text = _content_text(choice.get("text"))
        finish = choice.get("finish_reason")
    usage_raw = obj.get("usage") if isinstance(obj.get("usage"), Mapping) else {}
    return {
        "text": text,
        "model": str(obj.get("model") or profile.model),
        "usage": _openai_usage(usage_raw),
        "raw_usage": dict(usage_raw),
        "finish_reason": finish,
    }


def _parse_ollama_payload(obj: Mapping[str, Any], profile: ProviderProfile) -> dict:
    message = obj.get("message") if isinstance(obj.get("message"), Mapping) else {}
    text = _content_text(message.get("content", obj.get("response", "")))
    usage_raw = {
        k: obj[k]
        for k in ("prompt_eval_count", "eval_count", "total_tokens")
        if k in obj
    }
    finish = obj.get("done_reason") or ("stop" if obj.get("done") else None)
    return {
        "text": text,
        "model": str(obj.get("model") or profile.model),
        "usage": _ollama_usage(obj),
        "raw_usage": usage_raw,
        "finish_reason": finish,
    }


def _parse_anthropic_payload(obj: Mapping[str, Any], profile: ProviderProfile) -> dict:
    blocks = obj.get("content") or []
    parts: list[str] = []
    if isinstance(blocks, list):
        for block in blocks:
            if isinstance(block, Mapping) and block.get("type") in (None, "text"):
                parts.append(str(block.get("text", "")))
    usage_raw = obj.get("usage") if isinstance(obj.get("usage"), Mapping) else {}
    return {
        "text": "".join(parts),
        "model": str(obj.get("model") or profile.model),
        "usage": _anthropic_usage(usage_raw),
        "raw_usage": dict(usage_raw),
        "finish_reason": obj.get("stop_reason"),
    }


def _parse_google_payload(obj: Mapping[str, Any], profile: ProviderProfile) -> dict:
    candidates = obj.get("candidates") or []
    parts: list[str] = []
    finish = None
    if isinstance(candidates, list) and candidates and isinstance(candidates[0], Mapping):
        candidate = candidates[0]
        content = candidate.get("content") or {}
        if isinstance(content, Mapping):
            for part in content.get("parts") or []:
                if isinstance(part, Mapping) and part.get("text") is not None:
                    parts.append(str(part.get("text")))
        finish = candidate.get("finishReason")
    usage_raw = obj.get("usageMetadata") if isinstance(obj.get("usageMetadata"), Mapping) else {}
    return {
        "text": "".join(parts),
        "model": str(obj.get("modelVersion") or profile.model),
        "usage": _google_usage(usage_raw),
        "raw_usage": dict(usage_raw),
        "finish_reason": finish,
    }


def _parse_non_stream_response(
    profile: ProviderProfile,
    family: str,
    obj: Any,
    started: float,
) -> ChatResponse:
    if not isinstance(obj, Mapping):
        raise ProviderError(
            "Provider returned a non-object JSON response.",
            code="response_parse_error",
            provider_id=profile.id,
            kind=profile.kind,
            model=profile.model,
            secrets=[profile.api_key],
        )
    err = _error_from_payload(obj, profile)
    if err is not None:
        raise err
    if family == "openai":
        parsed = _parse_openai_payload(obj, profile)
    elif family == "ollama":
        parsed = _parse_ollama_payload(obj, profile)
    elif family == "anthropic":
        parsed = _parse_anthropic_payload(obj, profile)
    elif family == "google":
        parsed = _parse_google_payload(obj, profile)
    else:  # pragma: no cover
        raise ProviderError(f"Unsupported provider family {family!r}", code="configuration_error")
    latency_ms = round((time.monotonic() - started) * 1000.0, 3)
    return ChatResponse(
        text=parsed["text"],
        model=parsed["model"] or profile.model,
        provider_id=profile.id,
        kind=profile.kind,
        usage=parsed["usage"],
        raw_usage=parsed["raw_usage"],
        finish_reason=parsed["finish_reason"],
        streamed=False,
        requested_model=profile.model,
        latency_ms=latency_ms,
    )


@dataclass
class _Delta:
    text: str = ""
    model: str = ""
    usage: dict = field(default_factory=dict)
    raw_usage: Optional[dict] = None
    finish_reason: Optional[str] = None


def _extract_stream_delta(profile: ProviderProfile, family: str, obj: Mapping[str, Any]) -> _Delta:
    err = _error_from_payload(obj, profile)
    if err is not None:
        raise err
    if family == "openai":
        choices = obj.get("choices") or []
        text = ""
        finish = None
        if choices and isinstance(choices[0], Mapping):
            choice = choices[0]
            delta = choice.get("delta") if isinstance(choice.get("delta"), Mapping) else {}
            message = choice.get("message") if isinstance(choice.get("message"), Mapping) else {}
            text = (
                _content_text(delta.get("content"))
                or _content_text(message.get("content"))
                or _content_text(choice.get("text"))
            )
            finish = choice.get("finish_reason")
        usage_raw = obj.get("usage") if isinstance(obj.get("usage"), Mapping) else None
        return _Delta(
            text=text,
            model=str(obj.get("model") or ""),
            usage=_openai_usage(usage_raw) if usage_raw else {},
            raw_usage=dict(usage_raw) if usage_raw else None,
            finish_reason=finish,
        )
    if family == "ollama":
        message = obj.get("message") if isinstance(obj.get("message"), Mapping) else {}
        text = _content_text(message.get("content", obj.get("response", "")))
        usage_raw = {
            k: obj[k]
            for k in ("prompt_eval_count", "eval_count", "total_tokens")
            if k in obj
        }
        finish = obj.get("done_reason") or ("stop" if obj.get("done") else None)
        return _Delta(
            text=text,
            model=str(obj.get("model") or ""),
            usage=_ollama_usage(obj) if usage_raw else {},
            raw_usage=usage_raw or None,
            finish_reason=finish,
        )
    if family == "anthropic":
        typ = obj.get("type")
        if typ == "error":
            detail_obj = obj.get("error") if isinstance(obj.get("error"), Mapping) else {}
            detail = detail_obj.get("message") or detail_obj.get("type") or json.dumps(obj)
            raise ProviderError(
                f"Provider stream error: {detail}",
                code="provider_stream_error",
                provider_id=profile.id,
                kind=profile.kind,
                model=profile.model,
                secrets=[profile.api_key],
            )
        text = ""
        usage: dict = {}
        raw_usage: Optional[dict] = None
        model = ""
        finish = None
        if typ == "message_start":
            message = obj.get("message") if isinstance(obj.get("message"), Mapping) else {}
            model = str(message.get("model") or "")
            if isinstance(message.get("usage"), Mapping):
                raw_usage = dict(message["usage"])
                usage = _anthropic_usage(raw_usage)
        elif typ == "content_block_start":
            block = obj.get("content_block") if isinstance(obj.get("content_block"), Mapping) else {}
            if block.get("type") in (None, "text"):
                text = str(block.get("text", ""))
        elif typ == "content_block_delta":
            delta = obj.get("delta") if isinstance(obj.get("delta"), Mapping) else {}
            if delta.get("type") in (None, "text_delta"):
                text = str(delta.get("text", ""))
        elif typ == "message_delta":
            delta = obj.get("delta") if isinstance(obj.get("delta"), Mapping) else {}
            finish = delta.get("stop_reason")
            if isinstance(obj.get("usage"), Mapping):
                raw_usage = dict(obj["usage"])
                usage = _anthropic_usage(raw_usage)
        elif "content" in obj and isinstance(obj.get("content"), list):
            # Graceful fallback if a server ignores stream=true.
            blocks = obj["content"]
            text = "".join(
                str(b.get("text", ""))
                for b in blocks
                if isinstance(b, Mapping) and b.get("type") in (None, "text")
            )
            if isinstance(obj.get("usage"), Mapping):
                raw_usage = dict(obj["usage"])
                usage = _anthropic_usage(raw_usage)
            model = str(obj.get("model") or "")
            finish = obj.get("stop_reason")
        return _Delta(
            text=text,
            model=model,
            usage=usage,
            raw_usage=raw_usage,
            finish_reason=finish,
        )
    if family == "google":
        candidates = obj.get("candidates") or []
        parts: list[str] = []
        finish = None
        if isinstance(candidates, list) and candidates and isinstance(candidates[0], Mapping):
            candidate = candidates[0]
            content = candidate.get("content") or {}
            if isinstance(content, Mapping):
                for part in content.get("parts") or []:
                    if isinstance(part, Mapping) and part.get("text") is not None:
                        parts.append(str(part.get("text")))
            finish = candidate.get("finishReason")
        usage_raw = obj.get("usageMetadata") if isinstance(obj.get("usageMetadata"), Mapping) else None
        return _Delta(
            text="".join(parts),
            model=str(obj.get("modelVersion") or ""),
            usage=_google_usage(usage_raw) if usage_raw else {},
            raw_usage=dict(usage_raw) if usage_raw else None,
            finish_reason=finish,
        )
    raise ProviderError(f"Unsupported provider family {family!r}", code="configuration_error")


def _iter_lines(resp: Any) -> Iterator[Any]:
    if hasattr(resp, "iter_lines"):
        try:
            iterator = resp.iter_lines(decode_unicode=True)
        except TypeError:
            iterator = resp.iter_lines()
        for line in iterator:
            yield line
        return
    if hasattr(resp, "iter_content"):
        buffer = b""
        for chunk in resp.iter_content(chunk_size=None):
            if chunk is None:
                continue
            if isinstance(chunk, bytes):
                buffer += chunk
            else:
                buffer += str(chunk).encode("utf-8")
            while b"\n" in buffer:
                raw_line, buffer = buffer.split(b"\n", 1)
                yield raw_line.decode("utf-8", errors="replace")
        if buffer:
            yield buffer.decode("utf-8", errors="replace")
        return
    text = getattr(resp, "text", "") or ""
    for line in str(text).splitlines():
        yield line


def _parse_stream_response(
    profile: ProviderProfile,
    family: str,
    resp: Any,
    stream_callback: Optional[Callable[[str], None]],
    started: float,
) -> ChatResponse:
    text_parts: list[str] = []
    usage = _empty_usage()
    raw_usage: dict = {}
    model = ""
    finish_reason: Optional[str] = None

    for line in _iter_lines(resp):
        if isinstance(line, bytes):
            line = line.decode("utf-8", errors="replace")
        line = str(line).rstrip("\r\n")
        stripped = line.strip()
        if not stripped or stripped.startswith(":"):
            continue
        if stripped.startswith("event:") or stripped.startswith("id:") or stripped.startswith("retry:"):
            continue
        if stripped.startswith("data:"):
            payload = stripped[5:]
            if payload.startswith(" "):
                payload = payload[1:]
            payload = payload.strip()
        else:
            payload = stripped
        if not payload or payload == "[DONE]":
            continue
        try:
            obj = json.loads(payload)
        except json.JSONDecodeError:
            raise ProviderError(
                "Provider returned a malformed streaming chunk.",
                code="invalid_stream_chunk",
                provider_id=profile.id,
                kind=profile.kind,
                model=profile.model,
                secrets=[profile.api_key],
            ) from None
        items = obj if isinstance(obj, list) else [obj]
        for item in items:
            if not isinstance(item, Mapping):
                continue
            delta = _extract_stream_delta(profile, family, item)
            if delta.text:
                text_parts.append(delta.text)
                if stream_callback is not None:
                    stream_callback(delta.text)
            if delta.model:
                model = delta.model
            if delta.raw_usage:
                raw_usage = delta.raw_usage
            if delta.usage:
                _merge_usage(usage, delta.usage)
            if delta.finish_reason:
                finish_reason = delta.finish_reason

    latency_ms = round((time.monotonic() - started) * 1000.0, 3)
    return ChatResponse(
        text="".join(text_parts),
        model=model or profile.model,
        provider_id=profile.id,
        kind=profile.kind,
        usage=_finalize_usage(usage),
        raw_usage=raw_usage,
        finish_reason=finish_reason,
        streamed=True,
        requested_model=profile.model,
        latency_ms=latency_ms,
    )


def _status_code(resp: Any) -> int:
    code = getattr(resp, "status_code", None)
    if code is None:
        code = getattr(resp, "status", 0)
    try:
        return int(code or 0)
    except (TypeError, ValueError):
        return 0


def _response_json(resp: Any) -> Any:
    json_fn = getattr(resp, "json", None)
    if callable(json_fn):
        try:
            return json_fn()
        except Exception:
            pass
    text = getattr(resp, "text", None)
    if text is None:
        content = getattr(resp, "content", None)
        if isinstance(content, bytes):
            text = content.decode("utf-8", errors="replace")
        elif content is not None:
            text = str(content)
    if text:
        return json.loads(text)
    raise ValueError("empty response body")


def _error_detail(resp: Any, profile: ProviderProfile) -> str:
    detail = ""
    try:
        data = _response_json(resp)
        if isinstance(data, Mapping):
            err = data.get("error")
            if isinstance(err, Mapping):
                detail = str(err.get("message") or err.get("detail") or json.dumps(err))
            elif err:
                detail = str(err)
            else:
                detail = json.dumps(data)
        elif data is not None:
            detail = str(data)
    except Exception:
        text = getattr(resp, "text", None)
        if text is None:
            content = getattr(resp, "content", None)
            if isinstance(content, bytes):
                text = content.decode("utf-8", errors="replace")
        detail = str(text or "")
    return redact_secret_text(detail[:500], [profile.api_key]).strip()


def _close_response(resp: Any) -> None:
    if resp is None:
        return
    close = getattr(resp, "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            pass


def _send(
    transport: Any,
    session: Any,
    prepared: PreparedRequest,
    *,
    timeout: float,
    stream: bool,
) -> Any:
    kwargs = {
        "headers": prepared.headers,
        "json": prepared.body,
        "timeout": timeout,
        "stream": stream,
    }
    if transport is not None:
        if hasattr(transport, "post") and not callable(transport):
            return transport.post(prepared.url, **kwargs)
        if callable(transport):
            return transport("POST", prepared.url, **kwargs)
        raise TypeError("transport must be callable or expose .post()")
    active_session = session if session is not None else requests.Session()
    return active_session.post(prepared.url, **kwargs)


def chat(
    profile: ProviderProfile,
    messages: Sequence[Mapping[str, Any]],
    *,
    session: Any = None,
    stream_callback: Optional[Callable[[str], None]] = None,
    offline: bool = False,
    transport: Any = None,
    sleep: Optional[Callable[[float], None]] = None,
) -> ChatResponse:
    """Send a chat request and return a normalised :class:`ChatResponse`.

    ``session`` is a requests-compatible object with ``.post``; ``transport``
    is either such an object or a callable
    ``transport(method, url, *, headers, json, timeout, stream) -> response``.
    ``sleep`` is injectable so retry tests do not wait.
    """
    if not isinstance(profile, ProviderProfile):
        raise TypeError("profile must be a ProviderProfile")
    effective_offline = bool(offline or profile.offline)
    if effective_offline and not is_local_profile(profile):
        raise OfflineModeError(
            f"Offline mode: remote call to {profile.kind} provider is disabled.",
            provider_id=profile.id,
            kind=profile.kind,
            model=profile.model,
            secrets=[profile.api_key],
        )

    use_stream = bool(profile.stream or stream_callback is not None)
    models = [profile.model]
    if profile.fallback_model and profile.fallback_model != profile.model:
        models.append(profile.fallback_model)
    retries = max(0, int(profile.retries or 0))
    backoff = max(0.0, float(profile.retry_backoff or 0.0))
    sleep_fn = sleep or time.sleep
    last_error: Optional[ProviderError] = None

    for model_index, model_name in enumerate(models):
        attempt_profile = (
            profile if model_name == profile.model else replace(profile, model=model_name)
        )
        timeout = float(attempt_profile.timeout or 60.0)
        for attempt in range(retries + 1):
            started = time.monotonic()
            resp: Any = None
            try:
                prepared = prepare_request(attempt_profile, messages, stream=use_stream)
                resp = _send(transport, session, prepared, timeout=timeout, stream=use_stream)
                status = _status_code(resp)
                if status >= 400:
                    detail = _error_detail(resp, attempt_profile)
                    suffix = f": {detail}" if detail else ""
                    raise ProviderError(
                        f"Provider {attempt_profile.kind} returned HTTP {status}{suffix}",
                        code="http_error",
                        status=status,
                        provider_id=attempt_profile.id,
                        kind=attempt_profile.kind,
                        model=model_name,
                        transient=status in TRANSIENT_STATUSES,
                        secrets=[attempt_profile.api_key],
                    )
                if use_stream:
                    response = _parse_stream_response(
                        attempt_profile, prepared.family, resp, stream_callback, started
                    )
                else:
                    try:
                        obj = _response_json(resp)
                    except Exception as exc:
                        raise ProviderError(
                            f"Provider returned an invalid JSON response: {exc}",
                            code="invalid_json",
                            status=status,
                            provider_id=attempt_profile.id,
                            kind=attempt_profile.kind,
                            model=model_name,
                            secrets=[attempt_profile.api_key],
                        ) from None
                    response = _parse_non_stream_response(
                        attempt_profile, prepared.family, obj, started
                    )
                response.requested_model = profile.model
                response.fallback_used = model_index > 0
                response.provider_id = profile.id
                response.kind = profile.kind
                response.currency = profile.currency
                response.cost_estimate = estimate_cost(profile, response.usage)
                return response
            except OfflineModeError:
                raise
            except ProviderError as exc:
                last_error = exc
                if exc.transient and attempt < retries:
                    if backoff:
                        sleep_fn(backoff * (2 ** attempt))
                    continue
                break
            except (requests.Timeout, TimeoutError) as exc:
                suffix = f" ({exc})" if str(exc) else ""
                last_error = ProviderError(
                    f"Provider {attempt_profile.kind} request timed out after {timeout:.1f}s{suffix}",
                    code="timeout",
                    provider_id=attempt_profile.id,
                    kind=attempt_profile.kind,
                    model=model_name,
                    transient=True,
                    secrets=[attempt_profile.api_key],
                )
                if attempt < retries:
                    if backoff:
                        sleep_fn(backoff * (2 ** attempt))
                    continue
                break
            except requests.ConnectionError as exc:
                last_error = ProviderError(
                    f"Provider {attempt_profile.kind} connection failed: {exc}",
                    code="connection_error",
                    provider_id=attempt_profile.id,
                    kind=attempt_profile.kind,
                    model=model_name,
                    transient=True,
                    secrets=[attempt_profile.api_key],
                )
                if attempt < retries:
                    if backoff:
                        sleep_fn(backoff * (2 ** attempt))
                    continue
                break
            except requests.RequestException as exc:
                last_error = ProviderError(
                    f"Provider {attempt_profile.kind} request failed: {exc}",
                    code="request_error",
                    provider_id=attempt_profile.id,
                    kind=attempt_profile.kind,
                    model=model_name,
                    secrets=[attempt_profile.api_key],
                )
                break
            except ValueError as exc:
                last_error = ProviderError(
                    f"Invalid provider request: {exc}",
                    code="request_config_error",
                    provider_id=attempt_profile.id,
                    kind=attempt_profile.kind,
                    model=model_name,
                    secrets=[attempt_profile.api_key],
                )
                break
            finally:
                _close_response(resp)

    if last_error is not None:
        raise last_error
    raise ProviderError(
        "Provider call failed.",
        code="provider_error",
        provider_id=profile.id,
        kind=profile.kind,
        model=profile.model,
        secrets=[profile.api_key],
    )


def test_connection(
    profile: ProviderProfile,
    *,
    session: Any = None,
    offline: bool = False,
    transport: Any = None,
    timeout: Optional[float] = None,
    sleep: Optional[Callable[[float], None]] = None,
) -> ConnectionTestResult:
    """Run a tiny non-streaming probe and return a structured result."""
    effective_offline = bool(offline or profile.offline)
    if effective_offline and not is_local_profile(profile):
        return ConnectionTestResult(
            ok=False,
            model=profile.model,
            provider_id=profile.id,
            kind=profile.kind,
            error="Offline mode: remote provider calls are disabled.",
            offline_refused=True,
        )
    probe_profile = replace(
        profile,
        stream=False,
        timeout=float(timeout if timeout is not None else profile.timeout),
    )
    started = time.monotonic()
    try:
        response = chat(
            probe_profile,
            [{"role": "user", "content": "Reply with the single word OK."}],
            session=session,
            stream_callback=None,
            offline=effective_offline,
            transport=transport,
            sleep=sleep,
        )
        return ConnectionTestResult(
            ok=True,
            model=response.model,
            provider_id=profile.id,
            kind=profile.kind,
            latency_ms=round((time.monotonic() - started) * 1000.0, 3),
        )
    except OfflineModeError as exc:
        return ConnectionTestResult(
            ok=False,
            model=profile.model,
            provider_id=profile.id,
            kind=profile.kind,
            latency_ms=round((time.monotonic() - started) * 1000.0, 3),
            error=str(exc),
            offline_refused=True,
        )
    except ProviderError as exc:
        return ConnectionTestResult(
            ok=False,
            model=profile.model,
            provider_id=profile.id,
            kind=profile.kind,
            latency_ms=round((time.monotonic() - started) * 1000.0, 3),
            error=str(exc),
            offline_refused=exc.code == "offline_refused",
        )


test_connection.__test__ = False  # prevent pytest collecting an imported helper


def estimate_cost(profile: ProviderProfile, usage: Any) -> Optional[float]:
    """Estimate cost from per-million pricing fields; ``None`` when unavailable."""
    if isinstance(usage, ChatResponse):
        usage = usage.usage
    if not isinstance(usage, Mapping):
        return None
    input_price = profile.input_cost_per_million
    output_price = profile.output_cost_per_million
    if input_price is None and output_price is None:
        return None
    prompt_tokens = _as_int(usage.get("prompt_tokens"))
    completion_tokens = _as_int(usage.get("completion_tokens"))
    if prompt_tokens is None and completion_tokens is None:
        return None
    cost = 0.0
    if prompt_tokens is not None and input_price is not None:
        cost += (prompt_tokens / 1_000_000.0) * float(input_price)
    if completion_tokens is not None and output_price is not None:
        cost += (completion_tokens / 1_000_000.0) * float(output_price)
    return cost


_KIND_CAPABILITIES = {
    "ollama": {"streaming": True, "vision": False, "tools": False, "embeddings": True},
    "openai_compatible": {"streaming": True, "vision": False, "tools": False, "embeddings": False},
    "openai": {"streaming": True, "vision": True, "tools": True, "embeddings": True},
    "anthropic": {"streaming": True, "vision": True, "tools": True, "embeddings": False},
    "google": {"streaming": True, "vision": True, "tools": True, "embeddings": True},
    "deepseek": {"streaming": True, "vision": False, "tools": True, "embeddings": False},
    "custom": {"streaming": True, "vision": False, "tools": False, "embeddings": False},
}


def capability_summary(profile: ProviderProfile) -> dict:
    """Return a non-secret capability/settings summary for UI display."""
    local = is_local_profile(profile)
    caps = dict(_KIND_CAPABILITIES.get(profile.kind, {}))
    caps.update(profile.capabilities or {})
    return {
        "provider_id": profile.id,
        "provider_name": profile.name,
        "kind": profile.kind,
        "model": profile.model,
        "base_url": _base_for(profile),
        "local": local,
        "remote": not local,
        "offline_allowed": local,
        "streaming": bool(caps.get("streaming", True)),
        "vision": bool(caps.get("vision", False)),
        "tools": bool(caps.get("tools", False)),
        "embeddings": bool(caps.get("embeddings", False)),
        "context_limit": profile.context_limit,
        "output_limit": profile.output_limit,
        "currency": profile.currency,
        "has_api_key": bool(profile.api_key),
    }


provider_capabilities = capability_summary


def profile_to_public_dict(profile: ProviderProfile) -> dict:
    """Return a sanitised profile dictionary safe for UI/logging (no key)."""
    data: dict = {}
    secret = profile.api_key
    for f in fields(profile):
        if f.name == "api_key":
            continue
        value = getattr(profile, f.name)
        if f.name == "extra_headers":
            safe_headers = {}
            for hk, hv in (value or {}).items():
                if str(hk).lower() in ("authorization", "x-api-key", "x-goog-api-key"):
                    safe_headers[str(hk)] = "[REDACTED]"
                else:
                    safe_headers[str(hk)] = redact_secret_text(hv, [secret])
            data[f.name] = safe_headers
        elif isinstance(value, dict):
            data[f.name] = dict(value)
        elif isinstance(value, str):
            data[f.name] = redact_secret_text(value, [secret])
        else:
            data[f.name] = value
    data["has_api_key"] = bool(profile.api_key)
    return data


def profile_to_vault_dict(profile: ProviderProfile, encrypt: Callable[[str], str]) -> dict:
    """Serialise a profile with the API key encrypted by *encrypt*.

    Pass a callable wrapping the vault cipher (e.g. ``lambda s: vault.encrypt(s)``).
    The returned dictionary contains ``api_key_encrypted`` and never plaintext.
    """
    data: dict = {}
    for f in fields(profile):
        if f.name == "api_key":
            continue
        value = getattr(profile, f.name)
        if isinstance(value, dict):
            value = dict(value)
        data[f.name] = value
    if profile.api_key:
        if not callable(encrypt):
            raise TypeError("encrypt must be callable when an API key is present")
        data["api_key_encrypted"] = encrypt(profile.api_key)
    else:
        data["api_key_encrypted"] = None
    return data


def profile_from_vault_dict(data: Mapping[str, Any], decrypt: Callable[[str], str]) -> ProviderProfile:
    """Rebuild a profile from vault data using *decrypt* for the secret field."""
    if not isinstance(data, Mapping):
        raise TypeError("vault profile data must be a mapping")
    known = {f.name for f in fields(ProviderProfile)} - {"api_key"}
    encrypted = data.get("api_key_encrypted")
    api_key: Optional[str] = None
    if encrypted:
        if not callable(decrypt):
            raise TypeError("decrypt must be callable when an encrypted API key is present")
        api_key = str(decrypt(str(encrypted)))
    kwargs: dict = {k: v for k, v in data.items() if k in known}
    if api_key:
        kwargs["api_key"] = api_key
    return ProviderProfile(**kwargs)
