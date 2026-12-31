"""The background jobs of the proactive agent, one by one.

Each job has a name, says what it reads, whether it reaches outside services ("no", "model" when only your own model is called,
"optional" when a setting you turn on sends search words out, "yes" when it always does), and where its output goes. The user switches
each job on or off; where a job writes to the inbox the user also sets a daily cap for it.

Gating happens in one place per caller: proactive.review, brief.maybe and idle.run_due ask `allowed()` before a job runs, so a job that is
off does nothing and writes nothing. `proactive.add()` asks `capped()` before it writes, so a daily cap holds however the item was made.

Runs that found or wrote something are recorded in the activity log (the idle run log). Nothing here sends anything. See
docs/PROACTIVE_CONTROL_2026-11-12.md for the model and what is not built.
"""

from __future__ import annotations

import json
import time
from typing import Any

from biomni_ui.agent import idle
from biomni_ui.core import prefs, profile

CAP_MAX = 100
# Only these jobs are on until the user switches others on (T23): the question watch and the literature digest.
DEFAULT_ON = {"watch", "digest", "monitor", "kb_watcher_update"}
# All background cards together, per local day (the morning brief has its own card and is not counted).
TODAY_CARD_CAP = 3

# id, title, what it does, what it reads, outside, where it writes, the inbox kind it is capped on (None: not capped), default cap
JOBS: list[dict[str, Any]] = [
    {"id": "watch", "title": "Question watches",
     "what": "Tells you when a question you are watching gives a different answer.",
     "reads": "Your saved task results", "outside": "no", "writes": "Inbox", "kind": "watch", "cap": 20},
    {"id": "memory", "title": "Memory tidy notices",
     "what": "Says what the app changed when it tidied its memory. You can undo it in Settings.",
     "reads": "Your memory", "outside": "no", "writes": "Inbox", "kind": "memory", "cap": 5},
    {"id": "failed", "title": "Failed and interrupted tasks",
     "what": "Lists tasks that failed or were interrupted in the last day, so you can run them again.",
     "reads": "Your task history", "outside": "no", "writes": "Inbox", "kind": "failed", "cap": 10},
    {"id": "self_review", "title": "Weekly self-review",
     "what": "Summarises the week's ratings and failures, with the numbers.",
     "reads": "Your ratings and task history", "outside": "no", "writes": "Inbox", "kind": "self_review", "cap": 2},
    {"id": "brief", "title": "Morning brief",
     "what": "One brief a day, at the time you set, with the reason for each item. Its time, quiet hours and size are set in About you.",
     "reads": "The inbox, your dates and interests", "outside": "no", "writes": "Inbox, once a day", "kind": None, "cap": None},
    {"id": "learn", "title": "Learning from your work",
     "what": "Works out the topics you care about from your questions, your library and your interests.",
     "reads": "Your questions, library titles, watches and profile", "outside": "no",
     "writes": "Your profile, where you can see and forget each topic", "kind": None, "cap": None},
    {"id": "prepare", "title": "Preparation",
     "what": "Gets ready for the dates you gave and for your topics. Looks up new papers only when literature is on in About you.",
     "reads": "Dates and topics; the topic words when literature is on", "outside": "optional", "writes": "Inbox",
     "kind": "prep", "cap": 10},
    {"id": "digest", "title": "Literature digests",
     "what": "For each project you watch, lists new papers for its search words.",
     "reads": "The watch words of the project", "outside": "yes", "writes": "Inbox", "kind": "digest", "cap": 5},
    {"id": "progress", "title": "Weekly project progress",
     "what": "A short report on each active project, once a week.",
     "reads": "Your project tasks and papers", "outside": "no", "writes": "Inbox", "kind": "progress", "cap": 3},
    {"id": "events", "title": "Deadlines and failed tasks",
     "what": "Proposes a card in the chat for a plan item that is overdue or due within a week, and for a task that failed in the last day. Nothing starts until you say yes.",
     "reads": "Your plan items and task results", "outside": "no", "writes": "Chat (as cards)", "kind": "events", "cap": 3},
    {"id": "review", "title": "Low-rating reviews",
     "what": "For a task you rated low, writes the likely cause.",
     "reads": "The task and its answer", "outside": "model", "writes": "Inbox", "kind": "review", "cap": 10},
    {"id": "monitor", "title": "Task monitor",
     "what": "Watches the running tasks. A task whose last step is more than ten minutes old gets one line in the inbox, with what it last did. Nothing is stopped.",
     "reads": "The running tasks and their latest steps", "outside": "no", "writes": "Inbox", "kind": "monitor", "cap": 10},
    {"id": "files", "title": "Project file index",
     "what": "Once a week for each active project: how many result files it has, what is new, and which uploads it does not use yet. No model is called.",
     "reads": "The project's result files and uploads", "outside": "no", "writes": "Inbox", "kind": "files", "cap": 5},
    {"id": "reading", "title": "Reading plan (proactive model)",
     "what": "Every few days for an active project: orders its saved papers still to read, with one line on why each matters. Judges from titles and your notes only; it does not read the papers.",
     "reads": "Titles, authors and your notes of the project's to-read papers", "outside": "model", "writes": "Inbox", "kind": "reading", "cap": 5},
    {"id": "experience", "title": "Project lessons (proactive model)",
     "what": "Once a week for an active project: looks back at its recent finished tasks and proposes up to three lessons for its memory. You approve or delete each one.",
     "reads": "The project's recent questions, answers and ratings", "outside": "model", "writes": "Memory, as proposals you approve", "kind": "experience", "cap": 3},
    {"id": "dates", "title": "Dates in your messages",
     "what": "Finds dates you committed to in your messages and suggests them. Nothing is added without you.",
     "reads": "Your recent messages", "outside": "model", "writes": "Suggestions you accept or reject", "kind": None, "cap": None},
    {"id": "dream", "title": "Memory consolidation (dream)",
     "what": "Between sessions, merges duplicate notes, retires what your sessions contradict, and keeps every version so you can undo it. "
             "Running it by hand from Memory still works.",
     "reads": "Your memory and recent session transcripts", "outside": "model",
     "writes": "Your memory, as a new version you can undo", "kind": None, "cap": None},
    {"id": "kb_watcher_update", "title": "KB folder watcher",
     "what": "Watches your library folders for newly added scientific files and proposes indexing and summarizing them.",
     "reads": "Your library folder file lists", "outside": "no", "writes": "Inbox", "kind": "kb_watcher_update", "cap": 5},
]

