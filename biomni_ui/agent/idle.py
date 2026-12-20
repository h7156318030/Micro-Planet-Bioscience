"""Idle work: what the app does between sessions, on its own, and writes to the inbox for the user to read.

Two jobs, both written to the inbox (proactive.py), and both switched on or off in one place:
- a literature digest, once a week for each project the user watches: new papers from Europe PMC that the library does not have yet. It uses
  no model. The search words are the ones the user gave for the project, or else the words most common in the project's saved titles.
- a review of low-rated tasks (1 or 2 out of 5), written by the model: the likely cause, and up to three concrete changes. It uses a model
  call, so it is counted against a daily budget (20 by default; 0 switches it off).

Nothing is sent that the user did not ask to be searched: the watched words go to Europe PMC, the rated task goes to the model that is
already in use. The loop runs in a background thread; a failed run is logged and the next one runs as usual.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import uuid
from collections import Counter
from pathlib import Path
from typing import Any, Callable

from biomni_ui.agent import activity as live
from biomni_ui.store import notes

DIGEST_EVERY = 7 * 24 * 3600  # seconds between digests of one project
PROGRESS_EVERY = 7 * 24 * 3600  # seconds between progress reports of one active project
REPORT_WEEKDAY = 4  # the weekly progress draft is written on Fridays (Monday is 0; PLAN.md P2-3)
REPORT_GAP = PROGRESS_EVERY - 6 * 3600  # one draft a week, with an hour's margin for clock changes
ACTIVE_WINDOW = 14 * 24 * 3600  # a project with a task in this window is active
MODEL_KINDS = ("review", "plan", "reading", "experience")  # idle runs that make a model call (the 主动模型); all count against the daily budget
FILES_EVERY = 7 * 24 * 3600  # seconds between file indexes of one project
READING_EVERY = 3 * 24 * 3600  # seconds between reading plans of one project
EXPERIENCE_EVERY = 7 * 24 * 3600  # seconds between lesson passes of one project
EXPERIENCE_TASKS = 12  # the newest finished tasks of a project that a lesson pass reads
CHECK_EVERY = 6 * 3600  # seconds between checks of what is due
FIRST_CHECK = 600  # seconds after the app starts, before the first check
DEFAULT_BUDGET = 20
MAX_RECORDS = 10
RATED_LOW = 2  # a task scored at most this is reviewed
REVIEW_LOOKBACK = 7 * 24 * 3600
EUROPE_PMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
_STOP = set("""a an and are as at be by for from has have in into is it its of on or that the this to via vs with without using use based
study studies analysis role effect effects new data model models patients patient cells cell review""".split())
_lock = threading.Lock()


def _db():
    return notes._connect()


# ---- settings and the watch list -----------------------------------------------------------------------------------------

def _meta(key: str, default: str) -> str:
    db = _db()
    try:
        row = db.execute("SELECT value FROM idle_meta WHERE key = ?", (key,)).fetchone()
    finally:
        db.close()
    return row["value"] if row else default


def _set_meta(key: str, value: str) -> None:
    db = _db()
    try:
        db.execute("INSERT INTO idle_meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))
        db.commit()
    finally:
        db.close()


def spent_today(now: float | None = None) -> int:
    """How many model calls the idle work has made since local midnight."""
    now = time.time() if now is None else now
    midnight = time.mktime(time.localtime(now)[:3] + (0, 0, 0, 0, 0, -1))
    db = _db()
    try:
        marks = ",".join("?" * len(MODEL_KINDS))
        return int(db.execute(f"SELECT COUNT(*) FROM idle_runs WHERE kind IN ({marks}) AND started >= ?", (*MODEL_KINDS, midnight)).fetchone()[0])
    finally:
        db.close()


def settings(now: float | None = None) -> dict[str, Any]:
    budget = int(_meta("daily_budget", str(DEFAULT_BUDGET)))
    spent = spent_today(now)
    return {"enabled": _meta("enabled", "1") == "1", "daily_budget": budget, "spent_today": spent,
            "budget_left": max(0, budget - spent), "watches": watches(), "last_runs": recent_runs()}


def save_settings(enabled: bool | None = None, daily_budget: int | None = None) -> dict[str, Any]:
    if enabled is not None:
        _set_meta("enabled", "1" if enabled else "0")
    if daily_budget is not None:
        _set_meta("daily_budget", str(max(0, min(int(daily_budget), 500))))
    return settings()


def watches() -> list[dict[str, Any]]:
    db = _db()
    try:
        rows = db.execute("SELECT project_id, query, last_run FROM idle_watch ORDER BY project_id").fetchall()
    finally:
        db.close()
    return [dict(r) for r in rows]


def set_watch(project_id: str, query: str) -> dict[str, Any]:
    """Watch a project for new literature. An empty query means: take the words from the project's saved papers."""
    project_id = (project_id or "").strip()[:80]
    if not project_id or project_id == "quick":
        raise ValueError("Watch a project, not the quick tasks.")
    db = _db()
    try:
        db.execute("INSERT INTO idle_watch (project_id, query, last_run) VALUES (?, ?, 0) "
                   "ON CONFLICT(project_id) DO UPDATE SET query = excluded.query", (project_id, " ".join((query or "").split())[:200]))
        db.commit()
    finally:
        db.close()
    return {"project_id": project_id, "query": " ".join((query or "").split())[:200]}


