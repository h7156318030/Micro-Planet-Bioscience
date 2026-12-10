"""Scheduled research tasks: a saved question that runs by itself at a set time.

A job is {id, name, prompt, project_id, schedule, enabled, next_run, last_run, last_task_id, last_conversation_id, last_status,
created, fail_streak, history}. A schedule is one of:
- {"kind": "every", "minutes": N}              every N minutes (5 minutes to 31 days)
- {"kind": "daily", "time": "HH:MM"}           every day at that local time
- {"kind": "weekly", "weekdays": [0..6], "time": "HH:MM"}   0 = Monday; one or more days of the week
- {"kind": "monthly", "day": 1..28, "time": "HH:MM"}        once a month on that day
- {"kind": "once", "date": "YYYY-MM-DD", "time": "HH:MM"}   a single run
Any schedule may carry "until": "YYYY-MM-DD" (the last day it may run).

The scheduler runs inside the Biomni-Desk server, so a job runs only while the server is open. When a job is due but the agent
is busy or not ready, it is not dropped: the check is repeated a minute later. A job that is more than MISSED_SECONDS late
(for example the computer was off) is not started; it is recorded as missed and the next time is planned. A job that fails
MAX_FAILURES times in a row is paused. Each run starts in auto mode (no questions), and its results are saved in the normal
conversation history. The last HISTORY_LIMIT runs of each job are kept in its history.
"""

from __future__ import annotations

import json
import re
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

MIN_MINUTES = 5
MAX_MINUTES = 31 * 24 * 60
RETRY_SECONDS = 60
MISSED_SECONDS = 7 * 24 * 3600  # a run more than a week late is not started
MAX_FAILURES = 3  # consecutive failed starts before the job is paused
MAX_ACTIVE = 10  # enabled jobs at once
HISTORY_LIMIT = 50
_TIME = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_DATE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")


LATE_SECONDS = 180  # a run that starts later than this after its time says so in its history (the computer was asleep, the app was closed, the agent was busy)

# What the loop is doing, for the Schedules page: when it last looked, what it found, and why nothing started. A scheduler that has silently stopped looks exactly like one
# with nothing due, so the page shows these.
STATE: dict[str, Any] = {"started": None, "checked": None, "error": None, "waiting": None}


# Where a job's runs are kept. "own": a project of the job's own, so that one scheduled task never reads another's memory, notes or files (the default).
# "existing": a project the user chose. "shared": the one Scheduled project, for jobs the user wants together.
PROJECT_MODES = ("own", "existing", "shared")


def project_mode(job: dict[str, Any]) -> str:
    """A job saved before this choice existed keeps a project the user had picked for it; otherwise it gets a project of its own."""
    mode = job.get("project_mode")
    if mode in PROJECT_MODES:
        return mode
    return "existing" if job.get("project_id") not in (None, "", "quick", "scheduled") else "own"


class SkipRun(Exception):
    """Raised by the start function when a run cannot start now (agent busy); the job is retried later."""


def _check_time(at: str | None) -> str:
    if not at or not _TIME.match(at):
        raise ValueError("The time must look like 08:30.")
    return at


def _check_date(value: str | None, what: str) -> str:
    if not value or not _DATE.match(value):
        raise ValueError(f"{what} must look like 2026-11-30.")
    return value


def validate(kind: str, minutes: int | None, at: str | None, *, weekdays: list[int] | None = None, day: int | None = None,
             date: str | None = None, until: str | None = None, now: float | None = None) -> dict[str, Any]:
    """Check a schedule and return it in the stored form. Raises ValueError with a message the user can read."""
    now = time.time() if now is None else now
    if kind == "every":
        if minutes is None or not (MIN_MINUTES <= int(minutes) <= MAX_MINUTES):
            raise ValueError(f"The interval must be between {MIN_MINUTES} minutes and 31 days.")
        spec: dict[str, Any] = {"kind": "every", "minutes": int(minutes)}
    elif kind == "daily":
        spec = {"kind": "daily", "time": _check_time(at)}
    elif kind == "weekly":
        days = sorted({int(d) for d in (weekdays or [])})
        if not days or any(d < 0 or d > 6 for d in days):
            raise ValueError("Choose one or more days of the week.")
        spec = {"kind": "weekly", "weekdays": days, "time": _check_time(at)}
    elif kind == "monthly":
        if day is None or not (1 <= int(day) <= 28):
            raise ValueError("The day of the month must be between 1 and 28.")
        spec = {"kind": "monthly", "day": int(day), "time": _check_time(at)}
    elif kind == "once":
        _check_date(date, "The date")
        spec = {"kind": "once", "date": date, "time": _check_time(at)}
        if _at_epoch(spec) <= now:
            raise ValueError("That time has already passed.")
    else:
        raise ValueError("The schedule must be every, daily, weekly, monthly or once.")
    if until:
        spec["until"] = _check_date(until, "The end date")
        if kind != "once" and _end_epoch(spec) <= now:
            raise ValueError("The end date has already passed.")
    return spec


