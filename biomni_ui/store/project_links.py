"""Which library items a project uses: the second level of the library.

The library has two levels. The master library (level 2) holds everything: all papers, every folder of every category, every important website. A project (level 1) uses part of it:
its papers (kept with the papers themselves), and the folders and websites linked here. A link is (kind, ref, project): kind is "library" (a folder of a category) or "site".
Nothing is copied: a folder or a site linked to two projects is the same one.
"""

from __future__ import annotations

from typing import Any

from biomni_ui.store import notes

KINDS = ("library", "site")


def _connect():
    db = notes._connect()  # the same database as the rest of the app
    db.execute("CREATE TABLE IF NOT EXISTS project_links (kind TEXT NOT NULL, ref TEXT NOT NULL, project_id TEXT NOT NULL, PRIMARY KEY (kind, ref, project_id))")
    db.commit()
    return db


def of_project(project_id: str) -> dict[str, list[str]]:
    """What a project uses: {"library": [folder ids], "site": [site ids]}."""
    out: dict[str, list[str]] = {k: [] for k in KINDS}
    db = _connect()
    try:
        for r in db.execute("SELECT kind, ref FROM project_links WHERE project_id=? ORDER BY rowid", (project_id,)):
            if r["kind"] in out:
                out[r["kind"]].append(r["ref"])
    finally:
        db.close()
    return out


def projects_of(kind: str) -> dict[str, list[str]]:
    """For every item of a kind that a project uses: {item id: [project ids]}."""
    out: dict[str, list[str]] = {}
    db = _connect()
    try:
        for r in db.execute("SELECT ref, project_id FROM project_links WHERE kind=? ORDER BY rowid", (kind,)):
            out.setdefault(r["ref"], []).append(r["project_id"])
    finally:
        db.close()
    return out


def set_link(kind: str, ref: str, project_id: str, on: bool) -> dict[str, Any]:
    if kind not in KINDS:
        raise ValueError("A project uses library folders and websites.")
    if not ref or not project_id:
        raise ValueError("Say which item and which project.")
    db = _connect()
    try:
        if on:
            db.execute("INSERT OR IGNORE INTO project_links VALUES (?,?,?)", (kind, ref, project_id))
        else:
            db.execute("DELETE FROM project_links WHERE kind=? AND ref=? AND project_id=?", (kind, ref, project_id))
        db.commit()
    finally:
        db.close()
    return of_project(project_id)


def forget(kind: str, ref: str) -> None:
    """The item was deleted: its links go with it."""
    db = _connect()
    try:
        db.execute("DELETE FROM project_links WHERE kind=? AND ref=?", (kind, ref))
        db.commit()
    finally:
        db.close()


def forget_project(project_id: str) -> None:
    db = _connect()
    try:
        db.execute("DELETE FROM project_links WHERE project_id=?", (project_id,))
        db.commit()
    finally:
        db.close()