def unwatch(project_id: str) -> bool:
    db = _db()
    try:
        n = db.execute("DELETE FROM idle_watch WHERE project_id = ?", (project_id,)).rowcount
        db.commit()
    finally:
        db.close()
    return bool(n)


def _log(kind: str, subject: str, result: str, now: float | None = None) -> None:
    db = _db()
    try:
        db.execute("INSERT INTO idle_runs (id, kind, subject, started, result) VALUES (?,?,?,?,?)",
                   (uuid.uuid4().hex[:12], kind, subject[:120], time.time() if now is None else now, result[:300]))
        db.commit()
    finally:
        db.close()


def recent_runs(limit: int = 12) -> list[dict[str, Any]]:
    db = _db()
    try:
        rows = db.execute("SELECT kind, subject, started, result FROM idle_runs ORDER BY started DESC LIMIT ?", (limit,)).fetchall()
    finally:
        db.close()
    return [dict(r) for r in rows]


# ---- the literature digest --------------------------------------------------------------------------------------------------

def _words_of(titles: list[str], count: int = 4) -> str:
    """The words that most of a project's saved titles share, as a search. English words of 4+ letters, minus common ones."""
    c: Counter = Counter()
    for t in titles:
        c.update({w for w in re.findall(r"[a-z][a-z0-9-]{3,}", t.lower()) if w not in _STOP})
    return " ".join(w for w, _n in c.most_common(count))


def project_query(project_id: str, query: str) -> str:
    if query.strip():
        return query.strip()
    from biomni_ui.papers import papers

    titles = [p.get("title", "") for p in papers.list_papers(limit=40, level="project", ref_id=project_id)]
    return _words_of(titles)


def _search(query: str, since: str, today: str, size: int = 25) -> list[dict[str, Any]]:
    from biomni_ui import lit

    q = f"({query}) AND FIRST_PDATE:[{since} TO {today}]"
    data = lit._json(EUROPE_PMC, params={"query": q, "format": "json", "pageSize": size, "resultType": "lite"})
    out = []
    for r in (data.get("resultList") or {}).get("result") or []:
        out.append({"title": " ".join(str(r.get("title") or "").split()), "authors": str(r.get("authorString") or ""),
                    "journal": str(r.get("journalTitle") or ""), "year": str(r.get("pubYear") or ""), "doi": str(r.get("doi") or ""),
                    "pmid": str(r.get("pmid") or "")})
    return out


