"""Look at a picture with the ChatGPT account model, when no separate image model is set in Settings.

The ChatGPT backend accepts images in the Responses API (an input_image with a data address), so the same account that runs
the task can judge a rendered slide or a figure. Only a file inside the workspace or uploads reaches this function (the caller checks).
"""

from __future__ import annotations

import base64
import io
from pathlib import Path

SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
MAX_BYTES = 8_000_000
INSTRUCTIONS = "You check pictures carefully and answer briefly and concretely."


def _data_url(path: Path) -> str:
    raw = path.read_bytes()
    mime = {".png": "image/png", ".gif": "image/gif", ".webp": "image/webp"}.get(path.suffix.lower(), "image/jpeg")
    if path.suffix.lower() == ".webp":  # convert, so every backend that reads PNG or JPEG accepts it
        from PIL import Image

        with Image.open(io.BytesIO(raw)) as im:
            buf = io.BytesIO()
            im.convert("RGBA").save(buf, format="PNG")
        raw, mime = buf.getvalue(), "image/png"
    return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"


def describe(path: Path, question: str, model: str) -> str:
    """The model's answer about one picture. Raises RuntimeError with a readable message when it cannot be done."""
    from biomni_ui.agent import native_agent

    if path.suffix.lower() not in SUFFIXES:
        raise RuntimeError("This is not a picture file (use png, jpg, gif or webp).")
    if path.stat().st_size > MAX_BYTES:
        raise RuntimeError(f"The picture is too large (the limit is {MAX_BYTES // 1_000_000} MB).")
    question = question.strip() or "Describe this picture in detail, including any labels, numbers and axis titles."
    items = [{"role": "user", "content": [{"type": "input_text", "text": question}, {"type": "input_image", "image_url": _data_url(path)}]}]
    output, _meta = native_agent.call_model(model, "low", INSTRUCTIONS, items, [])
    texts = [native_agent.message_text(item) for item in output if item.get("type") == "message"]
    answer = "\n".join(t for t in texts if t).strip()
    if not answer:
        raise RuntimeError("The model returned no answer about this picture.")
    return answer
