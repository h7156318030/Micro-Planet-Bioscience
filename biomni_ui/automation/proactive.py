"""Working without being asked: the inbox of what the agent noticed between sessions, and the checks that fill it.

An assistant that only answers when asked is a tool. This module lets the app act on its own, within limits the user can see:
- Watches: a scheduled task (a question the user wants checked again and again) is compared with its previous result. When the answer has
  changed in substance, the inbox says so, and links to the new run.
- Memory: after each consolidation pass that changed something, the inbox says what changed (and offers the undo in Settings).
- Skills: a candidate skill that appeared, awaiting its results, is listed.
- Failures: finished tasks that failed or were interrupted in the last day are listed, so they can be run again.
- Self-review (weekly): the app reads its own ratings and failures of the past week and writes what it sees, with the numbers.

Nothing here changes a setting, sends anything, or spends a model call. The items are for the user to read and mark as seen. The checks run
every fifteen minutes while the app is open.
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from biomni_ui.store import notes

CHECK_EVERY = 900  # seconds between checks
SELF_REVIEW_EVERY = 7 * 24 * 3600  # the self-review is written at most once a week
SAME_ANSWER = 0.8  # two answers this alike are the same result (no watch item)
_lock = threading.Lock()


def _db() -> sqlite3.Connection:
    return notes._connect()


def add(kind: str, title: str, body: str = "", link: dict[str, Any] | None = None) -> dict[str, Any]:
    from biomni_ui.automation import proactive_jobs

    if proactive_jobs.capped(kind):  # the day's allowance for this kind is used up (Settings → Proactive agent)
        return {}
    item = {"id": uuid.uuid4().hex[:12], "created": time.time(), "kind": kind, "title": title[:200], "body": body[:1500],
            "link": json.dumps(link or {}, ensure_ascii=False), "seen": 0}
    db = _db()
    try:
        db.execute("INSERT INTO inbox (id, created, kind, title, body, link, seen) VALUES (?,?,?,?,?,?,?)",
                   (item["id"], item["created"], item["kind"], item["title"], item["body"], item["link"], 0))
        db.commit()
    finally:
        db.close()
    return item


# T23: a background card is for the day it was written. These kinds are weekly by nature and stay visible for a week.
WEEKLY_KINDS = ("brief", "self_review", "progress")
WEEK_SECONDS = 7 * 24 * 3600


def visible_clause(now: float | None = None) -> tuple[str, tuple[Any, ...]]:
    """The inbox condition for the list: today's cards (since local midnight), and the weekly kinds for a week. Older cards are not
    deleted; they simply stop being listed."""
    now = time.time() if now is None else now
    midnight = time.mktime(time.localtime(now)[:3] + (0, 0, 0, 0, 0, -1))
    marks = ",".join("?" * len(WEEKLY_KINDS))
    clause = f"((kind IN ({marks}) AND created >= ?) OR (kind NOT IN ({marks}) AND created >= ?))"
    return clause, (*WEEKLY_KINDS, now - WEEK_SECONDS, *WEEKLY_KINDS, midnight)


def items(limit: int = 50, unseen_only: bool = False, now: float | None = None) -> list[dict[str, Any]]:
    db = _db()
    try:
        clause, params = visible_clause(now)
        where = f"WHERE {clause}" + (" AND seen = 0" if unseen_only else "")
        q = f"SELECT id, created, kind, title, body, link, seen FROM inbox {where} ORDER BY created DESC LIMIT ?"
        rows = db.execute(q, (*params, int(limit))).fetchall()
    finally:
        db.close()
    return [{**dict(r), "link": json.loads(r["link"] or "{}")} for r in rows]


def get(item_id: str) -> dict[str, Any] | None:
    """One inbox item in full, whatever its age: the body is what the item says (the brief's text, a result, a warning)."""
    db = _db()
    try:
        row = db.execute("SELECT id, created, kind, title, body, link, seen FROM inbox WHERE id = ?", (item_id,)).fetchone()
    finally:
        db.close()
    if row is None:
        return None
    return {**dict(row), "link": json.loads(row["link"] or "{}")}


def mark_seen(item_id: str | None = None) -> int:
    db = _db()
    try:
        if item_id:
            cur = db.execute("UPDATE inbox SET seen = 1 WHERE id = ?", (item_id,))
        else:
            cur = db.execute("UPDATE inbox SET seen = 1 WHERE seen = 0")
        db.commit()
        return cur.rowcount
    finally:
        db.close()


def answer_of(task_id: str) -> str:
    db = _db()
    try:
        row = db.execute("SELECT body FROM events WHERE task_id=? AND body LIKE '%\"type\": \"answer\"%' ORDER BY seq DESC LIMIT 1", (task_id,)).fetchone()
        return str(json.loads(row["body"]).get("text", "")) if row else ""
    except (ValueError, sqlite3.Error):
        return ""
    finally:
        db.close()


def artifact_paths(task_id: str) -> list[str]:
    """The files a task made or changed: the artifacts its steps recorded, each once, in the order they were made, if they still exist."""
    db = _db()
    try:
        rows = db.execute("SELECT body FROM events WHERE task_id=? AND body LIKE '%\"artifacts\": [{%' ORDER BY seq", (task_id,)).fetchall()
    except sqlite3.Error:
        return []
    finally:
        db.close()
    out: list[str] = []
    for r in rows:
        try:
            body = json.loads(r["body"])
        except ValueError:
            continue
        for a in body.get("artifacts") or []:
            p = str(a.get("path") or "") if isinstance(a, dict) else ""
            if p and p not in out and Path(p).is_file():
                out.append(p)
    return out


def _task_status(task_id: str) -> str:
    db = _db()
    try:
        row = db.execute("SELECT status FROM tasks WHERE id=?", (task_id,)).fetchone()
        return row["status"] if row else ""
    finally:
        db.close()


def _similar_answers(a: str, b: str) -> bool:
    ta, tb = notes._terms(a), notes._terms(b)
    if not ta or not tb:
        return not (ta or tb)
    return len(ta & tb) / (len(ta) * len(tb)) ** 0.5 >= SAME_ANSWER


def watch_changes(schedule_store: Any) -> list[dict[str, Any]]:
    """Each scheduled job whose newest finished run gave a different answer from the one before. Remembers the answer it compared with."""
    out = []
    for job in schedule_store.list():
        task_id = job.get("last_task_id")
        if not task_id or job.get("reviewed_task") == task_id or _task_status(task_id) != "done":
            continue
        new = answer_of(task_id)
        old = job.get("last_digest") or ""
        schedule_store.mark(job["id"], reviewed_task=task_id, last_digest=new[:4000])
        if not new or not old or _similar_answers(old, new):
            continue
        out.append({"job": job, "task_id": task_id, "new": new})
        add("watch", f"Watch “{job.get('name', 'watch')}”: the result changed",
            new[:600], {"task_id": task_id, "schedule_id": job["id"]})
    return out


def _watcher_already(fingerprint: str) -> bool:
    if not fingerprint:
        return False
    db = _db()
    try:
        return db.execute(
            "SELECT 1 FROM inbox WHERE kind = 'kb_watcher_update' AND link LIKE ? LIMIT 1",
            (f'%"fingerprint": "{fingerprint}"%',),
        ).fetchone() is not None
    finally:
        db.close()


def watcher_changes(
    folders: list[dict[str, Any]] | None = None,
    *,
    snapshot_file: str | Path | None = None,
    baseline_on_first: bool = True,
) -> list[dict[str, Any]]:
    """Detect newly added scientific files across watched folders and emit deduplicated inbox items."""
    from biomni_ui.automation import watchers

    res = watchers.scan_folders(folders, snapshot_file=snapshot_file, persist=True, baseline_on_first=baseline_on_first)
    emitted: list[dict[str, Any]] = []
    for card in res.get("suggestions") or []:
        fp = str(card.get("fingerprint") or "")
        if fp and _watcher_already(fp):
            continue
        link = {
            "folder_path": card.get("folder_path", ""),
            "folder_name": card.get("folder_name", ""),
            "files": card.get("files") or [],
            "action": card.get("action", "index_and_summarize"),
            "requires_approval": True,
            "fingerprint": fp,
        }
        item = add("kb_watcher_update", card["title"], card["summary"], link)
        if item:
            emitted.append(card)
    return emitted


def memory_pass_items() -> int:
    """A line in the inbox for each memory pass that changed something and has no line yet. Returns how many were added."""
    db = _db()
    try:
        rows = db.execute("SELECT id, summary FROM dream_runs ORDER BY finished DESC LIMIT 20").fetchall()
    finally:
        db.close()
    added = 0
    for r in rows:
        summary = json.loads(r["summary"])
        changes = summary.get("changes") or []
        if summary.get("skipped") or not changes or _already(r["id"]):
            continue
        kinds: dict[str, int] = {}
        for c in changes:
            kinds[c.get("kind", "")] = kinds.get(c.get("kind", ""), 0) + 1
        text = ", ".join(f"{n} {k}" for k, n in sorted(kinds.items()))
        add("memory", f"Memory tidied: {len(changes)} changes", text + ". Undo it in Settings → Memory if it went wrong.", {"dream_run": r["id"]})
        added += 1
    return added


def failed_items(since: float) -> None:
    db = _db()
    try:
        rows = db.execute("SELECT id, prompt, status FROM tasks WHERE status IN ('error','interrupted','failed') AND created > ? ORDER BY created DESC LIMIT 20",
                          (since,)).fetchall()
    finally:
        db.close()
    for r in rows:
        if _already(r["id"]):
            continue
        add("failed", f"A task {r['status']}: {r['prompt'][:80]}", "It did not finish. You can run it again from the conversation.", {"task_id": r["id"]})


def _already(task_id: str) -> bool:
    db = _db()
    try:
        return db.execute("SELECT 1 FROM inbox WHERE link LIKE ? LIMIT 1", (f'%"{task_id}"%',)).fetchone() is not None
    finally:
        db.close()


def self_review(now: float | None = None) -> bool:
    """Once a week: the app's own numbers for the last week (ratings, failures, refused steps, memory changes), written as a line the user can act on."""
    now = time.time() if now is None else now
    db = _db()
    try:
        last = db.execute("SELECT MAX(created) FROM inbox WHERE kind='self_review'").fetchone()[0] or 0.0
        if now - last < SELF_REVIEW_EVERY:
            return False
        since = now - 7 * 24 * 3600
        done = db.execute("SELECT COUNT(*) FROM tasks WHERE status='done' AND created > ?", (since,)).fetchone()[0]
        bad = db.execute("SELECT COUNT(*) FROM tasks WHERE status IN ('error','interrupted','failed') AND created > ?", (since,)).fetchone()[0]
        scores = [r[0] for r in db.execute("SELECT score FROM task_ratings WHERE updated > ? AND score IS NOT NULL", (since,)).fetchall()]
    finally:
        db.close()
    avg = f"{sum(scores) / len(scores):.1f}/5 over {len(scores)} rated tasks" if scores else "no ratings this week"
    body = (f"Finished tasks: {done}. Failed or interrupted: {bad}. Average rating: {avg}. "
            "Failures and low ratings are the places to look first; the consolidation pass already reads the sessions for habits.")
    add("self_review", f"Weekly self-review: {done} tasks, {bad} failed", body, {})
    return True


MONITOR_SILENT = 10 * 60  # seconds without a new step before a running task is reported as quiet


def _monitored(task_id: str) -> bool:
    """Whether the quiet-task line for this task is already in the inbox (one per task)."""
    db = _db()
    try:
        return db.execute("SELECT 1 FROM inbox WHERE kind = 'monitor' AND link LIKE ? LIMIT 1", (f'%"monitor_task": "{task_id}"%',)).fetchone() is not None
    finally:
        db.close()


TASK_WATCH_EVERY = 120  # seconds between looks at the running tasks (review() looks every fifteen minutes)


def monitor_tasks(now: float | None = None) -> int:
    """Looks at the tasks that need it. A running task that has gone quiet is reminded and, if it stays quiet, restarted (see
    assistant.intervene); a task that ended with an error is offered a restart. A quiet running task also gets one line in the inbox saying what
    was done. Returns how many lines were written."""
    from biomni_ui.agent import assistant

    now = time.time() if now is None else now
    db = _db()
    try:
        rows = db.execute("SELECT t.id AS id, t.prompt AS prompt, t.status AS status, t.created AS created FROM tasks t "
                          "WHERE (t.status = 'running' AND t.created > ?) OR (t.status IN ('error', 'interrupted') AND t.created > ?)",
                          (now - 6 * 3600, now - 24 * 3600)).fetchall()
    finally:
        db.close()
    said = {"nudged": "I sent it a reminder", "waiting": "No reminder is sent (the setting is off), so I am waiting",
            "proposed": "I have asked you whether to restart it", "restarted": "I restarted it"}
    written = 0
    for r in rows:
        done = assistant.intervene(r["id"], now)
        if r["status"] != "running" or _monitored(r["id"]):
            continue
        prog = assistant.task_progress(r["id"], r["created"], now)
        if prog["quiet_s"] < MONITOR_SILENT:
            continue
        last = f"{prog['last_type']}: {prog['last_text']}".strip(": ") or "nothing yet"
        what = ". ".join(said[x] for x in done if x in said)
        tail = f"{what}." if what else "It may be stuck. You can look at it in its session."
        add("monitor", f"No new step for {prog['quiet_s'] // 60} min: {' '.join(str(r['prompt']).split())[:60]}",
            f"It has run {prog['steps']} steps; its last step was “{last}”. {tail}", {"monitor_task": r["id"]})
        written += 1
    return written


def _task_watch() -> None:
    """Looks at the running tasks every couple of minutes, so a stuck task is reminded and restarted in time (review() looks less often)."""
    from biomni_ui.core import profile
    from biomni_ui.automation import proactive_jobs

    time.sleep(90)
    while True:
        try:
            if profile.proactive_on() and proactive_jobs.allowed("monitor"):
                n = monitor_tasks()
                if n:
                    proactive_jobs.record("monitor", f"{n} new", "written")
        except Exception as e:  # logged; the next look runs as usual
            print(f"task watch check failed: {type(e).__name__}: {e}")
        time.sleep(TASK_WATCH_EVERY)


def review(schedule_store: Any | None = None) -> dict[str, int]:
    """One check of everything above. Safe to call often: each item is written once."""
    from biomni_ui.core import profile

    if not profile.proactive_on():  # switched off in Settings → Proactive agent: nothing runs in the background
        return {"off": 1}
    from biomni_ui.automation import proactive_jobs

    with _lock:
        counts = {"watch": 0, "memory": 0, "self_review": 0, "kb_watcher_update": 0}
        if schedule_store is not None and proactive_jobs.allowed("watch"):
            counts["watch"] = len(watch_changes(schedule_store))
        if proactive_jobs.allowed("memory"):
            counts["memory"] = memory_pass_items()
        if proactive_jobs.allowed("failed"):
            failed_items(time.time() - 24 * 3600)
        if proactive_jobs.allowed("self_review"):
            counts["self_review"] = int(self_review())
        if proactive_jobs.allowed("kb_watcher_update"):
            try:
                counts["kb_watcher_update"] = len(watcher_changes())
            except Exception as e:
                print(f"watcher check failed: {type(e).__name__}: {e}")

        for name, n in counts.items():
            if n:
                proactive_jobs.record(name, f"{n} new", "written")
        try:  # the daily learning and preparation, then the morning brief when it is due (see brief.py)
            from biomni_ui.automation import brief
            from biomni_ui.agent import activity as live

            with live.track("job", "brief"):
                brief.maybe()
        except Exception as e:  # a failed brief is logged; the other checks already ran
            print(f"morning brief check failed: {type(e).__name__}: {e}")
        return counts


def start_loop(schedule_store: Any) -> None:
    """Run review() every CHECK_EVERY seconds in a daemon thread."""
    def loop() -> None:
        time.sleep(120)
        while True:
            try:
                review(schedule_store)
            except Exception as e:  # a failed check is logged; the next one runs as usual
                print(f"inbox check failed: {type(e).__name__}: {e}")
            time.sleep(CHECK_EVERY)

    threading.Thread(target=loop, name="inbox-check", daemon=True).start()
    threading.Thread(target=_task_watch, name="task-watch", daemon=True).start()
