"""The morning brief, and the preparation behind it: what the app learns about you, what it gets ready, and what it leaves out.

Interruptions are fewer than before. Instead of a line in the inbox for every event, the app writes one brief a day, at the time you set.
It holds at most a few items you have not seen (the number is yours to set, and goes down when you say "too many"), every item with the
reason it is there, the work it prepared ahead of your dates and interests, and the dates coming up. Nothing is written during quiet hours.
Items that went into a brief are marked as seen, so they are not shown twice.

Learning is local: the topics come from your task questions, your library's titles, the watches you set, and the interests and projects
you wrote. A literature search (Europe PMC, the only outside call here) runs only when you switch it on in your profile, and then only
with the topic words. Feedback is kept in the database; it changes the next brief (fewer items of a kind you judge not useful).
"""

from __future__ import annotations

import re
import sqlite3
import time
import uuid
from datetime import datetime
from typing import Any, Callable

from biomni_ui.agent import idle
from biomni_ui.store import notes
from biomni_ui.core import profile
from biomni_ui.automation import proactive, proactive_jobs

VERDICTS = ("useful", "not_useful", "too_many")
REASON = {
    "failed": "a task did not finish, so you can run it again",
    "watch": "a question you are watching gave a different answer",
    "prep": "prepared ahead of a date or an interest you gave",
    "digest": "new papers appeared for a topic you watch",
    "review": "a task you rated low, with the likely cause",
    "progress": "a weekly report on a project you are working on",
    "memory": "the app tidied its memory (undo it in Settings)",
    "self_review": "a weekly summary of the app's own results",
}
PRIORITY = ("failed", "watch", "prep", "digest", "review", "progress", "memory", "self_review")
DAY = 24 * 3600
FEEDBACK_DAYS = 14
COOL_BASE_DAYS = 1  # after a kind is judged not useful, it rests this long; each further rejection in a row doubles the rest
COOL_MAX_DAYS = 8
RETIRE_AFTER = 3  # this many rejections in a row, with few acceptances, retires a kind (Hermes' rule, adapted)
RETIRE_RATE = 0.2
GENERIC = {"please", "what", "which", "about", "using", "study", "studies", "data", "results", "paper", "papers", "review", "find",
           "show", "give", "list", "need", "want", "help", "make", "write", "report", "with", "from", "this", "that", "your", "their",
           "have", "between", "into", "over", "more", "also", "does", "does", "like", "some", "other", "were", "been", "will", "would",
           "should", "could", "there", "these", "those", "where", "when", "than", "then", "only", "each", "very", "make", "name", "vivo", "human", "做", "帮我"}
_WORD = re.compile(r"[a-z][a-z0-9\-]{3,}")


def _db() -> sqlite3.Connection:
    return notes._connect()


def _local(now: float) -> tuple[str, int]:
    """(today's date, minutes after local midnight)."""
    t = time.localtime(now)
    return time.strftime("%Y-%m-%d", t), t.tm_hour * 60 + t.tm_min


def _minutes(clock: str) -> int:
    h, m = clock.split(":")
    return int(h) * 60 + int(m)


def _written_on(day: str) -> bool:
    """Whether the brief for this day is already in the inbox (the link stores the date)."""
    db = _db()
    try:
        return db.execute("SELECT 1 FROM inbox WHERE kind = 'brief' AND link LIKE ? LIMIT 1", (f'%"date": "{day}"%',)).fetchone() is not None
    finally:
        db.close()


def in_quiet(minute: int, start: str, end: str) -> bool:
    """True inside the quiet hours, which may run across midnight (22:00 to 07:00)."""
    a, b = _minutes(start), _minutes(end)
    return a <= minute < b if a < b else (minute >= a or minute < b)


# ---- feedback and what it changes ------------------------------------------------------------------------------------------