def _at_epoch(schedule: dict[str, Any]) -> float:
    return time.mktime(time.strptime(f"{schedule['date']} {schedule['time']}", "%Y-%m-%d %H:%M"))


def _end_epoch(schedule: dict[str, Any]) -> float:
    """The moment after the last allowed day (the end date counts as a whole day)."""
    return time.mktime(time.strptime(schedule["until"], "%Y-%m-%d")) + 24 * 3600


def _at_time(year: int, month: int, day: int, hour: int, minute: int) -> float:
    return time.mktime((year, month, day, hour, minute, 0, 0, 0, -1))


def next_after(schedule: dict[str, Any], now: float) -> float | None:
    """The next run time after `now`, or None when the schedule has no run left (a one-time run that has passed, or past its end)."""
    kind = schedule["kind"]
    if kind == "every":
        nxt: float | None = now + schedule["minutes"] * 60
    elif kind == "once":
        nxt = _at_epoch(schedule) if _at_epoch(schedule) > now else None
    else:
        hour, minute = (int(x) for x in schedule["time"].split(":"))
        local = time.localtime(now)
        nxt = None
        if kind == "daily":
            candidate = _at_time(local.tm_year, local.tm_mon, local.tm_mday, hour, minute)
            nxt = candidate if candidate > now else candidate + 24 * 3600  # DST changes are rare enough that this is accepted
        elif kind == "weekly":
            wanted = set(schedule["weekdays"])
            for offset in range(0, 8):
                candidate = _at_time(local.tm_year, local.tm_mon, local.tm_mday + offset, hour, minute)
                if candidate > now and time.localtime(candidate).tm_wday in wanted:
                    nxt = candidate
                    break
        elif kind == "monthly":
            for offset in range(0, 3):
                month_index = local.tm_mon - 1 + offset
                year, month = local.tm_year + month_index // 12, month_index % 12 + 1
                candidate = _at_time(year, month, schedule["day"], hour, minute)
                if candidate > now:
                    nxt = candidate
                    break
    if nxt is not None and schedule.get("until") and nxt >= _end_epoch(schedule):
        return None
    return nxt