def digest(project_id: str, query: str = "", now: float | None = None, search: Callable[..., list[dict[str, Any]]] | None = None) -> dict[str, Any]:
    """One digest for a project: the papers of the last week that the library does not have. Written to the inbox when there are any."""
    from biomni_ui.papers import papers
    from biomni_ui.automation import proactive

    now = time.time() if now is None else now
    words = project_query(project_id, query)
    if not words:
        _log("digest", project_id, "no search words: save a few papers in the project, or give words for it", now)
        return {"status": "skipped", "reason": "no search words"}
    day = time.strftime("%Y-%m-%d", time.localtime(now))
    since = time.strftime("%Y-%m-%d", time.localtime(now - 7 * 24 * 3600))
    try:
        hits = (search or _search)(words, since, day)
    except Exception as e:  # reported in the log; the watch waits for the next week
        _log("digest", project_id, f"search failed: {type(e).__name__}", now)
        return {"status": "failed", "reason": type(e).__name__}
    fresh = [h for h in hits if h["title"] and not papers.find_duplicate(h["doi"], h["title"], h["year"])]
    if fresh:
        lines = [f"- {h['title']} — {h['journal'] or 'journal not given'}, {h['year'] or 'year not given'}" + (f", doi:{h['doi']}" if h["doi"] else "")
                 for h in fresh[:MAX_RECORDS]]
        proactive.add("digest", f"{len(fresh)} new papers for “{words}”",
                      "Found in Europe PMC since " + since + " (search: " + words + "). Save the ones you want with the button below.\n" + "\n".join(lines),
                      {"project_id": project_id, "query": words, "papers": papers.identifiers_to_save(fresh[:MAX_RECORDS])})
    _log("digest", project_id, f"{len(hits)} found, {len(fresh)} new", now)
    _set_last_run(project_id, now)
    return {"status": "done", "found": len(hits), "new": len(fresh)}


def _set_last_run(project_id: str, now: float) -> None:
    db = _db()
    try:
        db.execute("UPDATE idle_watch SET last_run = ? WHERE project_id = ?", (now, project_id))
        db.commit()
    finally:
        db.close()


# ---- the review of low-rated tasks ---------------------------------------------------------------------------------------------

REVIEW_SYSTEM = """A user rated an answer that an AI research assistant gave, low (1 or 2 out of 5), with an optional comment. Look at the question,
the answer and the comment, and say what most likely went wrong. Then give up to three specific changes, each one of: how to ask the question,
what to check, or what the assistant should do differently next time. Be concrete and short; do not invent facts about the topic. Reply in
Markdown with the heading "Likely cause" and then "Changes", in the language of the question."""


def _low_rated(now: float) -> list[dict[str, Any]]:
    from biomni_ui.automation import proactive

    db = _db()
    try:
        rows = db.execute(
            "SELECT r.task_id, r.score, r.comment, t.prompt FROM task_ratings r JOIN tasks t ON t.id = r.task_id "
            "WHERE r.score IS NOT NULL AND r.score <= ? AND r.updated > ? ORDER BY r.updated DESC LIMIT 20",
            (RATED_LOW, now - REVIEW_LOOKBACK)).fetchall()
        done = {x[0] for x in db.execute("SELECT link FROM inbox WHERE kind = 'review'").fetchall()}
    finally:
        db.close()
    out = []
    for r in rows:
        if any(f'"{r["task_id"]}"' in (d or "") for d in done):
            continue
        out.append(dict(r))
    return out


def review_tasks(llm: Any, now: float | None = None, limit: int | None = None) -> dict[str, Any]:
    """Review the low-rated tasks not reviewed yet, up to the day's budget (or `limit`). Each review is one model call."""
    from biomni_ui.agent import assist
    from biomni_ui.automation import proactive

    now = time.time() if now is None else now
    if llm is None:
        return {"status": "skipped", "reason": "no model connected", "reviewed": 0}
    cfg = settings(now)
    room = cfg["budget_left"] if limit is None else min(limit, cfg["budget_left"])
    if not cfg["enabled"] or room <= 0:
        return {"status": "skipped", "reason": "off or budget used up", "reviewed": 0}
    reviewed = 0
    for r in _low_rated(now)[:room]:
        answer = proactive.answer_of(r["task_id"])
        user = (f"Question:\n{str(r['prompt'])[:1500]}\n\nRating: {r['score']} out of 5\nComment: {str(r['comment'] or '')[:400] or '(none)'}\n\n"
                f"Answer:\n{answer[:2500] or '(no answer kept)'}")
        try:
            text = assist._ask(llm, REVIEW_SYSTEM, user)
        except Exception as e:  # the budget still counts the call; the task is tried again next time
            _log("review", r["task_id"], f"model call failed: {type(e).__name__}", now)
            continue
        proactive.add("review", f"Low rating ({r['score']}/5): {str(r['prompt'])[:60]}", str(text).strip()[:1400], {"task_id": r["task_id"]})
        if str(text).strip():  # the rule it suggests waits as a lesson, shown with that question's rerun (see learning.earlier_failures)
            notes.add(f"Lesson (suggested by a review of a {r['score']}/5 answer): {str(text).strip()[:230]}", None, status=notes.PROPOSED,
                      category="Lesson", source="agent", task_id=r["task_id"])
        _log("review", r["task_id"], f"rated {r['score']}", now)
        reviewed += 1
    return {"status": "done", "reviewed": reviewed}


