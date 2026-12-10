"""File libraries: folders on this computer that the user adds, indexed so the agent can search and read their documents.

A library is a folder the user chose (for example a shared reference folder with PDFs of papers, or a protocols folder). The app indexes its
readable files (PDF, Word, text, Markdown, CSV/TSV, JSON, HTML) once, and again when the user asks: the index keeps each file's name, its
size, its modified time and its text (up to a limit), in the app database (table library_files). The agent searches the index by keywords
and reads a file by its path inside the library. Nothing outside the chosen folders is read, and nothing is uploaded.

Online libraries (cloud drives) need a sign-in with each provider and are not handled here.
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any

from biomni_ui.store import notes

TEXT_KINDS = {".txt": "text", ".md": "text", ".csv": "text", ".tsv": "text", ".json": "text", ".html": "html", ".htm": "html",
              ".pdf": "pdf", ".docx": "docx"}
MAX_FILE_BYTES = 60 * 1024 * 1024  # larger files are listed by name only
MAX_TEXT = 60000  # characters kept per file in the index
MAX_FILES = 5000  # files indexed per library
READ_CHARS = 20000  # characters the agent gets when it reads a file
_TAG = re.compile(r"<[^>]+>")


#: The categories the library starts with. "other" holds the folders that have no category and cannot be deleted.
DEFAULT_CATEGORY = "other"
DEFAULT_CATEGORIES = [("regulations", "Regulations"), ("templates", "Templates"), (DEFAULT_CATEGORY, "Other materials")]


def _connect() -> sqlite3.Connection:
    db = notes._connect()  # the same database as the rest of the app (migrated on first use)
    _schema(db)
    return db


def _schema(db: sqlite3.Connection) -> None:
    """Adds the category column and table on first use (an existing database keeps its folders, in the default category)."""
    columns = {r["name"] for r in db.execute("PRAGMA table_info(libraries)")}
    if "category" not in columns:
        db.execute(f"ALTER TABLE libraries ADD COLUMN category TEXT NOT NULL DEFAULT '{DEFAULT_CATEGORY}'")
    if "import_target" not in columns:  # the folder of a category that receives the files imported into it
        db.execute("ALTER TABLE libraries ADD COLUMN import_target INTEGER NOT NULL DEFAULT 0")
    db.execute("CREATE TABLE IF NOT EXISTS library_categories (id TEXT PRIMARY KEY, name TEXT NOT NULL, builtin INTEGER NOT NULL DEFAULT 0, position REAL NOT NULL)")
    # what the user keeps about a file: a star and a note (kept when the folder is indexed again)
    db.execute("CREATE TABLE IF NOT EXISTS library_file_meta (library_id TEXT NOT NULL, rel TEXT NOT NULL, starred INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '', "
               "PRIMARY KEY (library_id, rel))")
    if "top" not in {r["name"] for r in db.execute("PRAGMA table_info(library_categories)")}:  # a category the person lifted to the top level of the library, beside the papers
        db.execute("ALTER TABLE library_categories ADD COLUMN top INTEGER NOT NULL DEFAULT 0")
    if not db.execute("SELECT 1 FROM library_categories LIMIT 1").fetchone():
        for i, (cid, name) in enumerate(DEFAULT_CATEGORIES):
            db.execute("INSERT INTO library_categories (id, name, builtin, position) VALUES (?,?,1,?)", (cid, name, float(i)))
    db.commit()


def categories() -> list[dict[str, Any]]:
    """The folder categories in their order, each with the number of folders and of files in it. The paper library is not one of them: it is built in."""
    db = _connect()
    try:
        rows = db.execute("SELECT id, name, builtin, top FROM library_categories ORDER BY position, name").fetchall()
        counts = {r["category"]: (r["n"], r["f"] or 0) for r in db.execute("SELECT category, COUNT(*) AS n, SUM(files) AS f FROM libraries GROUP BY category")}
    finally:
        db.close()
    return [{"id": r["id"], "name": r["name"], "builtin": bool(r["builtin"]), "top": bool(r["top"]), "folders": counts.get(r["id"], (0, 0))[0], "files": counts.get(r["id"], (0, 0))[1]} for r in rows]


def _clean_category_name(name: str) -> str:
    cleaned = " ".join(str(name or "").split())[:40]
    if not cleaned:
        raise ValueError("The category name cannot be empty")
    return cleaned


def add_category(name: str) -> dict[str, Any]:
    cleaned = _clean_category_name(name)
    db = _connect()
    try:
        if db.execute("SELECT 1 FROM library_categories WHERE name=?", (cleaned,)).fetchone():
            raise ValueError("A category with this name already exists")
        cid = "c" + uuid.uuid4().hex[:8]
        pos = db.execute("SELECT COALESCE(MAX(position), 0) + 1 FROM library_categories").fetchone()[0]
        db.execute("INSERT INTO library_categories (id, name, builtin, position) VALUES (?,?,0,?)", (cid, cleaned, pos))
        db.commit()
    finally:
        db.close()
    return next(c for c in categories() if c["id"] == cid)


def reorder_categories(ids: list[str]) -> list[dict[str, Any]]:
    """Put the categories in the given order (ids not named keep their relative order after the named ones). Returns the categories in the new order."""
    db = _connect()
    try:
        known = [r["id"] for r in db.execute("SELECT id FROM library_categories ORDER BY position, name").fetchall()]
        first = [i for i in dict.fromkeys(ids) if i in known]
        order = first + [i for i in known if i not in first]
        for pos, cid in enumerate(order):
            db.execute("UPDATE library_categories SET position=? WHERE id=?", (float(pos), cid))
        db.commit()
    finally:
        db.close()
    return categories()


def set_category_top(cid: str, top: bool) -> bool:
    """Lift a category to the top level of the library (an entry of its own beside the paper library), or put it back under Other materials. False when there is no such category."""
    db = _connect()
    try:
        cur = db.execute("UPDATE library_categories SET top=? WHERE id=?", (1 if top else 0, cid))
        db.commit()
        return cur.rowcount > 0
    finally:
        db.close()


def rename_category(cid: str, name: str) -> bool:
    cleaned = _clean_category_name(name)
    db = _connect()
    try:
        if db.execute("SELECT 1 FROM library_categories WHERE name=? AND id<>?", (cleaned, cid)).fetchone():
            raise ValueError("A category with this name already exists")
        cur = db.execute("UPDATE library_categories SET name=? WHERE id=?", (cleaned, cid))
        db.commit()
        return cur.rowcount > 0
    finally:
        db.close()


def delete_category(cid: str) -> bool:
    """Removes a category; its folders move to the default category (they are not removed from the app or from disk)."""
    if cid == DEFAULT_CATEGORY:
        raise ValueError("The default category cannot be deleted")
    db = _connect()
    try:
        cur = db.execute("DELETE FROM library_categories WHERE id=?", (cid,))
        db.execute("UPDATE libraries SET category=? WHERE category=?", (DEFAULT_CATEGORY, cid))
        db.commit()
        return cur.rowcount > 0
    finally:
        db.close()


def set_category(lib_id: str, cid: str) -> bool:
    db = _connect()
    try:
        if not db.execute("SELECT 1 FROM library_categories WHERE id=?", (cid,)).fetchone():
            raise ValueError("No such category")
        cur = db.execute("UPDATE libraries SET category=? WHERE id=?", (cid, lib_id))
        db.commit()
        return cur.rowcount > 0
    finally:
        db.close()


def files(lib_id: str) -> list[dict[str, Any]]:
    """The indexed files of one folder, by path, each with the star and the note the user gave it and whether it has readable text."""
    db = _connect()
    try:
        rows = db.execute(
            "SELECT f.rel, f.kind, f.size, f.mtime, (f.text != '') AS has_text, COALESCE(m.starred, 0) AS starred, COALESCE(m.note, '') AS note "
            "FROM library_files f LEFT JOIN library_file_meta m ON m.library_id = f.library_id AND m.rel = f.rel WHERE f.library_id=? ORDER BY f.rel", (lib_id,)).fetchall()
    finally:
        db.close()
    return [dict(r, has_text=bool(r["has_text"]), starred=bool(r["starred"])) for r in rows]


def set_meta(lib_id: str, rel: str, starred: bool | None = None, note: str | None = None) -> dict[str, Any]:
    """Star a file or write a note on it. Raises ValueError when the file is not in the library."""
    db = _connect()
    try:
        if not db.execute("SELECT 1 FROM library_files WHERE library_id=? AND rel=?", (lib_id, rel)).fetchone():
            raise ValueError("That file is not in this library.")
        db.execute("INSERT OR IGNORE INTO library_file_meta (library_id, rel) VALUES (?, ?)", (lib_id, rel))
        if starred is not None:
            db.execute("UPDATE library_file_meta SET starred=? WHERE library_id=? AND rel=?", (1 if starred else 0, lib_id, rel))
        if note is not None:
            db.execute("UPDATE library_file_meta SET note=? WHERE library_id=? AND rel=?", (str(note)[:2000], lib_id, rel))
        db.commit()
        row = db.execute("SELECT starred, note FROM library_file_meta WHERE library_id=? AND rel=?", (lib_id, rel)).fetchone()
    finally:
        db.close()
    return {"rel": rel, "starred": bool(row["starred"]), "note": row["note"]}


def file_path(lib_id: str, rel: str) -> Path | None:
    """The file on disk for a path inside a library's folder, or None (not in the library, or a path that leaves the folder)."""
    lib = next((x for x in libraries() if x["id"] == lib_id), None)
    if lib is None:
        return None
    root = Path(lib["path"]).resolve()
    target = (root / rel).resolve()
    return target if root in target.parents and target.is_file() else None


