"""What the proactive agent is doing right now: its background jobs and the commands it is running.

The jobs run inside the app's server process, so the list lives in memory: a job is listed from the moment it starts until it ends, and is
then gone (its result is kept where it went: the inbox, the chat, the memory). Tasks are not kept here; they are read from the task records,
which are the researcher's and the agent's alike.
"""

from __future__ import annotations

import threading
import time
import uuid
from contextlib import contextmanager
from typing import Iterator

_lock = threading.Lock()
_running: dict[str, dict] = {}


@contextmanager
def track(kind: str, title: str, subject: str = "") -> Iterator[str]:
    """Lists a job while its block runs. `kind` is "job" for the background work, or "command" for an action the researcher gave in the chat;
    `title` is the job's name; `subject` is the project it works for ("" for none)."""
    rid = uuid.uuid4().hex[:12]
    with _lock:
        _running[rid] = {"id": rid, "kind": kind, "title": title, "subject": subject, "started": time.time()}
    try:
        yield rid
    finally:
        with _lock:
            _running.pop(rid, None)


def running(subjects: set[str] | None = None) -> list[dict]:
    """The jobs running now, newest first. With `subjects`: only those for these projects, and those that work for no project."""
    with _lock:
        items = [dict(v) for v in _running.values()]
    if subjects is not None:
        items = [x for x in items if x["subject"] in subjects or x["subject"] == ""]
    return sorted(items, key=lambda x: x["started"], reverse=True)


def get(rid: str) -> dict | None:
    with _lock:
        item = _running.get(rid)
    return dict(item) if item else None
