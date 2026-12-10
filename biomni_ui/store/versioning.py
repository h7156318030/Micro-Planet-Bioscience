"""Versions of the app, of the user's data and of the API (see docs/UPDATES.md).

- app_version(): the release, from pyproject.toml (calendar version, compared numerically).
- SCHEMA: the shape of the user's data that this code writes. ui_data/schema.json records the schema the data is in.
- API: the web-to-backend contract, reported by /api/health so that a half-applied update is noticed.
- migration(): registers one forward step. migrate() runs the pending steps in order, after copying the user's data to
  ui_data/backups/, and restores that copy if a step fails. Steps must be idempotent.
"""

from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parent.parent.parent
DATA = ROOT / "ui_data"
SCHEMA = 1  # the data shape this code writes. Bump it with a migration and a fixture test (docs/UPDATES.md section 3).
API = 1  # the web-to-backend contract. Bump it when a route the web app uses changes shape.

# Folders in ui_data that are never part of a data backup: the backups themselves and short-lived request files.
_NOT_BACKED_UP = {"backups", "permission_requests", "permission_decisions", "permission_answers", "bench", "evalbench", "resume"}

_MIGRATIONS: dict[int, tuple[str, Callable[[Path], None]]] = {}


def migration(to: int, description: str):
    """Register the step that turns data of schema `to - 1` into schema `to`."""

    def register(fn: Callable[[Path], None]) -> Callable[[Path], None]:
        if to in _MIGRATIONS:
            raise ValueError(f"a migration to schema {to} is already registered")
        _MIGRATIONS[to] = (description, fn)
        return fn

    return register


def app_version(root: Path = ROOT) -> str:
    """The release version from pyproject.toml, e.g. 2026.11.06.2 ("0.0.0" when it cannot be read)."""
    try:
        text = (root / "pyproject.toml").read_text(encoding="utf-8")
    except OSError:
        return "0.0.0"
    m = re.search(r'^version\s*=\s*"([^"]+)"', text, re.M)
    return m.group(1) if m else "0.0.0"


def read_schema(data_root: Path = DATA) -> int | None:
    """The schema number recorded in schema.json, or None when the file is missing (an installation that predates it)."""
    try:
        return int(json.loads((data_root / "schema.json").read_text(encoding="utf-8"))["schema"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def write_schema(data_root: Path = DATA, schema: int = SCHEMA) -> None:
    data_root.mkdir(parents=True, exist_ok=True)
    tmp = data_root / "schema.json.tmp"
    tmp.write_text(json.dumps({"schema": schema, "app_version": app_version(), "written": time.time()}, indent=2), encoding="utf-8")
    tmp.replace(data_root / "schema.json")


def stored_schema(data_root: Path = DATA) -> int:
    """The schema of the data on disk. Data without schema.json is from before versioning: schema 1. An empty folder is new."""
    recorded = read_schema(data_root)
    if recorded is not None:
        return recorded
    has_data = data_root.exists() and any(p for p in data_root.iterdir() if p.name not in _NOT_BACKED_UP and not p.name.startswith("."))
    return 1 if has_data else SCHEMA


def snapshot(data_root: Path, from_schema: int, to_schema: int, backups: Path | None = None) -> Path:
    """Copy the user's data (not the backups, not the short-lived request files) into ui_data/backups/<time>-from-N-to-M."""
    backups = backups or (data_root / "backups")
    target = backups / f"{time.strftime('%Y%m%d-%H%M%S')}-from-{from_schema}-to-{to_schema}"
    target.mkdir(parents=True, exist_ok=True)
    for item in data_root.iterdir():
        if item.name in _NOT_BACKED_UP:
            continue
        if item.is_dir():
            shutil.copytree(item, target / item.name, dirs_exist_ok=True)
        else:
            shutil.copy2(item, target / item.name)
    return target


def restore(backup: Path, data_root: Path) -> None:
    """Put a snapshot back in place. Files written after the snapshot are overwritten; backups and request files are left alone."""
    for item in backup.iterdir():
        dest = data_root / item.name
        if item.is_dir():
            shutil.copytree(item, dest, dirs_exist_ok=True)
        else:
            shutil.copy2(item, dest)


def pending_steps(current: int, target: int | None = None) -> list[int]:
    target = SCHEMA if target is None else target
    return [n for n in range(current + 1, target + 1) if n in _MIGRATIONS]


def migrate(data_root: Path = DATA, target: int | None = None) -> dict:
    """Bring the user's data up to the schema of this code. Returns what was done. Raises when the data is newer than this code, or when a step fails (after restoring the backup)."""
    target = SCHEMA if target is None else target
    current = stored_schema(data_root)
    if current > target:
        raise RuntimeError(f"The data in {data_root} was written by a newer version (schema {current}); this version understands up to schema {target}. "
                           "Update the app, or use a backup from before the newer version.")
    steps = pending_steps(current, target)
    if current == target or not steps:
        if read_schema(data_root) is None:
            write_schema(data_root, target)
        return {"from": current, "to": target, "ran": [], "backup": None}
    backup = snapshot(data_root, current, target)
    ran = []
    try:
        for n in range(current + 1, target + 1):
            if n in _MIGRATIONS:
                description, step = _MIGRATIONS[n]
                step(data_root)
                ran.append({"to": n, "description": description})
        write_schema(data_root, target)
    except Exception:
        restore(backup, data_root)
        raise
    return {"from": current, "to": target, "ran": ran, "backup": str(backup)}


# No migrations yet: schema 1 is the first versioned shape. The first real change registers one with @migration(to=2, ...).