# ---- project progress ----------------------------------------------------------------------------------------------------

PLAN_SYSTEM = """You help a researcher plan the next steps of a project. You get the project's recent questions and the assistant's answers to
them, and the papers it has saved with their reading status. Propose three next steps. Each is one line the researcher can act on (a check,
a dataset to get, a paper to read, a method to try), followed by one line on why it matters for the project. Name concrete things from the
material. Do not invent results or papers. Reply in Markdown as a numbered list, in the language the questions are written in."""


def project_stats(project_id: str, now: float | None = None) -> dict[str, Any]:
    """What a project did in the active window: task outcomes, the latest questions, its papers by status, and approved notes added."""
    now = time.time() if now is None else now
    since = now - ACTIVE_WINDOW
    db = _db()
    try:
        outcomes = {r[0]: r[1] for r in db.execute(
            "SELECT t.status, COUNT(*) FROM tasks t JOIN conversations c ON c.id = t.conversation_id "
            "WHERE c.project_id = ? AND t.created > ? GROUP BY t.status", (project_id, since)).fetchall()}
        questions = [dict(r) for r in db.execute(
            "SELECT t.prompt AS prompt, t.created AS created FROM tasks t JOIN conversations c ON c.id = t.conversation_id "
            "WHERE c.project_id = ? ORDER BY t.created DESC LIMIT 8", (project_id,)).fetchall()]
        papers_by_status = {r[0]: r[1] for r in db.execute(
            "SELECT p.status, COUNT(*) FROM papers p JOIN paper_links l ON l.paper_id = p.id "
            "WHERE l.level = 'project' AND l.ref_id = ? GROUP BY p.status", (project_id,)).fetchall()}
        to_read = [r[0] for r in db.execute(
            "SELECT p.title FROM papers p JOIN paper_links l ON l.paper_id = p.id "
            "WHERE l.level = 'project' AND l.ref_id = ? AND p.status = 'to_read' ORDER BY p.added DESC LIMIT 6", (project_id,)).fetchall()]
        notes_added = int(db.execute("SELECT COUNT(*) FROM memory_notes WHERE project_id = ? AND status = 'approved' AND created > ?",
                                     (project_id, since)).fetchone()[0])
        row = db.execute("SELECT name FROM projects WHERE id = ?", (project_id,)).fetchone()
    finally:
        db.close()
    return {"project_id": project_id, "name": row["name"] if row else project_id, "outcomes": outcomes, "questions": questions,
            "papers": papers_by_status, "to_read": to_read, "notes_added": notes_added}


def active_projects(now: float | None = None) -> list[str]:
    now = time.time() if now is None else now
    db = _db()
    try:
        rows = db.execute("SELECT DISTINCT c.project_id FROM tasks t JOIN conversations c ON c.id = t.conversation_id "
                          "WHERE t.created > ? AND c.project_id != 'quick'", (now - ACTIVE_WINDOW,)).fetchall()
    finally:
        db.close()
    return [r[0] for r in rows]


def _last_progress(project_id: str) -> float:
    try:
        return float(_meta(f"progress:{project_id}", "0"))
    except ValueError:
        return 0.0


def progress_text(st: dict[str, Any]) -> str:
    """The progress report as plain lines: what happened in the window and what is waiting. No model."""
    out = st["outcomes"]
    done = out.get("done", 0)
    failed = out.get("error", 0) + out.get("interrupted", 0) + out.get("failed", 0)
    total = sum(out.values())
    lines = [f"Last 14 days: {total} tasks ({done} finished, {failed} failed or interrupted); {st['notes_added']} new approved notes."]
    p = st["papers"]
    if sum(p.values()):
        lines.append(f"Papers in this project: {p.get('to_read', 0)} to read, {p.get('reading', 0)} reading, {p.get('done', 0)} done.")
    if st["to_read"]:
        lines.append("To read: " + "; ".join(t[:90] for t in st["to_read"][:6]))
    if st["questions"]:
        lines.append("Latest questions:")
        lines += [f"- {time.strftime('%Y-%m-%d', time.localtime(q['created']))}: {' '.join(str(q['prompt']).split())[:120]}"
                  for q in st["questions"][:5]]
    return "\n".join(lines)


