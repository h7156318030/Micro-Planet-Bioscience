"""Speech engines that run on this computer, so that voice works with no key and no cloud service.

- Speech to text: SenseVoice (Chinese, English, Japanese, Korean, Cantonese) through sherpa-onnx. It is an optional pack: a small library and a
  model of about 230 MB. Nothing is downloaded until the researcher chooses to install it (Settings → Voice, or the offer in the voice chat); the
  pack can be removed again.
- Text to speech: the voices Windows already has (the System.Speech voices, for example Microsoft Huihui for Chinese). No download.
- Audio in any common format (the browser's recordings, WeChat's voice messages after decoding) is turned into 16 kHz mono PCM with the
  ffmpeg that ships inside imageio-ffmpeg, or the one on the PATH.

The audio API (models/voice.py) and the browser's own voices stay available as the other choices; this module is the third: all on this computer.
"""

from __future__ import annotations

import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import requests

from biomni_ui.core import paths

PACK_ID = "speech-recognition"
PACK_LABEL = "Offline speech recognition (SenseVoice)"
HF = "https://huggingface.co/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/resolve/main/"
# (file, the smallest size it can have when complete): a short file is a broken download
MODEL_FILES: list[tuple[str, int]] = [("model.int8.onnx", 200_000_000), ("tokens.txt", 100_000)]
PACK_MB = 230
LIBRARIES = ["sherpa-onnx"]
SILK_LIBRARIES = ["pilk"]  # decodes WeChat voice messages (voice/silk.py)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SEGMENT_S = 50  # a recording longer than this is read in pieces
MAX_TTS_CHARS = 1500


def pack_dir() -> Path:
    return paths.data_dir() / "voice-packs" / "sensevoice-int8"


# ---- audio ---------------------------------------------------------------------------------------------------------------------


def ffmpeg_exe() -> str | None:
    """The ffmpeg program: the one inside imageio-ffmpeg, else one on the PATH; None when there is neither."""
    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            return exe
    except Exception:
        pass
    return shutil.which("ffmpeg")


