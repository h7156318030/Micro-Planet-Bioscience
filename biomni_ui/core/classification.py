"""The classification service: TypeSafe's Jev (or an endpoint that follows its format), used to make the fixed-answer judgments before work starts.

What it is used for (and only this): which lane a task takes (direct answer, standard loop, deep route with a plan: agent/lane.py) and which of
the candidate functions and skills a request needs (agent/relevant.py). It never writes text, never decides permissions, and a failed or unsure
answer falls back to the built-in rules, so a task never waits on it for long or depends on it.

What is sent: the user's message (at most 1,500 characters), the previous question of the conversation when the message is a follow-up, and, for
capability selection, the names and one-line descriptions of the candidates. Nothing else (no files, no answers, no keys). The service is a hosted
API (api.typesafe.ai); its key is stored encrypted on this computer (secrets_store) or read from TYPESAFE_API_KEY.

The switches are on once a key is present. "enabled" is the master switch: off, nothing leaves this computer for classification and the rules decide.
"""

from __future__ import annotations

import os
import re
from typing import Any

from biomni_ui.core import secrets_store

NAME = "classification"
ENV_KEY = "TYPESAFE_API_KEY"
DEFAULT_URL = "https://api.typesafe.ai"
DEFAULT_MODEL = "jev-1.14.0"  # a pinned version, not the moving alias: the numbers are tuned against one version (TypeSafe's own advice)
PROVIDERS = ("typesafe", "custom")
_MODEL = re.compile(r"^[A-Za-z0-9._:-]{1,60}$")
_LOCAL = re.compile(r"^http://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?(/|$)")

DEFAULTS: dict[str, Any] = {"enabled": True, "provider": "typesafe", "base_url": DEFAULT_URL, "model": DEFAULT_MODEL, "route_tasks": True, "select_capabilities": True}


def _stored() -> dict[str, Any]:
    data = secrets_store.load_json(NAME)
    return data if isinstance(data, dict) else {}


def config() -> dict[str, Any]:
    """The settings with the defaults filled in (the key is not part of it: see api_key)."""
    stored = _stored()
    out = {**DEFAULTS, **{k: stored[k] for k in DEFAULTS if k in stored}}
    if out["provider"] != "custom":
        out["base_url"] = DEFAULT_URL
    return out


def api_key() -> str:
    """The key in use: TYPESAFE_API_KEY when set (the environment wins), else the one saved in Settings."""
    return (os.environ.get(ENV_KEY) or str(_stored().get("api_key") or "")).strip()


def active() -> bool:
    """True when a classification request may be sent: the master switch is on and a key is present."""
    return bool(config()["enabled"]) and bool(api_key())


def use_for(purpose: str) -> bool:
    """True when the service is active and its switch for this purpose ("route" or "select") is on."""
    if not active():
        return False
    return bool(config()["route_tasks" if purpose == "route" else "select_capabilities"])


def public_state() -> dict[str, Any]:
    """What the settings page may show: the settings, whether a key is saved or comes from the environment (never the key), and whether it is active."""
    cfg = config()
    from_env = bool(os.environ.get(ENV_KEY, "").strip())
    saved = bool(str(_stored().get("api_key") or "").strip())
    return {**cfg, "key_saved": saved, "key_from_env": from_env, "active": active()}


def update(patch: dict[str, Any]) -> dict[str, Any]:
    """Changes the settings that are given. `api_key`: None keeps the saved key, an empty string removes it. Raises ValueError for a value that is not allowed."""
    data = dict(_stored())
    for flag in ("enabled", "route_tasks", "select_capabilities"):
        if patch.get(flag) is not None:
            data[flag] = bool(patch[flag])
    if patch.get("provider") is not None:
        if patch["provider"] not in PROVIDERS:
            raise ValueError("The provider must be typesafe or custom.")
        data["provider"] = patch["provider"]
    if patch.get("model") is not None:
        model = str(patch["model"]).strip()
        if not _MODEL.match(model):
            raise ValueError("The model name may use letters, digits and . _ : - only.")
        data["model"] = model
    if patch.get("base_url") is not None:
        url = str(patch["base_url"]).strip().rstrip("/")
        if url and not (url.startswith("https://") or _LOCAL.match(url)):
            raise ValueError("The address must start with https:// (http:// is allowed only for this computer).")
        data["base_url"] = url or DEFAULT_URL
    if patch.get("api_key") is not None:
        key = str(patch["api_key"]).strip()
        if key:
            data["api_key"] = key
        else:
            data.pop("api_key", None)
    if data:
        secrets_store.save_json(NAME, data)
    else:
        secrets_store.delete(NAME)
    return public_state()
