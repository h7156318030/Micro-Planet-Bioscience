"""The library's trash (回收站): everything the user deletes from the library goes here first and can be brought back.

What lands here, by kind:
- paper: a paper moved out of the paper library (it keeps its row, marked trashed; papers.py owns it, this module only lists and restores it);
- folder: a folder taken out of the library (only the app's link to it; the folder on disk is never touched);
- file: a file deleted from a library folder (the file itself is moved into ui_data/library_trash, and moved back by Restore);
- site: an important website;
- template: a research template of the user's;
- collection: a collection of papers (not the papers).

Each trashed thing other than a paper is one row of library_trash with the details needed to put it back (a JSON payload). "Delete for good" removes the row and, for a file, the
stored copy. Nothing here ever deletes a folder the user chose.
"""

from __future__ import annotations

import json
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

from biomni_ui.store import notes

KINDS = ("paper", "folder", "file", "site", "template", "collection")
FILES = Path(__file__).resolve().parent.parent.parent / "ui_data" / "library_trash"


def _connect():
    db = notes._connect()
    db.execute("CREATE TABLE IF NOT EXISTS library_trash (id TEXT PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL, subtitle TEXT NOT NULL DEFAULT '', "
               "payload TEXT NOT NULL DEFAULT '{}', deleted REAL NOT NULL)")
    return db


def put(kind: str, title: str, subtitle: str = "", payload: dict[str, Any] | None = None) -> str:
    """Records something that was deleted. Returns the id of the trash entry."""
    if kind not in KINDS or kind == "paper":
        raise ValueError(f"Cannot trash a {kind}.")
    tid = uuid.uuid4().hex[:12]
    db = _connect()
    try:
        db.execute("INSERT INTO library_trash (id, kind, title, subtitle, payload, deleted) VALUES (?,?,?,?,?,?)",
                   (tid, kind, str(title or "")[:300], str(subtitle or "")[:300], json.dumps(payload or {}, ensure_ascii=False), time.time()))
        db.commit()
    finally:
        db.close()
    return tid


def get(tid: str) -> dict[str, Any] | None:
    db = _connect()
    try:
        r = db.execute("SELECT * FROM library_trash WHERE id=?", (tid,)).fetchone()
    finally:
        db.close()
    return _view(r) if r else None


def _view(r: Any) -> dict[str, Any]:
    try:
        payload = json.loads(r["payload"] or "{}")
    except ValueError:
        payload = {}
    return {"id": r["id"], "kind": r["kind"], "title": r["title"], "subtitle": r["subtitle"], "deleted": r["deleted"], "payload": payload}


def listing() -> list[dict[str, Any]]:
    """Every trashed thing, newest first: the entries of this table and the papers in the paper trash (id "paper:<id>"). The payload is left out of the list."""
    db = _connect()
    try:
        rows = db.execute("SELECT * FROM library_trash ORDER BY deleted DESC").fetchall()
    finally:
        db.close()
    items = [{k: v for k, v in _view(r).items() if k != "payload"} for r in rows]
    try:
        from biomni_ui.papers import papers as ui_papers

        for p in ui_papers.list_trash():
            items.append({"id": f"paper:{p['id']}", "kind": "paper", "title": p.get("title") or p["id"], "subtitle": " · ".join(str(x) for x in (p.get("journal"), p.get("year")) if x),
                          "deleted": float(p.get("added") or 0)})
    except Exception:  # noqa: BLE001 - the other kinds are still shown
        pass
    items.sort(key=lambda x: x["deleted"], reverse=True)
    return items


def count() -> int:
    return len(listing())


def _forget(tid: str) -> None:
    db = _connect()
    try:
        db.execute("DELETE FROM library_trash WHERE id=?", (tid,))
        db.commit()
    finally:
        db.close()


def stash_file(source: Path) -> Path:
    """Moves a file into the trash folder (under its own id) and returns where it is now."""
    box = FILES / uuid.uuid4().hex[:12]
    box.mkdir(parents=True, exist_ok=True)
    dest = box / source.name
    shutil.move(str(source), str(dest))
    return dest


def restore(tid: str) -> dict[str, Any]:
    """Puts a trashed thing back and returns {"kind", "title"}. Raises ValueError (with a reason the person can read) when it cannot be put back."""
    if tid.startswith("paper:"):
        from biomni_ui.papers import papers as ui_papers

        if not ui_papers.restore(tid.split(":", 1)[1]):
            raise ValueError("That paper is not in the trash.")
        return {"kind": "paper", "title": ""}
    item = get(tid)
    if item is None:
        raise ValueError("That is not in the trash.")
    p = item["payload"]
    kind = item["kind"]
    if kind == "folder":
        from biomni_ui.store import libraries

        if not Path(p.get("path", "")).is_dir():
            raise ValueError(f"The folder is no longer on this computer: {p.get('path', '')}")
        libraries.add(p["path"], p.get("name", ""), p.get("category") or libraries.DEFAULT_CATEGORY)
    elif kind == "site":
        from biomni_ui.store import sites

        sites.add(p["url"], p.get("title", ""), p.get("note", ""), p.get("tags") or [], p.get("kind", ""), p.get("source_task", ""), p.get("source_prompt", ""), p.get("added_by", "user"))
    elif kind == "template":
        from biomni_ui.papers import library_templates

        library_templates.create(p.get("title", ""), p.get("group", ""), p.get("prompt", ""), p.get("yields", ""))
    elif kind == "collection":
        from biomni_ui.papers import collections

        made = collections.create(p.get("name", ""), path=collections.FILE, rule=p.get("rule") or None)
        if not p.get("rule") and p.get("paper_ids"):
            collections.update(made["id"], paper_ids=p["paper_ids"], path=collections.FILE)
    elif kind == "file":
        from biomni_ui.store import libraries

        stored = Path(p.get("stored", ""))
        lib = next((x for x in libraries.libraries() if x["id"] == p.get("library_id")), None)
        if lib is None:
            raise ValueError("The folder this file was in is no longer in the library. Restore the folder first.")
        if not stored.is_file():
            raise ValueError("The stored copy of this file is gone.")
        dest = Path(lib["path"]) / p.get("rel", stored.name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            dest = dest.with_name(f"{dest.stem} (restored){dest.suffix}")
        shutil.move(str(stored), str(dest))
        try:
            stored.parent.rmdir()
        except OSError:
            pass
        libraries.reindex(lib["id"])
    else:
        raise ValueError("Unknown kind.")
    _forget(tid)
    return {"kind": kind, "title": item["title"]}


def purge(tid: str) -> bool:
    """Deletes one trashed thing for good (for a file, the stored copy too). Returns False when it is not in the trash."""
    if tid.startswith("paper:"):
        from biomni_ui.papers import papers as ui_papers

        return ui_papers.remove(tid.split(":", 1)[1])
    item = get(tid)
    if item is None:
        return False
    if item["kind"] == "file":
        stored = Path(item["payload"].get("stored", ""))
        # only the copy this module made is ever deleted
        if stored.is_file() and FILES.resolve() in stored.resolve().parents:
            stored.unlink(missing_ok=True)
            try:
                stored.parent.rmdir()
            except OSError:
                pass
    _forget(tid)
    return True


def empty() -> int:
    """Deletes everything in the trash for good. Returns how many things were deleted."""
    n = 0
    for it in listing():
        if purge(it["id"]):
            n += 1
    return n
