"""Speech for the proactive agent: text to speech and speech to text through an OpenAI-compatible audio API.

The requests are the ones OpenAI's own speech endpoints take (/audio/speech and /audio/transcriptions), so any service that copies them works
with the same base address and key. A voice role is a named way of speaking: a voice, a speed and, with the newer speech models, a style
written in words. The browser's own voices are the default when no audio API is set (see core/voice_settings.py)."""

from __future__ import annotations

from typing import Any

import requests

# The built-in voices of the OpenAI speech models.
VOICES = ("alloy", "ash", "ballad", "coral", "echo", "fable", "nova", "onyx", "sage", "shimmer", "verse")
TTS_MODELS = ("gpt-4o-mini-tts", "tts-1", "tts-1-hd")
STT_MODELS = ("gpt-4o-transcribe", "gpt-4o-mini-transcribe", "whisper-1")
# One fixed voice: the researcher does not pick between speaking roles (the gpt-4o speech models take the style).
DEFAULT_ROLES: list[dict[str, Any]] = [
    {"id": "default", "name": "Voice", "voice": "marin", "speed": 1.0, "style": "Clear, calm and natural."},
]
MAX_TEXT = 4000  # characters read aloud in one request


def _headers(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


def speak(base: str, key: str, model: str, text: str, role: dict[str, Any], timeout: float = 90) -> bytes:
    """The spoken audio (MP3) of the text in the role's voice. Raises RuntimeError with a readable reason; the key is never in a message."""
    body: dict[str, Any] = {
        "model": model,
        "input": text.strip()[:MAX_TEXT],
        "voice": role.get("voice") or "alloy",
        "response_format": "mp3",
        "speed": float(role.get("speed") or 1.0),
    }
    if model.startswith("gpt-4o") and role.get("style"):
        body["instructions"] = str(role["style"])[:500]
    try:
        r = requests.post(base.rstrip("/") + "/audio/speech", headers=_headers(key), json=body, timeout=timeout)
    except requests.RequestException as e:
        raise RuntimeError("The speech service could not be reached.") from None
    if r.status_code >= 400:
        raise RuntimeError(f"The speech service answered {r.status_code}.")
    if not r.content:
        raise RuntimeError("The speech service sent no audio.")
    return r.content


def transcribe(base: str, key: str, model: str, data: bytes, filename: str, language: str = "", timeout: float = 120) -> str:
    """The text of one recording. Raises RuntimeError with a readable reason."""
    fields: dict[str, str] = {"model": model}
    if language:
        fields["language"] = language
    try:
        r = requests.post(base.rstrip("/") + "/audio/transcriptions", headers=_headers(key), data=fields,
                          files={"file": (filename or "speech.webm", data)}, timeout=timeout)
    except requests.RequestException:
        raise RuntimeError("The speech service could not be reached.") from None
    if r.status_code >= 400:
        raise RuntimeError(f"The speech service answered {r.status_code}.")
    try:
        return str(r.json().get("text") or "").strip()
    except ValueError as e:
        raise RuntimeError("The speech service sent no text.") from e