def feedback(item_id: str, verdict: str, now: float | None = None) -> dict[str, Any]:
    now = time.time() if now is None else now
    if verdict not in VERDICTS:
        raise ValueError("verdict must be useful, not_useful or too_many")
    db = _db()
    try:
        row = db.execute("SELECT kind FROM inbox WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise KeyError(item_id)
        db.execute("INSERT INTO proactive_feedback (id, item_id, kind, verdict, created) VALUES (?,?,?,?,?)",
                   (uuid.uuid4().hex[:12], item_id, row["kind"], verdict, now))
        db.commit()
    finally:
        db.close()
    return {"ok": True, "tuning": tuning(now)}


def tuning(now: float | None = None) -> dict[str, Any]:
    """How the brief is adjusted from the last two weeks of feedback: fewer items after "too many", and no more items of a kind
    the user has judged not useful three times or more (and at least twice as often as useful)."""
    now = time.time() if now is None else now
    cfg = profile.load()["brief"]
    db = _db()
    try:
        rows = db.execute("SELECT kind, verdict, created FROM proactive_feedback WHERE created > ? ORDER BY created",
                          (now - FEEDBACK_DAYS * DAY,)).fetchall()
    finally:
        db.close()
    useful: dict[str, int] = {}
    not_useful: dict[str, int] = {}
    too_many = 0
    streak: dict[str, int] = {}  # rejections in a row for each kind, in time order; an acceptance resets it
    last_rejected: dict[str, float] = {}
    for r in rows:
        k = r["kind"]
        if r["verdict"] == "too_many":
            too_many += 1
        elif r["verdict"] == "useful":
            useful[k] = useful.get(k, 0) + 1
            streak[k] = 0
        else:
            not_useful[k] = not_useful.get(k, 0) + 1
            streak[k] = streak.get(k, 0) + 1
            last_rejected[k] = r["created"]
    # A kind rejected just now rests for a while, longer after each rejection in a row.
    cooling: dict[str, float] = {}
    for k, n in streak.items():
        if n:
            until = last_rejected[k] + min(COOL_BASE_DAYS * 2 ** (n - 1), COOL_MAX_DAYS) * DAY
            if now < until:
                cooling[k] = round((until - now) / DAY, 1)
    # A kind rejected RETIRE_AFTER times in a row, with few acceptances, is retired: kept, not shown.
    suppressed = sorted(k for k, n in not_useful.items() if k != "brief" and streak.get(k, 0) >= RETIRE_AFTER
                        and useful.get(k, 0) / (useful.get(k, 0) + n) < RETIRE_RATE)
    configured = int(cfg["cap"])
    return {"cap": max(1, configured - min(configured - 1, too_many)), "configured_cap": configured, "too_many": too_many,
            "suppressed": suppressed, "cooling": cooling, "useful": useful, "not_useful": not_useful}


# ---- what the app learns and where it looks ---------------------------------------------------------------------------------

def _tokens(text: str) -> set[str]:
    return {w for w in _WORD.findall(str(text or "").lower()) if w not in idle._STOP and w not in GENERIC}


def learn(now: float | None = None) -> list[dict[str, Any]]:
    """Read your task questions (last 30 days), your library's titles and your watches, and keep the words that come up in at least
    two of them. Nothing leaves the computer. The list is shown in your profile, and each topic can be removed."""
    now = time.time() if now is None else now
    db = _db()
    try:
        prompts = [r["prompt"] for r in db.execute("SELECT prompt FROM tasks WHERE created > ? ORDER BY created DESC LIMIT 300",
                                                  (now - 30 * DAY,)).fetchall()]
        titles = [r["title"] for r in db.execute("SELECT title FROM papers ORDER BY rowid DESC LIMIT 400").fetchall()]
    finally:
        db.close()
    watches = [w.get("query", "") for w in idle.watches()]
    counts: dict[str, dict[str, int]] = {}
    for source, texts in (("tasks", prompts), ("library", titles), ("watches", watches)):
        for text in texts:
            for word in _tokens(text):
                entry = counts.setdefault(word, {"tasks": 0, "library": 0, "watches": 0})
                entry[source] += 1
    dismissed = set(profile.load()["dismissed"])
    topics = []
    for word, entry in counts.items():
        total = sum(entry.values())
        if total >= 2 and word not in dismissed:
            topics.append({"topic": word, "count": total, "sources": {k: v for k, v in entry.items() if v}})
    topics.sort(key=lambda t: (-t["count"], t["topic"]))
    topics = topics[:12]
    profile.set_learned(topics, now)
    return topics


def focus_topics(now: float | None = None) -> list[dict[str, Any]]:
    """The topics to prepare for, most important first: what you wrote (interests, projects) counts most, then what you watch, then
    what the app has learned from your work."""
    now = time.time() if now is None else now
    data = profile.load()
    dismissed = set(data["dismissed"])
    scored: dict[str, dict[str, Any]] = {}

    def add(topic: str, weight: float, origin: str) -> None:
        key = topic.strip().lower()[:80]
        if not key or key in dismissed:
            return
        entry = scored.setdefault(key, {"topic": key, "score": 0.0, "from": origin})
        entry["score"] += weight

    for x in data["interests"]:  # what the user wrote counts above everything the app inferred
        add(x, 10.0, "you")
    for x in data["projects"]:
        add(x, 10.0, "you")
    for w in idle.watches():
        add(w.get("query", ""), 4.0, "watch")
    for t in data["learned"]:
        add(t["topic"], min(float(t["count"]), 5.0), "learned")
    return sorted(scored.values(), key=lambda t: (-t["score"], t["topic"]))[:6]


# ---- preparing ahead -------------------------------------------------------------------------------------------------------

def _prepare_deadlines(data: dict[str, Any], today: str) -> int:
    added = 0
    base = datetime.strptime(today, "%Y-%m-%d").date()
    for d in data["deadlines"]:
        days = (datetime.strptime(d["date"], "%Y-%m-%d").date() - base).days
        if not 0 <= days <= 14 or proactive._already(d["id"]):
            continue
        steps = ("1) check the library for the sources you will cite and save them; 2) draft the outline; "
                 "3) ask the agent to check the draft against those sources")
        proactive.add("prep", f"In {days} days: {d['what']}", f"Due {d['date']}. Work to do before then: {steps}.", {"deadline": d["id"]})
        added += 1
    return added


def _prepare_literature(topics: list[dict[str, Any]], now: float, search: Callable[..., list[dict[str, Any]]] | None) -> int:
    added = 0
    day = time.strftime("%Y-%m-%d", time.localtime(now))
    since = time.strftime("%Y-%m-%d", time.localtime(now - 7 * DAY))
    for t in topics[:3]:
        key = f"brief.prep.{t['topic']}"
        last = float(idle._meta(key, "0") or 0)
        if now - last < 7 * DAY:
            continue
        try:
            hits = (search or idle._search)(t["topic"], since, day)
        except Exception as e:  # logged; the next day tries again
            idle._log("prep", t["topic"], f"search failed: {type(e).__name__}", now)
            continue
        from biomni_ui.papers import papers

        fresh = [h for h in hits if h["title"] and not papers.find_duplicate(h["doi"], h["title"], h["year"])]
        idle._set_meta(key, str(now))
        if fresh:
            shown = fresh[:5]
            lines = [f"- {h['title']} ({h['year'] or 'year not given'})" for h in shown]
            proactive.add("prep", f"{len(fresh)} new papers on “{t['topic']}”",
                          "Found in Europe PMC since " + since + ". Save the ones you want with the button below.\n" + "\n".join(lines),
                          {"topic": t["topic"], "papers": papers.identifiers_to_save(shown)})
            added += 1
    return added


def prepare(now: float | None = None, search: Callable[..., list[dict[str, Any]]] | None = None) -> dict[str, int]:
    """The work done ahead of time: a line for each deadline within two weeks, and (only if you switched it on) the new papers for your
    top topics. Once a day."""
    now = time.time() if now is None else now
    today, _ = _local(now)
    data = profile.load()
    deadlines = _prepare_deadlines(data, today)
    literature = 0
    if data["brief"]["prepare_literature"]:
        literature = _prepare_literature(focus_topics(now), now, search)
    return {"deadlines": deadlines, "literature": literature}


# ---- the brief -------------------------------------------------------------------------------------------------------------

def _waiting_proposals(now: float) -> list[dict[str, Any]]:
    """The chat's proposal cards that wait for a yes. If they cannot be read, the brief is written without this part."""
    try:
        from biomni_ui.agent import assistant

        return assistant.waiting_proposals(now)
    except Exception:
        return []


def compose(now: float | None = None) -> dict[str, Any] | None:
    """Write today's brief once, at the time you set (and never during quiet hours). Returns the item, or None when there is nothing."""
    now = time.time() if now is None else now
    data = profile.load()
    cfg = data["brief"]
    if not cfg["enabled"]:
        return None
    today, minute = _local(now)
    if minute < _minutes(cfg["time"]) or in_quiet(minute, cfg["quiet_start"], cfg["quiet_end"]):
        return None
    if _written_on(today):
        return None
    tune = tuning(now)
    recent = [i for i in proactive.items(200, unseen_only=True) if i["kind"] != "brief" and i["created"] >= now - DAY]
    eligible = [i for i in recent if i["kind"] in REASON and i["kind"] not in tune["suppressed"] and i["kind"] not in tune["cooling"]]
    eligible.sort(key=lambda i: (PRIORITY.index(i["kind"]), -i["created"]))
    chosen = eligible[:tune["cap"]]
    prepared = [i for i in recent if i["kind"] == "prep" and i not in chosen]
    held = [i for i in recent if i not in chosen and i not in prepared]
    soon = []
    base = datetime.strptime(today, "%Y-%m-%d").date()
    for d in data["deadlines"]:
        days = (datetime.strptime(d["date"], "%Y-%m-%d").date() - base).days
        if 0 <= days <= 7:
            soon.append(f"- {d['date']} ({days} days): {d['what']}")
    waiting = _waiting_proposals(now)
    lines: list[str] = []
    if chosen:
        lines.append("For you now")
        lines += [f"- {i['title']} — {REASON[i['kind']]}" for i in chosen]
    if soon:
        lines += ["", "Coming up"] + soon
    if waiting:  # the proposal cards of the chat that wait for a yes (P2-3: the brief joins the proposal stream)
        lines += ["", "Waiting for your yes"] + [f"- {w['text']}" for w in waiting]
    if prepared:
        lines += ["", "Prepared for you"] + [f"- {i['title']}" for i in prepared]
    if held:
        lines += ["", f"Also in the inbox: {len(held)} more item(s), not shown here."]
    if not lines:
        return None
    body = "\n".join(lines)[:1400]
    shown = chosen + prepared
    item = proactive.add("brief", f"Morning brief · {today}", body,
                         {"brief": True, "date": today, "item_ids": [i["id"] for i in shown]})
    for i in shown:
        proactive.mark_seen(i["id"])
    return item


def maybe(now: float | None = None, search: Callable[..., list[dict[str, Any]]] | None = None) -> dict[str, Any]:
    """One check, called from the inbox check every few minutes: the daily learning and preparation, then the brief if it is due.
    A failure in one part is logged and does not stop the others."""
    now = time.time() if now is None else now
    out: dict[str, Any] = {}
    if not profile.proactive_on():
        return {"off": 1}
    today, _ = _local(now)
    try:
        if proactive_jobs.allowed("learn") and idle._meta("brief.learned_day", "") != today:
            learn(now)
            idle._set_meta("brief.learned_day", today)
            out["learned"] = 1
            proactive_jobs.record("learn", today, "topics updated")
        if proactive_jobs.allowed("prepare") and idle._meta("brief.prepared_day", "") != today:
            out["prepared"] = prepare(now, search)
            idle._set_meta("brief.prepared_day", today)
            proactive_jobs.record("prepare", today, ", ".join(f"{k} {v}" for k, v in out["prepared"].items()))
    except Exception as e:  # logged; the brief below still runs
        print(f"preparation failed: {type(e).__name__}: {e}")
    try:
        item = compose(now) if proactive_jobs.allowed("brief") else None
        out["brief"] = 1 if item else 0
        if item:
            proactive_jobs.record("brief", today, "written")
    except Exception as e:
        print(f"morning brief failed: {type(e).__name__}: {e}")
        out["brief"] = 0
    return out
