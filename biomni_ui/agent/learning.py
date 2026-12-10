"""Learning from the user's ratings of finished tasks.

After a task, the user may give it a score from 1 (poor) to 5 (excellent) and a comment. That score is the only quality signal the app
has, so the app uses it, and nothing else, to decide what it keeps:

- Memory notes: a note that a task was given is retired (kept, not used) when that task scores 1 or 2 and the note was suggested by the
  agent; a suggested note that a task scoring 4 or 5 produced is approved. A suggestion that two different tasks made, with no low
  score among them, is approved too. The user's own notes are never retired by a rule.
- The user's comment becomes a note for the task's project ("Feedback on an earlier answer ..."), so a complaint about length or format
  is not repeated.
- Skills: a task that scores 4 or 5 gets a reusable skill drafted from it, saved as a candidate. A candidate that scores well in two tasks
  becomes an active skill; one that scores badly in two tasks is retired (kept on disk, out of the catalogue). Each skill's record of
  outcomes is kept in the database (skill_outcomes).

Nothing is deleted by these rules. Waiting suggestions stay saved until a rule or the user decides.
"""

from __future__ import annotations

import json
import math
import re
import time
from typing import Any, Callable

from biomni_ui.store import notes

HIGH = 4  # a score this high counts as a good result
LOW = 2  # a score this low counts as a poor result
COMMENT_MAX = 1000
PROMOTE_AFTER = 2  # good outcomes a candidate skill needs before it becomes active
RETIRE_AFTER = 2  # poor outcomes that retire a candidate skill (an active one needs one more)


def _connect():
    return notes._connect()  # the same database as the notes and the rest of the app


def valid_score(score: Any) -> int | None:
    if score is None:
        return None
    try:
        value = int(score)
    except (TypeError, ValueError) as e:
        raise ValueError("The score must be a whole number from 1 to 5.") from e
    if not 1 <= value <= 5:
        raise ValueError("The score must be from 1 to 5.")
    return value


def set_rating(task_id: str, score: Any, comment: str = "") -> dict[str, Any]:
    """Store the user's score and comment for a finished task (replacing an earlier one). Both may be empty when cleared."""
    value = valid_score(score)
    text = " ".join(str(comment or "").split())[:COMMENT_MAX]
    now = time.time()
    db = _connect()
    try:
        db.execute(
            "INSERT INTO task_ratings (task_id, score, comment, created, updated) VALUES (?,?,?,?,?) "
            "ON CONFLICT(task_id) DO UPDATE SET score=excluded.score, comment=excluded.comment, updated=excluded.updated",
            (task_id, value, text, now, now),
        )
        db.commit()
    finally:
        db.close()
    return {"task_id": task_id, "score": value, "comment": text}


def rating_of(task_id: str) -> dict[str, Any] | None:
    db = _connect()
    try:
        row = db.execute("SELECT task_id, score, comment, updated FROM task_ratings WHERE task_id=?", (task_id,)).fetchone()
    finally:
        db.close()
    return dict(row) if row else None


def ratings_for(task_ids: list[str]) -> dict[str, int | None]:
    if not task_ids:
        return {}
    db = _connect()
    try:
        marks = ",".join("?" * len(task_ids))
        rows = db.execute(f"SELECT task_id, score FROM task_ratings WHERE task_id IN ({marks})", tuple(task_ids)).fetchall()
    finally:
        db.close()
    return {r["task_id"]: r["score"] for r in rows}


def skills_used(events: list[dict[str, Any]]) -> list[str]:
    """The skills a task loaded, from the know-how it reported ("Skill: <id>")."""
    out: list[str] = []
    for e in events:
        if e.get("type") != "tools":
            continue
        for item in e.get("know_how") or []:
            m = re.match(r"^Skill: ([a-z0-9][a-z0-9_-]*)$", str(item))
            if m and m.group(1) not in out:
                out.append(m.group(1))
    return out