TITLES = {j["id"]: j["title"] for j in JOBS}
_BY_ID = {j["id"]: j for j in JOBS}
_BY_KIND = {j["kind"]: j["id"] for j in JOBS if j["kind"]}
# Older names in the run log, so earlier entries still read correctly.
LEGACY = {"prep": "prepare"}


def job(job_id: str) -> dict[str, Any]:
    if job_id not in _BY_ID:
        raise KeyError(job_id)
    return _BY_ID[job_id]


def _brief_enabled() -> bool:
    try:
        return bool(profile._store().load()["prefs"].get("brief", {}).get("enabled", True))
    except (OSError, ValueError, KeyError):
        return True


def config(job_id: str) -> dict[str, Any]:
    """{"on": bool, "cap": int | None}. The morning brief's switch is its enabled flag in About you, so there is only one."""
    j = job(job_id)
    if job_id == "brief":
        return {"on": _brief_enabled(), "cap": None}
    saved: dict[str, Any] = {}
    raw = idle._meta(f"job.{job_id}", "")
    if raw:
        try:
            saved = json.loads(raw)
        except ValueError:
            saved = {}
    cap = j["cap"]
    if cap is not None and isinstance(saved.get("cap"), int):
        cap = max(0, min(saved["cap"], CAP_MAX))
    return {"on": bool(saved.get("on", job_id in DEFAULT_ON)), "cap": cap}


