"""What is remembered across tasks and conversations: the user's notes, the facts the agent suggests, and what the user's ratings taught.

Notes live in the app database (table `memory_notes`, see db_migrations.py). Each note has a status:
- approved: used in the instructions of the tasks it applies to;
- proposed: waiting. It is kept (never deleted) and not used until it is approved, either by the user or by a rule (learning.py):
  a fact suggested again by different tasks, or a fact from a task the user rated well;
- archived: retired. A low rating retires the notes that a task was given; a dream run merges near-copies into one note. Kept, not used.

Ways a note gets in:
- The user says "remember …" or "记住 …": approved at once.
- After a finished task, the model may suggest lasting facts (`learn`). They are proposals; a fact that a second task suggests, or
  that a well-rated task produced, is approved by rule.
- The agent may call `propose_memory` during a task: a proposal, scoped to the project.
- A comment the user writes on a rated task becomes a note for that project (learning.py).

Each note has a scope: all projects (project_id None) or one project. A task's instructions include the approved notes for all
projects and for the task's own project.
"""

from __future__ import annotations

import contextlib
import json
import math
import re
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

DEFAULT_STORE = Path(__file__).resolve().parent.parent.parent / "ui_data" / "biomni_ui.db"
STORE = DEFAULT_STORE
DEFAULT_CATEGORY = "General"
MAX_CHARS = 300
APPROVED = "approved"
PROPOSED = "proposed"
ARCHIVED = "archived"
STATUSES = (APPROVED, PROPOSED, ARCHIVED)
SOURCES = ("you", "agent", "auto", "feedback", "dream")  # you: typed by the user; agent: propose_memory; auto: suggested after a task; feedback: the user's comment on a rated task; dream: changed by the consolidation
RECALL_CHARS = 1500  # the most remembered text one task's instructions carry; the rest stays saved for tasks it matches
RECALL_COUNT = 12
HABIT = "Habit"  # category of notes that say how to work (see learning.py)
HABIT_COUNT = 8  # habits given to every task, newest first
# The always-on profile: what the user is and how they like things done (their species, units, standing preferences). It is given to every
# task, within PROFILE_CHARS (about the size of a short profile file); the rest of the saved notes is found by the question, or by memory_search.
PROFILE_CATEGORIES = ("profile", "preference", "偏好", "个人")
PROFILE_CHARS = 1375
LEARN_MAX = 3  # at most this many suggestions from one finished task
_UNSET = object()
_STOP = {"the", "and", "for", "with", "what", "how", "can", "you", "use", "this", "that", "from", "are", "was", "not", "all", "any", "please", "about", "your"}
_WORD = re.compile(r"[a-z0-9][a-z0-9_\-]*(?:\.[a-z0-9_\-]+)*")  # a dot counts only inside a word (3.5, p-values), never at its end
_CJK = re.compile(r"[㐀-鿿豈-﫿]+")
# English "remember" and the Chinese 记住 both work; a leading "please" / 请 / 帮我 / 麻烦 is allowed.
COMMAND = re.compile(r"^\s*(?:请|帮我|麻烦|please\s+)?\s*(?:记住|remember\b)[：:，,\s]*(.+?)\s*$", re.S | re.I)
_lock = threading.Lock()
_ready: set[str] = set()  # database files already migrated in this process


def parse(prompt: str) -> str | None:
    """The text to remember when the whole message is a remember command, else None. A message with a question in it is a task, not a note."""
    text = str(prompt or "")
    if len(text) > 200 or re.search(r"[？?]", text):
        return None
    m = COMMAND.match(text)
    if not m:
        return None
    note = m.group(1).strip()
    return note[:MAX_CHARS] if note else None


# ------------------------------------------------------------------------------------------------ storage

def _connect() -> sqlite3.Connection:
    """A connection to the notes' database; the schema is brought up to date the first time a file is used in this process."""
    from biomni_ui.store import db_migrations

    STORE.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(STORE), timeout=30)
    db.row_factory = sqlite3.Row
    key = str(STORE)
    if key not in _ready:
        db_migrations.migrate(db)
        _ready.add(key)
    return db


