"""Which finished task a new request continues.

A follow-up belongs in the session of the work it follows: that session has the sources already read, the files already made and the
researcher's corrections. But unrelated jobs must not share one: their contexts would mix. So the main agent is shown the recent finished
tasks, and when it starts a task that looks like a follow-up of one of them without saying so, the start is held back once and the model is
told which task it resembles. The model decides (continue it, or start a separate session); this module only finds the resemblance.

Resemblance is the cosine of the two texts' weighted word pieces (pairs of Chinese characters, and Latin words and identifiers such as a PMID or
a gene name). A piece that many recent tasks share ("请", "用户", "核查") weighs little; a piece few share (a name, a number) weighs much.
"""

from __future__ import annotations

import math
import re
import time
from collections import Counter
from typing import Any

from biomni_ui.store import notes

WINDOW_S = 7 * 86400  # how far back a finished task can still be continued
POOL = 60  # the most recent finished sessions compared
THRESHOLD = 0.22  # at or above this, a new request is held back once and the model is told which task it resembles
ANSWER_CHARS = 400  # how much of a task's answer is read when comparing
ANCHOR_BONUS = 0.20  # added for each rare identifier (at most two) the request shares with a task
CUE_BONUS = 0.10  # added when the request itself says it follows earlier work
_CUE = re.compile(r"此前|之前|上一|上次|刚才|继续|接着|重新|再次|再|补充|previous|earlier|last time|again|continue|follow[- ]?up", re.I)
_LATIN_ONLY = re.compile(r"[a-z0-9][a-z0-9_.\-]+")
_HAN = re.compile(r"[一-鿿]")
_CJK = re.compile(r"[一-鿿]+")
_LATIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.\-]{1,}")


def tokens(text: str) -> list[str]:
    out: list[str] = []
    for run in _CJK.findall(text or ""):
        out += [run[i:i + 2] for i in range(len(run) - 1)] if len(run) > 1 else [run]
        if len(run) > 1:
            out += list(run)  # single characters too: a name written in full in one place and by its surname in another still shares the surname
    out += [w.lower() for w in _LATIN.findall(text or "")]
    return out


def _vector(toks: list[str], idf: dict[str, float]) -> dict[str, float]:
    tf = Counter(toks)
    return {t: (1 + math.log(c)) * idf.get(t, 1.0) for t, c in tf.items()}


def _cosine(a: dict[str, float], b: dict[str, float]) -> float:
    if not a or not b:
        return 0.0
    dot = sum(v * b[t] for t, v in a.items() if t in b)
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


def recent(project_id: str, now: float | None = None, limit: int = POOL) -> list[dict[str, Any]]:
    """The latest finished task of each recent session of the project, newest first: id, session, prompt, answer start, start time."""
    from biomni_ui.automation import proactive

    now = time.time() if now is None else now
    db = notes._connect()
    try:
        rows = db.execute(
            "SELECT t.id AS id, t.conversation_id AS conv, t.prompt AS prompt, t.created AS created FROM tasks t "
            "JOIN conversations c ON c.id = t.conversation_id "
            "WHERE COALESCE(NULLIF(c.project_id, ''), 'quick') = ? AND t.status = 'done' AND t.created >= ? ORDER BY t.created DESC LIMIT ?",
            (project_id, now - WINDOW_S, limit * 3)).fetchall()
    finally:
        db.close()
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for r in rows:
        if r["conv"] in seen:
            continue  # the session's later task is the one that continues it
        seen.add(r["conv"])
        out.append({"id": r["id"], "conv": r["conv"], "prompt": r["prompt"] or "", "answer": proactive.answer_of(r["id"])[:ANSWER_CHARS], "created": r["created"]})
        if len(out) >= limit:
            break
    return out


def title_of(task: dict[str, Any], width: int = 70) -> str:
    return " ".join(task["prompt"].split())[:width]


