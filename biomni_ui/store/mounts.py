"""Which skills, connectors and apps a project works with: the base ones every project has, and the optional ones a project mounts.

Each resource has one flag, base or optional, and each project can mount or unmount it:

- A base resource is on every project. A project can unmount it.
- An optional resource is on a project only when that project mounts it.

Skills, MCP servers, database connectors and the datasets of the data lake start as base, so nothing changes until the user makes one optional; apps start as optional (an app is started only on a project that mounts it).
The same rule is applied where the agent looks things up: the skills it can find and load, the connectors it can call, the apps it can start, the datasets its catalogue lists.
"""

from __future__ import annotations

import contextvars
import os
import re
from typing import Any, Iterable

from biomni_ui.store import notes

KINDS = ("skill", "mcp", "connector", "app", "dataset", "tool")
DEFAULT_BASE = {"skill": True, "mcp": True, "connector": True, "app": False, "dataset": True, "tool": True}


def default_base(kind: str, ref: str) -> bool:
    """Whether a resource with no flag of its own is base: its kind's default, except the tool groups that are extensions (ToolUniverse)."""
    if kind == "tool":
        from biomni_ui.agent import tool_groups

        return ref not in tool_groups.DEFAULT_OFF
    return DEFAULT_BASE.get(kind, True)


def auto_enabled() -> bool:
    """On-demand mounting: a resource that is not mounted on the project is still reachable when the agent asks for it by name (it is then mounted for that task, and
    counted). BIOMNI_AUTO_MOUNT=0 turns it off, and then an unmounted resource stays out of reach."""
    return os.environ.get("BIOMNI_AUTO_MOUNT", "1") != "0"


def _db():
    db = notes._connect()
    db.execute("CREATE TABLE IF NOT EXISTS resource_flags (kind TEXT NOT NULL, ref TEXT NOT NULL, base INTEGER NOT NULL, PRIMARY KEY (kind, ref))")
    db.execute("CREATE TABLE IF NOT EXISTS resource_mounts (project_id TEXT NOT NULL, kind TEXT NOT NULL, ref TEXT NOT NULL, mounted INTEGER NOT NULL, PRIMARY KEY (project_id, kind, ref))")
    return db


def _check(kind: str) -> str:
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    return kind


def set_base(kind: str, ref: str, base: bool) -> None:
    db = _db()
    try:
        db.execute("INSERT INTO resource_flags (kind, ref, base) VALUES (?,?,?) ON CONFLICT(kind, ref) DO UPDATE SET base=excluded.base", (_check(kind), ref, 1 if base else 0))
        db.commit()
    finally:
        db.close()


def set_mount(project_id: str, kind: str, ref: str, mounted: bool) -> None:
    db = _db()
    try:
        db.execute("INSERT INTO resource_mounts (project_id, kind, ref, mounted) VALUES (?,?,?,?) ON CONFLICT(project_id, kind, ref) DO UPDATE SET mounted=excluded.mounted",
                   (project_id or "quick", _check(kind), ref, 1 if mounted else 0))
        db.commit()
    finally:
        db.close()


def state(project_id: str, kind: str | None = None) -> dict[str, dict[str, Any]]:
    """{kind:ref: {base, mounted}} for the resources that have a flag or a mount on the project (the rest follow their kind's default)."""
    db = _db()
    try:
        flags = {(r["kind"], r["ref"]): bool(r["base"]) for r in db.execute("SELECT kind, ref, base FROM resource_flags").fetchall() if not kind or r["kind"] == kind}
        mounts = {(r["kind"], r["ref"]): bool(r["mounted"]) for r in db.execute("SELECT kind, ref, mounted FROM resource_mounts WHERE project_id = ?", (project_id or "quick",)).fetchall()
                  if not kind or r["kind"] == kind}
    finally:
        db.close()
    out: dict[str, dict[str, Any]] = {}
    for key in set(flags) | set(mounts):
        k, ref = key
        base = flags.get(key, default_base(k, ref))
        override = mounts.get(key)
        out[f"{k}:{ref}"] = {"base": base, "mounted": override if override is not None else base}
    return out


_active: contextvars.ContextVar["View | None"] = contextvars.ContextVar("biomni_mounts", default=None)


def activate(project_id: str) -> "View":
    """Make this project's mounts the rule for what the current task looks up (skills, connectors). Called where a task starts."""
    view = View(project_id)
    _active.set(view)
    return view


def active_on(kind: str, ref: str) -> bool:
    """Whether a resource is mounted for the task being run (or was mounted for it on demand); True when no project rule is active (a lookup outside a task sees everything)."""
    view = _active.get()
    return True if view is None else view.on(kind, ref) or f"{kind}:{ref}" in view.auto


def allow(kind: str, ref: str) -> bool:
    """Whether the agent may use a resource it asked for by name. Mounted: yes. Not mounted: yes when on-demand mounting is on, and then it is mounted for this task and counted
    (the Resource center shows how often each resource was mounted this way). The caller says no to a resource that does not exist."""
    if active_on(kind, ref):
        return True
    view = _active.get()
    if view is None or not auto_enabled():
        return False
    view.auto.add(f"{kind}:{ref}")
    try:
        import time

        from biomni_ui.store import capabilities

        capabilities.record_call("auto-" + time.strftime("%Y%m%d"), f"auto_mount:{kind}:{ref}", {}, "", 0.0, failed=False)
    except Exception:  # noqa: BLE001 - the count is an aid
        pass
    return True


def keep_active(kind: str, items: Iterable[dict[str, Any]], key: str = "id") -> list[dict[str, Any]]:
    return [i for i in items if active_on(kind, str(i.get(key)))]


class View:
    """The rule for one project, read once: `on(kind, ref)` says whether a resource is mounted on it."""

    def __init__(self, project_id: str) -> None:
        self.project_id = project_id or "quick"
        self.auto: set[str] = set()  # "kind:ref" of what was mounted on demand during this task
        try:
            self._state = state(self.project_id)
        except Exception:  # noqa: BLE001 - without the table everything follows its kind's default
            self._state = {}

    def on(self, kind: str, ref: str) -> bool:
        row = self._state.get(f"{kind}:{ref}")
        return default_base(kind, ref) if row is None else bool(row["mounted"])

    def keep(self, kind: str, items: Iterable[dict[str, Any]], key: str = "id") -> list[dict[str, Any]]:
        return [i for i in items if self.on(kind, str(i.get(key)))]

    def filter_lines(self, kind: str, text: str) -> str:
        """The lines of a "- id: title" list (find_skills) without the resources that are not mounted."""
        out = []
        for line in text.split("\n"):
            m = re.match(r"^- ([^:\s]+):", line)
            if m and not self.on(kind, m.group(1)):
                continue
            out.append(line)
        return "\n".join(out)