def to_pcm16k(data: bytes) -> bytes:
    """The audio (any format ffmpeg reads) as 16 kHz mono signed 16-bit PCM. Raises RuntimeError with a readable reason."""
    exe = ffmpeg_exe()
    if not exe:
        raise RuntimeError("No audio converter is available (ffmpeg).")
    if not data:
        raise RuntimeError("The recording is empty.")
    try:
        done = subprocess.run([exe, "-v", "error", "-i", "pipe:0", "-f", "s16le", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1", "pipe:1"],
                              input=data, capture_output=True, timeout=120, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise RuntimeError("The recording could not be converted.") from e
    if done.returncode != 0 or not done.stdout:
        raise RuntimeError("The recording could not be read as audio.")
    return done.stdout


def pcm_to_wav(pcm: bytes, rate: int = 16000) -> bytes:
    """Raw 16-bit mono PCM as a WAV file's bytes."""
    import io
    import wave

    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


# ---- the speech recognition pack -----------------------------------------------------------------------------------------------

_state: dict[str, Any] = {"state": "idle", "step": "", "done": 0, "total": 0, "error": "", "warning": "", "started": 0.0}
_lock = threading.Lock()
_cancel = threading.Event()
_thread: threading.Thread | None = None
_recognizer = None
_recognizer_lock = threading.Lock()


def library_ready() -> bool:
    return importlib.util.find_spec("sherpa_onnx") is not None


def model_ready() -> bool:
    d = pack_dir()
    return all((d / name).exists() and (d / name).stat().st_size >= minimum for name, minimum in MODEL_FILES)


def recognition_ready() -> bool:
    return library_ready() and model_ready()


def status() -> dict[str, Any]:
    """What the pack is now: whether the library and the model are there, whether it is being installed, and how far it has got."""
    with _lock:
        install = dict(_state)
    return {
        "id": PACK_ID, "label": PACK_LABEL, "size_mb": PACK_MB, "installed": recognition_ready(), "library": library_ready(), "model": model_ready(),
        "converter": ffmpeg_exe() is not None, "silk_decoder": importlib.util.find_spec("pilk") is not None, "install": install,
    }


def _set(**kw: Any) -> None:
    with _lock:
        _state.update(kw)


def _download(name: str, minimum: int) -> None:
    """One model file, resuming a part that is already on disk. Progress is counted across the whole pack."""
    d = pack_dir()
    d.mkdir(parents=True, exist_ok=True)
    final, part = d / name, d / (name + ".part")
    if final.exists() and final.stat().st_size >= minimum:
        return
    have = part.stat().st_size if part.exists() else 0
    headers = {"Range": f"bytes={have}-"} if have else {}
    try:
        with requests.get(HF + name, headers=headers, stream=True, timeout=(20, 60)) as r:
            if r.status_code == 416:  # the part is already the whole file
                part.replace(final)
                return
            if r.status_code not in (200, 206):
                raise RuntimeError(f"The model server answered {r.status_code}.")
            if r.status_code == 200:  # the server ignored the range: start again
                have = 0
            mode = "ab" if have else "wb"
            with open(part, mode) as f:
                for chunk in r.iter_content(1 << 20):
                    if _cancel.is_set():
                        raise RuntimeError("The download was stopped.")
                    if chunk:
                        f.write(chunk)
                        with _lock:
                            _state["done"] += len(chunk)
    except requests.RequestException as e:
        raise RuntimeError("The model could not be downloaded. Check the network and try again; the download resumes where it stopped.") from e
    if part.stat().st_size < minimum:
        raise RuntimeError("The downloaded model is incomplete. Try again.")
    part.replace(final)


def _pip_install(libs: list[str]) -> None:
    done = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-input", *libs],
                          capture_output=True, text=True, timeout=900, creationflags=NO_WINDOW)
    if done.returncode != 0:
        raise RuntimeError("The recognition library could not be installed: " + (done.stderr or done.stdout or "").strip().splitlines()[-1][:200])
    importlib.invalidate_caches()


def _install() -> None:
    global _recognizer
    try:
        if not library_ready():
            _set(step="library")
            _pip_install(LIBRARIES)
            if not library_ready():
                raise RuntimeError("The recognition library was installed but cannot be loaded.")
        warning = ""
        if importlib.util.find_spec("pilk") is None:  # the decoder for WeChat voice messages: small, and not needed for the browser's voice
            _set(step="decoder")
            try:
                _pip_install(SILK_LIBRARIES)
            except RuntimeError:
                warning = "The WeChat voice decoder could not be installed; WeChat voice messages cannot be read yet."
        total = 0
        for name, minimum in MODEL_FILES:
            part = pack_dir() / (name + ".part")
            total += max(minimum, 0)
        _set(step="model", done=sum((pack_dir() / (n + ".part")).stat().st_size for n, _ in MODEL_FILES if (pack_dir() / (n + ".part")).exists()),
             total=total)
        for name, minimum in MODEL_FILES:
            _download(name, minimum)
        with _recognizer_lock:
            _recognizer = None
        _set(state="done", step="", error="", warning=warning)
    except Exception as e:  # shown to the researcher as it is: the install can be started again
        _set(state="error", error=str(e)[:300])


def start_install() -> dict[str, Any]:
    """Starts installing the pack in the background (once). Returns the status. The researcher chose this: nothing calls it on its own."""
    global _thread
    with _lock:
        if _state["state"] != "running" and not recognition_ready():  # the state is the truth: a thread that has just ended may still look alive
            _cancel.clear()
            _state.update(state="running", step="library", done=0, total=0, error="", warning="", started=time.time())
            _thread = threading.Thread(target=_install, name="voice-pack-install", daemon=True)
            _thread.start()
    return status()


def cancel_install() -> dict[str, Any]:
    _cancel.set()
    return status()


def remove_pack() -> dict[str, Any]:
    """Deletes the model (the library stays: it is a few megabytes). Only this pack's own folder is removed."""
    global _recognizer
    d = pack_dir()
    if d.name == "sensevoice-int8" and d.parent.name == "voice-packs" and d.exists():
        shutil.rmtree(d, ignore_errors=True)
    with _recognizer_lock:
        _recognizer = None
    _set(state="idle", step="", done=0, total=0, error="")
    return status()


def _get_recognizer():
    global _recognizer
    with _recognizer_lock:
        if _recognizer is None:
            import sherpa_onnx

            d = pack_dir()
            _recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(
                model=str(d / "model.int8.onnx"), tokens=str(d / "tokens.txt"), use_itn=True, language="", num_threads=min(4, os.cpu_count() or 2), debug=False)
        return _recognizer


TAGS = re.compile(r"<\|[^|]*\|>")


def transcribe_pcm(pcm: bytes) -> str:
    """The words in 16 kHz mono 16-bit PCM, heard by the SenseVoice model on this computer."""
    if not recognition_ready():
        raise RuntimeError("The offline speech recognition pack is not installed.")
    import numpy as np

    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    if len(samples) < 1600:  # under a tenth of a second
        return ""
    rec = _get_recognizer()
    pieces: list[str] = []
    step = SEGMENT_S * 16000
    for start in range(0, len(samples), step):
        stream = rec.create_stream()
        stream.accept_waveform(16000, samples[start:start + step])
        rec.decode_stream(stream)
        pieces.append(TAGS.sub("", stream.result.text).strip())
    return " ".join(p for p in pieces if p).strip()


def transcribe(data: bytes) -> str:
    """The words in a recording of any common format (the browser's webm, a WeChat voice message decoded to WAV)."""
    return transcribe_pcm(to_pcm16k(data))


# ---- the system voice ----------------------------------------------------------------------------------------------------------

_SPEAK_PS = r"""
param([string]$TextFile, [string]$Out, [string]$Prefer, [int]$Rate)
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$v = $s.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -like "$Prefer*" } | Select-Object -First 1
if ($v) { $s.SelectVoice($v.VoiceInfo.Name) }
$s.Rate = $Rate
$s.SetOutputToWaveFile($Out)
$s.Speak([System.IO.File]::ReadAllText($TextFile, [System.Text.Encoding]::UTF8))
$s.Dispose()
"""

_LIST_PS = r"""
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.GetInstalledVoices() | Where-Object { $_.Enabled } | ForEach-Object { $_.VoiceInfo.Name + '|' + $_.VoiceInfo.Culture.Name }
$s.Dispose()
"""


def _powershell(script: str, *args: str, timeout: float = 60) -> subprocess.CompletedProcess:
    with tempfile.TemporaryDirectory() as d:
        ps = Path(d) / "run.ps1"
        ps.write_text(script, encoding="utf-8")
        return subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(ps), *args],
                              capture_output=True, text=True, timeout=timeout, creationflags=NO_WINDOW)


