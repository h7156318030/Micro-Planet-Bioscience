"""Admission-frozen 80/20 tool-result truncation & paginated reader (Open-Science tool-results.js pattern).

Why this dramatically improves speed and cost:
1. Tool outputs are shortened ONCE at admission and NEVER rewritten on later turns -> preserves the exact
   byte prefix required for 85-95% Anthropic / OpenAI / DeepSeek Prompt Cache hit rates.
2. Uses 80% head + 20% tail retention so BOTH headers/top hits AND final totals/errors stay visible.
3. Preserves structured `_handoff` continuation metadata (pagination cursors, IDs) even when shortened.
4. Appends an explicit anti-repeat directive ("Do not repeat the original tool; use read_tool_result(...)"),
   eliminating wasted duplicate API calls.
"""

from __future__ import annotations

import json
import threading
from typing import Any

DEFAULT_MAX_CHARS = 18_000
DEFAULT_MAX_LINES = 400
MAX_PAGE_LIMIT = 8192

_LOCK = threading.Lock()
_STORE: dict[str, str] = {}
_MAX_STORED = 200


def _extract_handoff(text: str) -> str | None:
    stripped = text.strip()
    if not stripped.startswith("{"):
        return None
    try:
        obj = json.loads(stripped)
        if isinstance(obj, dict) and "_handoff" in obj:
            return json.dumps({"_handoff": obj["_handoff"]}, ensure_ascii=False)
    except Exception:
        return None
    return None


def freeze_tool_result(
    text: str,
    call_id: str,
    *,
    max_chars: int = DEFAULT_MAX_CHARS,
    max_lines: int = DEFAULT_MAX_LINES,
) -> tuple[str, bool]:
    """Freeze a tool result ONCE at admission. Returns (model_facing_text, was_shortened)."""
    raw = str(text or "")
    lines = raw.count("\n") + 1
    if len(raw) <= max_chars and lines <= max_lines:
        return raw, False

    # Store full authoritative original for paginated `read_tool_result`
    with _LOCK:
        _STORE[call_id] = raw
        if len(_STORE) > _MAX_STORED:
            oldest = next(iter(_STORE))
            _STORE.pop(oldest, None)

    handoff = _extract_handoff(raw)
    marker = (
        f"\n[Tool output shortened at admission. Original length: {len(raw)} characters ({lines} lines). "
        f"If the visible evidence is sufficient, continue without reading more. "
        f'If required information is missing, call read_tool_result(call_id="{call_id}", offset=..., limit=4000). '
        f"Do not repeat the original tool to retrieve its result.]"
    )
    budget = max(800, max_chars - len(marker) - (len(handoff) + 2 if handoff else 0))
    head_len = int(budget * 0.8)
    tail_len = max(200, budget - head_len)

    head_part = raw[:head_len]
    tail_part = raw[-tail_len:] if tail_len > 0 else ""
    body = f"{head_part}\n[… {len(raw) - head_len - tail_len} characters omitted …]\n{tail_part}"
    if handoff:
        body = f"{handoff}\n{body}"
    return body + marker, True


def read_tool_result_page(call_id: str, offset: int = 0, limit: int = 4000) -> dict[str, Any]:
    """Paginated read over the stored full authoritative tool result."""
    off = max(0, int(offset))
    lim = max(1, min(int(limit), MAX_PAGE_LIMIT))
    with _LOCK:
        full = _STORE.get(call_id)
    if full is None:
        return {"error": f"No stored full result found for call_id={call_id!r}.", "text": "", "nextOffset": None}
    chunk = full[off : off + lim]
    next_off = off + len(chunk) if off + len(chunk) < len(full) else None
    return {
        "call_id": call_id,
        "offset": off,
        "limit": lim,
        "total_chars": len(full),
        "nextOffset": next_off,
        "text": chunk,
    }