def suggest(prompt: str, project_id: str, now: float | None = None, pool: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """The recent finished tasks of the project, most alike first, each with its `score` (0 to 1). Empty when there are none."""
    tasks = pool if pool is not None else recent(project_id, now)
    if not tasks:
        return []
    docs = [tokens(t["prompt"] + " " + t["answer"]) for t in tasks]
    query = tokens(prompt)
    # A single character counts only when it is rare among the recent tasks (a surname, say): "查" or "的" would match everything.
    seen_early = Counter(c for d in docs for c in set(d))
    few = max(2, int(0.12 * len(docs)))
    keep = lambda c: len(c) > 1 or not _HAN.fullmatch(c) or 0 < seen_early[c] <= few  # noqa: E731
    docs = [[c for c in d if keep(c)] for d in docs]
    query = [c for c in query if keep(c)]
    n = len(docs) + 1
    df: Counter[str] = Counter()
    for d in [*docs, query]:
        df.update(set(d))
    idf = {t: math.log((n + 1) / (c + 1)) + 1 for t, c in df.items()}
    q = _vector(query, idf)
    cue = CUE_BONUS if _CUE.search(prompt or "") else 0.0
    # A rare identifier shared with a task (a gene, a PMID, a product or file name) says more than the words around it: a short follow-up
    # ("the domains of TP53") has little else to match against a long earlier task.
    sets = [set(d) for d in docs]
    seen_in = Counter(t for st in sets for t in st)
    rare_limit = max(2, int(0.12 * len(sets)))
    anchors = {t for t in set(query) if len(t) >= 3 and _LATIN_ONLY.fullmatch(t) and 0 < seen_in[t] <= rare_limit}
    scored = []
    for t, d, st in zip(tasks, docs, sets):
        named = t["id"] in (prompt or "")  # the request names the earlier task's id: it is that task's follow-up
        bonus = min(2, len(anchors & st)) * ANCHOR_BONUS
        scored.append({**t, "score": 1.0 if named else min(1.0, _cosine(q, _vector(d, idf)) + cue + bonus)})
    return sorted(scored, key=lambda x: -x["score"])


def likely(prompt: str, project_id: str, now: float | None = None) -> dict[str, Any] | None:
    """The one finished task this request most resembles, when it resembles it enough to ask the model whether it is a follow-up."""
    best = suggest(prompt, project_id, now)
    return best[0] if best and best[0]["score"] >= THRESHOLD else None


RUNNING_THRESHOLD = 0.30  # a task already running on much the same work: stricter than for a finished one, since parallel jobs share a subject


def running(project_id: str, limit: int = 20) -> list[dict[str, Any]]:
    """The tasks of the project that are running or waiting for a place now: id, session, prompt, start time."""
    db = notes._connect()
    try:
        rows = db.execute(
            "SELECT t.id AS id, t.conversation_id AS conv, t.prompt AS prompt, t.created AS created FROM tasks t "
            "JOIN conversations c ON c.id = t.conversation_id "
            "WHERE COALESCE(NULLIF(c.project_id, ''), 'quick') = ? AND t.status IN ('running', 'queued', 'waiting', 'pending') "
            "ORDER BY t.created DESC LIMIT ?", (project_id, limit)).fetchall()
    finally:
        db.close()
    return [{"id": r["id"], "conv": r["conv"], "prompt": r["prompt"] or "", "answer": "", "created": r["created"]} for r in rows]


def running_alike(prompt: str, project_id: str) -> dict[str, Any] | None:
    """The running task this request most duplicates, when it duplicates it enough to say so (the model may add to it with task_steer)."""
    best = suggest(prompt, project_id, pool=running(project_id))
    return best[0] if best and best[0]["score"] >= RUNNING_THRESHOLD else None


def age_text(created: float, now: float | None = None) -> str:
    seconds = max(0, (time.time() if now is None else now) - created)
    if seconds < 3600:
        return f"{int(seconds // 60)} min ago"
    if seconds < 86400:
        return f"{int(seconds // 3600)} h ago"
    return f"{int(seconds // 86400)} d ago"


def recent_block(project_id: str, now: float | None = None, limit: int = 8) -> str:
    """The recent finished sessions as the main agent sees them each turn: the id to continue, how long ago, the question and the answer's start."""
    now = time.time() if now is None else now
    lines = []
    for t in recent(project_id, now, limit):
        answer = " ".join(t["answer"].split())[:120]
        lines.append(f"- {t['id']} · {age_text(t['created'], now)} · {title_of(t)}" + (f" → {answer}" if answer else ""))
    return "\n".join(lines)
