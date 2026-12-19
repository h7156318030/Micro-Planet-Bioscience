"""Lightweight KB Folder Watcher (M5): detects newly added scientific files.

Pure-stdlib snapshot diffing (zero native C watchers) so it runs reliably on
Windows & macOS without extra dependencies or file-handle leaks.
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

from biomni_ui.store.kb_autodiscover import SCIENTIFIC_EXTS


def snapshot_folder(folder: str | Path, *, max_files: int = 500) -> dict[str, float]:
    """Return {relative_path: mtime} for scientific files in folder (non-destructive)."""
    root = Path(folder)
    if not root.is_dir():
        return {}
    snap: dict[str, float] = {}
    count = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d.lower() not in {"node_modules", "__pycache__", ".git"}]
        for fn in filenames:
            if count >= max_files:
                return snap
            ext = Path(fn).suffix.lower()
            if ext not in SCIENTIFIC_EXTS:
                continue
            fp = Path(dirpath) / fn
            try:
                rel = str(fp.relative_to(root))
                snap[rel] = round(fp.stat().st_mtime, 2)
                count += 1
            except OSError:
                continue
    return snap


def detect_new_files(previous: dict[str, float], current: dict[str, float]) -> list[str]:
    """Return newly added or newly updated relative file paths."""
    changed: list[str] = []
    for rel, mtime in current.items():
        if rel not in previous or mtime > previous[rel] + 0.5:
            changed.append(rel)
    changed.sort()
    return changed


def build_suggestion_cards(folder_name: str, new_files: list[str]) -> list[dict[str, Any]]:
    """Turn newly detected research files into proactive inbox suggestion cards."""
    if not new_files:
        return []
    now = round(time.time(), 2)
    sample = ", ".join(new_files[:4])
    more = f" (+{len(new_files) - 4} more)" if len(new_files) > 4 else ""
    return [{
        "kind": "kb_watcher_update",
        "title": f"{len(new_files)} new research file(s) in {folder_name}",
        "summary": f"Detected: {sample}{more}. Index & summarize key findings?",
        "files": new_files[:20],
        "action": "index_and_summarize",
        "requires_approval": True,
        "created_at": now,
    }]
