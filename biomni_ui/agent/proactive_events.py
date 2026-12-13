"""What the proactive agent notices in the app (PLAN.md P2-1 and P2-2).

P2-1 collects events, reading only: a plan item that is overdue or due within a week, and a task that failed, was interrupted or ended in
error in the last day. P2-2 turns each new event into one proposal card in the project's chat: a task the researcher can confirm, so
nothing starts without a yes. The same event is not proposed again for a week (its key is remembered in the app's settings store).
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from datetime import date, timedelta
from typing import Any

DUE_SOON_DAYS = 7
COOLDOWN_S = 7 * 86400  # the same event is not proposed twice within a week
TASK_WINDOW_S = 86400  # failed tasks from the last day
FAILED = ("error", "failed", "interrupted")


def _event(kind: str, project_id: str, subject: str, title: str, detail: str) -> dict[str, Any]:
    return {"key": f"{kind}:{subject}", "kind": kind, "project": project_id, "subject": subject, "title": title, "detail": detail}


def plan_events(project_id: str, today: date) -> list[dict[str, Any]]:
    """The plan items of one project that are overdue, or due within DUE_SOON_DAYS and not done."""
    from biomni_ui.store import plans

    out: list[dict[str, Any]] = []

    def walk(nodes: list[dict[str, Any]]) -> None:
        for n in nodes:
            if n.get("status") != "done" and n.get("due"):
                due = date.fromisoformat(n["due"])
                if n.get("overdue"):
                    out.append(_event("plan_overdue", project_id, n["id"], n["title"], f"due {n['due']}"))
                elif today <= due <= today + timedelta(days=DUE_SOON_DAYS):
                    out.append(_event("plan_due_soon", project_id, n["id"], n["title"], f"due {n['due']}"))
            walk(n.get("children") or [])

    walk(plans.plan(project_id, today.isoformat())["items"])
    return out


def task_events(db: Any, now: float) -> list[dict[str, Any]]:
    """Tasks of any project that failed, were interrupted or ended in error in the last day."""
    marks = ",".join("?" for _ in FAILED)
    rows = db.execute(
        f"SELECT t.id, t.prompt, t.status, c.project_id FROM tasks t JOIN conversations c ON c.id = t.conversation_id "
        f"WHERE t.status IN ({marks}) AND t.created >= ?",
        (*FAILED, now - TASK_WINDOW_S),
    ).fetchall()
    return [_event("task_failed", r["project_id"], r["id"], " ".join(str(r["prompt"]).split())[:80], f"status {r['status']}") for r in rows]


def _project_of_task(db: Any, task_id: str) -> str | None:
    row = db.execute("SELECT c.project_id AS project_id FROM tasks t JOIN conversations c ON c.id = t.conversation_id WHERE t.id = ?",
                     (task_id,)).fetchone()
    return row["project_id"] if row else None


def inbox_events(db: Any, now: float) -> list[dict[str, Any]]:
    """Two kinds the background checks already write to the inbox, read here in the last day: a watched question whose result changed
    (kind 'watch', watch_hit) and a running task that has gone quiet (kind 'monitor', task_stuck). Each belongs to the task's project."""
    try:
        rows = db.execute("SELECT id, kind, title, body, link FROM inbox WHERE kind IN ('watch', 'monitor', 'files') AND created >= ? ORDER BY created",
                          (now - TASK_WINDOW_S,)).fetchall()
    except sqlite3.OperationalError as e:  # a database that has no inbox yet has nothing to read here
        if "no such table" in str(e):
            return []
        raise
    out: list[dict[str, Any]] = []
    for r in rows:
        link = json.loads(r["link"] or "{}")
        if r["kind"] == "files":  # the project file index: new results this week (kind file_added)
            project_id = str(link.get("project_id") or "")
            if int(link.get("new") or 0) > 0 and project_id and project_id != "quick":
                out.append(_event("file_added", project_id, r["id"], str(r["title"])[:80], f"{int(link['new'])} new this week"))
            continue
        if r["kind"] == "watch":
            kind, task_id = "watch_hit", link.get("task_id")
        else:
            kind, task_id = "task_stuck", link.get("monitor_task")
        project_id = _project_of_task(db, task_id) if task_id else None
        if not project_id:
            continue
        detail = " ".join(str(r["body"] or "").split())[:120]
        out.append(_event(kind, project_id, task_id if kind == "task_stuck" else r["id"], str(r["title"])[:80], detail))
    return out


def collect(db: Any, project_ids: list[str], now: float | None = None) -> list[dict[str, Any]]:
    """Every event right now, for the given projects plus the task failures, watch hits and quiet tasks. Reading only; nothing is changed."""
    now = time.time() if now is None else now
    today = date.fromtimestamp(now)
    out: list[dict[str, Any]] = []
    for pid in project_ids:
        if pid != "quick":
            out.extend(plan_events(pid, today))
    out.extend(task_events(db, now))
    out.extend(inbox_events(db, now))
    return out


