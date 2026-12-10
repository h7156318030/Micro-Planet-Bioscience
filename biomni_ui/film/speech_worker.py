"""The Chinese voices as a worker of the film maker's Node process: python -m biomni_ui.film.speech_worker.

One JSON line in ({"id", "text", "language", "voice"}), one out ({"id", "wav": base64 of a 24 kHz mono WAV} or {"id", "error"}). The requests are answered as they come, on threads, so that
the film maker's two narration lanes can speak at the same time. The text may carry the spaces the film maker puts between Chinese words (they are only for its timing): they are taken out
before the voice reads it, because a voice reads a space between two Chinese characters as a pause.
"""

from __future__ import annotations

import base64
import json
import re
import sys
import tempfile
import threading
from pathlib import Path

from biomni_ui.film import speech

_CJK_GAP = re.compile(r"(?<=[　-〿一-鿿＀-￯]) +(?=[　-〿一-鿿＀-￯])")
_out_lock = threading.Lock()


def desegment(text: str) -> str:
    """The text as it is read: no space between two Chinese characters or marks."""
    return _CJK_GAP.sub("", text or "").strip()


def handle(request: dict, folder: Path) -> dict:
    wav = folder / f"{request['id']}.wav"
    try:
        speech.say(desegment(str(request.get("text") or "")), str(request.get("language") or "zh"), wav, str(request.get("voice") or "auto"))
        return {"id": request["id"], "wav": base64.b64encode(wav.read_bytes()).decode("ascii")}
    except Exception as e:  # noqa: BLE001 - the film maker shows the reason
        return {"id": request["id"], "error": f"{type(e).__name__}: {str(e)[:200]}"}
    finally:
        wav.unlink(missing_ok=True)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdin.reconfigure(encoding="utf-8")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)

        def work(request: dict) -> None:
            reply = handle(request, folder)
            with _out_lock:
                sys.stdout.write(json.dumps(reply) + "\n")
                sys.stdout.flush()

        for line in sys.stdin:
            try:
                request = json.loads(line)
            except ValueError:
                continue
            threading.Thread(target=work, args=(request,), daemon=True).start()


if __name__ == "__main__":
    main()