def system_voices() -> list[dict[str, str]]:
    """The voices Windows has: [{"name", "culture"}]. Empty on another system or when they cannot be listed."""
    if os.name != "nt":
        return []
    try:
        done = _powershell(_LIST_PS, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return []
    out = []
    for line in (done.stdout or "").splitlines():
        if "|" in line:
            name, culture = line.strip().split("|", 1)
            out.append({"name": name, "culture": culture})
    return out


def speakable(text: str) -> str:
    """The text as it is read aloud: code, links, pictures and the marks of markdown left out."""
    t = re.sub(r"```.*?```", " ", text or "", flags=re.S)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", t)
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"https?://\S+", " ", t)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"^[#>\-\*\s]+", "", t, flags=re.M)
    t = re.sub(r"[*_~|]+", "", t)
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{2,}", "。\n", t)
    return t.strip()[:MAX_TTS_CHARS]


def _cjk_share(text: str) -> float:
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return 0.0
    return sum(1 for c in letters if "一" <= c <= "鿿") / len(letters)


def speak_system(text: str, speed: float = 1.0) -> bytes:
    """The text spoken by a Windows voice (Chinese text by a Chinese voice, other text by an English one) as WAV bytes. Raises RuntimeError."""
    if os.name != "nt":
        raise RuntimeError("The system voice is available on Windows only. Choose the audio API or the browser's voices.")
    said = speakable(text)
    if not said:
        raise RuntimeError("There is nothing to read aloud.")
    prefer = "zh" if _cjk_share(said) >= 0.3 else "en"
    rate = max(-10, min(10, round((float(speed or 1.0) - 1.0) * 6)))
    with tempfile.TemporaryDirectory() as d:
        src, out = Path(d) / "text.txt", Path(d) / "speech.wav"
        src.write_text(said, encoding="utf-8")
        try:
            done = _powershell(_SPEAK_PS, "-TextFile", str(src), "-Out", str(out), "-Prefer", prefer, "-Rate", str(rate), timeout=90)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise RuntimeError("The system voice did not answer in time.") from e
        if done.returncode != 0 or not out.exists() or out.stat().st_size < 100:
            raise RuntimeError("The system voice could not speak this.")
        return out.read_bytes()


