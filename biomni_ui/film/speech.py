"""The Chinese narration of a film. The film maker's own voice (Kokoro, in the film component) speaks English only; for a Chinese film each sentence is spoken by one of this app's voices:

- "edge": Microsoft's neural voices (no key, needs the network): natural Mandarin.
- "doubao": Volcengine's Doubao voices (online, with the key saved for the live voice).
- "windows": the voices Windows has (offline, the plainest).
- "auto": Doubao when a key is saved, else Edge; and Windows when the others fail.

`say` turns one text into one WAV with the first voice that works. speech_worker.py serves it to the film maker's Node process, one line of JSON in and one out.
"""

from __future__ import annotations

import subprocess
import wave
from pathlib import Path
from typing import Any, Callable

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
EDGE_VOICE = {"zh": "zh-CN-XiaoxiaoNeural", "en": "en-US-AriaNeural"}
ENGINES = ("auto", "edge", "doubao", "windows")
SAMPLE = {"zh": "这项研究比较了两种归一化方法。结果显示，分位数归一化更稳定。", "en": "The agent rebuilt the fit from scratch. It came ten points short of the best list."}


def ffmpeg() -> str:
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def available() -> dict[str, bool]:
    """Which voices can be used now (for the choice in the film dialog)."""
    try:
        import edge_tts  # noqa: F401

        edge = True
    except ImportError:
        edge = False
    return {"edge": edge, "doubao": bool(_volc_key()), "windows": True}


def _volc_key() -> str:
    try:
        from biomni_ui.core import voice_settings

        v = voice_settings.load() if hasattr(voice_settings, "load") else {}
        return str((v or {}).get("live_keys", {}).get("volc") or "") if isinstance(v, dict) else ""
    except Exception:  # noqa: BLE001 - no key is an answer
        return ""


def wav_seconds(path: Path) -> float:
    with wave.open(str(path)) as w:
        return w.getnframes() / float(w.getframerate())


def _to_wav(data: bytes, suffix: str, out: Path) -> float:
    """Any audio a voice returned, as a 24 kHz mono WAV at `out`; its length in seconds."""
    raw = out.with_suffix(suffix)
    raw.write_bytes(data)
    subprocess.run([ffmpeg(), "-y", "-loglevel", "error", "-i", str(raw), "-ac", "1", "-ar", "24000", str(out)], check=True, capture_output=True, creationflags=NO_WINDOW)
    raw.unlink(missing_ok=True)
    return wav_seconds(out)


def _edge(text: str, voice: str) -> bytes:
    """The mp3 the service sends. Raises RuntimeError."""
    import asyncio

    try:
        import edge_tts
    except ImportError as e:
        raise RuntimeError("The edge-tts package is not installed.") from e

    async def run() -> bytes:
        audio = bytearray()
        async for chunk in edge_tts.Communicate(text, voice).stream():
            if chunk["type"] == "audio":
                audio.extend(chunk["data"])
        return bytes(audio)

    last: Exception | None = None
    for _ in range(3):  # the service now and then answers with no audio: a second try nearly always works
        try:
            audio = asyncio.run(run())
            if audio:
                return audio
            last = RuntimeError("no audio")
        except Exception as e:  # noqa: BLE001 - the network or the service: the name says which
            last = e
    raise RuntimeError(f"The neural voice did not answer ({type(last).__name__}).") from last


def _system(text: str) -> bytes:
    from biomni_ui.voice import engines

    return engines.speak_system(text)


def _volc(text: str) -> bytes:
    from biomni_ui.voice import engines

    key = _volc_key()
    if not key:
        raise RuntimeError("No Doubao key is saved.")
    return engines.speak_volc(text, key)


def choose(engine: str, lang: str) -> list[str]:
    """The voices to try, in order, for this choice (the last one is always Windows)."""
    have = available()
    order = [engine] if engine in ("edge", "doubao", "windows") else ["doubao", "edge"]
    return [e for e in order if have.get(e) and e != "windows"] + ["windows"]


def say(text: str, lang: str, wav: Path, engine: str = "auto", *, edge: Callable[..., Any] | None = None, system: Callable[[str], bytes] | None = None) -> tuple[str, float]:
    """One text as one WAV with the first of the voices that works. Returns (voice used, seconds)."""
    edge = edge or _edge
    system = system or _system
    last: Exception | None = None
    for name in choose(engine, lang):
        try:
            if name == "edge":
                return name, _to_wav(edge(text, EDGE_VOICE.get(lang, EDGE_VOICE["zh"])), ".mp3", wav)
            if name == "doubao":
                return name, _to_wav(_volc(text), ".mp3", wav)
            return "windows", _to_wav(system(text), ".wav.tmp", wav)
        except (RuntimeError, OSError, subprocess.CalledProcessError, ImportError) as e:
            last = e
    raise RuntimeError(f"No voice could speak this ({type(last).__name__ if last else 'none'}).")


def sample(engine: str, lang: str, out: Path) -> dict[str, Any]:
    """A short sample of a voice (for choosing one): the WAV at `out`, and which voice spoke it."""
    out.parent.mkdir(parents=True, exist_ok=True)
    name, seconds = say(SAMPLE.get(lang, SAMPLE["zh"]), lang, out, engine)
    return {"engine": name, "seconds": seconds}