def record_skill_outcomes(task_id: str, skill_ids: list[str], score: int | None) -> None:
    if not skill_ids:
        return
    db = _connect()
    try:
        for sid in skill_ids:
            db.execute(
                "INSERT INTO skill_outcomes (skill_id, task_id, score, created) VALUES (?,?,?,?) "
                "ON CONFLICT(skill_id, task_id) DO UPDATE SET score=excluded.score",
                (sid, task_id, score, time.time()),
            )
        db.commit()
    finally:
        db.close()


def outcomes(skill_id: str) -> list[int | None]:
    db = _connect()
    try:
        rows = db.execute("SELECT score FROM skill_outcomes WHERE skill_id=? ORDER BY created", (skill_id,)).fetchall()
    finally:
        db.close()
    return [r["score"] for r in rows]


def judge_skill(outs: list[int | None]) -> str | None:
    """'promote', 'retire' or None for a candidate skill, given its outcomes (unrated outcomes count for nothing)."""
    good = sum(1 for s in outs if s is not None and s >= HIGH)
    poor = sum(1 for s in outs if s is not None and s <= LOW)
    if poor >= RETIRE_AFTER and poor > good:
        return "retire"
    if good >= PROMOTE_AFTER and poor == 0:
        return "promote"
    return None


def apply_to_skills(skill_store: Any, skill_ids: list[str]) -> list[str]:
    """Promote or retire the given (user-made) skills by their outcomes. Built-in skills are read-only: their outcomes are kept, nothing else."""
    changed: list[str] = []
    for sid in skill_ids:
        meta = skill_store.get(sid)
        if not meta or meta.get("source") != "mine":
            continue
        verdict = judge_skill(outcomes(sid))
        if verdict == "promote" and meta.get("status") == "candidate":
            skill_store.set_status(sid, "active")
            changed.append(f"promoted {sid}")
        elif verdict == "retire" and meta.get("status") != "retired":
            skill_store.set_status(sid, "retired")
            changed.append(f"retired {sid}")
    return changed


def apply_rating(task_id: str, score: int | None, comment: str, project_id: str | None, skill_store: Any, used_skills: list[str],
                 prompt: str = "") -> dict[str, Any]:
    """Everything a rating changes: notes that the task was given, the comment as a note, the skills it used. Returns what changed."""
    report: dict[str, Any] = {"task_id": task_id, "score": score, "notes": [], "skills": []}
    if score is not None and score <= LOW:
        for n in notes.notes_used_by(task_id):
            # Only what the app learned goes back to waiting. The user's own notes and comments are never retired by a rating: the user said them.
            if n["status"] == notes.APPROVED and n["source"] in ("auto", "agent"):
                notes.set_status(n["id"], notes.PROPOSED, f"the task it was given was rated {score}/5")
                report["notes"].append(f"back to waiting: {n['text'][:60]}")
    if score is not None and score >= HIGH:
        for n in notes.list_items(notes.PROPOSED):
            if task_id in n["task_ids"]:
                notes.set_status(n["id"], notes.APPROVED, f"a task that suggested it was rated {score}/5")
                report["notes"].append(f"approved: {n['text'][:60]}")
    if comment.strip():
        q = " ".join(str(prompt or "").split())[:100]
        if score is not None and score <= LOW:
            # A poor result: the lesson keeps its question, so a similar question later finds it (see earlier_failures).
            head = f"Lesson: on “{q}” the answer was rated {score}/5." if q else f"Lesson: an answer was rated {score}/5."
            text, category = f"{head} The user said: {comment.strip()}", "Lesson"
        elif score:
            text, category = f"Feedback on an earlier answer (rated {score}/5): {comment.strip()}", "Feedback"
        else:
            text, category = f"Feedback on an earlier answer: {comment.strip()}", "Feedback"
        notes.add(text[:notes.MAX_CHARS], project_id, status=notes.APPROVED, category=category, source="feedback", task_id=task_id)
        report["notes"].append("comment saved as a note")
    record_skill_outcomes(task_id, used_skills, score)
    report["skills"] = apply_to_skills(skill_store, used_skills)
    return report


