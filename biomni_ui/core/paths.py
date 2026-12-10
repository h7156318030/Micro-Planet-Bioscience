"""Where the app keeps its data (PLAN.md P7): the program folder holds only the code and one small pointer file; the data folder holds the
databases and settings, the library (papers, PDFs, extracted text, folder files) and the work files (task results and uploads).

The pointer is ui_data/data_root.json, {"root": "<folder>"}. Without it, the data stays where it has always been (the program's ui_data
folder), so nothing moves by itself. A chosen folder gets three parts: data/, library/ and work/. Modules that need a location ask this
module for it; moving the data is a separate, confirmed step (it copies, checks and keeps the old copy).
"""

from __future__ import annotations

import json
from pathlib import Path

PROGRAM = Path(__file__).resolve().parent.parent.parent  # the program folder (code, the virtual environment, the web build)
POINTER = PROGRAM / "ui_data" / "data_root.json"


def _chosen_root() -> Path | None:
    try:
        raw = json.loads(POINTER.read_text(encoding="utf-8")).get("root", "")
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(raw, str) or not raw.strip():
        return None
    root = Path(raw.strip())
    return root if root.is_absolute() else None


def data_root() -> Path:
    """The folder that holds the data: the chosen one, or the program's ui_data folder when none is chosen (the default)."""
    return _chosen_root() or (PROGRAM / "ui_data")


def is_default() -> bool:
    """True while the data is still in the program's ui_data folder (nothing has been moved)."""
    return _chosen_root() is None


def data_dir() -> Path:
    """Databases, settings and secrets. Under the default it is the ui_data folder itself, as before."""
    return data_root() if is_default() else data_root() / "data"


def library_dir() -> Path:
    """The library: papers, PDFs, extracted text and the folder files. Under the default it is the ui_data folder, as before."""
    return data_root() if is_default() else data_root() / "library"


def work_dir() -> Path:
    """Task results and uploads. Under the default it is the workspace folder next to the program, as before."""
    return PROGRAM.parent / "workspace" if is_default() else data_root() / "work"


def set_root(folder: str) -> Path:
    """Records the chosen data folder in the pointer. It only records: nothing is moved here. The folder must be absolute and not inside
    the program folder."""
    root = Path(folder.strip())
    if not root.is_absolute():
        raise ValueError("The data folder must be an absolute path.")
    try:
        root.resolve().relative_to(PROGRAM.resolve())
    except ValueError:
        pass
    else:
        raise ValueError("The data folder must be outside the program folder.")
    POINTER.parent.mkdir(parents=True, exist_ok=True)
    POINTER.write_text(json.dumps({"root": str(root)}, ensure_ascii=False, indent=2), encoding="utf-8")
    return root


def clear_root() -> None:
    """Goes back to the default: the pointer is removed, and the data is read from the program's ui_data folder again."""
    try:
        POINTER.unlink()
    except FileNotFoundError:
        pass