class ScheduleStore:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()

    def _read(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        try:
            return json.loads(self.path.read_text(encoding="utf-8")).get("jobs", [])
        except (OSError, ValueError):
            return []

    def _write(self, jobs: list[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"jobs": jobs}, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            return self._read()

    def get(self, job_id: str) -> dict[str, Any] | None:
        return next((j for j in self.list() if j["id"] == job_id), None)

    def active_count(self, exclude: str | None = None) -> int:
        return sum(1 for j in self.list() if j.get("enabled") and j["id"] != exclude)

    def create(self, name: str, prompt: str, project_id: str | None, schedule: dict[str, Any], enabled: bool = True, now: float | None = None,
               project_mode: str | None = None) -> dict[str, Any]:
        now = time.time() if now is None else now
        job = {
            "id": uuid.uuid4().hex[:10],
            "name": name.strip() or prompt.strip()[:40],
            "prompt": prompt.strip(),
            "project_id": project_id or "quick",
            **({"project_mode": project_mode} if project_mode in PROJECT_MODES else {}),
            "schedule": schedule,
            "enabled": bool(enabled),
            "created": now,
            "next_run": next_after(schedule, now) if enabled else None,
            "last_run": None,
            "last_task_id": None,
            "last_conversation_id": None,
            "last_status": "",
            "fail_streak": 0,
            "history": [],
        }
        with self._lock:
            jobs = self._read()
            jobs.append(job)
            self._write(jobs)
        return job

    def update(self, job_id: str, name: str, prompt: str, project_id: str | None, schedule: dict[str, Any], enabled: bool, now: float | None = None,
               project_mode: str | None = None) -> dict[str, Any] | None:
        now = time.time() if now is None else now
        with self._lock:
            jobs = self._read()
            job = next((j for j in jobs if j["id"] == job_id), None)
            if job is None:
                return None
            job.update(name=name.strip() or prompt.strip()[:40], prompt=prompt.strip(), project_id=project_id or "quick", schedule=schedule, enabled=bool(enabled))
            if project_mode in PROJECT_MODES:
                job["project_mode"] = project_mode
                if project_mode == "own" and job.get("own_project"):
                    job["project_id"] = job["own_project"]
            job["next_run"] = next_after(schedule, now) if enabled else None
            job["fail_streak"] = 0
            self._write(jobs)
            return job

    def delete(self, job_id: str) -> bool:
        with self._lock:
            jobs = self._read()
            kept = [j for j in jobs if j["id"] != job_id]
            if len(kept) == len(jobs):
                return False
            self._write(kept)
            return True

    def mark(self, job_id: str, **fields: Any) -> None:
        with self._lock:
            jobs = self._read()
            for j in jobs:
                if j["id"] == job_id:
                    j.update(fields)
            self._write(jobs)

    def add_history(self, job_id: str, entry: dict[str, Any]) -> None:
        with self._lock:
            jobs = self._read()
            for j in jobs:
                if j["id"] == job_id:
                    j["history"] = ([*j.get("history", []), entry])[-HISTORY_LIMIT:]
            self._write(jobs)

    def due(self, now: float) -> list[dict[str, Any]]:
        return [j for j in self.list() if j.get("enabled") and j.get("next_run") and j["next_run"] <= now]


def run_due(store: ScheduleStore, start: Callable[[dict[str, Any]], Any], ready: Callable[[], bool], now: float | None = None) -> list[str]:
    """Start every due job the agent can take now. Returns the ids started. Jobs that cannot start are retried in a minute."""
    now = time.time() if now is None else now
    STATE["checked"] = now
    if not ready():
        STATE["waiting"] = "the agent is not ready yet" if store.due(now) else None
        return []
    started: list[str] = []
    for job in store.due(now):
        planned = next_after(job["schedule"], now)
        if now - job["next_run"] > MISSED_SECONDS:  # the computer was off for longer than a week: do not start an old run
            store.mark(job["id"], last_status="missed: more than 7 days late, not started", next_run=planned, enabled=planned is not None)
            store.add_history(job["id"], {"time": now, "status": "missed"})
            continue
        try:
            task = start(job)
        except SkipRun as e:
            store.mark(job["id"], last_status=f"skipped: {str(e)[:120]}", next_run=now + RETRY_SECONDS)
            STATE["waiting"] = f"{job.get('name', '')}: {str(e)[:120]}"
            continue
        except Exception as e:  # a failed start must not stop the other jobs; it is shown on the schedule page
            streak = int(job.get("fail_streak") or 0) + 1
            message = f"failed: {type(e).__name__}: {str(e)[:120]}"
            store.add_history(job["id"], {"time": now, "status": "failed", "detail": message[:160]})
            if streak >= MAX_FAILURES:
                store.mark(job["id"], last_status=f"paused after {MAX_FAILURES} failures in a row: {message}", last_run=now, fail_streak=streak,
                           enabled=False, next_run=None)
            else:
                store.mark(job["id"], last_status=message, last_run=now, fail_streak=streak, next_run=planned)
            continue
        store.mark(
            job["id"],
            last_status="started",
            last_run=now,
            last_task_id=getattr(task, "id", None),
            last_conversation_id=getattr(task, "conversation_id", None),
            next_run=planned,
            fail_streak=0,
            enabled=planned is not None and job["schedule"]["kind"] != "once",
        )
        entry = {"time": now, "status": "started", "task_id": getattr(task, "id", None), "conversation_id": getattr(task, "conversation_id", None)}
        late = now - float(job["next_run"])
        if late > LATE_SECONDS:
            entry["late_seconds"] = int(late)  # it was due earlier: the page says by how much
        store.add_history(job["id"], entry)
        STATE["waiting"] = None
        if planned is None and job["schedule"]["kind"] != "once":
            store.mark(job["id"], last_status="ended: no run left before the end date", enabled=False)
        started.append(job["id"])
    return started


def loop(store: ScheduleStore, start: Callable[[dict[str, Any]], Any], ready: Callable[[], bool], stop: threading.Event, interval: float = 30.0) -> None:
    """Background loop used by the server: checks for due jobs every `interval` seconds until `stop` is set."""
    STATE["started"] = time.time()
    while not stop.is_set():
        try:
            run_due(store, start, ready)
            STATE["error"] = None
        except Exception as e:  # the loop keeps running; the error is shown on the Schedules page until a check succeeds
            STATE["error"] = f"{type(e).__name__}: {str(e)[:160]}"
        stop.wait(interval)


def status(store: ScheduleStore, now: float | None = None, interval: float = 30.0) -> dict[str, Any]:
    """The scheduler as the Schedules page shows it: running (it looked within the last few intervals), when it last looked, the last error, why a due job is waiting, and
    the jobs that are overdue now (due more than a few minutes ago and not started)."""
    now = time.time() if now is None else now
    checked = STATE.get("checked")
    overdue = [{"id": j["id"], "name": j.get("name", ""), "due": j["next_run"]} for j in store.due(now - LATE_SECONDS)]
    return {"running": checked is not None and now - checked < interval * 4, "started": STATE.get("started"), "checked": checked, "error": STATE.get("error"),
            "waiting": STATE.get("waiting"), "overdue": overdue}


def upcoming(jobs: list[dict[str, Any]], now: float, days: int = 14, per_job: int = 30, total: int = 200) -> list[dict[str, Any]]:
    """When the switched-on schedules will run in the next `days` days, soonest first: [{job_id, name, at}]. A job that repeats often is cut at
    `per_job` entries so one every-ten-minutes job does not fill the list."""
    end = now + max(1, min(int(days), 60)) * 86400
    out: list[dict[str, Any]] = []
    for job in jobs:
        if not job.get("enabled"):
            continue
        cursor = now
        for _ in range(per_job):
            nxt = next_after(job["schedule"], cursor)
            if nxt is None or nxt > end:
                break
            out.append({"job_id": job["id"], "name": job.get("name", ""), "at": nxt})
            cursor = nxt
    out.sort(key=lambda r: r["at"])
    return out[:total]
