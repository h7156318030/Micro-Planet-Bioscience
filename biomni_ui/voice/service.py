"""Speaking and hearing, with the engine the voice settings choose. The server's speech endpoints use it, and so does anything that has to hear
audio whatever the browser is set to (a WeChat voice message): `hear_any` takes the best engine that is ready."""

from __future__ import annotations

import logging
import os
from typing import Any

from biomni_ui.core import voice_settings
from biomni_ui.models import voice as voice_api
from biomni_ui.voice import engines

log = logging.getLogger("biomni.voice")


class Unavailable(RuntimeError):
    """The chosen engine cannot be used now for a reason the researcher can fix (the message says how). The server answers 409."""


def speak(cfg: dict[str, Any], text: str, role_id: str | None = None) -> tuple[bytes, str]:
    """(audio, media type) for the text, in the output the settings choose. Raises Unavailable, or RuntimeError for a failure of the engine."""
    out = cfg.get("output")
    role = voice_settings.role(cfg, role_id)
    speed = float(role.get("speed") or 1.0)
    if out == "volc":
        key = str((cfg.get("live_keys") or {}).get("volc") or "")
        try:
            return engines.speak_volc(text, key, cfg.get("volc_voice") or engines.DEFAULT_VOLC_VOICE, speed), "audio/mpeg"
        except RuntimeError as e:
            log.warning("Doubao voice unavailable, the Edge voice reads instead: %s", e)
            out = "edge"  # the reply is still spoken: by the Edge voice, then by Windows
    if out == "edge":
        try:
            return engines.speak_edge(text, cfg.get("edge_voice") or engines.DEFAULT_EDGE_VOICE, speed), "audio/mpeg"
        except RuntimeError as e:
            log.warning("Edge voice unavailable, the Windows voice reads instead: %s", e)
            if os.name != "nt":
                raise
            # the network voice is not reachable now: the voice Windows has reads it instead, so the reply is still spoken
            return engines.speak_system(text, speed), "audio/wav"
    if out == "system":
        return engines.speak_system(text, speed), "audio/wav"
    if out == "api":
        if not cfg.get("api_key"):
            raise Unavailable("Add the audio API key in Settings → Voice first.")
        return voice_api.speak(cfg["api_base"], cfg["api_key"], cfg["tts_model"], text, role), "audio/mpeg"
    raise Unavailable("The browser speaks the replies. Choose the system voice or the audio API in Settings → Voice to use another voice.")


def hear(cfg: dict[str, Any], data: bytes, filename: str = "speech.webm", language: str = "") -> str:
    """The words in a recording, with the input the settings choose. Raises Unavailable, or RuntimeError for a failure of the engine."""
    inp = cfg.get("input")
    if inp == "local":
        if not engines.recognition_ready():
            raise Unavailable("The offline speech recognition pack is not installed. Install it in Settings → Voice.")
        return engines.transcribe(data)
    if inp == "api":
        if not cfg.get("api_key"):
            raise Unavailable("Add the audio API key in Settings → Voice first.")
        return voice_api.transcribe(cfg["api_base"], cfg["api_key"], cfg["stt_model"], data, filename or "speech.webm", language=language)
    raise Unavailable("The browser hears the speech. Choose the offline pack or the audio API in Settings → Voice to use it.")


def can_hear(cfg: dict[str, Any] | None = None) -> str:
    """The engine that can hear audio now, whatever the input setting says: 'local', 'api', or '' when there is none."""
    cfg = cfg or voice_settings.load()
    if engines.recognition_ready():
        return "local"
    if cfg.get("api_key"):
        return "api"
    return ""


def hear_any(data: bytes, filename: str = "speech.wav", language: str = "") -> str:
    """The words in a recording with the best engine that is ready (the offline pack first, then the audio API). Raises Unavailable when none is."""
    cfg = voice_settings.load()
    engine = can_hear(cfg)
    if engine == "local":
        return engines.transcribe(data)
    if engine == "api":
        return voice_api.transcribe(cfg["api_base"], cfg["api_key"], cfg["stt_model"], data, filename, language=language)
    raise Unavailable("No speech recognition is set up. Install the offline pack, or add an audio API key, in Settings → Voice.")