def progress(project_id: str, now: float | None = None, llm: Any = None) -> dict[str, Any]:
    """One progress report for a project, written to the inbox. With a model and budget left, it adds three next steps (one model call)."""
    from biomni_ui.agent import assist
    from biomni_ui.automation import proactive

    now = time.time() if now is None else now
    st = project_stats(project_id, now)
    body = progress_text(st)
    if llm is not None and settings(now)["budget_left"] > 0 and st["questions"]:
        material = "\n".join(f"Q: {' '.join(str(q['prompt']).split())[:300]}" for q in st["questions"][:8])
        material += "\nPapers to read: " + ("; ".join(st["to_read"]) or "none")
        try:
            steps = str(assist._ask(llm, PLAN_SYSTEM, material)).strip()
            if steps:
                body += "\n\nNext steps:\n" + steps[:1200]
            _log("plan", project_id, "next steps written", now)
        except Exception as e:  # the report stands without the steps; the failed call still counts
            _log("plan", project_id, f"model call failed: {type(e).__name__}", now)
    proactive.add("progress", f"Progress: {st['name']}", body, {"project_id": project_id})
    _log("progress", project_id, f"{sum(st['outcomes'].values())} tasks, {sum(st['papers'].values())} papers", now)
    _set_meta(f"progress:{project_id}", str(now))
    return {"status": "done", "tasks": sum(st["outcomes"].values())}


# ---- the schedule ----------------------------------------------------------------------------------------------------------------

# ---- project preparation: files, reading plan, lessons ---------------------------------------------------------------------------
# These run in idle time on the 主动模型 (or, for the file index, with no model at all). Each writes to the inbox or, for lessons, to
# the memory as a proposal the user approves. Nothing is deleted, moved or downloaded here.

FILE_SOURCE: Callable[[str], dict[str, Any]] | None = None  # set by the server: project -> {generated, uploads, used}


def set_file_source(source: Callable[[str], dict[str, Any]] | None) -> None:
    """The server tells the file index where a project's files are: its result files, its uploads, and the names it uses."""
    global FILE_SOURCE
    FILE_SOURCE = source


def _last(kind: str, project_id: str) -> float:
    try:
        return float(_meta(f"last:{kind}:{project_id}", "0"))
    except ValueError:
        return 0.0


def _mark(kind: str, project_id: str, now: float) -> None:
    _set_meta(f"last:{kind}:{project_id}", str(now))


def file_index(project_id: str, now: float | None = None) -> dict[str, Any]:
    """An index of a project's files, written to the inbox: what kinds of results it has, what is new this week, and which uploads it
    does not use yet. No model is called."""
    from biomni_ui.automation import proactive

    now = time.time() if now is None else now
    if FILE_SOURCE is None:
        return {"status": "skipped", "reason": "no file source"}
    data = FILE_SOURCE(project_id)
    generated = list(data.get("generated") or [])
    uploads = list(data.get("uploads") or [])
    used = set(data.get("used") or [])
    kinds = Counter(str(f.get("kind") or "other") for f in generated)
    new = [f for f in generated if float(f.get("time") or 0) >= now - FILES_EVERY]
    unused = [u for u in uploads if u.get("rel") not in used]
    lines = [f"Result files: {len(generated)}" + (f" ({', '.join(f'{n} {k}' for k, n in kinds.most_common())})" if generated else "") + f". New this week: {len(new)}."]
    if unused:
        lines.append(f"Uploads not in this project yet: {len(unused)}. " + "; ".join(str(u.get("name", ""))[:60] for u in unused[:5]))
    if generated:
        lines.append("Latest results: " + "; ".join(str(f.get("name", ""))[:60] for f in generated[:5]))
    proactive.add("files", f"Files: {len(generated)} results, {len(unused)} unused uploads", "\n".join(lines),
                  {"project_id": project_id, "new": len(new)})  # "new" lets the events read what changed (P2-1)
    _log("files", project_id, f"{len(generated)} results, {len(unused)} unused uploads", now)
    _mark("files", project_id, now)
    return {"status": "done", "results": len(generated), "unused": len(unused), "text": "\n".join(lines)}


