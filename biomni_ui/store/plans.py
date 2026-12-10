"""A project's plan: its period, goals, milestones and tasks (a task can sit under a goal, a milestone or another task), progress and
tracking, acceptance against criteria, a retrospective, and the schedule that follows from the dates and dependencies.

Everything is kept in the app's database (migrations 22 and 24). A goal, milestone, task or acceptance criterion is one row in project_items.
A parent's progress is the average of the parts under it; a row marked done counts as 100. Dates are YYYY-MM-DD strings, so they compare as
text. A task or milestone may start after another one (`after_id`): its forecast start then waits for that one to finish.
"""

from __future__ import annotations

import contextlib
import time
import uuid
from datetime import date, datetime, timedelta
from typing import Any

from biomni_ui.store import notes

KINDS = ("goal", "milestone", "task", "criterion")
STATUSES = ("todo", "doing", "done", "blocked")
RETRO_KINDS = ("worked", "improve", "lesson")
# Which kinds a kind may sit under. Goals and criteria are always top level; a criterion has no parts and only ever means done or not.
PARENT_KINDS = {"goal": (), "milestone": ("goal",), "task": ("goal", "milestone", "task"), "criterion": ()}
EDITABLE = ("title", "detail", "start", "due", "status", "progress", "parent_id", "after_id")
STALE_DAYS = 14  # an item in progress that nobody has touched for this long is reported


def _connect():
    return notes._connect()  # the app's one database, brought up to date on first use


@contextlib.contextmanager
def _write():
    db = _connect()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _date(value: str, field: str) -> str:
    text = (value or "").strip()
    if not text:
        return ""
    try:
        date.fromisoformat(text)
    except ValueError as e:
        raise ValueError(f"{field} must be a real date, like 2026-11-30") from e
    return text


def _text(value: str, field: str, limit: int, required: bool = False) -> str:
    text = (value or "").strip()
    if required and not text:
        raise ValueError(f"{field} cannot be empty")
    if len(text) > limit:
        raise ValueError(f"{field} is longer than {limit} characters")
    return text


def _choice(value: str, options: tuple[str, ...], field: str) -> str:
    if value not in options:
        raise ValueError(f"{field} must be one of: {', '.join(options)}")
    return value


def _percent(value: int) -> int:
    if not isinstance(value, int) or not 0 <= value <= 100:
        raise ValueError("progress must be a whole number from 0 to 100")
    return value


def _status(kind: str, status: str) -> str:
    status = _choice(status, STATUSES, "status")
    if kind == "criterion" and status not in ("todo", "done"):
        raise ValueError("A criterion is either done or not done yet")
    return status


def _fetch(db, project_id: str, item_id: str) -> dict[str, Any]:
    row = db.execute("SELECT * FROM project_items WHERE id = ? AND project_id = ?", (item_id, project_id)).fetchone()
    if row is None:
        raise KeyError("That item is not in this project")
    return dict(row)


def _check_parent(db, project_id: str, kind: str, parent_id: str, item_id: str = "") -> None:
    if not parent_id:
        return
    try:
        parent = _fetch(db, project_id, parent_id)
    except KeyError as e:
        raise ValueError("The item it would sit under is not in this project") from e
    if parent["kind"] not in PARENT_KINDS[kind]:
        allowed = ", ".join(PARENT_KINDS[kind]) or "nothing (it is always top level)"
        raise ValueError(f"A {kind} can sit under {allowed}, not under a {parent['kind']}")
    # Walk up from the new parent: reaching the item itself would make a loop.
    seen: set[str] = set()
    cursor: dict[str, Any] | None = parent
    while cursor is not None and cursor["id"] not in seen:
        if cursor["id"] == item_id:
            raise ValueError("An item cannot sit under one of its own parts")
        seen.add(cursor["id"])
        cursor = _fetch(db, project_id, cursor["parent_id"]) if cursor["parent_id"] else None


def _check_after(db, project_id: str, kind: str, after_id: str, item_id: str = "") -> None:
    """An item may start after another one of the project's work items (not a goal or a criterion), and never after itself or after
    something that waits for it."""
    if not after_id:
        return
    if kind == "criterion" or kind == "goal":
        raise ValueError("Only milestones and tasks can wait for another item")
    try:
        before = _fetch(db, project_id, after_id)
    except KeyError as e:
        raise ValueError("The item it should start after is not in this project") from e
    if before["kind"] in ("goal", "criterion"):
        raise ValueError("A milestone or task can only start after another milestone or task")
    seen: set[str] = set()
    cursor: dict[str, Any] | None = before
    while cursor is not None and cursor["id"] not in seen:
        if cursor["id"] == item_id:
            raise ValueError("An item cannot wait for an item that waits for it")
        seen.add(cursor["id"])
        cursor = _fetch(db, project_id, cursor["after_id"]) if cursor["after_id"] else None