@contextlib.contextmanager
def _db():
    db = _connect()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _normal(r: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    d = dict(r)
    try:
        task_ids = json.loads(d.get("task_ids") or "[]")
    except ValueError:
        task_ids = []
    return {
        "id": str(d["id"]),
        "text": str(d["text"]),
        "created": float(d.get("created") or 0),
        "updated": float(d.get("updated") or 0),
        "status": d["status"] if d.get("status") in STATUSES else APPROVED,
        "project_id": None if d.get("project_id") in (None, "", "quick") else d.get("project_id"),
        "category": str(d.get("category") or DEFAULT_CATEGORY).strip()[:40] or DEFAULT_CATEGORY,
        "source": d.get("source") if d.get("source") in SOURCES else "you",
        "evidence": int(d.get("evidence") or 0),
        "task_ids": [str(t) for t in task_ids] if isinstance(task_ids, list) else [],
        "note": str(d.get("note") or ""),
    }


def _read(db: sqlite3.Connection | None = None) -> list[dict[str, Any]]:
    """Every stored note, oldest first. An unreadable store reads as empty."""
    try:
        if db is None:
            with _db() as conn:
                rows = conn.execute("SELECT * FROM memory_notes ORDER BY created").fetchall()
        else:
            rows = db.execute("SELECT * FROM memory_notes ORDER BY created").fetchall()
        return [_normal(r) for r in rows]
    except (sqlite3.Error, OSError):
        return []


def _save(db: sqlite3.Connection, item: dict[str, Any]) -> None:
    db.execute(
        "INSERT OR REPLACE INTO memory_notes (id, text, created, updated, status, project_id, category, source, evidence, task_ids, note) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (item["id"], item["text"], item["created"], item.get("updated") or time.time(), item["status"], item["project_id"],
         item["category"], item["source"], int(item.get("evidence") or 0), json.dumps(item.get("task_ids") or [], ensure_ascii=False),
         item.get("note") or ""),
    )


def _get(db: sqlite3.Connection, item_id: str) -> dict[str, Any] | None:
    row = db.execute("SELECT * FROM memory_notes WHERE id=?", (item_id,)).fetchone()
    return _normal(row) if row else None


def list_items(status: str | None = None) -> list[dict[str, Any]]:
    items = _read()
    return [i for i in items if status is None or i["status"] == status]


# ------------------------------------------------------------------------------------------------ writing

def add(text: str, project_id: str | None = None, status: str = APPROVED, category: str = DEFAULT_CATEGORY, source: str = "you",
        task_id: str | None = None) -> dict[str, Any]:
    """Store one note. A note that says the same as one already in this scope is not stored twice: it is counted as more evidence (when
    a task suggested it) and, when the user himself says it, approved. Nothing is deleted to make room."""
    text = str(text or "").strip()[:MAX_CHARS]
    category = str(category or DEFAULT_CATEGORY).strip()[:40] or DEFAULT_CATEGORY
    scope = None if project_id in (None, "", "quick") else project_id
    with _lock, _db() as db:
        items = _read(db)
        for i in items:
            if i["project_id"] is not None and i["project_id"] != scope:
                continue  # another project's note does not match this one
            # The user's own notes match only the same text; a suggestion also matches a note that says the same thing in other words.
            same = _norm(i["text"]) == _norm(text) or (source in ("auto", "agent") and _similar(text, i["text"]))
            if same:
                changed = False
                if task_id and task_id not in i["task_ids"]:
                    i["task_ids"].append(task_id)
                    i["evidence"] = len(i["task_ids"])
                    changed = True
                if status == APPROVED and i["status"] != APPROVED and source in ("you", "feedback"):
                    i["status"] = APPROVED
                    i["note"] = "approved again by you"
                    changed = True
                if changed:
                    i["updated"] = time.time()
                    _save(db, i)
                return i
        item = {"id": uuid.uuid4().hex[:10], "text": text, "created": time.time(), "updated": time.time(), "status": status,
                "project_id": scope, "category": category, "source": source, "evidence": 1 if task_id else 0,
                "task_ids": [task_id] if task_id else [], "note": ""}
        _save(db, item)
    return item


def propose(text: str, project_id: str | None = None, category: str = DEFAULT_CATEGORY) -> dict[str, Any]:
    """A note the agent suggests. It waits, and is not used until it is approved (by you, or by a rule in learning.py)."""
    return add(text, project_id, status=PROPOSED, category=category, source="agent")


def approve(item_id: str) -> bool:
    with _lock, _db() as db:
        item = _get(db, item_id)
        if item is None:
            return False
        item["status"] = APPROVED
        item["note"] = "approved by you"
        item["updated"] = time.time()
        _save(db, item)
    return True