def _linked(task_id: str, source: str, category: str | None = None) -> list[dict[str, Any]]:
    """The notes of one source (and category) that were written for this task."""
    return [n for n in notes.list_items(None) if task_id in n["task_ids"] and n["source"] == source and (category is None or n["category"] == category)]


def earlier_failures(prompt: str, limit: int = 2) -> list[dict[str, Any]]:
    """Earlier tasks, in any project, that answered a similar question and were rated 1 or 2: the question, the score, what the user said
    about it, and the rule the review suggested when there is one. A similar question shares at least two terms with this one (one, when
    the question has only one)."""
    from biomni_ui.store import worklog

    qt = notes._terms(prompt)
    if not qt:
        return []
    hits = worklog.search(prompt, allowed=None, limit=25)
    ratings = ratings_for([h["task_id"] for h in hits if h.get("task_id")])
    out: list[dict[str, Any]] = []
    for h in hits:
        score = ratings.get(h.get("task_id"))
        if score is None or score > LOW or len(qt & notes._terms(h.get("question", ""))) < min(2, len(qt)):
            continue
        said = _linked(h["task_id"], "feedback")
        rule = _linked(h["task_id"], "agent", "Lesson")
        out.append({"task_id": h["task_id"], "question": h["question"], "score": score,
                    "note": said[-1]["text"] if said else "", "rule": rule[-1]["text"] if rule else ""})
        if len(out) >= limit:
            break
    return out


def failures_block(items: list[dict[str, Any]]) -> str:
    """The instructions text for earlier poor answers to a similar question (empty for none)."""
    if not items:
        return ""
    lines = ["## Earlier answers to a similar question were rated poorly. Do what the user asked for, and do not repeat the same mistake."]
    for f in items:
        lines.append(f"- Question: {f['question'][:160]} (rated {f['score']}/5)")
        if f["note"]:
            lines.append(f"  The user said: {f['note'][:300]}")
        if f["rule"]:
            lines.append(f"  Suggested rule (not yet confirmed by the user): {f['rule'][:300]}")
    return "\n".join(lines)


def review_suggestions() -> dict[str, int]:
    """Approve suggestions by rule (a suggestion that two tasks made with no poor score, or that a well-rated task made), and leave
    the rest waiting. Returns the counts. Nothing is deleted."""
    ratings: dict[str, int | None] = {}
    approved = 0
    all_ids = [t for n in notes.list_items(notes.PROPOSED) for t in n["task_ids"]]
    ratings.update(ratings_for(all_ids))
    for n in notes.list_items(notes.PROPOSED):
        scores = [ratings[t] for t in n["task_ids"] if ratings.get(t) is not None]
        if any(s >= HIGH for s in scores):
            notes.set_status(n["id"], notes.APPROVED, "a task that suggested it was rated well")
            approved += 1
        elif len({t for t in n["task_ids"]}) >= 2 and not any(s <= LOW for s in scores):
            notes.set_status(n["id"], notes.APPROVED, "suggested by two different tasks")
            approved += 1
    return {"approved": approved}


MIN_PROCEDURE_STEPS = 4  # a skill is drafted only from a task that ran at least this many code or tool steps: a short answer is not a procedure
MAX_CANDIDATES = 5  # candidate skills kept waiting at most; more would only crowd the library
OVERLAP = 0.35  # a draft that shares this much of its wording with a skill already there is a duplicate, not a new skill
HABIT_SYSTEM = (
    "You keep a short list of working habits for an research assistant. From the task below, which the user rated well, write at most two "
    "habits the assistant should keep next time. A habit is a general way of working: how to search, verify, cite, handle an ambiguous name, "
    "structure the answer, or check its own answer. It is not a fact about this task, not a result, and not a step specific to one topic. "
    "Each habit is one short imperative sentence in English. Reply with only a JSON array of strings, or [] if nothing new is worth keeping."
)


def procedure_steps(events: list[dict[str, Any]]) -> int:
    """How many code and tool steps the task ran (a plan or a sub-agent card is not a step of its own)."""
    return sum(1 for e in events if e.get("type") in ("code", "tool") and not str(e.get("code") or "").startswith("delegate_task"))


