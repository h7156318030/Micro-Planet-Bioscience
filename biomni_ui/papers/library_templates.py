"""Library templates the user saved: a prompt with [blanks] to fill in, in one of the library's groups. The built-in templates live in the web
app; these are the user's own. Stored in ui_data/library_templates.json (plain JSON: no keys or secrets in it)."""

from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path
from typing import Any

LEGACY_FILE = Path(__file__).resolve().parent.parent.parent / "ui_data" / "library_templates.json"
FILE = LEGACY_FILE  # where the templates were kept before the library gave them a folder of their own; tests pass their own path
GROUPS = ("review", "design", "analysis", "writing")
MAX_TITLE = 80
MAX_YIELDS = 200
MAX_PROMPT = 4000
MAX_TEMPLATES = 200
_lock = threading.Lock()


def _read(path: Path) -> list[dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [t for t in data if isinstance(t, dict) and t.get("id")] if isinstance(data, list) else []


def _write(path: Path, items: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def _clean(title: Any, group: Any, prompt: Any, yields: Any) -> dict[str, str]:
    """The fields checked and trimmed. A template needs a title and a prompt; the group must be one of the library's groups."""
    out = {
        "title": " ".join(str(title or "").split())[:MAX_TITLE],
        "group": str(group or ""),
        "prompt": str(prompt or "").strip()[:MAX_PROMPT],
        "yields": " ".join(str(yields or "").split())[:MAX_YIELDS],
    }
    if not out["title"]:
        raise ValueError("A template needs a title.")
    if not out["prompt"]:
        raise ValueError("A template needs a prompt.")
    if out["group"] not in GROUPS:
        raise ValueError("The group must be one of: " + ", ".join(GROUPS) + ".")
    return out


def _view(t: dict[str, Any]) -> dict[str, Any]:
    return {"id": t["id"], "title": t.get("title", ""), "group": t.get("group", ""), "prompt": t.get("prompt", ""),
            "yields": t.get("yields", ""), "created": t.get("created", 0), "updated": t.get("updated", 0)}


def store_file() -> Path:
    """The file that keeps the user's templates: research-templates.json in the library's templates folder (the person chooses the folder). Templates saved before that folder existed
    are copied into it the first time."""
    from biomni_ui.store import libraries

    target = libraries.extra_path("research_templates") / "research-templates.json"
    try:
        if not target.exists() and LEGACY_FILE.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(LEGACY_FILE.read_bytes())
    except OSError:
        return LEGACY_FILE
    return target


def list_templates(path: Path | None = None) -> list[dict[str, Any]]:
    """The user's templates, oldest first."""
    path = path or store_file()
    with _lock:
        return [_view(t) for t in _read(path)]


def create(title: str, group: str, prompt: str, yields: str = "", path: Path | None = None) -> dict[str, Any]:
    fields = _clean(title, group, prompt, yields)
    path = path or store_file()
    with _lock:
        items = _read(path)
        if len(items) >= MAX_TEMPLATES:
            raise ValueError("There are too many templates; delete some first.")
        now = time.time()
        item = {"id": uuid.uuid4().hex[:12], **fields, "created": now, "updated": now}
        items.append(item)
        _write(path, items)
    return _view(item)


def update(template_id: str, title: str, group: str, prompt: str, yields: str = "", path: Path | None = None) -> dict[str, Any] | None:
    """Replace a template's fields. None when it does not exist."""
    fields = _clean(title, group, prompt, yields)
    path = path or store_file()
    with _lock:
        items = _read(path)
        for t in items:
            if t["id"] == template_id:
                t.update(fields)
                t["updated"] = time.time()
                _write(path, items)
                return _view(t)
    return None


def delete(template_id: str, path: Path | None = None) -> bool:
    path = path or store_file()
    with _lock:
        items = _read(path)
        kept = [t for t in items if t["id"] != template_id]
        if len(kept) == len(items):
            return False
        _write(path, kept)
    return True