# ---- the Microsoft Edge online voices ------------------------------------------------------------------------------------------

# The natural voices of Microsoft's read-aloud service. No key; it needs the network. The package edge-tts talks to it.
EDGE_VOICES: list[dict[str, str]] = [
    {"id": "zh-CN-XiaoxiaoNeural", "label": "晓晓（普通话，女，温暖）"},
    {"id": "zh-CN-XiaoyiNeural", "label": "晓伊（普通话，女，活泼）"},
    {"id": "zh-CN-YunxiNeural", "label": "云希（普通话，男，年轻）"},
    {"id": "zh-CN-YunjianNeural", "label": "云健（普通话，男，沉稳）"},
    {"id": "zh-CN-YunyangNeural", "label": "云扬（普通话，男，新闻播报）"},
    {"id": "zh-HK-HiuMaanNeural", "label": "晓曼（粤语，女）"},
    {"id": "en-US-AriaNeural", "label": "Aria（English, female）"},
    {"id": "en-US-JennyNeural", "label": "Jenny（English, female）"},
    {"id": "en-US-GuyNeural", "label": "Guy（English, male）"},
]
EDGE_VOICE_RE = re.compile(r"[a-z]{2,3}-[A-Za-z]{2,4}-[A-Za-z0-9]+Neural")
DEFAULT_EDGE_VOICE = "zh-CN-XiaoxiaoNeural"


def speak_edge(text: str, voice: str = DEFAULT_EDGE_VOICE, speed: float = 1.0) -> bytes:
    """The text read by a Microsoft Edge voice, as MP3 bytes (no key; needs the network). Raises RuntimeError with a readable reason."""
    import asyncio

    try:
        import edge_tts
    except ImportError as e:
        raise RuntimeError("The edge-tts package is not installed (pip install edge-tts).") from e
    said = speakable(text)
    if not said:
        raise RuntimeError("There is nothing to read aloud.")
    if not EDGE_VOICE_RE.fullmatch(voice or ""):
        voice = DEFAULT_EDGE_VOICE
    rate = f"{max(-50, min(100, round((float(speed or 1.0) - 1.0) * 100))):+d}%"

    async def run() -> bytes:
        buf = bytearray()
        async for chunk in edge_tts.Communicate(said, voice, rate=rate).stream():
            if chunk["type"] == "audio":
                buf.extend(chunk["data"])
        return bytes(buf)

    last: Exception | None = None
    for attempt in range(3):  # the service now and then answers a request with no audio at all (NoAudioReceived): a second try nearly always works
        try:
            data = asyncio.run(run())
            if data:
                return data
            last = RuntimeError("no audio")
        except Exception as e:  # the network, or the service refused the voice: the reason is the exception's name
            last = e
        time.sleep(0.4 * (attempt + 1))
    raise RuntimeError(f"The Edge voice could not speak this ({type(last).__name__}).") from last