def _tree(rows: list[dict[str, Any]], today: str) -> list[dict[str, Any]]:
    """The items as a tree, top level first. Each node carries its parts, its stored progress, the progress it shows (the average of its
    parts when it has any, 100 once done) and whether its due date has passed while it is not done."""
    ids = {r["id"] for r in rows}
    kids: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        kids.setdefault(r["parent_id"] if r["parent_id"] in ids else "", []).append(r)

    def build(row: dict[str, Any]) -> dict[str, Any]:
        children = [build(c) for c in kids.get(row["id"], [])]
        done = row["status"] == "done"
        if done:
            shown = 100
        elif children:
            shown = round(sum(c["effective"] for c in children) / len(children))
        else:
            shown = row["progress"]
        return {
            "id": row["id"],
            "parent_id": row["parent_id"],
            "after_id": row.get("after_id") or "",
            "kind": row["kind"],
            "title": row["title"],
            "detail": row["detail"],
            "start": row.get("start") or "",
            "due": row["due"],
            "status": row["status"],
            "progress": row["progress"],
            "effective": shown,
            "overdue": bool(row["due"]) and row["due"] < today and not done and row["kind"] != "criterion",
            "updated": row.get("updated") or 0,
            "children": children,
        }

    return [build(r) for r in kids.get("", [])]


