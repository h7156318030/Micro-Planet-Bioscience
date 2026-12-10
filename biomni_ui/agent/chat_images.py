"""Pictures sent in the proactive agent's chat. The picture model (Settings → Models) reads the picture; its description goes to the chat model
with the researcher's words, so the agent can answer about the picture. The picture itself is kept in the app's data folder."""

from __future__ import annotations

import base64
import binascii
import re
import uuid
from pathlib import Path
from typing import Callable

ALLOWED = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}
MAX_BYTES = 6 * 1024 * 1024
MAX_DESCRIPTION = 1500  # characters of the picture model's answer that the chat model is given
DATA_URL = re.compile(r"^data:(image/[a-z+]+);base64,(.+)$", re.S)  # the payload is checked by the base64 decoder itself
DEFAULT_QUESTION = "Describe this picture for the researcher, with the details that matter."


def save(data_url: str, folder: Path) -> Path:
    """Writes the picture in the data URL into the folder. Raises ValueError for anything but a PNG, JPEG or WebP picture of a sane size."""
    m = DATA_URL.match((data_url or "").strip())
    if not m or m.group(1) not in ALLOWED:
        raise ValueError("Send a PNG, JPEG or WebP picture.")
    try:
        raw = base64.b64decode(re.sub(r"\s", "", m.group(2)), validate=True)
    except (binascii.Error, ValueError) as e:
        raise ValueError("The picture is not valid base64 data.") from e
    if not raw:
        raise ValueError("The picture is empty.")
    if len(raw) > MAX_BYTES:
        raise ValueError("The picture is larger than 6 MB.")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{uuid.uuid4().hex}{ALLOWED[m.group(1)]}"
    path.write_bytes(raw)
    return path


def describe(path: Path, question: str, target: tuple[str, str, str] | None, read: Callable[..., str]) -> str:
    """What the picture model says about the picture. `target` is (base URL, key, model) of the picture model, or None when none is set."""
    if target is None:
        raise RuntimeError("Choose a picture model in Settings → Models first.")
    base, key, model = target
    text = (read(base, key, model, path, (question or "").strip() or DEFAULT_QUESTION) or "").strip()
    return text[:MAX_DESCRIPTION] or "(the picture model gave no description)"


def compose(text: str, description: str) -> str:
    """The message the chat model receives: the researcher's words, and the picture's description, marked as the picture model's."""
    note = f"[Picture, read by the picture model: {description}]"
    words = (text or "").strip()
    return f"{words}\n\n{note}" if words else note
