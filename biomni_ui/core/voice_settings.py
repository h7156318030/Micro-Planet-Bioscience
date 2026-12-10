"""The speech settings: where the replies are spoken (the browser, an audio API, or the voice Windows has) and where the speech is heard (the
browser, an audio API, or the offline recognition pack on this computer), the API address and key (kept in the encrypted store), the speech
models, and the voice roles. Read by the main agent's chat and by Settings → Voice."""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any

from biomni_ui.core import secrets_store
from biomni_ui.models import voice
from biomni_ui.voice import engines
from biomni_ui.voice.live import PROVIDERS as LIVE_PROVIDERS, providers_for

STORE_NAME = "voice"
BASE: Path | None = None  # None: the app's own folder; tests point it at a temporary one
OUTPUTS = ("browser", "api", "system", "edge", "volc")  # volc: the Doubao voices (Volcengine), the live voice's own; edge: Microsoft's natural voices over the network, no key; system: the voices Windows has
INPUTS = ("browser", "api", "local")  # local: the offline recognition pack (voice/engines.py)
PROVIDERS = OUTPUTS  # kept for callers that read the old name
DEFAULT: dict[str, Any] = {
    "output": "edge",  # where the replies are spoken: the Doubao voices (Volcengine key), the Edge voices (no key), the system voice, the browser's voices, or the audio API
    "input": "browser",  # where the speech is heard: the browser's recognition, the audio API, or the offline pack
    "volc_voice": "zh_female_vv_uranus_bigtts",  # the Doubao voice that reads the replies (voice/engines.py VOLC_VOICES)
    "edge_voice": "zh-CN-XiaoxiaoNeural",  # the Edge voice that reads the replies (voice/engines.py EDGE_VOICES)
    "api_base": "https://api.openai.com/v1",
    "api_key": "",
    "tts_model": "gpt-4o-mini-tts",
    "stt_model": "gpt-4o-transcribe",
    "role": "default",
    "roles": copy.deepcopy(voice.DEFAULT_ROLES),
    "read_aloud": False,
    "live_provider": "openai",  # the live voice conversation: OpenAI Realtime, or xAI's Grok voice (biomni_ui/voice/live.py)
    "live_model": "",  # empty: the provider's default model
    "live_keys": {},  # one key per live provider, encrypted with the rest of these settings
    "live_mode": "cloud",  # the voice conversation of the chat: the live cloud voice when its key is set ("cloud"), or the voice on this computer ("local")
    "live_vad_ms": 500,  # how long a pause must be before the researcher's turn is over (200 to 2000 ms)
    "live_base": "",  # the address of your own resource (Azure, or a service of your own); empty: the service's own address
    "live_custom": [],  # the services the researcher adds: the same fields as the built-in ones (see voice/live.py)
}
URL_RE = re.compile(r"^https?://[^\s]+$")


def _stored() -> dict[str, Any]:
    try:
        return secrets_store.load_json(STORE_NAME, BASE) or {}
    except Exception:  # an unreadable file is treated as none saved: the defaults apply
        return {}


def load() -> dict[str, Any]:
    """The whole settings, with the defaults filled in. The key is included (the server gives it out only masked)."""
    saved = _stored()
    out = copy.deepcopy(DEFAULT)
    for k in DEFAULT:
        if k in saved:
            out[k] = saved[k]
    out["roles"] = copy.deepcopy(voice.DEFAULT_ROLES)  # one fixed voice: saved speaking roles are no longer used
    out["role"] = voice.DEFAULT_ROLES[0]["id"]
    return out


def _key_hint(key: str) -> str:
    if not key:
        return ""
    return f"••••{key[-4:]}" if len(key) > 8 else "••••"


