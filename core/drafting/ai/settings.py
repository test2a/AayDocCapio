"""Provider profile settings persisted in the encrypted vault (Phase 4).

Profiles are stored under the vault settings key ``drafting_ai``. API keys are
never stored in plaintext: ``profile_to_vault_dict`` encrypts them with the
vault cipher (``api_key_encrypted``) and ``profile_from_vault_dict`` decrypts
them only in memory. Offline mode is a hard switch; remote calls are refused
before any HTTP request.
"""

from __future__ import annotations

import copy
import uuid
from dataclasses import replace
from typing import Any

from core.drafting.ai.providers import (
    ProviderProfile,
    capability_summary,
    estimate_cost,
    is_local_profile,
    profile_from_vault_dict,
    profile_to_public_dict,
    profile_to_vault_dict,
    test_connection as _test_connection,
)

AI_SETTINGS_KEY = "drafting_ai"
DEFAULT_PROFILE_ID = "local-ollama"


def default_profile() -> ProviderProfile:
    return ProviderProfile(
        id=DEFAULT_PROFILE_ID,
        name="Local Ollama",
        kind="ollama",
        base_url="http://127.0.0.1:11434",
        model="sample-local-model",
        context_limit=8192,
        output_limit=2048,
        temperature=0.0,
        timeout=60.0,
        retries=1,
        stream=False,
    )


def _default_settings() -> dict[str, Any]:
    return {
        "schema": 1,
        "profiles": [],
        "active_profile_id": DEFAULT_PROFILE_ID,
        "task_profiles": {"chat": DEFAULT_PROFILE_ID},
        "offline_mode": False,
    }


