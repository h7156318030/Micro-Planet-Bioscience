"""Versioned schema for the app database (ui_data/biomni_ui.db).

The version is kept in SQLite's own `PRAGMA user_version`. Each migration runs once, in order, inside one transaction; a failed migration
leaves the database at the version it had before. Migrations are only ever added at the end: an old migration is never edited, because a
database that already ran it would not run the change again.

Version history:
  1  the original tables (conversations, tasks, events, projects, project settings, published), and the columns added to them later
  2  indexes for the common lookups; task ratings (the user's 1-5 score and comment for a finished task)
  3  memory notes move from ui_data/memory_notes.json into the database, with their evidence (which tasks suggested them)
  4  skill outcomes (how a skill fared in tasks, from the user's rating), dream runs (the memory consolidation log)
  5  which memory notes each task was given (so a low rating can retire the notes that caused it)
  6  file libraries: the folders the user added, and the index of their readable files
  7  memory versions: a saved copy of the memory before each consolidation pass, so a pass can be undone
  8  inbox: what the agent noticed between sessions (a watched result that changed, a memory pass, a failed task, a self-review)
  9  paper library: the papers the user saved (from PubMed, DOI or a link), with reading status, tags and a note
  10 paper library levels and PDFs: which project and conversation each paper belongs to, and where its PDF is kept
  11 the article text of a paper, kept when no PDF can be had (added after 10 had already run on some databases)
  12 the knowledge base: one searchable index over the saved papers and the files of the folders (kb_items, kb_fts, kb_links)
  13 Notion pages: the pages the user shares with the integration, with the time Notion last edited them (notion_pages)
  14 paper key-facts cards (paper_cards), the idle work log and its settings (idle_runs, idle_watch, idle_meta)
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Callable

LATEST = 27

_V1 = """
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL, prompt TEXT NOT NULL,
    created REAL NOT NULL, status TEXT NOT NULL DEFAULT 'running'
);
CREATE INDEX IF NOT EXISTS tasks_conv ON tasks(conversation_id, created);
CREATE TABLE IF NOT EXISTS events (
    task_id TEXT NOT NULL, seq INTEGER NOT NULL, body TEXT NOT NULL, PRIMARY KEY (task_id, seq)
);
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS project_settings (
    project_id TEXT PRIMARY KEY, body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS published (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, created REAL NOT NULL, task_id TEXT NOT NULL DEFAULT ''
);
"""


def _script(db: sqlite3.Connection, sql: str) -> None:
    """Run several statements inside the caller's transaction (executescript would commit first)."""
    for stmt in sql.split(";" + chr(10)):
        lines = [ln for ln in stmt.splitlines() if ln.strip() and not ln.strip().startswith("--")]
        if lines:
            db.execute(chr(10).join(lines))


def _columns(db: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in db.execute(f"PRAGMA table_info({table})")}


def _v1_columns(db: sqlite3.Connection) -> None:
    # Columns that older databases were given with ALTER TABLE; a fresh one already has them.
    cols = _columns(db, "conversations")
    if "project_id" not in cols:
        db.execute("ALTER TABLE conversations ADD COLUMN project_id TEXT NOT NULL DEFAULT 'quick'")
    if "notes" not in cols:
        db.execute("ALTER TABLE conversations ADD COLUMN notes TEXT NOT NULL DEFAULT ''")


_V2 = """
CREATE INDEX IF NOT EXISTS conversations_project ON conversations(project_id, updated);
CREATE INDEX IF NOT EXISTS tasks_status ON tasks(status);
CREATE INDEX IF NOT EXISTS published_task ON published(task_id);
CREATE TABLE IF NOT EXISTS task_ratings (
    task_id TEXT PRIMARY KEY,
    score INTEGER,                         -- 1 (poor) to 5 (excellent), NULL when only a comment was given
    comment TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL,
    updated REAL NOT NULL,
    CHECK (score IS NULL OR (score BETWEEN 1 AND 5))
);
"""

_V3 = """
CREATE TABLE IF NOT EXISTS memory_notes (
    id TEXT PRIMARY KEY,
    text TEXT NOT NULL,
    created REAL NOT NULL,
    updated REAL NOT NULL,
    status TEXT NOT NULL,                  -- approved | proposed | archived
    project_id TEXT,                       -- NULL: all projects
    category TEXT NOT NULL DEFAULT 'General',
    source TEXT NOT NULL,                  -- you | agent | auto | feedback | dream
    evidence INTEGER NOT NULL DEFAULT 0,   -- how many different tasks suggested it
    task_ids TEXT NOT NULL DEFAULT '[]',   -- JSON list of those task ids
    note TEXT NOT NULL DEFAULT ''          -- why it was archived, merged or approved by rule
);
CREATE INDEX IF NOT EXISTS memory_notes_status ON memory_notes(status, project_id);
"""

_V4 = """
CREATE TABLE IF NOT EXISTS skill_outcomes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    skill_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    score INTEGER,                         -- the rating of the task that used the skill (NULL when not rated)
    created REAL NOT NULL,
    UNIQUE (skill_id, task_id)
);
CREATE INDEX IF NOT EXISTS skill_outcomes_skill ON skill_outcomes(skill_id);
CREATE TABLE IF NOT EXISTS dream_runs (
    id TEXT PRIMARY KEY,
    started REAL NOT NULL,
    finished REAL NOT NULL,
    summary TEXT NOT NULL                  -- JSON: what was merged, archived, promoted, retired
);
"""


_V5 = """
CREATE TABLE IF NOT EXISTS note_uses (
    note_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    PRIMARY KEY (note_id, task_id)
);
CREATE INDEX IF NOT EXISTS note_uses_task ON note_uses(task_id);
"""


_V6 = """
CREATE TABLE IF NOT EXISTS libraries (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    path TEXT NOT NULL,                    -- the folder on this computer that the user chose
    added REAL NOT NULL,
    indexed REAL,                          -- when the folder was last read
    files INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS library_files (
    library_id TEXT NOT NULL,
    rel TEXT NOT NULL,                     -- the path inside the library, with forward slashes
    kind TEXT NOT NULL,
    size INTEGER NOT NULL,
    mtime REAL NOT NULL,
    text TEXT NOT NULL DEFAULT '',         -- the readable text (up to a limit); empty when none could be read
    PRIMARY KEY (library_id, rel)
);
"""


_V7 = """
CREATE TABLE IF NOT EXISTS memory_versions (
    id TEXT PRIMARY KEY,
    created REAL NOT NULL,
    reason TEXT NOT NULL,
    body TEXT NOT NULL                     -- JSON: the memory notes as they were
);
CREATE INDEX IF NOT EXISTS memory_versions_created ON memory_versions(created);
"""


_V8 = """
CREATE TABLE IF NOT EXISTS inbox (
    id TEXT PRIMARY KEY,
    created REAL NOT NULL,
    kind TEXT NOT NULL,                    -- watch | memory | skill | failed | self_review
    title TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    link TEXT NOT NULL DEFAULT '',         -- JSON: the task or schedule the item is about
    seen INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS inbox_seen ON inbox(seen, created);
"""


_V10 = """
CREATE TABLE IF NOT EXISTS paper_links (
    paper_id TEXT NOT NULL,
    level TEXT NOT NULL,                   -- project | conversation (every paper is in the whole library)
    ref_id TEXT NOT NULL,                  -- the project id or the conversation id
    added REAL NOT NULL,
    PRIMARY KEY (paper_id, level, ref_id)
);
CREATE INDEX IF NOT EXISTS paper_links_ref ON paper_links(level, ref_id);
"""

_V10_PAPER_COLUMNS = {
    # PubMed Central id, when the paper is in PMC
    "pmcid": "TEXT NOT NULL DEFAULT ''",
    # the PDF file, relative to ui_data/papers_pdf
    "pdf_path": "TEXT NOT NULL DEFAULT ''",
    # where the PDF came from: europepmc | unpaywall | upload
    "pdf_source": "TEXT NOT NULL DEFAULT ''",
    # why the last PDF attempt failed, or what was found
    "pdf_note": "TEXT NOT NULL DEFAULT ''",
    # the item key in the user's Zotero library, once pushed
    "zotero_key": "TEXT NOT NULL DEFAULT ''",
    # the article text, when no PDF could be had (ui_data/papers_text)
    "text_path": "TEXT NOT NULL DEFAULT ''",
}


_V12 = """
CREATE TABLE IF NOT EXISTS kb_items (
    id TEXT PRIMARY KEY,                   -- paper:<paper id> or file:<library id>:<path inside the library>
    kind TEXT NOT NULL,                    -- paper | file
    title TEXT NOT NULL DEFAULT '',
    subtitle TEXT NOT NULL DEFAULT '',     -- authors, journal and year; or the path inside the folder
    body TEXT NOT NULL DEFAULT '',         -- what is searched: notes, tags, and the text of the paper or file
    ref TEXT NOT NULL DEFAULT '',          -- a paper's DOI or link; a file's path inside its folder
    source TEXT NOT NULL DEFAULT '',       -- papers, or the id of the folder the file is in
    updated REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS kb_items_kind ON kb_items(kind, source);
CREATE VIRTUAL TABLE IF NOT EXISTS kb_fts USING fts5(item_id UNINDEXED, title, body, tokenize = 'trigram');
CREATE TABLE IF NOT EXISTS kb_links (
    item_id TEXT NOT NULL,
    level TEXT NOT NULL,                   -- project | conversation
    ref_id TEXT NOT NULL,
    added REAL NOT NULL,
    PRIMARY KEY (item_id, level, ref_id)
);
CREATE INDEX IF NOT EXISTS kb_links_ref ON kb_links(level, ref_id);
CREATE TABLE IF NOT EXISTS kb_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

_V13 = """
CREATE TABLE IF NOT EXISTS notion_pages (
    id TEXT PRIMARY KEY,                   -- the Notion page id
    title TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    parent TEXT NOT NULL DEFAULT '',       -- page | database (a row of a database) | workspace
    edited TEXT NOT NULL DEFAULT '',       -- last_edited_time, as Notion gives it; a page is read again only when it changes
    text_file TEXT NOT NULL DEFAULT '',    -- the page as text, a file name under ui_data/notion_text
    synced REAL NOT NULL
);
"""


_V14 = """
CREATE TABLE IF NOT EXISTS paper_cards (
    paper_id TEXT PRIMARY KEY,             -- the paper (papers.id)
    facts TEXT NOT NULL DEFAULT '{}',      -- JSON: question, method, data, results, limitations, takeaway (short texts)
    source TEXT NOT NULL DEFAULT '',       -- fulltext (written from the saved text) or edited (the user changed it)
    made_by TEXT NOT NULL DEFAULT '',      -- the model that wrote it, or 'you'
    updated REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS idle_runs (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,                    -- digest (no model) | review (a model call, counted against the daily budget)
    subject TEXT NOT NULL DEFAULT '',      -- the project or the task it was about
    started REAL NOT NULL,
    result TEXT NOT NULL DEFAULT ''        -- a short line: how many items, or why it stopped
);
CREATE INDEX IF NOT EXISTS idle_runs_started ON idle_runs(started, kind);
CREATE TABLE IF NOT EXISTS idle_watch (
    project_id TEXT PRIMARY KEY,           -- the project whose new literature is looked for
    query TEXT NOT NULL DEFAULT '',        -- the search words the user gave (empty: taken from the project's saved papers)
    last_run REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS idle_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def _v11(db: sqlite3.Connection) -> None:
    """Version 10 first shipped without text_path; a database that already ran 10 gets the column here."""
    if "text_path" not in _columns(db, "papers"):
        db.execute("ALTER TABLE papers ADD COLUMN text_path TEXT NOT NULL DEFAULT ''")


def _v10(db: sqlite3.Connection) -> None:
    _script(db, _V10)
    have = _columns(db, "papers")
    for name, decl in _V10_PAPER_COLUMNS.items():
        if name not in have:
            db.execute(f"ALTER TABLE papers ADD COLUMN {name} {decl}")


_V9 = """
CREATE TABLE IF NOT EXISTS papers (
    id TEXT PRIMARY KEY,
    key TEXT NOT NULL UNIQUE,              -- how it was added: pmid:12345, doi:10.x/y or url:https://...
    title TEXT NOT NULL DEFAULT '',
    authors TEXT NOT NULL DEFAULT '',
    journal TEXT NOT NULL DEFAULT '',
    year TEXT NOT NULL DEFAULT '',
    doi TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'to_read', -- to_read | reading | done
    tags TEXT NOT NULL DEFAULT '',         -- comma-separated, typed by the user
    note TEXT NOT NULL DEFAULT '',
    added REAL NOT NULL,
    updated REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS papers_status ON papers(status, added);
CREATE INDEX IF NOT EXISTS papers_doi ON papers(doi);
"""


def _import_memory_json(db: sqlite3.Connection) -> None:
    """Move the notes of the old JSON store into the table, once. The JSON file is kept as it was (it is not deleted)."""
    dbfile = db.execute("PRAGMA database_list").fetchone()[2]  # the file beside the database: a test database in another folder imports nothing
    path = Path(dbfile).parent / "memory_notes.json" if dbfile else Path("")
    if not path.exists() or db.execute("SELECT COUNT(*) FROM memory_notes").fetchone()[0]:
        return
    try:
        items = json.loads(path.read_text(encoding="utf-8")).get("items", [])
    except (OSError, ValueError, AttributeError):
        return
    now = time.time()
    for i in items:
        if not isinstance(i, dict) or not i.get("id") or not i.get("text"):
            continue
        status = i.get("status") if i.get("status") in ("approved", "proposed") else "approved"
        source = i.get("source") if i.get("source") in ("you", "agent", "auto") else "you"
        db.execute(
            "INSERT OR IGNORE INTO memory_notes (id, text, created, updated, status, project_id, category, source, evidence, task_ids, note) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (str(i["id"]), str(i["text"])[:300], float(i.get("created") or now), now, status, i.get("project_id") or None,
             str(i.get("category") or "General")[:40] or "General", source, 1 if source == "auto" else 0,
             json.dumps([], ensure_ascii=False), "imported from memory_notes.json"),
        )


_V15 = """
CREATE TABLE IF NOT EXISTS proactive_feedback (
    id TEXT PRIMARY KEY,
    item_id TEXT NOT NULL,                 -- the inbox item the user judged (or the brief itself)
    kind TEXT NOT NULL DEFAULT '',         -- the inbox kind at the time: digest, prep, brief, ...
    verdict TEXT NOT NULL,                 -- useful | not_useful | too_many
    created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS proactive_feedback_created ON proactive_feedback(created);
"""

_V16 = """
UPDATE memory_notes SET status = 'approved', note = ''
 WHERE source = 'feedback' AND status = 'proposed' AND note LIKE 'the task it was given was rated%';
"""

_V17 = """
UPDATE memory_notes SET project_id = NULL WHERE project_id = 'quick';
"""


def _v19(db: sqlite3.Connection) -> None:
    # S6-4: a pin is kept on the server, so it is the same on every page and browser (it used to be in this browser only).
    if "pinned" not in _columns(db, "conversations"):
        db.execute("ALTER TABLE conversations ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0")


def _v21(db: sqlite3.Connection) -> None:
    # A trashed paper keeps its row, marked trashed = 1 (papers.py). The knowledge base reads this column too, so it is part of the
    # schema, not added only when the papers page is first opened.
    cols = _columns(db, "papers")  # empty when the table does not exist (a database older than version 9 in a test)
    if cols and "trashed" not in cols:
        db.execute("ALTER TABLE papers ADD COLUMN trashed INTEGER NOT NULL DEFAULT 0")


def _v20(db: sqlite3.Connection) -> None:
    # G7 (docs/UI_GAP_VS_AIPOCH_2026-11-14.md): a conversation whose task finished and that the user has not opened yet.
    # Existing conversations start as read (0), so the upgrade does not mark the whole history unread.
    if "unread" not in _columns(db, "conversations"):
        db.execute("ALTER TABLE conversations ADD COLUMN unread INTEGER NOT NULL DEFAULT 0")


def _v18(db: sqlite3.Connection) -> None:
    # U6 (docs/UI_PLAN_2026-11-13.md): an archived conversation is kept but hidden from the default list. Reversible; nothing is deleted.
    if "archived" not in _columns(db, "conversations"):
        db.execute("ALTER TABLE conversations ADD COLUMN archived INTEGER NOT NULL DEFAULT 0")

def _v23(db: sqlite3.Connection) -> None:
    """The proactive agent's chat turns: their conversations are kept out of the session list. Adds the column only when it is missing."""
    if "origin" not in _columns(db, "conversations"):
        db.execute("ALTER TABLE conversations ADD COLUMN origin TEXT NOT NULL DEFAULT ''")


_V25 = """
CREATE TABLE IF NOT EXISTS capability_use (
    task_id TEXT NOT NULL,
    kind TEXT NOT NULL,                    -- tool, skill, func, database, mcp, app, library, paper, memory
    name TEXT NOT NULL,
    technique TEXT NOT NULL DEFAULT '',    -- how a shell or Python step went about it (curl, requests, ...)
    calls INTEGER NOT NULL DEFAULT 0,
    failed INTEGER NOT NULL DEFAULT 0,
    seconds REAL NOT NULL DEFAULT 0,
    created REAL NOT NULL,
    PRIMARY KEY (task_id, kind, name, technique)
);
CREATE INDEX IF NOT EXISTS capability_use_name ON capability_use(kind, name);
CREATE INDEX IF NOT EXISTS capability_use_created ON capability_use(created);
CREATE TABLE IF NOT EXISTS capability_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


_V26 = """
CREATE TABLE IF NOT EXISTS sites (
    id TEXT PRIMARY KEY,
    url TEXT NOT NULL UNIQUE,
    host TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',          -- what the site is for and what was found there
    tags TEXT NOT NULL DEFAULT '',          -- comma separated
    kind TEXT NOT NULL DEFAULT '',          -- regulator, database, journal, company, news, tool, other
    source_task TEXT NOT NULL DEFAULT '',   -- the task that found it
    source_prompt TEXT NOT NULL DEFAULT '', -- and its question, shortened
    added_by TEXT NOT NULL DEFAULT 'user',  -- user or agent
    created REAL NOT NULL,
    updated REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS sites_host ON sites(host);
"""


_V27 = """
CREATE TABLE IF NOT EXISTS local_apps (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    path TEXT NOT NULL,                     -- a program path, a Store/Office app id, or an address such as kuwo://
    kind TEXT NOT NULL DEFAULT 'exe',       -- exe, shell or url
    args TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'auto',    -- auto (found by the scan) or manual (added by the user)
    created REAL NOT NULL,
    last_used REAL NOT NULL DEFAULT 0,
    uses INTEGER NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX IF NOT EXISTS local_apps_path ON local_apps(path);
CREATE TABLE IF NOT EXISTS project_apps (
    project_id TEXT NOT NULL,
    app_id TEXT NOT NULL,
    PRIMARY KEY (project_id, app_id)
);
"""


def _v24(db: sqlite3.Connection) -> None:
    """Project items get a start date and can wait for another item. Adds the columns only when they are missing."""
    cols = _columns(db, "project_items")
    if cols and "start" not in cols:  # an empty set means the table does not exist yet (the version 22 step made it)
        db.execute("ALTER TABLE project_items ADD COLUMN start TEXT NOT NULL DEFAULT ''")
    if cols and "after_id" not in cols:
        db.execute("ALTER TABLE project_items ADD COLUMN after_id TEXT NOT NULL DEFAULT ''")

_V22 = """
CREATE TABLE IF NOT EXISTS project_plans (
    project_id TEXT PRIMARY KEY,
    start_date TEXT NOT NULL DEFAULT '',
    end_date TEXT NOT NULL DEFAULT '',
    accepted_at REAL,
    accept_note TEXT NOT NULL DEFAULT '',
    updated REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS project_items (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    parent_id TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    due TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'todo',
    progress INTEGER NOT NULL DEFAULT 0,
    position INTEGER NOT NULL DEFAULT 0,
    created REAL NOT NULL,
    updated REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS project_items_by_project ON project_items (project_id, position);
CREATE TABLE IF NOT EXISTS project_retros (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    text TEXT NOT NULL,
    created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS project_retros_by_project ON project_retros (project_id, created);
"""

MIGRATIONS: list[tuple[int, str, Callable[[sqlite3.Connection], None]]] = [
    (1, "original tables and their columns", lambda db: (_script(db, _V1), _v1_columns(db))),
    (2, "indexes and task ratings", lambda db: _script(db, _V2)),
    (3, "memory notes in the database", lambda db: (_script(db, _V3), _import_memory_json(db))),
    (4, "skill outcomes and dream runs", lambda db: _script(db, _V4)),
    (5, "which notes each task used", lambda db: _script(db, _V5)),
    (6, "file libraries", lambda db: _script(db, _V6)),
    (7, "memory versions", lambda db: _script(db, _V7)),
    (8, "inbox", lambda db: _script(db, _V8)),
    (9, "paper library", lambda db: _script(db, _V9)),
    (10, "paper library levels and PDFs", _v10),
    (11, "article text of a paper", lambda db: _v11(db)),
    (12, "knowledge base index", lambda db: _script(db, _V12)),
    (13, "Notion pages", lambda db: _script(db, _V13)),
    (14, "paper key-facts cards and idle work", lambda db: _script(db, _V14)),
    (15, "feedback on proactive items", lambda db: _script(db, _V15)),
    (16, "the user's own comments restored", lambda db: _script(db, _V16)),
    (17, "quick-project notes are all-project notes", lambda db: _script(db, _V17)),
    (18, "conversations can be archived", _v18),
    (19, "pinned conversations", _v19),
    (20, "conversations can be unread", _v20),
    (21, "trashed papers", lambda db: _v21(db)),
    (22, "project plans: dates, items, acceptance and retrospectives", lambda db: _script(db, _V22)),
    (23, "conversations can be kept out of the session list (the proactive agent's chat turns)", lambda db: _v23(db)),
    (24, "project items have a start date and can wait for another item (the schedule and the Gantt chart)", lambda db: _v24(db)),
    (25, "the track record of the tools, skills and connectors the agent uses", lambda db: _script(db, _V25)),
    (26, "the directory of important websites", lambda db: _script(db, _V26)),
    (27, "the apps on this computer and which projects they are mounted on", lambda db: _script(db, _V27)),
]


def current_version(db: sqlite3.Connection) -> int:
    return int(db.execute("PRAGMA user_version").fetchone()[0])


def migrate(db: sqlite3.Connection) -> int:
    """Bring the database up to LATEST. Returns the version it ends at. Each migration is its own transaction."""
    have = current_version(db)
    for version, _name, step in MIGRATIONS:
        if version <= have:
            continue
        db.execute("BEGIN IMMEDIATE")
        try:
            step(db)
            db.execute(f"PRAGMA user_version = {int(version)}")
            db.execute("COMMIT")
        except Exception:
            db.execute("ROLLBACK")
            raise
        have = version
    return have