def public(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """What Settings shows: the same settings with every key masked, and the choices for the live voice."""
    cfg = cfg or load()
    keys = cfg.get("live_keys") or {}
    services = providers_for(cfg.get("live_custom") or [])
    return {
        **{k: v for k, v in cfg.items() if k not in ("api_key", "live_keys")},
        "api_key_hint": _key_hint(cfg.get("api_key", "")), "api_key_set": bool(cfg.get("api_key")),
        "live_key_hints": {p: _key_hint(str(keys.get(p) or "")) for p in services},
        "live_keys_set": {p: bool(keys.get(p)) for p in services},
        "live_providers": [{"id": p, "label": v["label"], "models": v["models"], "default_model": v["default_model"],
                            "voices": v["voices"], "default_voice": v["default_voice"], "auth": v.get("auth", "bearer"),
                            "dialect": v.get("dialect", "ga"), "url": v.get("url", ""), "url_required": bool(v.get("url_required")),
                            "custom": bool(v.get("custom")), "note": v.get("note", "")} for p, v in services.items()],
        "voices": list(voice.VOICES), "tts_models": list(voice.TTS_MODELS), "stt_models": list(voice.STT_MODELS),
        "edge_voices": engines.EDGE_VOICES, "volc_voices": engines.VOLC_VOICES,
    }


def _clean_role(r: Any, seen: set[str]) -> dict[str, Any]:
    if not isinstance(r, dict):
        raise ValueError("A voice role must be an object")
    rid = str(r.get("id") or "").strip()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,31}", rid):
        raise ValueError("A role id is lowercase letters, digits, - or _ (at most 32)")
    if rid in seen:
        raise ValueError(f"The role id {rid} is used twice")
    seen.add(rid)
    name = str(r.get("name") or "").strip()[:40]
    if not name:
        raise ValueError("Every voice role needs a name")
    vname = str(r.get("voice") or "alloy").strip()  # the built-in names are suggested; another service may have voices of its own
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{1,31}", vname):
        raise ValueError("A voice name is letters, digits, - or _ (2 to 32 characters)")
    try:
        speed = float(r.get("speed", 1.0))
    except (TypeError, ValueError) as e:
        raise ValueError("The speed is a number from 0.25 to 4") from e
    if not 0.25 <= speed <= 4:
        raise ValueError("The speed is a number from 0.25 to 4")
    return {"id": rid, "name": name, "voice": vname, "speed": round(speed, 2), "style": str(r.get("style") or "").strip()[:500]}


def _clean_service(c: Any, seen: set[str]) -> dict[str, Any]:
    """One live voice service the researcher added. Every field is checked; an unknown or malformed one is refused with the reason."""
    if not isinstance(c, dict):
        raise ValueError("A live voice service must be an object")
    sid = str(c.get("id") or "").strip()
    if not re.fullmatch(r"[a-z][a-z0-9_-]{1,31}", sid):
        raise ValueError("A service id is lowercase letters, digits, - or _ (2 to 32 characters)")
    if sid in seen or sid in LIVE_PROVIDERS:
        raise ValueError(f"The service id {sid} is used twice or is a built-in one")
    seen.add(sid)
    label = str(c.get("label") or "").strip()[:40]
    if not label:
        raise ValueError("Every live voice service needs a name")
    url = str(c.get("url") or "").strip().rstrip("/")
    if not re.match(r"^wss?://[^\s]+$", url):
        raise ValueError("The address of a live voice service starts with wss:// or ws://")
    auth = str(c.get("auth") or "bearer")
    if auth not in ("bearer", "api-key"):
        raise ValueError("The key goes as a bearer token or in an api-key header")
    dialect = str(c.get("dialect") or "ga")
    if dialect not in ("ga", "beta"):
        raise ValueError("The protocol is the current OpenAI Realtime one (ga) or the older one (beta)")
    models = [str(m).strip() for m in (c.get("models") or []) if str(m).strip()]
    if len(models) > 10 or any(not re.fullmatch(r"[A-Za-z0-9._:/-]{1,80}", m) for m in models):
        raise ValueError("The model names are letters, digits and . _ : / - (at most ten)")
    default_model = str(c.get("default_model") or (models[0] if models else "")).strip()
    if default_model and default_model not in models:
        models = [default_model, *models]
    voices = [str(x).strip() for x in (c.get("voices") or []) if str(x).strip()]
    if len(voices) > 40 or any(not re.fullmatch(r"[A-Za-z0-9_.-]{1,40}", x) for x in voices):
        raise ValueError("The voice names are letters, digits and . _ - (at most forty)")
    default_voice = str(c.get("default_voice") or (voices[0] if voices else "")).strip()
    transcribe = str(c.get("transcribe") or "").strip()
    if transcribe and not re.fullmatch(r"[A-Za-z0-9._/-]{1,80}", transcribe):
        raise ValueError("The hearing model name is not valid")
    return {"id": sid, "label": label, "url": url, "auth": auth, "dialect": dialect, "models": models, "default_model": default_model,
            "voices": voices, "default_voice": default_voice, "transcribe": transcribe, "fallback": {}, "custom": True,
            "url_required": False, "voice_ids": False, "note": str(c.get("note") or "").strip()[:200]}