# ---- the Volcengine Doubao voices (speech synthesis 2.0) ------------------------------------------------------------------------

# The same Doubao voices the live voice conversation speaks with, for reading the replies aloud. It uses the Volcengine key saved for the live voice.
VOLC_TTS_URL = "https://openspeech.bytedance.com/api/v3/tts/unidirectional"
VOLC_VOICES: list[dict[str, str]] = [
    {"id": "zh_female_vv_uranus_bigtts", "label": "Vivi（普通话，女，与豆包实时语音同一音色）"},
    {"id": "zh_female_xiaohe_uranus_bigtts", "label": "小何（普通话，女）"},
    {"id": "zh_female_meilinvyou_uranus_bigtts", "label": "魅力女友（普通话，女）"},
    {"id": "zh_female_tianmeixiaoyuan_uranus_bigtts", "label": "甜美小源（普通话，女）"},
    {"id": "zh_male_m191_uranus_bigtts", "label": "云舟（普通话，男）"},
    {"id": "zh_male_taocheng_uranus_bigtts", "label": "小天（普通话，男）"},
    {"id": "zh_male_ruyayichen_uranus_bigtts", "label": "儒雅逸辰（普通话，男）"},
]
VOLC_VOICE_RE = re.compile(r"[a-z]{2}_(?:fe)?male_[A-Za-z0-9_]+_bigtts")
DEFAULT_VOLC_VOICE = "zh_female_vv_uranus_bigtts"


def speak_volc(text: str, key: str, voice: str = DEFAULT_VOLC_VOICE, speed: float = 1.0) -> bytes:
    """The text read by a Doubao voice (Volcengine speech synthesis 2.0), as MP3 bytes. Raises RuntimeError with a readable reason."""
    import base64
    import json
    import uuid

    import requests

    if not key:
        raise RuntimeError("Add the Volcengine key in Settings → Voice first (the key of the live voice).")
    said = speakable(text)
    if not said:
        raise RuntimeError("There is nothing to read aloud.")
    if not VOLC_VOICE_RE.fullmatch(voice or ""):
        voice = DEFAULT_VOLC_VOICE
    rate = max(-50, min(100, round((float(speed or 1.0) - 1.0) * 100)))
    body = {"user": {"uid": "biomni-desk"},
            "req_params": {"text": said[:1500], "speaker": voice, "audio_params": {"format": "mp3", "sample_rate": 24000, "speech_rate": rate}}}
    headers = {"X-Api-Key": key, "X-Api-Resource-Id": "seed-tts-2.0", "Content-Type": "application/json", "X-Api-Request-Id": str(uuid.uuid4())}
    last = "no audio"
    for attempt in range(2):
        audio = bytearray()
        try:
            r = requests.post(VOLC_TTS_URL, headers=headers, json=body, timeout=40, stream=True)
            if r.status_code in (401, 403):
                raise RuntimeError("The Volcengine key was refused for speech synthesis 2.0: open that service in the Volcengine console.")
            for line in r.iter_lines():
                if not line:
                    continue
                try:
                    j = json.loads(line)
                except ValueError:
                    continue
                if j.get("data"):
                    audio.extend(base64.b64decode(j["data"]))
                elif j.get("code") not in (None, 0, 20000000):
                    last = str(j.get("message") or j.get("code"))
            if audio:
                return bytes(audio)
        except RuntimeError:
            raise
        except Exception as e:
            last = type(e).__name__
        time.sleep(0.4 * (attempt + 1))
    raise RuntimeError(f"The Doubao voice could not speak this ({last}).")


def engines() -> dict[str, Any]:
    """What can be used here now: the recognition pack, the converter and the system voices. Settings shows it; the voice chat checks it."""
    voices = system_voices()
    return {
        "recognition": status(),
        "system_voice": {"available": bool(voices), "voices": voices, "platform": os.name},
    }