def excerpt(lib_id: str, rel: str, chars: int = READ_CHARS) -> dict[str, Any]:
    """The start of a file's text for a preview: {text, truncated, readable}. Scans and other files without text are `readable: False`."""
    target = file_path(lib_id, rel)
    if target is None:
        raise ValueError("That file is not in this library.")
    kind = TEXT_KINDS.get(target.suffix.lower())
    if kind is None:
        return {"text": "", "truncated": False, "readable": False}
    if kind in ("text",):
        try:
            raw = target.read_text(encoding="utf-8", errors="replace")
        except OSError:
            raw = ""
        text = raw.replace("\r\n", "\n")
    else:
        text = _text_of(target, kind)
    return {"text": text[:chars], "truncated": len(text) > chars, "readable": bool(text.strip())}


# ---- where imported files go ---------------------------------------------------------------------------------------------------------
# Each category of the library has a folder that receives the files imported into it (by the agent's library_import tool or the import button). It is one of the category's
# folders, chosen on the library page; when the category has none, a folder is made under the workspace (library/<category>) and added as the category's first folder.

ROOT_FILE = Path(__file__).resolve().parent.parent.parent / "ui_data" / "library_root.json"


def default_root() -> Path:
    from biomni.config import default_config

    return Path(default_config.path).resolve() / "library"