def archive(item_id: str, reason: str) -> bool:
    """Retire a note: it is kept with the reason, and no longer used. Nothing is deleted."""
    with _lock, _db() as db:
        item = _get(db, item_id)
        if item is None or item["status"] == ARCHIVED:
            return False
        item["status"] = ARCHIVED
        item["note"] = reason[:200]
        item["updated"] = time.time()
        _save(db, item)
    return True


def set_status(item_id: str, status: str, reason: str) -> bool:
    """Move a note to another status (approved, proposed or archived) with the reason it moved."""
    if status not in STATUSES:
        raise ValueError("bad status")
    with _lock, _db() as db:
        item = _get(db, item_id)
        if item is None or item["status"] == status:
            return False
        item["status"] = status
        item["note"] = reason[:200]
        item["updated"] = time.time()
        _save(db, item)
    return True


def update_evidence(item_id: str, task_ids: list[str]) -> bool:
    """Set which tasks a note came from (used when copies are merged); the evidence count follows the list."""
    with _lock, _db() as db:
        item = _get(db, item_id)
        if item is None:
            return False
        item["task_ids"] = list(dict.fromkeys(task_ids))
        item["evidence"] = len(item["task_ids"])
        item["updated"] = time.time()
        _save(db, item)
    return True


def delete(item_id: str) -> bool:
    """Remove a note for good. Only the user does this, from Settings; the learning rules never delete."""
    with _lock, _db() as db:
        cur = db.execute("DELETE FROM memory_notes WHERE id=?", (item_id,))
        db.execute("DELETE FROM note_uses WHERE note_id=?", (item_id,))
        return cur.rowcount > 0


def delete_project(project_id: str) -> int:
    """Remove the notes that belong only to one project (notes for all projects stay). Returns how many were removed."""
    with _lock, _db() as db:
        ids = [r["id"] for r in db.execute("SELECT id FROM memory_notes WHERE project_id=?", (project_id,)).fetchall()]
        for i in ids:
            db.execute("DELETE FROM memory_notes WHERE id=?", (i,))
            db.execute("DELETE FROM note_uses WHERE note_id=?", (i,))
        return len(ids)


def count_for_project(project_id: str) -> int:
    return sum(1 for i in list_items() if i["project_id"] == project_id)


def record_use(task_id: str, note_ids: list[str]) -> None:
    """Remember which approved notes a task was given, so a rating of that task can judge them."""
    if not task_id or not note_ids:
        return
    with _lock, _db() as db:
        db.executemany("INSERT OR IGNORE INTO note_uses (note_id, task_id) VALUES (?,?)", [(n, task_id) for n in note_ids])


def notes_used_by(task_id: str) -> list[dict[str, Any]]:
    with _db() as db:
        rows = db.execute("SELECT m.* FROM note_uses u JOIN memory_notes m ON m.id = u.note_id WHERE u.task_id=?", (task_id,)).fetchall()
    return [_normal(r) for r in rows]


# ------------------------------------------------------------------------------------------------ reading for a task

def block(project_id: str | None = None, enabled: bool = True) -> str:
    """The approved notes for a task's instructions: all-project notes plus the task's own project. Nothing when there are none,
    or when memory is switched off for the project. The heading is model-facing, so it stays in Chinese."""
    if not enabled:
        return ""
    items = [i for i in list_items(APPROVED) if i["project_id"] is None or i["project_id"] == project_id]
    if not items:
        return ""
    lines = ["## Things the user asked to remember (said earlier; still in force for this task; if they conflict with the question, the question wins)"]
    lines += [f"- {i['text']}" for i in items]
    return "\n".join(lines)


def _terms(text: str) -> set[str]:
    """Words for matching: Latin words and numbers as they are, Chinese as two-character pieces (a lone character stays as it is)."""
    s = str(text or "").lower()
    out = {w for w in _WORD.findall(s) if w not in _STOP}
    for run in _CJK.findall(s):
        if len(run) == 1:
            out.add(run)
        else:
            out.update(run[k:k + 2] for k in range(len(run) - 1))
    return out


def _score(query_terms: set[str], item: dict[str, Any]) -> float:
    """How closely a note matches the question: shared terms, scaled by the size of both (cosine-like), so a long note does not win by length."""
    nt = _terms(f"{item['text']} {item['category']}")
    shared = len(query_terms & nt)
    if not shared:
        return 0.0
    return shared / math.sqrt(len(query_terms) * len(nt))


