"""WeChat's voice messages are SILK audio (Tencent's codec). This turns one into a WAV file the speech recognition can read.

The decoder is the small `pilk` library. It is installed with the offline speech recognition pack (voice/engines.py); without it a WeChat voice
message cannot be decoded, and the researcher is told so. Audio that is not SILK (an AMR, MP3 or WAV recording) goes straight to ffmpeg.
"""

from __future__ import annotations

import importlib.util
import tempfile
from pathlib import Path

from biomni_ui.voice import engines

SILK_MARKS = (b"#!SILK_V3", b"#!SILK")  # the stream starts with this, after one stray byte in WeChat's files
SILK_RATE = 24000  # the rate WeChat's voice is recorded at
LIBRARY = "pilk"


class DecoderMissing(RuntimeError):
    """The SILK decoder is not installed."""


def decoder_ready() -> bool:
    return importlib.util.find_spec("pilk") is not None


def is_silk(data: bytes) -> bool:
    head = data[:16]
    return any(mark in head for mark in SILK_MARKS)


def decode_to_pcm(data: bytes, rate: int = SILK_RATE) -> bytes:
    """SILK bytes as 16-bit mono PCM at `rate`. Raises DecoderMissing, or RuntimeError when the stream cannot be decoded."""
    if not decoder_ready():
        raise DecoderMissing("The WeChat voice decoder is not installed. Install the offline speech recognition pack in Settings → Voice.")
    import pilk

    with tempfile.TemporaryDirectory() as d:
        src, out = Path(d) / "voice.silk", Path(d) / "voice.pcm"
        src.write_bytes(data)
        try:
            pilk.decode(str(src), str(out), pcm_rate=rate)
        except Exception as e:  # the library raises its own error types for a damaged stream
            raise RuntimeError("The voice message could not be decoded.") from e
        pcm = out.read_bytes() if out.exists() else b""
    if len(pcm) < 1000:
        raise RuntimeError("The voice message is empty.")
    return pcm


def to_wav(data: bytes, rate: int = SILK_RATE) -> bytes:
    """A voice message as a WAV file: SILK is decoded here, any other audio is converted by ffmpeg."""
    if is_silk(data):
        return engines.pcm_to_wav(decode_to_pcm(data, rate), rate)
    return engines.pcm_to_wav(engines.to_pcm16k(data), 16000)