PROMPTS = {
    "plan_overdue": "检查计划项「{title}」为什么逾期（{detail}），给出调整建议。不要修改计划，等我确认。",
    "plan_due_soon": "计划项「{title}」即将到期（{detail}）。检查它的进展，给出下一步建议。不要修改计划。",
    "task_failed": "分析失败的任务「{title}」（{detail}）的原因，给出修复建议。不要自动重新运行。",
    "watch_hit": "关注项「{title}」的结果有变化（{detail}）。比较新旧结果，说明变化的要点。不要重新运行任务。",
    "task_stuck": "任务「{title}」长时间没有新进展（{detail}）。检查它卡在哪一步，给出处理建议。不要自动重启。",
    "file_added": "项目有新的结果文件（{detail}，{title}）。列出这些新文件，说明各自与计划的关系。不要改动或删除文件。",
}
TEXTS = {
    "plan_overdue": "计划项「{title}」已逾期（{detail}）。要我看看原因并给出调整建议吗？",
    "plan_due_soon": "计划项「{title}」快到期了（{detail}）。要我检查一下进展吗？",
    "task_failed": "任务「{title}」{detail}。要我分析原因并给出修复建议吗？",
    "watch_hit": "关注项「{title}」有新结果（{detail}）。要我比较新旧结果并说明变化吗？",
    "task_stuck": "任务「{title}」好像卡住了（{detail}）。要我看看它卡在哪一步吗？",
    "file_added": "{title}：{detail}。要我看看这些新文件吗？",
}


MIN_BATCH = 3  # unfiled papers needed before a filing proposal (P8)
DAILY_CAP = 3  # at most this many proposals a day, so the agent does not crowd the chat (P2-5)
QUIET_FROM, QUIET_TO = 23, 7  # local hours with no proposals: the events wait for the morning (P2-5)


def quiet(now: float) -> bool:
    """True inside the quiet hours (from QUIET_FROM until QUIET_TO, across midnight)."""
    hour = time.localtime(now).tm_hour
    return hour >= QUIET_FROM or hour < QUIET_TO


def library_event(papers: list[dict[str, Any]], suggestion: dict[str, Any]) -> list[dict[str, Any]]:
    """The unfiled papers as one event (P8), when there are enough of them. Its key is the set of papers, so a new paper makes a new event."""
    if len(papers) < MIN_BATCH:
        return []
    ids = sorted(p["id"] for p in papers)
    digest = hashlib.sha1(",".join(ids).encode("utf-8")).hexdigest()[:12]
    target = suggestion["name"]
    text = f"有 {len(ids)} 篇文献还没有归入合集。建议归入「{target}」。要我归类吗？"
    action = {"name": "classify", "label": "File papers into a collection", "by": "agent",
              "args": {"collection_id": suggestion.get("collection_id") or "", "name": target, "paper_ids": json.dumps(ids)}}
    return [{"key": f"papers_unfiled:{digest}", "kind": "papers_unfiled", "project": "quick", "subject": digest, "title": target,
             "detail": f"{len(ids)} papers", "text": text, "action": action}]


def propose(events: list[dict[str, Any]], store: Any, now: float | None = None) -> list[str]:
    """One proposal card per new event, in its project's chat. `store` supplies the chat writer and the memory of what was already
    proposed: {"append": fn(project_id, text, meta), "seen": fn(key) -> float or None, "mark": fn(key, when),
    "today": fn() -> int (proposals made today), "bump": fn() (counts one more)}. Returns the keys proposed."""
    now = time.time() if now is None else now
    done: list[str] = []
    for ev in events:
        if int(store["today"]()) >= DAILY_CAP:
            break
        last = store["seen"](ev["key"])
        if last is not None and now - last < COOLDOWN_S:
            continue
        if ev.get("action"):  # an event that brings its own card and action (P8: papers to file); nothing runs before the yes
            meta = {"action": ev["action"], "status": "pending", "result": ""}
            store["append"](ev["project"], ev["text"], meta)
        else:
            values = {"title": ev["title"], "detail": ev["detail"]}
            meta = {"action": {"name": "task", "args": {"prompt": PROMPTS[ev["kind"]].format(**values)}, "label": "Start a task in the project",
                               "by": "agent"}, "status": "pending", "result": ""}
            store["append"](ev["project"], TEXTS[ev["kind"]].format(**values), meta)
        store["mark"](ev["key"], now)
        store["bump"]()
        done.append(ev["key"])
    return done