def overlaps_existing(skill_store: Any, text: str) -> bool:
    """True when a skill already in the library (active or candidate) says much the same thing."""
    from biomni_ui.store import notes

    mine = notes._terms(text)
    if not mine:
        return False
    for s in skill_store.list(include_retired=False):
        other = notes._terms(" ".join(str(s.get(k) or "") for k in ("title", "description", "when_to_use")))
        if other and len(mine & other) / math.sqrt(len(mine) * len(other)) >= OVERLAP:
            return True
    return False


def habits_from_task(llm: Any, prompt: str, answer: str) -> list[str]:
    """Up to two working habits the task shows, from the model's reply (a JSON array of short sentences)."""
    from biomni_ui.agent import assist

    raw = assist._ask(llm, HABIT_SYSTEM, f"Task:\n{prompt[:1200]}\n\nAnswer:\n{answer[:1500]}")
    m = re.search(r"\[.*\]", str(raw or ""), re.DOTALL)
    try:
        data = json.loads(m.group(0)) if m else []
    except ValueError:
        return []
    out = [" ".join(str(x).split())[:200] for x in data if isinstance(x, str) and 12 <= len(str(x).strip()) <= 200]
    return out[:2]


def learn_habits(llm: Any, prompt: str, answer: str, task_id: str, project_id: str | None) -> list[dict[str, Any]]:
    """Store the habits a well-rated task shows as proposals (approved by the rating rule, or by two tasks agreeing)."""
    from biomni_ui.store import notes

    try:
        found = habits_from_task(llm, prompt, answer)
    except Exception:  # a habit that cannot be read is simply not learned; the rating is kept either way
        return []
    return [notes.add(t, project_id, status=notes.PROPOSED, category=notes.HABIT, source="auto", task_id=task_id) for t in found]


def draft_skill_for_task(store: Any, skill_store: Any, llm: Any, task_id: str, prompt: str, events: list[dict[str, Any]],
                         draft: Callable[..., dict[str, str]], project_id: str | None = None) -> str | None:
    """For a task rated well. A skill is drafted only when the task was a real procedure (enough steps), the library has room for
    another candidate, and the draft says something no existing skill says. Otherwise the task's habits are learned instead.
    Returns the new skill id, or None."""
    if any(m.get("source_task") == task_id for m in skill_store.list(include_retired=True)):
        return None
    answer = next((e.get("text", "") for e in events if e.get("type") == "answer"), "")
    waiting = [s for s in skill_store.list() if s.get("status") == "candidate"]
    if procedure_steps(events) < MIN_PROCEDURE_STEPS or len(waiting) >= MAX_CANDIDATES:
        learn_habits(llm, prompt, answer, task_id, project_id)
        return None
    code = [e.get("code", "") for e in events if e.get("type") == "code" and e.get("code")]
    try:
        found = draft(llm, prompt, code, answer)
    except Exception:  # a failed draft is not an error for the user; it can be tried again after another good rating
        learn_habits(llm, prompt, answer, task_id, project_id)
        return None
    wording = " ".join(str(found.get(k, "")) for k in ("title", "description", "when_to_use"))
    if overlaps_existing(skill_store, wording):
        learn_habits(llm, prompt, answer, task_id, project_id)
        return None
    base = re.sub(r"[^a-z0-9]+", "-", str(found.get("title", "")).lower()).strip("-")[:40] or "skill"
    sid = base
    n = 2
    while skill_store.get(sid) is not None:
        sid = f"{base[:40]}-{n}"
        n += 1
    meta = {"title": found.get("title", sid), "description": found.get("description", ""), "category": found.get("category", ""),
            "when_to_use": found.get("when_to_use", ""), "avoid": found.get("avoid", ""), "uses": found.get("uses", ""),
            "chain": found.get("chain", ""), "status": "candidate", "source_task": task_id}
    skill_store.save(sid, meta, found.get("body", ""))
    return sid