def set_config(job_id: str, on: bool | None = None, cap: int | None = None) -> dict[str, Any]:
    j = job(job_id)
    if cap is not None:
        if j["cap"] is None:
            raise ValueError("This task has no daily cap. Its own settings decide how often it writes.")
        if not 0 <= int(cap) <= CAP_MAX:
            raise ValueError(f"The daily cap is between 0 and {CAP_MAX}.")
    if job_id == "brief":
        if on is not None:
            prefs.PrefsStore(profile.STORE).save({"prefs": {"brief": {"enabled": bool(on)}}})
        return config(job_id)
    cur = config(job_id)
    if on is not None:
        cur["on"] = bool(on)
    if cap is not None:
        cur["cap"] = int(cap)
    idle._set_meta(f"job.{job_id}", json.dumps({"on": cur["on"], "cap": cur["cap"]}))
    return cur


def allowed(job_id: str) -> bool:
    """Whether the job may run now: the master switch is on, and the job itself is on."""
    if not profile.proactive_on():
        return False
    return bool(config(job_id)["on"])


def written_today(kind: str, now: float | None = None) -> int:
    """How many inbox items of this kind were written since local midnight."""
    from biomni_ui.automation import proactive

    now = time.time() if now is None else now
    midnight = time.mktime(time.localtime(now)[:3] + (0, 0, 0, 0, 0, -1))
    db = proactive._db()
    try:
        return int(db.execute("SELECT COUNT(*) FROM inbox WHERE kind = ? AND created >= ?", (kind, midnight)).fetchone()[0])
    finally:
        db.close()


def today_total(now: float | None = None) -> int:
    """How many background cards were written since local midnight (brief excluded)."""
    from biomni_ui.automation import proactive

    now = time.time() if now is None else now
    midnight = time.mktime(time.localtime(now)[:3] + (0, 0, 0, 0, 0, -1))
    db = proactive._db()
    try:
        return int(db.execute("SELECT COUNT(*) FROM inbox WHERE kind != 'brief' AND created >= ?", (midnight,)).fetchone()[0])
    finally:
        db.close()


def capped(kind: str, now: float | None = None) -> bool:
    """Whether the day's allowance for this inbox kind is used up, or the day's total of background cards (TODAY_CARD_CAP).
    Called by proactive.add() before it writes."""
    if kind != "brief" and today_total(now) >= TODAY_CARD_CAP:
        return True
    job_id = _BY_KIND.get(kind)
    if job_id is None:
        return False
    cap = config(job_id)["cap"]
    if cap is None:
        return False
    return written_today(kind, now) >= cap


def record(job_id: str, subject: str, result: str, now: float | None = None) -> None:
    """One line in the activity log: what ran, on what, and what came of it."""
    idle._log(job_id, subject, result, now)


def activity(limit: int = 40) -> list[dict[str, Any]]:
    rows = []
    for r in idle.recent_runs(limit):
        jid = LEGACY.get(r["kind"], r["kind"])
        rows.append({"job": jid, "title": TITLES.get(jid, jid), "subject": r["subject"], "result": r["result"], "started": r["started"]})
    return rows


def status(now: float | None = None) -> dict[str, Any]:
    """Everything the Settings page shows: the master switch, each job with its switch, cap and today's count, and the activity log."""
    now = time.time() if now is None else now
    rows = []
    for j in JOBS:
        cfg = config(j["id"])
        rows.append({
            "id": j["id"], "title": j["title"], "what": j["what"], "reads": j["reads"], "outside": j["outside"], "writes": j["writes"],
            "on": cfg["on"], "cap": cfg["cap"], "default_cap": j["cap"],
            "today": written_today(j["kind"], now) if j["kind"] else None,
        })
    return {"master": profile.proactive_on(), "idle_enabled": idle._meta("enabled", "1") == "1", "jobs": rows, "log": activity()}
