"""The main agent's view of the researcher's conversations in every project: the sessions of tasks (their questions and answers) and the proactive
chat's own threads. It does not look at the memory switch: the main agent is the researcher's coordinator and may read all of it. The task
agents keep using memory_search, which is limited to the projects whose memory is on."""

from __future__ import annotations

import json
import re
from typing import Any

from biomni_ui.store import notes

MAX_SNIPPET = 160  # characters of a match shown in a search result
ANSWER_HINT = 90  # characters of a conversation's latest answer shown beside it
MAX_READ = 20000  # characters of a conversation returned by history_read
MAX_ITEM = 1200  # characters of one answer or message inside a read


def _like(text: str) -> str:
    """A LIKE pattern that matches the text as it is (the % and _ and \\ in it are escaped)."""
    return "%" + re.sub(r"([\\%_])", r"\\\1", text) + "%"


def _snippet(text: str, query: str) -> str:
    flat = " ".join((text or "").split())
    i = flat.lower().find(query.lower())
    if i < 0:
        return flat[:MAX_SNIPPET]
    start = max(0, i - MAX_SNIPPET // 2)
    return ("…" if start else "") + flat[start:start + MAX_SNIPPET] + ("…" if start + MAX_SNIPPET < len(flat) else "")


def _latest_answer(task_id: str) -> str:
    from biomni_ui.automation import proactive

    return " ".join(proactive.answer_of(task_id).split())[:ANSWER_HINT]


def _answer_text(body: str) -> str:
    try:
        ev = json.loads(body)
    except ValueError:
        return ""
    return str(ev.get("text") or "") if ev.get("type") == "answer" else ""


def search(query: str, project: str | None = None, limit: int = 12) -> list[dict[str, Any]]:
    """Matches across every project, newest first: each with its kind (task or chat), where it is (the conversation or thread id to read),
    the project, the date and a snippet. `project` is a project id to narrow to."""
    q = (query or "").strip()
    if not q:
        raise ValueError("Give keywords to search for.")
    db = notes._connect()
    try:
        names = {r["id"]: r["name"] for r in db.execute("SELECT id, name FROM projects")}
        pattern = _like(q)
        hits: list[dict[str, Any]] = []
        rows = db.execute(
            "SELECT t.id AS task_id, t.conversation_id AS cid, t.prompt AS text, t.created AS created, c.project_id AS project "
            "FROM tasks t JOIN conversations c ON c.id = t.conversation_id WHERE t.prompt LIKE ? ESCAPE '\\' ORDER BY t.created DESC LIMIT ?",
            (pattern, limit * 3)).fetchall()
        hits += [{"kind": "task", "where": r["cid"], "project": r["project"], "created": r["created"], "text": r["text"], "task": r["task_id"]} for r in rows]
        rows = db.execute(
            "SELECT e.task_id AS task_id, e.body AS body, t.conversation_id AS cid, t.created AS created, c.project_id AS project "
            "FROM events e JOIN tasks t ON t.id = e.task_id JOIN conversations c ON c.id = t.conversation_id "
            "WHERE e.body LIKE ? ESCAPE '\\' AND e.body LIKE '%\"type\": \"answer\"%' ORDER BY t.created DESC LIMIT ?",
            (pattern, limit * 3)).fetchall()
        for r in rows:
            text = _answer_text(r["body"])
            if q.lower() in text.lower():
                hits.append({"kind": "task", "where": r["cid"], "project": r["project"], "created": r["created"], "text": text, "task": r["task_id"]})
        rows = db.execute(
            "SELECT c.id AS cid, c.title AS text, c.updated AS created, COALESCE(NULLIF(c.project_id, ''), 'quick') AS project, "
            "(SELECT t.id FROM tasks t WHERE t.conversation_id = c.id ORDER BY t.created DESC LIMIT 1) AS latest "
            "FROM conversations c WHERE c.title LIKE ? ESCAPE '\\' ORDER BY c.updated DESC LIMIT ?", (pattern, limit * 3)).fetchall()
        hits += [{"kind": "task", "where": r["cid"], "project": r["project"], "created": r["created"], "text": r["text"] or "", "latest": r["latest"] or ""} for r in rows]
        rows = db.execute(
            "SELECT m.text AS text, m.created AS created, th.id AS thread, th.project_id AS project, th.title AS title FROM assistant_messages m "
            "JOIN assistant_threads th ON th.id = m.thread_id WHERE m.text LIKE ? ESCAPE '\\' ORDER BY m.created DESC LIMIT ?",
            (pattern, limit * 3)).fetchall()
        hits += [{"kind": "chat", "where": r["thread"], "project": r["project"], "created": r["created"], "text": r["text"], "title": r["title"]} for r in rows]
    finally:
        db.close()
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for h in sorted(hits, key=lambda x: -(x["created"] or 0)):
        key = f"{h['kind']}:{h['where']}:{h.get('task', '')}:{h['text'][:40]}"
        if key in seen or (project and h["project"] != project):
            continue
        seen.add(key)
        if h.get("latest") and not h.get("answer"):
            h["answer"] = _latest_answer(h["latest"])
        out.append({"kind": h["kind"], "where": h["where"], "project": names.get(h["project"], h["project"]), "project_id": h["project"], "latest": h.get("latest", ""), "answer": h.get("answer", ""),
                    "created": h["created"], "snippet": _snippet(h["text"], q), "title": h.get("title", "")})
        if len(out) >= limit:
            break
    return out


def list_conversations(project: str | None = None, contains: str = "", offset: int = 0, limit: int = 20) -> dict[str, Any]:
    """The conversations, newest first: id, title, project, date, number of tasks and the latest task (the id to continue it with). `contains` keeps
    those whose title has the text. The totals say how many there are in all, in each project and how many match."""
    offset, limit = max(0, int(offset)), max(1, min(40, int(limit)))
    where, args = [], []
    if project:
        where.append("COALESCE(NULLIF(c.project_id, ''), 'quick') = ?")
        args.append(project)
    if (contains or "").strip():
        where.append("c.title LIKE ? ESCAPE '\\'")
        args.append(_like(contains.strip()))
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    db = notes._connect()
    try:
        names = {r["id"]: r["name"] for r in db.execute("SELECT id, name FROM projects")}
        total = db.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
        by_project = {r["p"]: r["n"] for r in db.execute("SELECT COALESCE(NULLIF(project_id, ''), 'quick') AS p, COUNT(*) AS n FROM conversations GROUP BY p")}
        matching = db.execute("SELECT COUNT(*) FROM conversations c" + clause, args).fetchone()[0]
        rows = db.execute(
            "SELECT c.id AS id, c.title AS title, COALESCE(NULLIF(c.project_id, ''), 'quick') AS project, c.updated AS updated, "
            "(SELECT COUNT(*) FROM tasks t WHERE t.conversation_id = c.id) AS n, "
            "(SELECT t.id FROM tasks t WHERE t.conversation_id = c.id ORDER BY t.created DESC LIMIT 1) AS latest "
            "FROM conversations c" + clause + " ORDER BY c.updated DESC LIMIT ? OFFSET ?", [*args, limit, offset]).fetchall()
    finally:
        db.close()
    from biomni_ui.automation import proactive

    def found(task_id: str) -> str:
        return " ".join(proactive.answer_of(task_id).split())[:ANSWER_HINT] if task_id else ""

    return {
        "total": total, "matching": matching, "offset": offset,
        "by_project": {names.get(k, k): v for k, v in by_project.items()},
        "rows": [{"id": r["id"], "title": r["title"] or "", "project_id": r["project"], "project": names.get(r["project"], r["project"]),
                  "updated": r["updated"], "tasks": r["n"], "latest": r["latest"] or "", "answer": found(r["latest"] or "")} for r in rows],
    }


def project_of(where: str) -> str | None:
    """The project a conversation or chat thread belongs to, or None when there is no such one."""
    db = notes._connect()
    try:
        row = db.execute("SELECT project_id AS p FROM conversations WHERE id = ? UNION ALL SELECT project_id AS p FROM assistant_threads WHERE id = ?",
                         (where, where)).fetchone()
    finally:
        db.close()
    return (row["p"] or "quick") if row is not None else None


def read(where: str, max_chars: int = MAX_READ) -> str:
    """A whole conversation (a task conversation id) or chat thread (a thread id), in order, cut to `max_chars`."""
    key = (where or "").strip()
    if not key:
        raise ValueError("Give the conversation or thread id to read.")
    db = notes._connect()
    try:
        parts: list[str] = []
        row = db.execute("SELECT c.id AS id, c.title AS title, c.project_id AS project FROM conversations c WHERE c.id = ?", (key,)).fetchone()
        if row is not None:
            parts.append(f"[Conversation {row['title'] or row['id']} · project {row['project']}]")
            for t in db.execute("SELECT id, prompt, created FROM tasks WHERE conversation_id = ? ORDER BY created", (key,)).fetchall():
                parts.append(f"Question: {(t['prompt'] or '')[:MAX_ITEM]}")
                ans = db.execute("SELECT body FROM events WHERE task_id = ? AND body LIKE '%\"type\": \"answer\"%' ORDER BY seq DESC LIMIT 1",
                                 (t["id"],)).fetchone()
                if ans is not None:
                    parts.append(f"Answer: {_answer_text(ans['body'])[:MAX_ITEM]}")
        else:
            th = db.execute("SELECT id, title, project_id AS project FROM assistant_threads WHERE id = ?", (key,)).fetchone()
            if th is None:
                raise ValueError("No conversation or chat thread has that id.")
            parts.append(f"[Chat thread {th['title'] or th['id']} · project {th['project']}]")
            for m in db.execute("SELECT role, text FROM assistant_messages WHERE thread_id = ? ORDER BY created", (key,)).fetchall():
                parts.append(f"{'Researcher' if m['role'] == 'user' else 'Agent'}: {(m['text'] or '')[:MAX_ITEM]}")
    finally:
        db.close()
    text = "\n".join(parts)
    return text if len(text) <= max_chars else text[:max_chars] + "\n…(cut)"
