"""The consolidation pass ("dream"): the app reviews what it has learned between sessions, tidies it, and writes the result as a new version.

It follows the shape of Claude's dreaming feature: a pass runs between sessions, reads the existing memory together with the transcripts
of recent sessions (the transcripts are the ground truth), merges duplicates, retires what the sessions contradict, corrects wording, and
draws general habits from what repeats across sessions. Its result is a new version of the memory. The version before the pass is kept,
so any pass can be undone.

Triggers (as Claude Code's automatic dreams): at least 24 hours since the last pass and at least 5 finished tasks since then, checked
hourly while the app runs; or a manual run at any time.

What a run does, in order:
1. A snapshot of the app's memory is saved as a version (memory_versions), so the pass can be undone.
2. The rules run: near-copies of the app's own notes are merged (the copy with more evidence is kept, the other is archived with a pointer);
   the suggestion rules apply; the user-made skills are judged by their outcomes.
3. A model pass (when a model is given) reads the app's notes, the recent ratings and the recent session transcripts, and merges, rewrites,
   retires and generalises. It changes only notes the app wrote; the user's own notes are only reported, never changed.
4. The changes are listed (added, rewritten, retired, merged) and stored in dream_runs, so the user can see what changed.

Nothing is deleted. A restore (restore_version) brings the app's notes back to a chosen version, and keeps the state it replaced as a version too.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from typing import Any

from biomni_ui.agent import learning
from biomni_ui.store import notes

MERGE_SIMILARITY = 0.7  # two app-written notes this alike are one note
FIRST_RUN_AFTER = 600  # seconds after the server starts, before the first check
CHECK_EVERY = 3600  # seconds between automatic checks of the trigger
MIN_HOURS = 24  # at least this long since the last pass (Claude Code's rule)
MIN_TASKS = 5  # and at least this many finished tasks since then
MODEL_PASS_NOTES = 80  # the most app-written notes one model pass reads
MODEL_PASS_RATINGS = 25  # the most recent rated tasks one model pass reads
MODEL_PASS_SESSIONS = 20  # the most recent sessions one model pass reads, as ground truth
SESSION_PROMPT_CHARS = 400
SESSION_ANSWER_CHARS = 700
APP_SOURCES = ("auto", "agent", "feedback", "dream")

_schedule_lock = threading.Lock()
_running = threading.Lock()


def _db() -> sqlite3.Connection:
    return notes._connect()


# ------------------------------------------------------------------------------------------------ rules

def _merge_copies() -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    approved = [n for n in notes.list_items(notes.APPROVED) if n["source"] in APP_SOURCES]
    approved.sort(key=lambda n: (-n["evidence"], -n["created"]))  # the stronger note is seen first and kept
    kept: list[dict[str, Any]] = []
    for n in approved:
        twin = next((k for k in kept if (k["project_id"] == n["project_id"]) and notes._similar(k["text"], n["text"], MERGE_SIMILARITY)), None)
        if twin is None:
            kept.append(n)
            continue
        for t in n["task_ids"]:  # the twin takes the evidence of this copy, and this copy is archived with a pointer to the kept note
            if t not in twin["task_ids"]:
                twin["task_ids"].append(t)
        twin["evidence"] = len(twin["task_ids"])
        notes.update_evidence(twin["id"], twin["task_ids"])
        notes.archive(n["id"], f"merged into {twin['id']}")
        merged.append({"kept": twin["id"], "archived": n["id"], "text": n["text"][:80]})
    return merged


def _user_twins() -> list[str]:
    """The user's own notes that say the same thing as another note: reported for the user to look at, not changed."""
    mine = [n for n in notes.list_items() if n["source"] == "you" and n["status"] != notes.ARCHIVED]
    out = []
    for i, a in enumerate(mine):
        for b in mine[i + 1:]:
            if notes._similar(a["text"], b["text"], MERGE_SIMILARITY):
                out.append(f"{a['id']} ~ {b['id']}")
    return out


def _user_skill_ids(skill_store: Any) -> list[str]:
    return [s["id"] for s in skill_store.list(include_retired=True) if s.get("source") == "mine"]


# ------------------------------------------------------------------------------------------------ versions

def _app_rows() -> list[dict[str, Any]]:
    """Every note as it is stored (the user's included, so a restore can see them and leave them alone)."""
    db = _db()
    try:
        return [dict(r) for r in db.execute("SELECT * FROM memory_notes").fetchall()]
    finally:
        db.close()


