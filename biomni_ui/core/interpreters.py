"""The Python programs on this computer, and the one the notebook's Python steps run on.

The choice is kept in ui_data/runtime.json. It is not a secret, so it is a plain file. Without a choice the notebook uses the Python
of the Biomni environment (Scripts/python.exe next to this program) or, failing that, the one this program runs on.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

STORE = Path(__file__).resolve().parent.parent.parent / "ui_data" / "runtime.json"


def default_python() -> str:
    """The Python the notebook uses when the user has not chosen one."""
    scripts = Path(sys.prefix) / "Scripts" / "python.exe"
    return str(scripts) if scripts.is_file() else sys.executable


def _load() -> dict[str, Any]:
    try:
        data = json.loads(STORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save(data: dict[str, Any]) -> None:
    STORE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STORE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STORE)


def selected_python() -> str:
    """The Python the notebook's Python steps run on: the user's choice while that file still exists, else the default."""
    chosen = _load().get("python")
    if isinstance(chosen, str) and chosen and os.path.isfile(chosen):
        return chosen
    return default_python()


def _version(path: str) -> str | None:
    try:
        r = subprocess.run([path, "-c", "import sys; print(sys.version.split()[0])"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None


def _candidates() -> list[str]:
    found = [default_python(), sys.executable]
    if os.name == "nt":
        listing = shutil.which("where")
        args = [listing, "python"] if listing else None
    else:
        args = ["which", "-a", "python3"]
    if args:
        try:
            r = subprocess.run(args, capture_output=True, text=True, timeout=8)
            found += [line.strip() for line in r.stdout.splitlines() if line.strip()]
        except (OSError, subprocess.SubprocessError):
            pass
    unique: list[str] = []
    for p in found:
        if p not in unique:
            unique.append(p)
    return unique[:10]


def list_interpreters() -> list[dict[str, Any]]:
    """Each runnable-or-not Python found, marked `current` (the notebook uses it) and `default`."""
    chosen = os.path.normcase(selected_python())
    default = os.path.normcase(default_python())
    items = []
    for path in _candidates():
        if not os.path.exists(path):
            continue
        key = os.path.normcase(path)
        items.append({"path": path, "version": _version(path), "current": key == chosen, "default": key == default})
    return items


def choose(path: str | None) -> str:
    """Makes the notebook use `path`, which must be one of the programs found here and must run. None goes back to the default.
    Returns the Python the notebook now uses. Raises ValueError with a message the page can show."""
    data = _load()
    if not path or not path.strip():
        data.pop("python", None)
        _save(data)
        return selected_python()
    wanted = os.path.normcase(os.path.abspath(path.strip()))
    match = next((p for p in _candidates() if os.path.normcase(p) == wanted), None)
    if match is None:
        raise ValueError("That Python is not one of the programs found on this computer.")
    if _version(match) is None:
        raise ValueError("That Python does not run.")
    data["python"] = match
    _save(data)
    return match