def _settings() -> dict[str, Any]:
    """What the user chose about where the library lives (ui_data/library_root.json): the main folder ("root") and the folders of the websites and the research templates."""
    try:
        data = json.loads(ROOT_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save_settings(data: dict[str, Any]) -> None:
    data = {k: v for k, v in data.items() if v}
    if not data:
        ROOT_FILE.unlink(missing_ok=True)
        return
    ROOT_FILE.parent.mkdir(parents=True, exist_ok=True)
    ROOT_FILE.write_text(json.dumps(data), encoding="utf-8")


def root() -> Path:
    """The main library folder: the one the user set, else `library` in the workspace. The folders of the sub-libraries are made under it, unless one was given its own."""
    chosen = str(_settings().get("root") or "").strip()
    return Path(chosen).expanduser() if chosen else default_root()


def set_root(path: str) -> Path:
    """Set the main library folder (made when it does not exist). An empty path goes back to the default. Raises ValueError for a path that cannot be used."""
    text = str(path or "").strip().strip('"')
    settings = _settings()
    if not text:
        settings.pop("root", None)
        _save_settings(settings)
        return root()
    folder = Path(text).expanduser()
    if not folder.is_absolute():
        raise ValueError("Give the full path of the folder, for example D:\\Library.")
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise ValueError(f"That folder cannot be made: {e}") from e
    settings["root"] = str(folder)
    _save_settings(settings)
    return folder


# The other two sub-libraries are not folders of files: the websites live in the app's database and the research templates in a JSON file. Each still has a folder: the templates
# are kept in it (research-templates.json), and a copy of the websites is written to it (sites.json) so that it can be backed up or shared. The person can choose the folders.
EXTRAS = {"sites": "Important websites", "research_templates": "Research templates", "paper_pdfs": "Paper PDFs"}
EXTRA_DIRS = {"sites": "sites", "research_templates": "research-templates", "paper_pdfs": "paper-pdfs"}


def default_extra_path(kind: str) -> Path:
    if kind == "paper_pdfs":  # the PDFs of the paper library are kept where they always were (ui_data/papers_pdf) until the person chooses another folder
        from biomni_ui.papers import papers

        return papers.PDF_DIR
    return root() / EXTRA_DIRS[kind]


def extra_path(kind: str) -> Path:
    """The folder of the websites ("sites") or of the research templates ("research_templates"): the one the user chose, else a folder under the main library folder."""
    chosen = str(_settings().get(f"{kind}_path") or "").strip()
    return Path(chosen).expanduser() if chosen else default_extra_path(kind)


def set_extra_path(kind: str, path: str) -> Path:
    """Choose the folder of the websites or the research templates (made when it does not exist; an empty path goes back to the default). The templates already kept are copied to
    the new folder. Raises ValueError for a path that cannot be used."""
    if kind not in EXTRAS:
        raise ValueError(f"No such sub-library: {kind}")
    old = extra_path(kind)
    text = str(path or "").strip().strip('"')
    folder = Path(text).expanduser() if text else default_extra_path(kind)
    if not folder.is_absolute():
        raise ValueError("Give the full path of the folder, for example D:\\Library\\Templates.")
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise ValueError(f"That folder cannot be made: {e}") from e
    settings = _settings()
    if text and folder != default_extra_path(kind):
        settings[f"{kind}_path"] = str(folder)
    else:
        settings.pop(f"{kind}_path", None)
    _save_settings(settings)
    if kind == "paper_pdfs" and old.resolve() != folder.resolve():  # the PDFs already kept are copied to the new folder (the old ones stay until the person removes them)
        import shutil

        for pdf in old.glob("*.pdf") if old.is_dir() else []:
            if not (folder / pdf.name).exists():
                shutil.copy2(pdf, folder / pdf.name)
    if kind == "research_templates" and old.resolve() != folder.resolve():
        import shutil

        kept = old / "research-templates.json"
        if kept.is_file() and not (folder / "research-templates.json").exists():
            shutil.copy2(kept, folder / "research-templates.json")
    if kind == "sites":
        try:
            from biomni_ui.store import sites

            sites.mirror()
        except Exception:  # noqa: BLE001 - the copy is written again on the next change
            pass
    return folder


def default_import_path(category: str) -> Path:
    return root() / re.sub(r"[^A-Za-z0-9_-]", "_", category or DEFAULT_CATEGORY)


def paths() -> dict[str, Any]:
    """The main library folder and, for each sub-library (category), the folder that receives its imported files (and whether the user chose it)."""
    out = []
    for c in categories():
        target = import_target(c["id"], create=False)
        default = default_import_path(c["id"])
        path = Path(target["path"]) if target else default
        out.append({"id": c["id"], "name": c["name"], "builtin": bool(c.get("builtin")), "path": str(path), "default_path": str(default), "custom": bool(target) and path != default})
    extras = []
    for kind, name in EXTRAS.items():
        path = extra_path(kind)
        extras.append({"id": kind, "name": name, "path": str(path), "default_path": str(default_extra_path(kind)), "custom": path != default_extra_path(kind)})
    return {"root": str(root()), "default_root": str(default_root()), "categories": out, "extras": extras}


def set_category_path(category: str, path: str) -> dict[str, Any]:
    """Give a sub-library its own folder for imported files: the folder is made when needed, added to the category and made its import folder.
    An empty path goes back to the default folder under the main library folder. Raises ValueError for an unknown category or a folder that cannot be used."""
    cid = next((c["id"] for c in categories() if str(category).lower() in (c["id"].lower(), c["name"].lower())), None)
    if cid is None:
        raise ValueError(f"No library category called “{category}”.")
    text = str(path or "").strip().strip('"')
    folder = Path(text).expanduser() if text else default_import_path(cid)
    if not folder.is_absolute():
        raise ValueError("Give the full path of the folder, for example D:\\Library\\Regulations.")
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise ValueError(f"That folder cannot be made: {e}") from e
    existing = next((r for r in libraries() if Path(r["path"]).resolve() == folder.resolve()), None)
    if existing is not None and existing["category"] != cid:
        raise ValueError(f"That folder is already a folder of the category “{existing['category']}”.")
    lib = existing or add(str(folder), f"{next((c['name'] for c in categories() if c['id'] == cid), cid)} ({folder.name})", cid)
    set_import_target(lib["id"])
    return paths()


def ensure_extras() -> None:
    """Makes the folders of the websites and of the research templates, and puts into them what the app already keeps (the copy of the websites, the templates file), so that a folder
    that is shown on the library home is there and has something in it. Safe to call again; a failure leaves the folders as they are."""
    try:
        for kind in EXTRAS:
            extra_path(kind).mkdir(parents=True, exist_ok=True)
        from biomni_ui.papers import library_templates
        from biomni_ui.store import sites

        sites.mirror()
        library_templates.list_templates()  # moves the templates kept before the folder existed into it
        kept = extra_path("research_templates") / "research-templates.json"
        if not kept.exists():
            kept.write_text("[]", encoding="utf-8")
    except OSError:
        pass


def paths_line() -> str:
    """One sentence for the agent: where the files imported into each category go, so that it can say so and the user can name another folder."""
    info = paths()
    where = "; ".join(f"{c['id']} → {c['path']}" for c in info["categories"])
    extra = "; ".join(f"{c['id']} → {c['path']}" for c in info["extras"])
    return f"The library folders (where an imported file is copied to): {where}. The main library folder is {info['root']}. The websites and research templates are kept in: {extra}."


def _library_for_folder(category: str, folder: str) -> dict[str, Any]:
    """The library of the category at this folder, made (and indexed) when the folder is not one yet. Raises ValueError for a folder that cannot be used."""
    path = Path(str(folder).strip().strip('"')).expanduser()
    if not path.is_absolute():
        raise ValueError("Give the full path of the folder.")
    path.mkdir(parents=True, exist_ok=True)
    found = next((r for r in libraries() if Path(r["path"]).resolve() == path.resolve()), None)
    if found is not None and found["category"] != category:
        raise ValueError(f"That folder already belongs to the category “{found['category']}”.")
    return found or add(str(path), f"{category} ({path.name})", category)


def import_target(category: str, create: bool = True) -> dict[str, Any] | None:
    """The folder that receives files imported into the category: the one chosen, else the category's first folder, else (with `create`) a new folder made for it."""
    rows = [r for r in libraries() if r["category"] == category]
    chosen = next((r for r in rows if r.get("import_target")), None) or (rows[0] if rows else None)
    if chosen is not None or not create:
        return chosen
    folder = default_import_path(category)
    folder.mkdir(parents=True, exist_ok=True)
    name = next((c["name"] for c in categories() if c["id"] == category), category)
    made = add(str(folder), f"{name} (imported files)", category)
    set_import_target(made["id"])
    return next((r for r in libraries() if r["id"] == made["id"]), made)


def set_import_target(lib_id: str) -> bool:
    """Make this folder the one that receives the files imported into its category."""
    db = _connect()
    try:
        row = db.execute("SELECT category FROM libraries WHERE id=?", (lib_id,)).fetchone()
        if row is None:
            return False
        db.execute("UPDATE libraries SET import_target=0 WHERE category=?", (row["category"],))
        db.execute("UPDATE libraries SET import_target=1 WHERE id=?", (lib_id,))
        db.commit()
        return True
    finally:
        db.close()


def import_file(category: str, source: str, name: str = "", folder: str = "", subdir: str = "") -> dict[str, Any]:
    """Copy a file into the category's import folder, index it, and say where it went. The original stays where it is. Raises ValueError for what cannot be imported."""
    import shutil

    cats = categories()
    wanted = (category or DEFAULT_CATEGORY).strip()
    cid = next((c["id"] for c in cats if wanted.lower() in (c["id"].lower(), c["name"].lower())), None)
    if cid is None:
        raise ValueError(f"No library category called “{wanted}”. The categories are: " + ", ".join(f"{c['id']} ({c['name']})" for c in cats) + ".")
    src = Path(str(source or "").strip().strip('"')).expanduser()
    if not src.is_file():
        raise ValueError(f"There is no file at {source}.")
    # the folder the user named for this file, else the category's import folder
    target = _library_for_folder(cid, folder) if str(folder or "").strip() else import_target(cid)
    assert target is not None
    folder = Path(target["path"])
    parts = [re.sub(r'[\\/:*?"<>|]', "_", x.strip()) for x in re.split(r"[\\/]+", str(subdir or "")) if x.strip() not in ("", ".", "..")]  # a dropped folder keeps its own folders, never leaving the import folder
    for part in parts[:8]:
        folder = folder / part
    folder.mkdir(parents=True, exist_ok=True)
    root_folder = Path(target["path"])
    stem = re.sub(r'[\\/:*?"<>|]', "_", (name.strip() or src.name))
    dest = folder / stem
    n = 1
    while dest.exists():
        if dest.stat().st_size == src.stat().st_size and dest.read_bytes() == src.read_bytes():
            reindex(target["id"])
            return {"category": cid, "library": target["id"], "path": str(dest), "rel": dest.relative_to(root_folder).as_posix(), "existing": True}
        dest = folder / f"{Path(stem).stem} ({n}){Path(stem).suffix}"
        n += 1
    shutil.copy2(src, dest)
    reindex(target["id"])
    return {"category": cid, "library": target["id"], "path": str(dest), "rel": dest.relative_to(root_folder).as_posix(), "existing": False}


def agent_import(args: dict[str, Any]) -> str:
    """library_import: the agent puts a file into a category of the user's library, where the next task finds it with library_search."""
    source = str(args.get("source") or "").strip()
    if source.lower().startswith(("http://", "https://")):  # a page, a regulation or a PDF on the web: kept with its address
        from biomni_ui.store import web_save

        try:
            return web_save.agent_text(web_save.save_url(source, str(args.get("category") or ""), str(args.get("name") or "")))
        except ValueError as e:
            return str(e)
    try:
        r = import_file(str(args.get("category") or ""), str(args.get("source") or ""), str(args.get("name") or ""), str(args.get("folder") or ""))
    except ValueError as e:
        return str(e)
    from biomni_ui.store import kb

    item = kb.file_item(r["library"], r["rel"])
    return (f"{'That file was already in' if r['existing'] else 'Added to'} the library category “{r['category']}”: {r['path']}. Find it again with library_search; its item id is {item}.")


def libraries() -> list[dict[str, Any]]:
    db = _connect()
    try:
        rows = db.execute("SELECT id, name, path, added, indexed, files, category, import_target FROM libraries ORDER BY added").fetchall()
    finally:
        db.close()
    return [dict(r) for r in rows]


def category_folder(category: str) -> Path:
    """The folder where a new folder of this category is made when the person gives only a name: the category's folder under the main library folder. It is never inside a folder that
    is already one of the library's (where imported files go, which may be the person's own folder): a file there would be listed twice."""
    return default_import_path(category)


def add(path: str, name: str = "", category: str = DEFAULT_CATEGORY, create: bool = False) -> dict[str, Any]:
    """Add a folder to a category and index it. With `create`, the folder is made when it does not exist; and a name that is not a full path is made as a new folder in the
    category's folder under the main library folder. Without it, the folder must already exist."""
    text = str(path or "").strip().strip('"').strip("'").strip()
    p = Path(text).expanduser() if text else Path("")
    if create:
        if not text:
            raise ValueError("Give a name for the new folder.")
        if not p.is_absolute():
            plain = re.sub(r'[\\/:*?"<>|]', "_", text).strip(" .")
            if not plain:
                raise ValueError("Give a name for the new folder.")
            p = category_folder(category) / plain
        try:
            p.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise ValueError(f"That folder cannot be made: {e}") from e
    elif not text:
        raise ValueError("Give the full path of a folder on this computer, or choose one with Browse.")
    elif not p.is_absolute():
        raise ValueError(f"“{text}” is not a full path. Use Browse, type the whole path (for example D:\\Papers), or make a new folder by its name.")
    elif p.is_file():
        raise ValueError(f"{text} is a file, not a folder. Choose the folder that holds it.")
    elif not p.is_dir():
        raise ValueError(f"There is no folder at {text}. Check the path, or make it as a new folder.")
    resolved = str(p.resolve())
    twin = next((x for x in libraries() if Path(x["path"]).resolve() == Path(resolved)), None)
    if twin is not None:
        raise ValueError(f"That folder is already in the library, in the category “{twin['category']}” as “{twin['name']}”.")
    lib_id = uuid.uuid4().hex[:10]
    db = _connect()
    try:
        if not db.execute("SELECT 1 FROM library_categories WHERE id=?", (category,)).fetchone():
            raise ValueError("No such category")
        db.execute("INSERT INTO libraries (id, name, path, added, indexed, files, category) VALUES (?,?,?,?,?,?,?)",
                   (lib_id, (name or p.name)[:80], resolved, time.time(), None, 0, category))
        db.commit()
    finally:
        db.close()
    reindex(lib_id)
    return next(x for x in libraries() if x["id"] == lib_id)


def rename(lib_id: str, name: str) -> bool:
    """Give a folder another name in the app (the folder on disk keeps its name)."""
    cleaned = " ".join(str(name or "").split())[:80]
    if not cleaned:
        raise ValueError("The name cannot be empty.")
    db = _connect()
    try:
        cur = db.execute("UPDATE libraries SET name=? WHERE id=?", (cleaned, lib_id))
        db.commit()
        return cur.rowcount > 0
    finally:
        db.close()


def delete_file(lib_id: str, rel: str) -> dict[str, Any]:
    """Delete a file of a library folder: it is moved to the trash (ui_data/library_trash) and can be brought back. Returns what was trashed. Raises ValueError when the file is
    not in the library."""
    from biomni_ui.store import trash

    target = file_path(lib_id, rel)
    if target is None:
        raise ValueError("That file is not in this library.")
    lib = next(x for x in libraries() if x["id"] == lib_id)
    meta = {r["rel"]: r for r in files(lib_id)}.get(rel, {})
    size = target.stat().st_size
    stored = trash.stash_file(target)
    tid = trash.put("file", Path(rel).name, f"{lib['name']} / {Path(rel).parent.as_posix()}".rstrip(" /."), {"library_id": lib_id, "rel": rel, "stored": str(stored), "size": size,
                    "starred": bool(meta.get("starred")), "note": meta.get("note", "")})
    reindex(lib_id)
    return {"trash_id": tid, "rel": rel}


def _index_library(lib_id: str, removed: bool = False) -> None:
    """Keep the knowledge base index in step with this folder (it is rebuilt on use if this fails)."""
    try:
        from biomni_ui.store import kb

        if removed:
            kb.remove_library(lib_id)
        else:
            kb.sync_library(lib_id)
    except Exception:
        pass


def remove(lib_id: str) -> bool:
    db = _connect()
    try:
        db.execute("DELETE FROM library_files WHERE library_id=?", (lib_id,))
        cur = db.execute("DELETE FROM libraries WHERE id=?", (lib_id,))
        db.commit()
        removed = cur.rowcount > 0
    finally:
        db.close()
    _index_library(lib_id, removed=True)
    return removed


def _text_of(path: Path, kind: str) -> str:
    try:
        if kind == "pdf":
            import PyPDF2

            reader = PyPDF2.PdfReader(str(path))
            return " ".join((page.extract_text() or "") for page in reader.pages[:200])[:MAX_TEXT]
        if kind == "docx":
            with zipfile.ZipFile(path) as z:
                xml = z.read("word/document.xml").decode("utf-8", "replace")
            return " ".join(re.sub(r"<[^>]+>", " ", xml).split())[:MAX_TEXT]
        raw = path.read_text(encoding="utf-8", errors="replace")
        if kind == "html":
            raw = _TAG.sub(" ", raw)
        return " ".join(raw.split())[:MAX_TEXT]
    except Exception:  # a file that cannot be read is listed by name; the index does not fail
        return ""


def reindex(lib_id: str) -> dict[str, Any]:
    """Re-read the library's folder: new and changed files are read, removed ones dropped. Returns the counts."""
    lib = next((x for x in libraries() if x["id"] == lib_id), None)
    if lib is None:
        raise ValueError("No such library")
    root = Path(lib["path"])
    seen: dict[str, tuple[float, int]] = {}
    db = _connect()
    try:
        old = {r["rel"]: (r["mtime"], r["size"]) for r in db.execute("SELECT rel, mtime, size FROM library_files WHERE library_id=?", (lib_id,))}
        count = 0
        for f in sorted(root.rglob("*")):
            if count >= MAX_FILES:
                break
            if not f.is_file() or any(part.startswith(".") for part in f.relative_to(root).parts):
                continue
            st = f.stat()
            rel = f.relative_to(root).as_posix()
            kind = TEXT_KINDS.get(f.suffix.lower(), "other")
            seen[rel] = (st.st_mtime, st.st_size)
            count += 1
            if old.get(rel) == (st.st_mtime, st.st_size):
                continue
            text = _text_of(f, kind) if kind != "other" and st.st_size <= MAX_FILE_BYTES else ""
            db.execute(
                "INSERT INTO library_files (library_id, rel, kind, size, mtime, text) VALUES (?,?,?,?,?,?) "
                "ON CONFLICT(library_id, rel) DO UPDATE SET kind=excluded.kind, size=excluded.size, mtime=excluded.mtime, text=excluded.text",
                (lib_id, rel, kind, st.st_size, st.st_mtime, text))
        gone = [rel for rel in old if rel not in seen]
        for rel in gone:
            db.execute("DELETE FROM library_files WHERE library_id=? AND rel=?", (lib_id, rel))
        db.execute("UPDATE libraries SET indexed=?, files=? WHERE id=?", (time.time(), len(seen), lib_id))
        db.commit()
    finally:
        db.close()
    _index_library(lib_id)
    return {"files": len(seen), "removed": len(gone)}


def _terms(q: str) -> list[str]:
    """The words of a query: Latin words and numbers, and each run of Chinese characters as one term."""
    return [w for w in re.findall(r"[a-z0-9][a-z0-9_.\-]{1,}|[\u4e00-\u9fff]+", (q or "").lower()) if w not in ("the", "and", "for", "with", "of", "in")]


def search(query: str, limit: int = 10, category: str = "", library_id: str = "") -> list[dict[str, Any]]:
    """Files whose name or text contains the query's words, best first, each with a short snippet around the first word found. `category` and
    `library_id` narrow the search to one category or one folder."""
    words = _terms(query)
    if not words:
        return []
    where, args = [], []
    if category:
        where.append("l.category = ?")
        args.append(category)
    if library_id:
        where.append("l.id = ?")
        args.append(library_id)
    db = _connect()
    try:
        rows = db.execute("SELECT f.library_id, f.rel, f.kind, f.size, f.mtime, f.text, l.name AS lib FROM library_files f JOIN libraries l ON l.id = f.library_id"
                          + (" WHERE " + " AND ".join(where) if where else ""), args).fetchall()
    finally:
        db.close()
    out = []
    for r in rows:
        hay = (r["rel"] + " " + (r["text"] or "")).lower()
        hits = [w for w in words if w in hay]
        if not hits:
            continue
        score = len(hits) / len(words) + 0.1 * sum(hay.count(w) > 2 for w in hits)

        at_text = (r["text"] or "").lower().find(hits[0])
        snippet = (r["text"] or "")[max(0, at_text - 100): at_text + 160] if r["text"] and at_text >= 0 else ""
        out.append({"library": r["lib"], "library_id": r["library_id"], "path": r["rel"], "kind": r["kind"], "size": r["size"], "mtime": r["mtime"],
                    "score": round(score, 3), "snippet": snippet, "in_name": any(w in r["rel"].lower() for w in hits)})
    out.sort(key=lambda x: -x["score"])
    return out[:max(1, min(limit, 30))]


def read(library: str, rel: str) -> str:
    """The text of one file in a library (up to READ_CHARS). Only files that the library's folder holds; a path that leaves the folder is refused."""
    lib = next((x for x in libraries() if x["id"] == library or x["name"] == library), None)
    if lib is None:
        return f"No library named {library!r}. Libraries: {', '.join(x['name'] for x in libraries()) or 'none'}."
    root = Path(lib["path"]).resolve()
    target = (root / rel).resolve()
    if root not in target.parents or not target.is_file():
        return "That file is not in this library."
    kind = TEXT_KINDS.get(target.suffix.lower())
    if kind is None:
        return f"{target.name}: this file type is not read as text."
    text = _text_of(target, kind)
    if not text:
        return f"{target.name}: no readable text (the file may be a scan, or empty)."
    return text[:READ_CHARS] + ("\n... (truncated)" if len(text) > READ_CHARS else "")


def agent_search(query: str) -> str:
    rows = search(query)
    if not rows:
        return f"No file in the libraries matches {query!r}."
    lines = [f"Files in the libraries matching {query!r}:"]
    for r in rows:
        snip = f" — …{r['snippet']}…" if r["snippet"] else ""
        lines.append(f"- [{r['library']}] {r['path']} ({r['kind']}){snip}")
    return "\n".join(lines)


def status() -> dict[str, Any]:
    return {"libraries": libraries()}
