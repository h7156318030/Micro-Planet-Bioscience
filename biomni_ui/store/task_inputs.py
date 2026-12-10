"""What a task was given as input: the files, data and earlier sessions the user picked with @ or #, and the project's own files.

Written when the task starts, one JSON file per task in the conversation's trace folder, and read by the Provenance view. These are
what was OFFERED to the task. Which of them it actually opened is in its code steps and execution log, not here.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

KINDS = {"file", "data", "session", "project_file"}
MAX_ITEMS = 40


def _path(folder: Path, task_id: str) -> Path:
    safe = "".join(c for c in str(task_id) if c.isalnum() or c in "-_")[:80] or "task"
    return folder / "execution_trace" / "inputs" / f"{safe}.json"


def clean(items: Any) -> list[dict[str, str]]:
    """Keep the input kinds we record, each once, with a short identifier. Skills and tools are not inputs and are dropped."""
    out: list[dict[str, str]] = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        kind = str(it.get("kind", ""))
        ident = str(it.get("id", ""))[:300]
        if kind in KINDS and ident and {"kind": kind, "id": ident} not in out:
            out.append({"kind": kind, "id": ident})
    return out[:MAX_ITEMS]


def record(folder: Path, task_id: str, items: Any) -> list[dict[str, str]]:
    """Save what the task was given. Nothing is written when there is no input."""
    kept = clean(items)
    if not kept:
        return []
    path = _path(folder, task_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(kept, ensure_ascii=False, indent=2), encoding="utf-8")
    return kept


def read(folder: Path, task_id: str) -> list[dict[str, str]]:
    """The inputs of a task; an empty list when none were recorded or the file cannot be read."""
    path = _path(folder, task_id)
    if not path.exists():
        return []
    try:
        return clean(json.loads(path.read_text(encoding="utf-8")))
    except (ValueError, OSError):
        return []
