"""Dates the user states in their own messages ("submit the report by Friday 20 November"), found by the model and kept only when the user says yes.

Once a day the app reads the messages of the last thirty days that it has not read yet (at most ten a day), sends only their text to the
model you chose as the helper model, and keeps the dates it finds as suggestions in the profile. Nothing is added to your dates until you
press "Add"; a suggestion you refuse is not suggested again. Each message is read once. Only your messages are read, never the answers.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import datetime
from typing import Any

from biomni_ui.agent import assist, idle
from biomni_ui.store import notes
from biomni_ui.core import profile

BATCH = 10  # messages read in one scan
WINDOW = 30 * 24 * 3600  # how far back a message can be
DAY = 24 * 3600
MIN_CHARS = 8  # shorter messages ("ok", "continue") have no dates in them
MAX_SCANNED = 400  # how many read messages are remembered
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

SYSTEM = (
    "You find dates the user committed to in their own messages. Each message is numbered. For each message that states a deadline, a "
    "meeting or a date to do something by, output one item: {\"n\": message number, \"what\": a short phrase in the user's language, "
    "\"date\": \"YYYY-MM-DD\"}. Resolve words like 'tomorrow' or 'next Friday' from today's date given below. Leave out anything without a "
    "clear date, and anything that is a question rather than a commitment. Reply with a JSON list only; reply [] when there is nothing."
)


def _fingerprint(what: str, day: str) -> str:
    return hashlib.sha1(f"{what.strip().lower()}|{day}".encode("utf-8")).hexdigest()[:12]


def candidates(now: float, limit: int = BATCH) -> list[dict[str, Any]]:
    """The user's messages of the last thirty days that have not been read yet, newest first."""
    seen = set(_scanned())
    db = notes._connect()
    try:
        rows = db.execute("SELECT id, prompt, created FROM tasks WHERE created > ? ORDER BY created DESC LIMIT 200",
                          (now - WINDOW,)).fetchall()
    finally:
        db.close()
    out = []
    for r in rows:
        text = " ".join(str(r["prompt"] or "").split())
        if r["id"] in seen or len(text) < MIN_CHARS or assist.is_continue(text):
            continue
        out.append({"task_id": r["id"], "text": text[:600]})
        if len(out) >= limit:
            break
    return out


def parse(reply: str, items: list[dict[str, Any]], today: str) -> list[dict[str, Any]]:
    """The model's list, checked: a real message number, a real date that is not in the past, and a short description."""
    start, end = reply.find("["), reply.rfind("]")
    if start < 0 or end <= start:
        return []
    try:
        raw = json.loads(reply[start:end + 1])
    except ValueError:
        return []
    if not isinstance(raw, list):
        return []
    base = datetime.strptime(today, "%Y-%m-%d").date()
    out: list[dict[str, Any]] = []
    for x in raw:
        if not isinstance(x, dict) or not isinstance(x.get("n"), int):
            continue
        n = x["n"]
        if not 1 <= n <= len(items):
            continue
        day = str(x.get("date", "")).strip()
        what = " ".join(str(x.get("what", "")).split())[:200]
        if not DATE.match(day) or not what:
            continue
        try:
            when = datetime.strptime(day, "%Y-%m-%d").date()
        except ValueError:
            continue
        if when < base:  # a date already gone is not something to prepare for
            continue
        out.append({"what": what, "date": day, "task_id": items[n - 1]["task_id"]})
    return out


def _scanned() -> list[str]:
    try:
        return json.loads(idle._meta("commitments.scanned", "[]"))
    except ValueError:
        return []


def _remember(task_ids: list[str]) -> None:
    kept = (_scanned() + task_ids)[-MAX_SCANNED:]
    idle._set_meta("commitments.scanned", json.dumps(kept))


def scan(llm: Any, now: float | None = None, batch: int = BATCH) -> dict[str, Any]:
    """Read the unread messages once and keep the dates found as suggestions. Returns how many were read and suggested."""
    from langchain_core.messages import HumanMessage, SystemMessage

    now = time.time() if now is None else now
    today = time.strftime("%Y-%m-%d", time.localtime(now))
    items = candidates(now, batch)
    if not items:
        return {"read": 0, "suggested": 0}
    listing = "\n".join(f"{i}. {x['text']}" for i, x in enumerate(items, 1))
    reply = llm.invoke([SystemMessage(content=SYSTEM), HumanMessage(content=f"Today: {today}\n\nMessages:\n{listing}")])
    found = parse(str(getattr(reply, "content", reply)), items, today)
    data = profile.load()
    known = {(d["what"].lower(), d["date"]) for d in data["deadlines"]}
    known |= {(p["what"].lower(), p["date"]) for p in data["proposed"]}
    rejected = set(data["rejected"])
    fresh = []
    for f in found:
        key = (f["what"].lower(), f["date"])
        if key in known or _fingerprint(f["what"], f["date"]) in rejected:
            continue
        known.add(key)
        fresh.append({"id": _fingerprint(f["what"], f["date"]) + f["task_id"][:4], **f})
    if fresh:
        profile._store().save({"profile": {"proposed": (data["proposed"] + fresh)[-30:]}})
    _remember([x["task_id"] for x in items])
    return {"read": len(items), "suggested": len(fresh)}


def scan_due(llm: Any, now: float | None = None) -> dict[str, Any] | None:
    """The daily scan, from the background check. One attempt a day, whether or not it found anything."""
    now = time.time() if now is None else now
    today = time.strftime("%Y-%m-%d", time.localtime(now))
    if idle._meta("commitments.day", "") == today:
        return None
    idle._set_meta("commitments.day", today)
    return scan(llm, now)


def accept(proposal_id: str) -> dict[str, Any]:
    """Add a suggested date to your dates (it then appears in the brief and the preparation)."""
    data = profile.load()
    hit = next((p for p in data["proposed"] if p["id"] == proposal_id), None)
    if hit is None:
        raise KeyError(proposal_id)
    deadlines = [{"date": d["date"], "what": d["what"]} for d in data["deadlines"]]
    if (hit["what"].lower(), hit["date"]) not in {(d["what"].lower(), d["date"]) for d in deadlines}:
        deadlines.append({"date": hit["date"], "what": hit["what"]})
    rest = [p for p in data["proposed"] if p["id"] != proposal_id]
    profile.save({"deadlines": deadlines})
    profile._store().save({"profile": {"proposed": rest}})
    return profile.load()


def reject(proposal_id: str) -> dict[str, Any]:
    """Refuse a suggested date: it is removed and not suggested again."""
    data = profile.load()
    hit = next((p for p in data["proposed"] if p["id"] == proposal_id), None)
    if hit is None:
        raise KeyError(proposal_id)
    rest = [p for p in data["proposed"] if p["id"] != proposal_id]
    rejected = (data["rejected"] + [_fingerprint(hit["what"], hit["date"])])[-200:]
    profile._store().save({"profile": {"proposed": rest, "rejected": rejected}})
    return profile.load()