class ProfileManager:
    """CRUD and active/task selection for drafting AI provider profiles."""

    def __init__(self, vault):
        self._vault = vault

    # -- raw settings ----------------------------------------------------

    def _read_raw(self) -> dict[str, Any]:
        data = _default_settings()
        if self._vault is None:
            data["profiles"] = [
                profile_to_vault_dict(default_profile(),
                                      lambda value: f"enc:{value}")]
            return data
        try:
            raw = self._vault.get_setting(AI_SETTINGS_KEY, {}) or {}
        except Exception:
            raw = {}
        if isinstance(raw, dict):
            if isinstance(raw.get("profiles"), list):
                data["profiles"] = copy.deepcopy(raw["profiles"])
            if raw.get("active_profile_id"):
                data["active_profile_id"] = str(raw["active_profile_id"])
            if isinstance(raw.get("task_profiles"), dict):
                data["task_profiles"] = {
                    str(k): str(v) for k, v in raw["task_profiles"].items() if v
                }
            data["offline_mode"] = bool(raw.get("offline_mode", False))
            if raw.get("schema"):
                data["schema"] = raw.get("schema")
        return data

    def _write_raw(self, data: dict[str, Any]) -> None:
        if self._vault is None:
            return
        self._vault.update_setting(AI_SETTINGS_KEY, data)

    def _encrypt(self, value: str) -> str:
        if self._vault is None or not hasattr(self._vault, "encrypt_password"):
            return f"plain-disabled:{value}"
        return self._vault.encrypt_password(value)

    def _decrypt(self, value: str) -> str:
        if self._vault is None or not hasattr(self._vault, "decrypt_password"):
            if isinstance(value, str) and value.startswith("plain-disabled:"):
                return value.split(":", 1)[1]
            return value
        return self._vault.decrypt_password(value)

    def _default_profile_vault_dict(self) -> dict[str, Any]:
        return profile_to_vault_dict(default_profile(), self._encrypt)

    # -- profiles --------------------------------------------------------

    def profiles(self) -> list[ProviderProfile]:
        raw = self._read_raw()
        stored = raw.get("profiles") or []
        out: list[ProviderProfile] = []
        seen: set[str] = set()
        for item in stored:
            if not isinstance(item, dict):
                continue
            try:
                profile = profile_from_vault_dict(item, self._decrypt)
            except Exception:
                continue
            if profile.id in seen:
                continue
            seen.add(profile.id)
            out.append(profile)
        # The built-in local Ollama profile is always available as a safe
        # local-first fallback unless explicitly stored/edited.
        if DEFAULT_PROFILE_ID not in seen:
            out.insert(0, default_profile())
        return out

    def public_profiles(self) -> list[dict[str, Any]]:
        return [profile_to_public_dict(p) for p in self.profiles()]

    def get(self, profile_id: str) -> ProviderProfile | None:
        profile_id = str(profile_id or "")
        for profile in self.profiles():
            if profile.id == profile_id:
                return profile
        return None

    def _normalise_profile(self, profile: ProviderProfile | dict) -> ProviderProfile:
        if isinstance(profile, ProviderProfile):
            return profile
        if not isinstance(profile, dict):
            raise TypeError("profile must be a ProviderProfile or dict")
        data = dict(profile)
        data.pop("api_key_encrypted", None)
        if not data.get("id"):
            data["id"] = f"profile-{uuid.uuid4().hex[:10]}"
        return ProviderProfile(**data)

    def save_profile(self, profile: ProviderProfile | dict, *,
                     clear_key: bool = False) -> ProviderProfile:
        tpl = self._normalise_profile(profile)
        raw = self._read_raw()
        existing_models = self.profiles()
        existing = next((p for p in existing_models if p.id == tpl.id), None)
        # Preserve the stored key when the UI leaves the key field blank.
        if existing is not None and tpl.api_key is None and not clear_key:
            tpl = replace(tpl, api_key=existing.api_key)
        if clear_key:
            tpl = replace(tpl, api_key=None)
        stored = profile_to_vault_dict(tpl, self._encrypt)
        profiles = list(raw.get("profiles") or [])
        replaced = False
        for idx, item in enumerate(profiles):
            if isinstance(item, dict) and str(item.get("id")) == tpl.id:
                profiles[idx] = stored
                replaced = True
                break
        if not replaced:
            profiles.append(stored)
        raw["profiles"] = profiles
        if not raw.get("active_profile_id") or self.get(raw["active_profile_id"]) is None:
            raw["active_profile_id"] = tpl.id
        task_profiles = dict(raw.get("task_profiles") or {})
        if not task_profiles.get("chat"):
            task_profiles["chat"] = raw["active_profile_id"]
        raw["task_profiles"] = task_profiles
        self._write_raw(raw)
        return tpl

    def delete_profile(self, profile_id: str) -> bool:
        raw = self._read_raw()
        profiles = list(raw.get("profiles") or [])
        remaining = [p for p in profiles
                     if not (isinstance(p, dict) and str(p.get("id")) == str(profile_id))]
        if len(remaining) == len(profiles):
            return False
        raw["profiles"] = remaining
        if str(raw.get("active_profile_id")) == str(profile_id):
            raw["active_profile_id"] = (
                str(remaining[0].get("id")) if remaining else DEFAULT_PROFILE_ID)
        tasks = {k: v for k, v in (raw.get("task_profiles") or {}).items()
                 if str(v) != str(profile_id)}
        raw["task_profiles"] = tasks
        self._write_raw(raw)
        return True

    def duplicate_profile(self, profile_id: str,
                          new_name: str | None = None) -> ProviderProfile:
        existing = self.get(profile_id)
        if existing is None:
            raise KeyError(f"Unknown profile: {profile_id}")
        new_id = f"profile-{uuid.uuid4().hex[:10]}"
        dup = replace(existing, id=new_id,
                      name=new_name or f"Copy of {existing.name}")
        return self.save_profile(dup)

    # -- active/task profiles --------------------------------------------

    def active_profile(self) -> ProviderProfile | None:
        raw = self._read_raw()
        active_id = raw.get("active_profile_id")
        profile = self.get(active_id) if active_id else None
        if profile is not None:
            return profile
        profiles = self.profiles()
        return profiles[0] if profiles else None

    def set_active_profile(self, profile_id: str) -> bool:
        if self.get(profile_id) is None and str(profile_id) != DEFAULT_PROFILE_ID:
            return False
        raw = self._read_raw()
        raw["active_profile_id"] = str(profile_id)
        self._write_raw(raw)
        return True

    def task_profile(self, task: str = "chat") -> ProviderProfile | None:
        raw = self._read_raw()
        task_id = (raw.get("task_profiles") or {}).get(str(task))
        profile = self.get(task_id) if task_id else None
        return profile or self.active_profile()

    def set_task_profile(self, task: str, profile_id: str | None) -> bool:
        if profile_id and self.get(profile_id) is None:
            return False
        raw = self._read_raw()
        tasks = dict(raw.get("task_profiles") or {})
        if profile_id:
            tasks[str(task)] = str(profile_id)
        else:
            tasks.pop(str(task), None)
        raw["task_profiles"] = tasks
        self._write_raw(raw)
        return True

    # -- offline / capabilities / connection ----------------------------

    def offline_mode(self) -> bool:
        return bool(self._read_raw().get("offline_mode", False))

    def set_offline_mode(self, enabled: bool) -> None:
        raw = self._read_raw()
        raw["offline_mode"] = bool(enabled)
        self._write_raw(raw)

    def effective_profile(self, profile: ProviderProfile | str | None = None) -> ProviderProfile | None:
        if isinstance(profile, ProviderProfile):
            return profile
        if profile is not None:
            return self.get(str(profile))
        return self.task_profile("chat") or self.active_profile()

    def capabilities(self, profile: ProviderProfile | str | None = None) -> dict[str, Any]:
        resolved = self.effective_profile(profile)
        if resolved is None:
            return {}
        info = capability_summary(resolved)
        info["offline_mode"] = self.offline_mode()
        return info

    def cost_estimate(self, profile: ProviderProfile | str | None, usage: dict) -> float | None:
        resolved = self.effective_profile(profile)
        if resolved is None:
            return None
        return estimate_cost(resolved, usage)

    def test_connection(self, profile: ProviderProfile | str | None = None, **kwargs):
        resolved = self.effective_profile(profile)
        if resolved is None:
            raise KeyError("Unknown provider profile")
        kwargs.setdefault("offline", self.offline_mode())
        return _test_connection(resolved, **kwargs)

    def is_local(self, profile: ProviderProfile | str | None = None) -> bool:
        resolved = self.effective_profile(profile)
        return bool(resolved is not None and is_local_profile(resolved))

    def public_summary(self, profile: ProviderProfile | str | None = None) -> dict[str, Any]:
        resolved = self.effective_profile(profile)
        if resolved is None:
            return {}
        return profile_to_public_dict(resolved)
