"""The server's log files in ui_data, for Settings → General → Diagnostics.

Only plain *.log files directly in the data folder are listed, and a file is named by its plain name only, so the
viewer cannot be pointed at anything outside the folder. Reading is a tail: the last part of a file, never all of it.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}\.log$")
MAX_LISTED = 30
MAX_LINES = 1000
TAIL_BYTES = 256 * 1024


def list_logs(root: Path) -> list[dict[str, Any]]:
    """Log files, newest first. Missing folder gives an empty list."""
    if not root.is_dir():
        return []
    rows = []
    for p in root.iterdir():
        if not p.is_file() or p.is_symlink() or not NAME_RE.match(p.name):
            continue
        st = p.stat()
        rows.append({"name": p.name, "bytes": st.st_size, "modified": st.st_mtime})
    rows.sort(key=lambda r: r["modified"], reverse=True)
    return rows[:MAX_LISTED]


class UnknownLog(LookupError):
    """The name is not a log file in the folder."""


def tail(root: Path, name: str, lines: int = 200) -> dict[str, Any]:
    """The last `lines` lines of one log file. Raises UnknownLog for any name that is not a listed log."""
    if not NAME_RE.match(name):
        raise UnknownLog(name)
    path = root / name
    if not path.is_file() or path.is_symlink() or path.parent.resolve() != root.resolve():
        raise UnknownLog(name)
    lines = max(1, min(int(lines), MAX_LINES))
    size = path.stat().st_size
    with path.open("rb") as fh:
        if size > TAIL_BYTES:
            fh.seek(size - TAIL_BYTES)
            fh.readline()  # the first line may start mid-way: drop it
        data = fh.read()
    text = data.decode("utf-8", errors="replace").splitlines()
    return {"name": name, "bytes": size, "truncated": size > TAIL_BYTES or len(text) > lines, "lines": text[-lines:]}