def _walk(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for n in nodes:
        out.append(n)
        out.extend(_walk(n["children"]))
    return out


def _summary(roots: list[dict[str, Any]]) -> dict[str, Any]:
    everything = _walk(roots)
    work = [n for n in everything if n["kind"] != "criterion"]
    criteria = [n for n in everything if n["kind"] == "criterion"]
    top = [n for n in roots if n["kind"] != "criterion"]
    criteria_done = sum(1 for c in criteria if c["status"] == "done")
    return {
        "percent": round(sum(n["effective"] for n in top) / len(top)) if top else 0,
        "total": len(work),
        "done": sum(1 for n in work if n["status"] == "done"),
        "overdue": sum(1 for n in work if n["overdue"]),
        "criteria_total": len(criteria),
        "criteria_done": criteria_done,
        "all_criteria_met": criteria_done == len(criteria),
    }


def _ensure_plan(db, project_id: str) -> None:
    db.execute(
        "INSERT OR IGNORE INTO project_plans (project_id, start_date, end_date, accepted_at, accept_note, updated) VALUES (?, '', '', NULL, '', ?)",
        (project_id, time.time()),
    )


# ------------------------------------------------------------------------------------------------ the schedule

def _day(ts: float | None) -> date:
    return datetime.fromtimestamp(ts or time.time()).date()


def schedule(rows: list[dict[str, Any]], start_date: str, end_date: str, today: str) -> dict[str, Any]:
    """The schedule the dates and dependencies give, and where the project stands against it.

    Each work item (a task or milestone with no parts) has a planned window: its start (or the day it was made) and its due date (or the
    project's end). Its remaining work is the part of the window not yet done. It starts when it is planned to, or when the item it waits for
    is forecast to finish, whichever is later; its forecast end is that start plus the remaining work. The project's forecast end is the
    latest of those. Nothing here changes the plan; it says what the current dates and progress imply."""
    t = date.fromisoformat(today)
    by_id = {r["id"]: r for r in rows}
    parents = {r["parent_id"] for r in rows if r["parent_id"]}
    units = {r["id"]: r for r in rows if r["kind"] in ("task", "milestone") and r["id"] not in parents}
    proj_start = date.fromisoformat(start_date) if start_date else None
    proj_end = date.fromisoformat(end_date) if end_date else None
    memo: dict[str, dict[str, Any]] = {}

    def window(r: dict[str, Any]) -> tuple[date, date]:
        ps = date.fromisoformat(r["start"]) if r.get("start") else (proj_start or _day(r.get("created")))
        pe = date.fromisoformat(r["due"]) if r.get("due") else (proj_end or ps + timedelta(days=7))
        return ps, max(pe, ps)

    def forecast(uid: str, guard: frozenset = frozenset()) -> dict[str, Any]:
        if uid in memo:
            return memo[uid]
        r = units[uid]
        ps, pe = window(r)
        dur = max(1, (pe - ps).days)
        done = r["status"] == "done"
        remaining = 0 if done else max(1, round(dur * (1 - r["progress"] / 100)))
        pred = r.get("after_id") or ""
        pred_end = None
        if pred in units and pred not in guard:
            pred_end = date.fromisoformat(forecast(pred, guard | {uid})["forecast_end"])
        if done:
            fs, fe = ps, pe
        else:
            fs = max(t, pred_end or t)
            fe = fs + timedelta(days=remaining)
        expected = 0 if t < ps else min(100, round(100 * (t - ps).days / dur))
        out = {
            "id": uid, "title": r["title"], "status": r["status"], "progress": r["progress"],
            "start": ps.isoformat(), "end": pe.isoformat(), "forecast_start": fs.isoformat(), "forecast_end": fe.isoformat(),
            "expected": expected, "after_id": pred if pred in units else "", "done": done,
            "overdue": (not done) and pe < t, "late": (not done) and fe > pe,
            "behind": (not done) and t >= ps and r["progress"] < expected - 10,
            "blocked": r["status"] == "blocked",
            "stale": r["status"] == "doing" and (time.time() - (r.get("updated") or time.time())) > STALE_DAYS * 86400,
            "due_soon": (not done) and t <= pe <= t + timedelta(days=7),
        }
        memo[uid] = out
        return out

    items = [forecast(uid) for uid in units]
    planned_end = proj_end or (max((date.fromisoformat(i["end"]) for i in items), default=None))
    forecast_end = max((date.fromisoformat(i["forecast_end"]) for i in items), default=None)
    slip = (forecast_end - planned_end).days if (forecast_end and planned_end) else 0
    critical: list[str] = []
    if items:
        last = max(items, key=lambda i: i["forecast_end"])
        chain = [last]
        seen = {last["id"]}
        while chain[0]["after_id"] and chain[0]["after_id"] not in seen and chain[0]["after_id"] in units:
            seen.add(chain[0]["after_id"])
            chain.insert(0, memo[chain[0]["after_id"]] | {"id": chain[0]["after_id"]})
        critical = [c["title"] for c in chain]
    done_recent = sum(1 for r in units.values() if r["status"] == "done" and r.get("updated") and time.time() - r["updated"] <= 14 * 86400)
    open_units = [i for i in items if not i["done"]]
    if not items:
        risk = "no_items"
    elif slip > 0:
        risk = "late"
    elif any(i["overdue"] or i["behind"] or i["blocked"] for i in items):
        risk = "at_risk"
    else:
        risk = "on_track"
    suggestions: list[dict[str, Any]] = []
    overdue = [i["title"] for i in open_units if i["overdue"]]
    if overdue:
        suggestions.append({"kind": "overdue", "titles": overdue[:6]})
    if slip > 0 and forecast_end and planned_end:
        suggestions.append({"kind": "slip", "days": slip, "forecast": forecast_end.isoformat(), "planned": planned_end.isoformat()})
    for i in open_units:
        if i["behind"]:
            suggestions.append({"kind": "behind", "title": i["title"], "progress": i["progress"], "expected": i["expected"]})
    blocked = [i["title"] for i in items if i["blocked"]]
    if blocked:
        suggestions.append({"kind": "blocked", "titles": blocked[:6]})
    stale = [i["title"] for i in items if i["stale"]]
    if stale:
        suggestions.append({"kind": "stale", "titles": stale[:6]})
    soon = [i["title"] for i in open_units if i["due_soon"]]
    if soon:
        suggestions.append({"kind": "due_soon", "titles": soon[:6]})
    return {
        "today": today,
        "risk": risk,
        "forecast_end": forecast_end.isoformat() if forecast_end else "",
        "planned_end": planned_end.isoformat() if planned_end else "",
        "slip_days": slip,
        "critical_path": critical,
        "velocity_per_week": round(done_recent / 2, 1),
        "items": items,
        "suggestions": suggestions,
    }


# ------------------------------------------------------------------------------------------------ reading

def plan(project_id: str, today: str | None = None) -> dict[str, Any]:
    """Everything the project page shows about the plan. `today` is YYYY-MM-DD (the server's date when not given)."""
    today = today or date.today().isoformat()
    db = _connect()
    try:
        head = db.execute(
            "SELECT start_date, end_date, accepted_at, accept_note FROM project_plans WHERE project_id = ?", (project_id,)
        ).fetchone()
        rows = [dict(r) for r in db.execute("SELECT * FROM project_items WHERE project_id = ? ORDER BY position, created", (project_id,))]
        retros = [dict(r) for r in db.execute(
            "SELECT id, kind, text, created FROM project_retros WHERE project_id = ? ORDER BY created", (project_id,)
        )]
    finally:
        db.close()
    roots = _tree(rows, today)
    start_date = head["start_date"] if head else ""
    end_date = head["end_date"] if head else ""
    return {
        "start_date": start_date,
        "end_date": end_date,
        "accepted_at": head["accepted_at"] if head else None,
        "accept_note": head["accept_note"] if head else "",
        "today": today,
        "items": roots,
        "retros": retros,
        "progress": _summary(roots),
        "schedule": schedule(rows, start_date, end_date, today),
    }


def brief(project_id: str, today: str | None = None) -> str:
    """A few plain lines about the plan, for the proactive agent's context. Empty when the project has no plan yet."""
    p = plan(project_id, today)
    if not (p["items"] or p["start_date"] or p["end_date"] or p["retros"]):
        return ""
    pr = p["progress"]
    sc = p["schedule"]
    lines = []
    if p["start_date"] or p["end_date"]:
        lines.append(f"Period: {p['start_date'] or '?'} to {p['end_date'] or '?'}.")
    lines.append(f"Progress: {pr['percent']}% ({pr['done']} of {pr['total']} items done, {pr['overdue']} overdue).")
    if sc["forecast_end"]:
        lines.append(f"Forecast finish: {sc['forecast_end']} ({'late by ' + str(sc['slip_days']) + ' days' if sc['slip_days'] > 0 else 'on time or early'}); risk: {sc['risk']}.")
    overdue = [n["title"] for n in _walk(p["items"]) if n["overdue"]][:5]
    if overdue:
        lines.append("Overdue: " + "; ".join(overdue) + ".")
    lines.append(
        "Accepted." if p["accepted_at"] else f"Not accepted yet ({pr['criteria_done']} of {pr['criteria_total']} acceptance criteria met)."
    )
    return "\n".join(lines)


# ------------------------------------------------------------------------------------------------ changing

def set_dates(project_id: str, start: str, end: str) -> None:
    start, end = _date(start, "start_date"), _date(end, "end_date")
    if start and end and start > end:
        raise ValueError("end_date is before start_date")
    with _write() as db:
        _ensure_plan(db, project_id)
        db.execute("UPDATE project_plans SET start_date = ?, end_date = ?, updated = ? WHERE project_id = ?", (start, end, time.time(), project_id))


def add_item(
    project_id: str,
    kind: str,
    title: str,
    parent_id: str = "",
    detail: str = "",
    due: str = "",
    status: str = "todo",
    progress: int = 0,
    start: str = "",
    after_id: str = "",
) -> str:
    kind = _choice(kind, KINDS, "kind")
    title = _text(title, "title", 200, required=True)
    detail = _text(detail, "detail", 2000)
    due = _date(due, "due")
    start = _date(start, "start")
    if start and due and start > due:
        raise ValueError("start is after the due date")
    status = _status(kind, status)
    progress = 100 if status == "done" else _percent(progress)
    item_id = uuid.uuid4().hex[:12]
    now = time.time()
    with _write() as db:
        _check_parent(db, project_id, kind, parent_id)
        _check_after(db, project_id, kind, after_id)
        position = db.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM project_items WHERE project_id = ?", (project_id,)).fetchone()[0]
        db.execute(
            "INSERT INTO project_items (id, project_id, parent_id, kind, title, detail, start, due, status, progress, position, created, updated, after_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (item_id, project_id, parent_id, kind, title, detail, start, due, status, progress, position, now, now, after_id),
        )
    return item_id


def update_item(project_id: str, item_id: str, **changes: Any) -> None:
    unknown = set(changes) - set(EDITABLE)
    if unknown:
        raise ValueError(f"cannot change: {', '.join(sorted(unknown))}")
    with _write() as db:
        cur = _fetch(db, project_id, item_id)  # KeyError when the item is not in this project
        kind = cur["kind"]
        title = _text(changes["title"], "title", 200, required=True) if "title" in changes else cur["title"]
        detail = _text(changes["detail"], "detail", 2000) if "detail" in changes else cur["detail"]
        due = _date(changes["due"], "due") if "due" in changes else cur["due"]
        start = _date(changes["start"], "start") if "start" in changes else cur["start"]
        if start and due and start > due:
            raise ValueError("start is after the due date")
        if "status" in changes:
            status = _status(kind, changes["status"])
            progress = 100 if status == "done" else (0 if cur["status"] == "done" else cur["progress"])
            if "progress" in changes:
                progress = _percent(changes["progress"])
        elif "progress" in changes:
            if kind == "criterion":
                raise ValueError("A criterion is either done or not done yet, it has no progress")
            progress = _percent(changes["progress"])
            status = "done" if progress == 100 else ("doing" if cur["status"] == "done" else cur["status"])
        else:
            status, progress = cur["status"], cur["progress"]
        if status == "done":
            progress = 100
        parent_id = cur["parent_id"]
        if "parent_id" in changes:
            parent_id = changes["parent_id"] or ""
            _check_parent(db, project_id, kind, parent_id, item_id)
        after_id = cur["after_id"] or ""
        if "after_id" in changes:
            after_id = changes["after_id"] or ""
            _check_after(db, project_id, kind, after_id, item_id)
        db.execute(
            "UPDATE project_items SET title = ?, detail = ?, start = ?, due = ?, status = ?, progress = ?, parent_id = ?, after_id = ?, updated = ? "
            "WHERE id = ? AND project_id = ?",
            (title, detail, start, due, status, progress, parent_id, after_id, time.time(), item_id, project_id),
        )


def delete_item(project_id: str, item_id: str) -> int:
    """Removes the item and every part under it. Returns how many items went. Items that waited for one of them stop waiting."""
    with _write() as db:
        _fetch(db, project_id, item_id)
        under: dict[str, list[str]] = {}
        for r in db.execute("SELECT id, parent_id FROM project_items WHERE project_id = ?", (project_id,)):
            under.setdefault(r["parent_id"], []).append(r["id"])
        gone = {item_id}
        frontier = [item_id]
        while frontier:
            for child in under.get(frontier.pop(), []):
                if child not in gone:
                    gone.add(child)
                    frontier.append(child)
        db.executemany("DELETE FROM project_items WHERE id = ? AND project_id = ?", [(i, project_id) for i in gone])
        for i in gone:
            db.execute("UPDATE project_items SET after_id = '' WHERE after_id = ? AND project_id = ?", (i, project_id))
    return len(gone)


def accept(project_id: str, note: str = "") -> None:
    """Signs the project off. Refused while any acceptance criterion is not done."""
    note = _text(note, "note", 1000)
    with _write() as db:
        _ensure_plan(db, project_id)
        counts = db.execute(
            "SELECT COUNT(*) AS n, COALESCE(SUM(status = 'done'), 0) AS d FROM project_items WHERE project_id = ? AND kind = 'criterion'",
            (project_id,),
        ).fetchone()
        if counts["n"] and counts["d"] < counts["n"]:
            raise ValueError("Not every acceptance criterion is done yet")
        now = time.time()
        db.execute("UPDATE project_plans SET accepted_at = ?, accept_note = ?, updated = ? WHERE project_id = ?", (now, note, now, project_id))


def reopen(project_id: str) -> None:
    with _write() as db:
        _ensure_plan(db, project_id)
        db.execute("UPDATE project_plans SET accepted_at = NULL, accept_note = '', updated = ? WHERE project_id = ?", (time.time(), project_id))


def add_retro(project_id: str, kind: str, text: str) -> str:
    kind = _choice(kind, RETRO_KINDS, "kind")
    text = _text(text, "text", 1000, required=True)
    retro_id = uuid.uuid4().hex[:12]
    with _write() as db:
        db.execute("INSERT INTO project_retros (id, project_id, kind, text, created) VALUES (?,?,?,?,?)", (retro_id, project_id, kind, text, time.time()))
    return retro_id


def delete_retro(project_id: str, retro_id: str) -> None:
    with _write() as db:
        cur = db.execute("DELETE FROM project_retros WHERE id = ? AND project_id = ?", (retro_id, project_id))
        if cur.rowcount == 0:
            raise KeyError("That note is not in this project")


def delete_project(project_id: str) -> None:
    """Called when a project is deleted: its plan goes with it."""
    with _write() as db:
        for table in ("project_items", "project_retros", "project_plans"):
            db.execute(f"DELETE FROM {table} WHERE project_id = ?", (project_id,))