READING_SYSTEM = """You help a researcher decide what to read next for one project. You get the project's name and its saved papers that are still
to read, each with its title, authors, journal, year, and the researcher's own note when there is one. Order them: first the papers most likely to
change this project's work, then the rest. For each paper give one line with its short title, then one line on why it matters for this project.
Judge only from the title and the note; when that is not enough to judge, say so. Do not describe the papers' contents. Reply in Markdown as a
numbered list, in the language of the titles and notes."""


def reading_plan(llm: Any, project_id: str, now: float | None = None) -> dict[str, Any]:
    """Orders a project's saved papers still to read, with one line each on why it matters. One model call."""
    from biomni_ui.agent import assist
    from biomni_ui.automation import proactive
    from biomni_ui.papers import papers

    now = time.time() if now is None else now
    if llm is None:
        return {"status": "skipped", "reason": "no model connected"}
    to_read = papers.list_papers(status="to_read", limit=8, level="project", ref_id=project_id)
    if not to_read:
        return {"status": "skipped", "reason": "nothing to read"}
    name = project_stats(project_id, now)["name"]
    material = "\n".join(
        f"- {p.get('title', '')} ({p.get('authors', '')}, {p.get('journal', '')}, {p.get('year', '')})" + (f" Note: {p['note']}" if p.get("note") else "")
        for p in to_read
    )
    try:
        text = str(assist._ask(llm, READING_SYSTEM, f"Project: {name}\nSaved papers to read:\n{material}")).strip()
    except Exception as e:  # the call still counts against the budget; the plan is tried again at the next check
        _log("reading", project_id, f"model call failed: {type(e).__name__}", now)
        return {"status": "failed", "reason": type(e).__name__}
    proactive.add("reading", f"Reading plan: {len(to_read)} papers in “{name}”", text[:1400], {"project_id": project_id})
    _log("reading", project_id, f"{len(to_read)} papers ordered", now)
    _mark("reading", project_id, now)
    return {"status": "done", "papers": len(to_read), "text": text}


EXPERIENCE_SYSTEM = """You look back over a researcher's recent work in one project: their questions, the assistant's answers, and their ratings
where they gave them. Write up to three lessons that would help the next task in this project: a method that worked, a check that caught a
mistake, or a preference the researcher showed. Each lesson is one sentence. Give only lessons the material supports; if it supports none, reply
with the single word NONE. Reply in Markdown as a bullet list, in the language of the questions."""


def project_experience(llm: Any, project_id: str, now: float | None = None) -> dict[str, Any]:
    """Lessons from a project's recent finished tasks. Each lesson is proposed to the memory; the user approves or deletes it. One model call."""
    from biomni_ui.agent import assist
    from biomni_ui.automation import proactive

    now = time.time() if now is None else now
    if llm is None:
        return {"status": "skipped", "reason": "no model connected"}
    db = _db()
    try:
        rows = db.execute(
            "SELECT t.id AS id, t.prompt AS prompt, r.score AS score, r.comment AS comment FROM tasks t "
            "JOIN conversations c ON c.id = t.conversation_id LEFT JOIN task_ratings r ON r.task_id = t.id "
            "WHERE c.project_id = ? AND t.status = 'done' ORDER BY t.created DESC LIMIT ?",
            (project_id, EXPERIENCE_TASKS)).fetchall()
    finally:
        db.close()
    if not rows:
        return {"status": "skipped", "reason": "no finished tasks"}
    parts = []
    for r in rows:
        answer = proactive.answer_of(r["id"])
        rating = f" (rated {r['score']}/5{': ' + str(r['comment'])[:200] if r['comment'] else ''})" if r["score"] is not None else ""
        parts.append(f"Q: {' '.join(str(r['prompt']).split())[:300]}{rating}\nA: {' '.join(answer.split())[:500] or '(no answer kept)'}")
    material = "\n\n".join(parts)[:6000]
    try:
        text = str(assist._ask(llm, EXPERIENCE_SYSTEM, material)).strip()
    except Exception as e:
        _log("experience", project_id, f"model call failed: {type(e).__name__}", now)
        return {"status": "failed", "reason": type(e).__name__}
    lessons = [ln.lstrip("-*• ").strip() for ln in text.splitlines() if ln.strip().startswith(("-", "*", "•"))]
    lessons = [x for x in lessons if x and x.upper() != "NONE"][:3]
    for lesson in lessons:
        notes.add(f"Lesson from this project's work: {lesson[:230]}", project_id, status=notes.PROPOSED, category="Lesson", source="agent")
    if lessons:
        proactive.add("experience", f"{len(lessons)} lessons from recent work", "\n".join(f"- {x}" for x in lessons), {"project_id": project_id})
    _log("experience", project_id, f"{len(lessons)} lessons proposed", now)
    _mark("experience", project_id, now)
    return {"status": "done", "lessons": len(lessons), "text": "\n".join(f"- {x}" for x in lessons)}