def snapshot(reason: str) -> str:
    """Save the current memory as a version. Returns the version id."""
    vid = uuid.uuid4().hex[:12]
    db = _db()
    try:
        db.execute("INSERT INTO memory_versions (id, created, reason, body) VALUES (?,?,?,?)",
                   (vid, time.time(), reason[:200], json.dumps({"notes": _app_rows()}, ensure_ascii=False, default=str)))
        db.commit()
    finally:
        db.close()
    return vid


def versions(limit: int = 30) -> list[dict[str, Any]]:
    db = _db()
    try:
        rows = db.execute("SELECT id, created, reason, length(body) AS size FROM memory_versions ORDER BY created DESC LIMIT ?", (int(limit),)).fetchall()
    finally:
        db.close()
    return [dict(r) for r in rows]


def _diff(before: dict[str, dict[str, Any]], after: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What changed among the app's notes between two states: added, rewritten, status changed (approved, archived, proposed)."""
    out: list[dict[str, Any]] = []
    now = {r["id"]: r for r in after if r["source"] != "you"}
    for nid, r in now.items():
        old = before.get(nid)
        if old is None:
            out.append({"kind": "added", "id": nid, "text": r["text"][:200], "category": r["category"]})
        elif old["text"] != r["text"]:
            out.append({"kind": "rewritten", "id": nid, "from": old["text"][:200], "to": r["text"][:200]})
        elif old["status"] != r["status"]:
            out.append({"kind": r["status"], "id": nid, "text": r["text"][:200], "note": (r.get("note") or "")[:160]})
    return out[:200]


def restore_version(version_id: str) -> dict[str, Any]:
    """Bring the app's notes back to a saved version. The user's own notes are never changed. The state before the restore is saved too,
    so the restore can be undone the same way. Notes the app wrote after that version are archived, not deleted."""
    db = _db()
    try:
        row = db.execute("SELECT body FROM memory_versions WHERE id=?", (version_id,)).fetchone()
    finally:
        db.close()
    if row is None:
        raise ValueError("No such version")
    before_id = snapshot(f"before restoring {version_id}")
    wanted = {r["id"]: r for r in json.loads(row["body"]).get("notes", []) if r.get("source") != "you"}
    db = _db()
    counts = {"restored": 0, "archived": 0}
    try:
        current = {r["id"]: dict(r) for r in db.execute("SELECT * FROM memory_notes").fetchall()}
        for nid, r in wanted.items():
            cols = ["id", "text", "created", "updated", "status", "project_id", "category", "source", "evidence", "task_ids", "note"]
            db.execute(f"INSERT OR REPLACE INTO memory_notes ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                       tuple(r.get(c) for c in cols[:-1]) + (r.get("note") or "",))
            counts["restored"] += 1
        for nid, r in current.items():
            if r["source"] != "you" and nid not in wanted and r["status"] != "archived":
                db.execute("UPDATE memory_notes SET status='archived', note=?, updated=? WHERE id=?",
                           (f"not in version {version_id}", time.time(), nid))
                counts["archived"] += 1
        db.commit()
    finally:
        db.close()
    return {"restored_from": version_id, "undo_version": before_id, **counts}


# ------------------------------------------------------------------------------------------------ model pass

PASS_SYSTEM = (
    "You tidy the memory of a research assistant between its sessions, the way a person reviews notes after a day's work. You get (1) the notes "
    "it wrote itself, each with an id, status and evidence; (2) the user's recent ratings of finished tasks with their comments; and (3) the "
    "recent sessions themselves: the question and the answer each session gave. The sessions are the ground truth: a note that a session "
    "contradicts is wrong; a pattern that several sessions show is a habit worth keeping. Make these changes, and only these:\n"
    "- merge: groups of ids that say the same thing (keep the best-worded one first in each group).\n"
    "- rewrite: {id: new text} for a note that is true but badly worded or too specific; keep the meaning, one short sentence.\n"
    "- retire: [{\"id\": ..., \"reason\": ...}] for a note the sessions or the ratings contradict, or that no longer makes sense. Do not retire a "
    "note that a well-rated session supports.\n"
    "- habits: at most three general working habits (how to search, verify, cite, handle an ambiguous name, check the answer) that the "
    "sessions show again and again. Not facts, not topic steps.\n"
    "Reply with only a JSON object with keys merge, rewrite, retire, habits. Use only ids given to you. When unsure, change nothing."
)


def _pass_input() -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    own = [n for n in notes.list_items() if n["source"] in APP_SOURCES and n["status"] != notes.ARCHIVED]
    own = own[-MODEL_PASS_NOTES:]
    db = _db()
    try:
        rows = db.execute("SELECT task_id, score, comment FROM task_ratings ORDER BY updated DESC LIMIT ?", (MODEL_PASS_RATINGS,)).fetchall()
    finally:
        db.close()
    return own, [dict(r) for r in rows], sessions(MODEL_PASS_SESSIONS)


def sessions(limit: int = 20, since: float = 0.0) -> list[dict[str, Any]]:
    """The most recent finished sessions: the question, the answer, and the rating if the user gave one. The ground truth for a pass."""
    db = _db()
    try:
        rows = db.execute(
            "SELECT t.id, t.prompt, t.created, r.score, r.comment FROM tasks t LEFT JOIN task_ratings r ON r.task_id = t.id "
            "WHERE t.status = 'done' AND t.created > ? ORDER BY t.created DESC LIMIT ?", (float(since), int(limit))).fetchall()
        out = []
        for r in rows:
            body = db.execute("SELECT body FROM events WHERE task_id=? AND body LIKE '%\"type\": \"answer\"%' ORDER BY seq DESC LIMIT 1",
                              (r["id"],)).fetchone()
            answer = ""
            if body:
                try:
                    answer = str(json.loads(body["body"]).get("text", ""))
                except ValueError:
                    answer = ""
            out.append({"id": r["id"], "question": str(r["prompt"])[:SESSION_PROMPT_CHARS], "answer": answer[:SESSION_ANSWER_CHARS],
                        "score": r["score"], "comment": r["comment"] or ""})
        return out
    finally:
        db.close()


def model_pass(llm: Any) -> dict[str, Any]:
    """Ask the model to merge, rewrite, retire and generalise the app's own notes, given the ratings and the recent sessions. Applies only
    to ids it was shown, never to the user's own notes, and never deletes. New habits are stored as proposals (the rating and evidence
    rules decide what becomes active)."""
    import re

    from biomni_ui.agent import assist

    own, ratings, recent = _pass_input()
    if not own and not ratings and not recent:
        return {"changed": 0, "note": "nothing to tidy"}
    shown = [{"id": n["id"], "text": n["text"], "category": n["category"], "status": n["status"], "evidence": n["evidence"]} for n in own]
    user = ("Notes:\n" + json.dumps(shown, ensure_ascii=False) + "\n\nRecent ratings:\n" + json.dumps(ratings, ensure_ascii=False)
            + "\n\nRecent sessions (ground truth):\n" + json.dumps(recent, ensure_ascii=False))
    raw = assist._ask(llm, PASS_SYSTEM, user)
    m = re.search(r"\{.*\}", str(raw or ""), re.DOTALL)
    try:
        plan = json.loads(m.group(0)) if m else {}
    except ValueError:
        return {"changed": 0, "note": "the model's reply could not be read", "sessions": len(recent)}
    if not isinstance(plan, dict):
        return {"changed": 0, "note": "the model's reply could not be read", "sessions": len(recent)}
    known = {n["id"]: n for n in own}
    done: dict[str, Any] = {"merged": [], "rewritten": [], "retired": [], "habits": [], "sessions": len(recent)}
    for group in plan.get("merge") or []:
        ids = [i for i in (group or []) if i in known]
        if len(ids) < 2:
            continue
        keep = ids[0]
        for other in ids[1:]:
            if notes.archive(other, f"merged into {keep} (model pass)"):
                done["merged"].append({"kept": keep, "archived": other})
    archived = {m["archived"] for m in done["merged"]}
    for nid, text in (plan.get("rewrite") or {}).items():
        if nid in known and nid not in archived and isinstance(text, str) and 8 <= len(text.strip()) <= notes.MAX_CHARS:
            notes.update(nid, text=text.strip())
            done["rewritten"].append(nid)
    for item in plan.get("retire") or []:
        if isinstance(item, dict) and item.get("id") in known and item["id"] not in archived:
            if notes.archive(item["id"], "retired by the model pass: " + str(item.get("reason") or "not supported by the sessions")[:150]):
                done["retired"].append(item["id"])
    habits = [" ".join(str(h).split())[:200] for h in (plan.get("habits") or []) if isinstance(h, str) and 12 <= len(str(h).strip()) <= 200]
    for h in habits[:3]:
        notes.add(h, None, status=notes.PROPOSED, category=notes.HABIT, source="dream")
        done["habits"].append(h)
    done["changed"] = len(done["merged"]) + len(done["rewritten"]) + len(done["retired"]) + len(done["habits"])
    return done


# ------------------------------------------------------------------------------------------------ a pass

def run_once(skill_store: Any | None = None, reason: str = "scheduled", llm: Any | None = None) -> dict[str, Any]:
    """One pass, from a snapshot to a recorded list of changes. Only one pass runs at a time. The rules run first; a model pass follows
    when a model is given. A failed model pass is reported in the summary; the rules' changes stand."""
    if not _running.acquire(blocking=False):
        return {"skipped": "a consolidation pass is already running"}
    started = time.time()
    try:
        before_state = {r["id"]: r for r in _app_rows()}
        version = snapshot(f"before the {reason} pass")
        summary: dict[str, Any] = {"reason": reason, "version_before": version, "merged": _merge_copies()}
        summary["suggestions"] = learning.review_suggestions()
        summary["user_notes_with_twins"] = _user_twins()
        summary["skills"] = learning.apply_to_skills(skill_store, _user_skill_ids(skill_store)) if skill_store is not None else []
        if llm is not None:
            try:
                summary["model_pass"] = model_pass(llm)
            except Exception as e:  # the rules above already happened; a failed model pass is reported, not fatal
                summary["model_pass"] = {"error": f"{type(e).__name__}: {str(e)[:160]}"}
        summary["waiting"] = len(notes.list_items(notes.PROPOSED))
        summary["changes"] = _diff(before_state, _app_rows())
        _log(started, time.time(), summary)
        return summary
    finally:
        _running.release()


def last_pass_time() -> float:
    db = _db()
    try:
        row = db.execute("SELECT MAX(finished) AS f FROM dream_runs WHERE summary NOT LIKE '%\"skipped\"%'").fetchone()
    except sqlite3.Error:
        row = None
    finally:
        db.close()
    return float(row["f"] or 0.0) if row else 0.0


def finished_since(ts: float) -> int:
    db = _db()
    try:
        return int(db.execute("SELECT COUNT(*) FROM tasks WHERE status='done' AND created > ?", (float(ts),)).fetchone()[0])
    finally:
        db.close()


def due(now: float | None = None) -> bool:
    """Claude Code's rule: at least MIN_HOURS since the last pass, and at least MIN_TASKS finished tasks since then."""
    now = time.time() if now is None else now
    last = last_pass_time()
    if now - last < MIN_HOURS * 3600:
        return False
    return finished_since(last) >= MIN_TASKS


def _log(started: float, finished: float, summary: dict[str, Any]) -> None:
    db = _db()
    try:
        db.execute("INSERT INTO dream_runs (id, started, finished, summary) VALUES (?,?,?,?)",
                   (uuid.uuid4().hex[:12], started, finished, json.dumps(summary, ensure_ascii=False, default=str)))
        db.commit()
    finally:
        db.close()


def runs(limit: int = 20) -> list[dict[str, Any]]:
    db = _db()
    try:
        rows = db.execute("SELECT id, started, finished, summary FROM dream_runs ORDER BY started DESC LIMIT ?", (int(limit),)).fetchall()
    except sqlite3.Error:
        rows = []
    finally:
        db.close()
    return [{"id": r["id"], "started": r["started"], "finished": r["finished"], "summary": json.loads(r["summary"])} for r in rows]


def check_due(skill_store: Any, llm_factory: Any | None = None) -> dict[str, Any] | None:
    """One trigger check. Runs only when memory consolidation is due."""
    if not due():
        return None
    return run_once(skill_store, "scheduled", llm_factory() if llm_factory else None)


def start_schedule(skill_store: Any, llm_factory: Any | None = None) -> None:
    """Check the trigger shortly after start, then every CHECK_EVERY seconds, in a daemon thread. A pass runs only when due(). Idempotent."""
    with _schedule_lock:
        if getattr(start_schedule, "_started", False):
            return
        start_schedule._started = True  # type: ignore[attr-defined]

    def loop() -> None:
        time.sleep(FIRST_RUN_AFTER)
        while True:
            try:
                check_due(skill_store, llm_factory)
            except Exception as e:  # a failed check is logged; the next one runs as usual
                print(f"consolidation pass failed: {type(e).__name__}: {e}")
            time.sleep(CHECK_EVERY)

    threading.Thread(target=loop, name="dream-schedule", daemon=True).start()
