"""How much disk the app's data folder (ui_data) uses, grouped in terms the user knows.

The folder grows without a visible owner: a browser profile, a literature-search environment and backups can each be
hundreds of megabytes. This module only measures; it never deletes anything. Symbolic links are not followed, so a
link cannot make the measurement leave the folder.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

# Known folders, with the group they report under. Anything else in the folder is "other".
GROUPS: dict[str, str] = {
    "browser_profile": "browser",
    "paperqa_venv": "literature",
    "backups": "backups",
}
LABELS: dict[str, str] = {
    "database": "Conversations and settings database",
    "logs": "Server logs",
    "browser": "Browser profile",
    "literature": "Literature search environment",
    "backups": "Backups",
    "other": "Everything else",
}
DB_PREFIX = "biomni_ui.db"


def _tree_size(path: Path) -> tuple[int, int]:
    """(bytes, files) under a folder, without following links. Unreadable entries count as zero."""
    total = 0
    files = 0
    for dirpath, _dirs, names in os.walk(path, followlinks=False):
        for name in names:
            full = Path(dirpath) / name
            try:
                if full.is_symlink() or not full.is_file():
                    continue
                total += full.stat().st_size
                files += 1
            except OSError:
                continue
    return total, files


def _group_of(entry: Path) -> str:
    if entry.is_dir():
        return GROUPS.get(entry.name, "other")
    if entry.name.startswith(DB_PREFIX):
        return "database"
    if entry.suffix.lower() == ".log":
        return "logs"
    return "other"


def usage(root: Path) -> dict[str, Any]:
    """Sizes per group, largest first. An empty or missing folder reports zero everywhere."""
    sums: dict[str, dict[str, int]] = {}
    if root.is_dir():
        for entry in sorted(root.iterdir()):
            if entry.is_symlink():
                continue
            group = _group_of(entry)
            if entry.is_dir():
                size, files = _tree_size(entry)
            else:
                try:
                    size, files = entry.stat().st_size, 1
                except OSError:
                    continue
            bucket = sums.setdefault(group, {"bytes": 0, "files": 0})
            bucket["bytes"] += size
            bucket["files"] += files
    items = [
        {"key": key, "label": LABELS[key], "bytes": v["bytes"], "files": v["files"]}
        for key, v in sums.items()
    ]
    items.sort(key=lambda i: i["bytes"], reverse=True)
    return {"total_bytes": sum(i["bytes"] for i in items), "items": items}