def run_due(llm_factory: Callable[[], Any] | None = None, now: float | None = None, search: Callable[..., list[dict[str, Any]]] | None = None) -> dict[str, Any]:
    """One check: the weekly literature digests and progress reports that are due, then the reviews the budget allows. Safe to call often."""
    now = time.time() if now is None else now
    from biomni_ui.core import profile

    if not profile.proactive_on():  # the one switch in Settings → Proactive agent
        return {"status": "off", "why": "proactive agent is switched off"}
    with _lock:  # the master switch above is the only switch for idle work; the budget and the watched projects still apply
        cfg = settings(now)
        from biomni_ui.automation import proactive_jobs

        digests = 0
        for w in (watches() if proactive_jobs.allowed("digest") else []):
            if now - (w["last_run"] or 0) >= DIGEST_EVERY:
                with live.track("job", "digest", w["project_id"]):  # listed in the activity while it runs
                    digest(w["project_id"], w["query"], now, search)
                digests += 1
        reports = 0
        for pid in (active_projects(now) if proactive_jobs.allowed("progress") else []):
            if time.localtime(now).tm_wday == REPORT_WEEKDAY and now - _last_progress(pid) >= REPORT_GAP:  # Friday's draft
                with live.track("job", "progress", pid):
                    progress(pid, now, None)
                reports += 1
        files_done = 0
        if FILE_SOURCE is not None and proactive_jobs.allowed("files"):  # no model: the index of each active project's files
            for pid in active_projects(now):
                if now - _last("files", pid) >= FILES_EVERY:
                    with live.track("job", "files", pid):
                        file_index(pid, now)
                    files_done += 1
        reviews = {"reviewed": 0}
        if llm_factory is not None and cfg["budget_left"] > 0 and proactive_jobs.allowed("review"):
            try:
                with live.track("job", "review"):
                    reviews = review_tasks(llm_factory(), now)
            except Exception as e:  # a failed review is logged; the next check runs as usual
                _log("review", "loop", f"check failed: {type(e).__name__}", now)
        dates = {"dates_read": 0}
        if llm_factory is not None and proactive_jobs.allowed("dates"):
            try:  # the daily look at your messages for dates you committed to (see commitments.py); one attempt a day
                from biomni_ui.agent import commitments

                with live.track("job", "dates"):
                    found = commitments.scan_due(llm_factory(), now)
                if found:
                    dates["dates_read"] = found["read"]
                    proactive_jobs.record("dates", f"{found['read']} messages read", "checked")
            except Exception as e:  # logged; the next check runs as usual
                _log("dates", "loop", f"check failed: {type(e).__name__}", now)
        prep = {"reading": 0, "experience": 0}
        if llm_factory is not None:  # the 主动模型 work: one project per kind per check, while the day's budget lasts
            for kind, every, job in (("reading", READING_EVERY, reading_plan), ("experience", EXPERIENCE_EVERY, project_experience)):
                if not proactive_jobs.allowed(kind):
                    continue
                for pid in active_projects(now):
                    if settings(now)["budget_left"] <= 0:
                        break
                    if now - _last(kind, pid) < every:
                        continue
                    try:
                        with live.track("job", kind, pid):
                            res = job(llm_factory(), pid, now)
                    except Exception as e:  # logged; the next check tries again
                        _log(kind, pid, f"check failed: {type(e).__name__}", now)
                        continue
                    if res.get("status") == "done":
                        prep[kind] += 1
                        break
        proposed = 0  # P2-1/P2-2: deadlines and failed tasks become cards in the chat (quiet hours and the daily cap apply inside)
        if proactive_jobs.allowed("events"):
            try:
                from biomni_ui.agent import assistant

                with live.track("job", "events"):
                    proposed = len(assistant.run_events(now))
            except Exception as e:  # logged; the next check runs as usual
                _log("events", "loop", f"check failed: {type(e).__name__}", now)
        wm_watches = 0
        if proactive_jobs.allowed("watch"):
            try:
                with live.track("job", "watch"):
                    wm_watches = len(world_model_watch(now=now))
            except Exception as e:
                _log("watch", "world_model", f"check failed: {type(e).__name__}", now)
        return {"status": "done", "digests": digests, "progress": reports, "files": files_done, **prep, **reviews, **dates, "events": proposed, "world_model_watches": wm_watches}