def save(patch: dict[str, Any]) -> dict[str, Any]:
    """Saves the given settings (the rest are kept). Validates each one; a refused value changes nothing."""
    cfg = load()
    for k, v in patch.items():
        if k not in DEFAULT:
            raise ValueError(f"unknown voice setting: {k}")
        if k in ("output", "input"):
            if v not in (OUTPUTS if k == "output" else INPUTS):
                raise ValueError(f"{k} must be one of: {', '.join(OUTPUTS if k == 'output' else INPUTS)}")
        elif k == "volc_voice":
            v = str(v or "").strip()
            if not engines.VOLC_VOICE_RE.fullmatch(v):
                raise ValueError("A Doubao voice name looks like zh_female_vv_uranus_bigtts")
        elif k == "edge_voice":
            v = str(v or "").strip()
            if not engines.EDGE_VOICE_RE.fullmatch(v):
                raise ValueError("An Edge voice name looks like zh-CN-XiaoxiaoNeural")
        elif k == "api_base":
            base = str(v or "").strip().rstrip("/")
            if base and not URL_RE.match(base):
                raise ValueError("The API address must start with http:// or https://")
            v = base or DEFAULT["api_base"]
        elif k == "api_key":
            v = str(v or "").strip()
            if len(v) > 300:
                raise ValueError("The key is too long")
        elif k == "tts_model":
            if str(v) not in voice.TTS_MODELS and not re.fullmatch(r"[A-Za-z0-9._-]{2,80}", str(v or "")):
                raise ValueError("The speech model name is not valid")
        elif k == "stt_model":
            if str(v) not in voice.STT_MODELS and not re.fullmatch(r"[A-Za-z0-9._-]{2,80}", str(v or "")):
                raise ValueError("The transcription model name is not valid")
        elif k == "live_provider":
            known = set(LIVE_PROVIDERS) | {str(c.get("id")) for c in (patch.get("live_custom", cfg.get("live_custom")) or [])}
            if v not in known:
                raise ValueError("live_provider is one of the services listed under Live voice")
        elif k == "live_model":
            v = str(v or "").strip()
            if v and not re.fullmatch(r"[A-Za-z0-9._-]{2,80}", v):
                raise ValueError("The live model name is not valid")
        elif k == "live_vad_ms":
            try:
                v = int(v)
            except (TypeError, ValueError) as e:
                raise ValueError("The pause length is a whole number of milliseconds (200 to 2000)") from e
            if not 200 <= v <= 2000:
                raise ValueError("The pause length is a whole number of milliseconds (200 to 2000)")
        elif k == "live_mode":
            if v not in ("cloud", "local"):
                raise ValueError("live_mode is cloud (the live voice) or local (the voice on this computer)")
        elif k == "live_base":
            base = str(v or "").strip().rstrip("/")
            if base and not re.match(r"^wss?://[^\s]+$", base):
                raise ValueError("The live address must start with wss:// or ws://")
            v = base
        elif k == "live_custom":
            if not isinstance(v, list) or len(v) > 10:
                raise ValueError("Keep at most ten live voice services of your own")
            seen_ids: set[str] = set()
            v = [_clean_service(c, seen_ids) for c in v]
        elif k == "live_keys":
            if not isinstance(v, dict):
                raise ValueError("live_keys must be an object of provider to key")
            merged = dict(cfg.get("live_keys") or {})
            for prov, key in v.items():
                if prov not in providers_for(cfg.get("live_custom") or []):
                    raise ValueError(f"unknown live provider: {prov}")
                key = str(key or "").strip()
                if len(key) > 300:
                    raise ValueError("The key is too long")
                if key:
                    merged[prov] = key
                else:
                    merged.pop(prov, None)  # an empty key removes the saved one
            v = merged
        elif k == "roles":
            if not isinstance(v, list) or not v or len(v) > 12:
                raise ValueError("Keep between one and twelve voice roles")
            seen: set[str] = set()
            v = [_clean_role(r, seen) for r in v]
        elif k == "role":
            v = str(v or "")
        elif k == "read_aloud":
            if not isinstance(v, bool):
                raise ValueError("read_aloud must be true or false")
        cfg[k] = v
    cfg["roles"] = copy.deepcopy(voice.DEFAULT_ROLES)  # one fixed voice: a saved list of roles is not kept
    cfg["role"] = voice.DEFAULT_ROLES[0]["id"]
    secrets_store.save_json(STORE_NAME, cfg, BASE)
    return public(cfg)


def role(cfg: dict[str, Any], role_id: str | None = None) -> dict[str, Any]:
    """The role to speak with: the one named, else the chosen one, else the first."""
    roles = cfg.get("roles") or voice.DEFAULT_ROLES
    wanted = role_id or cfg.get("role")
    return next((r for r in roles if r["id"] == wanted), roles[0])