def _similar(a: str, b: str, threshold: float = 0.5) -> bool:
    """Two notes say the same thing when they share most of their words (the same measure the recall uses)."""
    ta, tb = _terms(a), _terms(b)
    if not ta or not tb:
        return False
    return len(ta & tb) / math.sqrt(len(ta) * len(tb)) >= threshold


def recall(query: str, project_id: str | None = None, enabled: bool = True, budget: int | None = None) -> str:
    """The approved notes to put in one task's instructions, chosen for the question. When everything fits the budget, all of it is used.
    Otherwise the notes that share terms with the question are used, best match first, within the budget (Settings; RECALL_CHARS by
    default). A note that matches nothing is left out of this task, but stays saved. Empty when memory is off, or when nothing is in scope."""
    return format_block(pick(query, project_id, enabled, budget))


def is_profile(item: dict[str, Any]) -> bool:
    return str(item.get("category") or "").strip().lower() in PROFILE_CATEGORIES


def _active_bitemporal(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Filter out superseded notes via bi-temporal resolution without modifying original dicts."""
    if len(items) <= 1:
        return items
    try:
        from biomni_ui.store import hybrid_memory

        resolved = hybrid_memory.resolve_bitemporal_notes(items)
        active_ids = {str(n.get("id") or "") for n in resolved if n.get("is_active")}
        return [i for i in items if str(i.get("id") or "") in active_ids]
    except Exception:  # noqa: BLE001
        return items


def profile_items(project_id: str | None = None, enabled: bool = True, budget: int | None = None) -> list[dict[str, Any]]:
    """The always-on profile notes for a task: the approved notes in a profile category (all-project ones and the task's project), newest
    first, within the budget. Empty when memory is off or there is none."""
    if not enabled:
        return []
    limit = int(budget) if budget else PROFILE_CHARS
    items = _active_bitemporal([i for i in list_items(APPROVED) if is_profile(i) and (i["project_id"] is None or i["project_id"] == project_id)])
    chosen, used = [], 0
    for i in sorted(items, key=lambda i: -i["created"]):
        if used + len(i["text"]) + 2 > limit:
            continue
        chosen.append(i)
        used += len(i["text"]) + 2
    return chosen


def profile_block(items: list[dict[str, Any]]) -> str:
    """The instructions text for the profile notes a task is given (empty for none)."""
    if not items:
        return ""
    return "\n".join(["## About the user (always in force; if it conflicts with the question, the question wins)"]
                      + [f"- {i['text']}" for i in sorted(items, key=lambda i: i["created"])])


def format_block(chosen: list[dict[str, Any]]) -> str:
    """The instructions text for the notes a task is given (empty for none)."""
    if not chosen:
        return ""
    lines = ["## Things the user asked to remember (said earlier; still in force for this task; if they conflict with the question, the question wins)"]
    lines += [f"- {i['text']}" for i in chosen]
    return "\n".join(lines)


def pick(query: str, project_id: str | None = None, enabled: bool = True, budget: int | None = None) -> list[dict[str, Any]]:
    """The approved notes a task is given (as note records). Empty when memory is off.

    Habits (category "Habit": how the assistant should work, learned from well-rated tasks) are given to every task, newest first, up to
    HABIT_COUNT of them. The rest are chosen for the question, as before, inside the remaining budget."""
    if not enabled:
        return []
    limit = int(budget) if budget else RECALL_CHARS
    items = _active_bitemporal([i for i in list_items(APPROVED) if i["project_id"] is None or i["project_id"] == project_id])
    if not items:
        return []
    habits = [i for i in items if i["category"] == HABIT][-HABIT_COUNT:]
    from biomni_ui.agent import recall

    rest = [i for i in items if i["category"] != HABIT and not is_profile(i)]
    limit_rest = max(0, limit - sum(len(i["text"]) for i in habits))
    count_rest = max(0, RECALL_COUNT - len(habits))
    # The user's own notes are given whenever they all fit. What the app learned, and the user's comments (source "feedback"), are given
    # only when they share terms with this question. Giving every learned note to every task is what let one low rating retire notes
    # that had nothing to do with it (see learning.apply_rating). When the user's notes do not all fit, every note is ranked by the question.
    mine = [i for i in rest if i["source"] == "you"]
    everything = {i["id"]: i for i in rest}
    scored = [everything[k] for _s, k in recall.rank(query, [(k, f"{i['text']} {i['category']}") for k, i in everything.items()])] if query else []
    fits = sum(len(i["text"]) for i in mine) <= limit_rest and len(mine) <= count_rest
    if fits:
        chosen, used = list(mine), sum(len(i["text"]) for i in mine)
        pool = [i for i in scored if i["source"] != "you"]
    else:
        chosen, used = [], 0
        pool = scored
    for i in pool:
        if len(chosen) >= count_rest:
            break
        if used + len(i["text"]) > limit_rest:
            continue
        chosen.append(i)
        used += len(i["text"])
    return sorted(habits + chosen, key=lambda i: i["created"])


def search(query: str = "", status: str | None = None) -> list[dict[str, Any]]:
    """Notes whose text or category matches the query (any project), newest first. An empty query lists them all."""
    ql = str(query or "").strip().lower()
    qt = _terms(ql)
    out = []
    for i in list_items():
        if status and i["status"] != status:
            continue
        hay = f"{i['text']} {i['category']}".lower()
        if ql and ql not in hay and not (qt and qt & _terms(hay)):
            continue
        out.append(i)
    return out[::-1]


def update(item_id: str, text: str | None = None, category: str | None = None, project_id: Any = _UNSET) -> dict[str, Any] | None:
    """Edit a note's text, category or scope. Only the fields given change. None when there is no such note; ValueError for empty text."""
    with _lock, _db() as db:
        hit = _get(db, item_id)
        if hit is None:
            return None
        if text is not None:
            clean = str(text).strip()[:MAX_CHARS]
            if not clean:
                raise ValueError("A note cannot be empty.")
            hit["text"] = clean
        if category is not None:
            hit["category"] = str(category).strip()[:40] or DEFAULT_CATEGORY
        if project_id is not _UNSET:
            hit["project_id"] = project_id or None
        hit["updated"] = time.time()
        _save(db, hit)
    return hit


# ------------------------------------------------------------------------------------------------ suggestions after a task

LEARN_SYSTEM = (
    "You keep a short memory for a research assistant. From the exchange below, pick at most three facts that will still matter in a later, "
    "different task: a standing preference of the user (output format, citation style, a database or genome build they always use), a convention "
    "of their project or lab (units, species, naming, thresholds), or a correction they made to the assistant. Do not record facts about this "
    "one answer, anything found in search results, or things the assistant said. Write each fact as one short sentence, in the language the user "
    "wrote in. Reply with only a JSON array such as [{\"text\": \"...\", \"category\": \"Preference\"}], or [] when nothing qualifies."
)


def parse_candidates(raw: str) -> list[dict[str, str]]:
    """The suggestions in a model reply: a JSON array of {text, category}. Anything unreadable gives none."""
    m = re.search(r"\[.*\]", str(raw or ""), re.S)
    if not m:
        return []
    try:
        data = json.loads(m.group(0))
    except ValueError:
        return []
    out = []
    for c in data if isinstance(data, list) else []:
        if isinstance(c, str):
            c = {"text": c}
        if not isinstance(c, dict):
            continue
        text = str(c.get("text") or "").strip()
        if 8 <= len(text) <= MAX_CHARS:
            out.append({"text": text, "category": str(c.get("category") or DEFAULT_CATEGORY).strip()[:40] or DEFAULT_CATEGORY})
        if len(out) >= LEARN_MAX:
            break
    return out


def learn(question: str, answer: str, project_id: str | None, ask: Callable[[str, str], str], task_id: str | None = None) -> list[dict[str, Any]]:
    """After a finished task, suggest lasting facts from the exchange. They are stored as proposals (not used until a rule or the user
    approves them). A fact that is already on file in this scope is counted again as evidence instead of being stored twice; a short answer
    gives no suggestions."""
    if not str(question or "").strip() or len(str(answer or "").strip()) < 120:
        return []
    raw = ask(LEARN_SYSTEM, f"Question:\n{str(question)[:2000]}\n\nAnswer:\n{str(answer)[:3000]}")
    started = time.time()
    for c in parse_candidates(raw):
        add(c["text"], project_id, status=PROPOSED, category=c["category"], source="auto", task_id=task_id)
    return [i for i in list_items(PROPOSED) if i["created"] >= started]  # the new suggestions; a repeat only adds evidence to the old one


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "").strip().lower())