def _world_model_snapshot_text(model: dict[str, Any]) -> str:
    parts = [f"Objective: {model.get('objective') or ''}".strip()]
    for h in model.get("hypotheses") or []:
        parts.append(f"H[{h.get('status', 'untested')}]: {h.get('statement', '')}")
    for f in model.get("findings") or []:
        parts.append(f"F[{'verified' if f.get('verified') else 'unverified'}]: {f.get('claim', '')}")
    for q in model.get("open_questions") or []:
        parts.append(f"Q[{q.get('status', 'open')}]: {q.get('question', '')}")
    return "\n".join(p for p in parts if p)


def world_model_watch(
    project_ids: list[str] | None = None,
    *,
    world_model_dir: Path | None = None,
    now: float | None = None,
) -> list[dict[str, Any]]:
    """Compare each project's World Model & Goal Mode outcomes against its prior snapshot and surface substantial changes in inbox."""
    from biomni_ui.automation import proactive
    from biomni_ui.store import world_model as wm

    now = time.time() if now is None else now
    base_dir = Path(world_model_dir) if world_model_dir is not None else wm.WORLD_MODELS_DIR
    pids = list(project_ids) if project_ids is not None else []
    if not pids and base_dir.is_dir():
        pids = [p.stem for p in sorted(base_dir.glob("*.json"))]
    for w in watches():
        if w["project_id"] not in pids:
            pids.append(w["project_id"])

    changes: list[dict[str, Any]] = []
    for pid in pids:
        model = wm.load(pid, base_dir=base_dir)
        version = int(model.get("version") or 0)
        summary = _world_model_snapshot_text(model)
        if version == 0 and not summary.replace("Objective:", "").strip():
            continue
        digest_hex = hashlib.sha256(f"v{version}\n{summary}".encode("utf-8")).hexdigest()[:16]
        meta_key = f"wm_watch:{pid}"
        raw_prev = _meta(meta_key, "")
        if not raw_prev:
            _set_meta(meta_key, json.dumps({"version": version, "digest": digest_hex, "summary": summary[:2000]}))
            continue
        try:
            prev = json.loads(raw_prev)
        except ValueError:
            prev = {}
        if prev.get("digest") == digest_hex:
            continue
        prev_summary = str(prev.get("summary") or "")
        prev_version = int(prev.get("version") or 0)
        _set_meta(meta_key, json.dumps({"version": version, "digest": digest_hex, "summary": summary[:2000]}))
        # Substantial change: version jumped or content diverges significantly from prior snapshot
        if version == prev_version and proactive._similar_answers(prev_summary, summary):
            continue
        title = f"World model changed ({pid}: v{prev_version} → v{version})"
        body = summary[:600] or f"Hypotheses: {len(model.get('hypotheses') or [])}, Findings: {len(model.get('findings') or [])}"
        item = proactive.add("watch", title, body, {"project_id": pid, "world_model_version": version, "digest": digest_hex})
        _log("watch", pid, f"world model v{prev_version} -> v{version}", now)
        changes.append({"project_id": pid, "prev_version": prev_version, "version": version, "inbox_id": item.get("id")})
    return changes


def start_loop(llm_factory: Callable[[], Any] | None = None) -> None:
    """Run run_due() in a daemon thread: first after FIRST_CHECK seconds, then every CHECK_EVERY seconds."""
    def loop() -> None:
        time.sleep(FIRST_CHECK)
        while True:
            try:
                run_due(llm_factory)
            except Exception as e:
                print(f"idle work check failed: {type(e).__name__}: {e}")
            time.sleep(CHECK_EVERY)

    threading.Thread(target=loop, name="idle-work", daemon=True).start()
