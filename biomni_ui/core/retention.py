"""S6-3: how long the task list keeps conversations in view (docs/UPGRADE_MASTER_PLAN_2026-11-13.md, S6-3).

The setting is "forever", "30", "60" or "90" (days since a conversation was last updated). A conversation older than that is
archived, not deleted: it moves to the archive view, where it can be restored. A conversation with a running task is never
archived. The check runs at start-up and then every SIX_HOURS.
"""

from __future__ import annotations

import threading
import time
from typing import Callable

DAY = 86400
CHOICES = ("forever", "30", "60", "90")
DEFAULT = "forever"
SIX_HOURS = 6 * 3600


def days_of(choice: str) -> int | None:
    """Days kept for a setting value, or None for "forever" (and for anything unknown: nothing is archived)."""
    return int(choice) if choice in CHOICES and choice != "forever" else None


def archive_old(store, choice: str, now: float | None = None) -> list[str]:
    """Archive the conversations older than the setting allows. Returns the ids that were archived."""
    days = days_of(choice)
    if days is None:
        return []
    now = time.time() if now is None else now
    return store.archive_older_than(now - days * DAY)


def loop(store, get_choice: Callable[[], str], stop: threading.Event, every: float = SIX_HOURS) -> None:
    """Apply the setting now and then every `every` seconds, until `stop` is set. A failure is not fatal: the next round tries again."""
    while not stop.is_set():
        try:
            archive_old(store, get_choice())
        except Exception as e:  # keep the loop alive; the task list just stays as it was
            print(f"retention: {type(e).__name__}: {e}")
        stop.wait(every)
