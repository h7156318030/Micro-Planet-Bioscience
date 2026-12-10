"""P0-3: the recipe of a run: the settings and environment a task ran under, kept with its conversation.

Why: a result can only be trusted, compared or repeated if you can see what produced it. The version history (versions.py) keeps what
a file held and which step wrote it; the receipts (receipts.py) keep every tool call. This keeps the rest: which model and effort, the
permissions and network rules in force, the switches, the programs and package versions, and a fingerprint of the instructions.

How it is kept:
- one file per task, execution_trace/recipes/<task id>.json, written once when the task starts and never rewritten (the file is created
  exclusively, so a later setting change, or a second write, cannot change an old record);
- what is only known at the end (steps, answer fingerprint, files written, whether the checks sent it back) goes to a separate file,
  <task id>.end.json, so the recipe itself stays as it was at the start;
- no key, token or password is ever written: only the host of a model endpoint, never its address with a key; environment switches are
  taken only from the BIOMNI_UI_* family and anything that looks like a secret is left out; the instructions are fingerprinted (SHA-256
  and length), not copied, because they can hold the researcher's private notes.

Nothing here may break a task: callers wrap these functions and go on when they raise.
"""

from __future__ import annotations

import hashlib
import importlib.metadata as md
import json
import os
import platform
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

SCHEMA = 1
_PACKAGES = ("numpy", "pandas", "scipy", "statsmodels", "scikit-learn", "lifelines", "pydeseq2", "matplotlib", "seaborn", "biopython", "scanpy", "anndata",
             "httpx", "requests", "pymupdf", "paperqa")
_SECRET = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|AUTH", re.IGNORECASE)
_LOCK = threading.Lock()
_R_SEEN: dict[str, str] = {}


def _dir(conv_dir: Path) -> Path:
    d = Path(conv_dir) / "execution_trace" / "recipes"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _safe(task_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", task_id or "")[:80] or "task"


def fingerprint(text: str) -> dict[str, Any]:
    raw = (text or "").encode("utf-8", "replace")
    return {"sha256": hashlib.sha256(raw).hexdigest(), "chars": len(text or "")}


def _package_versions() -> dict[str, str]:
    out = {}
    for name in _PACKAGES:
        try:
            out[name] = md.version(name)
        except md.PackageNotFoundError:
            continue
    return out


def _r_version() -> str:
    """The R version, '' when there is no R. Looked up once per process (it starts a program)."""
    from biomni_ui.tools import pykernel

    exe = pykernel.find_rscript()
    if not exe:
        return ""
    if exe not in _R_SEEN:
        try:
            proc = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            line = (proc.stdout or proc.stderr).strip().splitlines()[0] if (proc.stdout or proc.stderr).strip() else ""
            _R_SEEN[exe] = line
        except (OSError, subprocess.SubprocessError):
            _R_SEEN[exe] = ""
    return _R_SEEN[exe]


def environment() -> dict[str, Any]:
    from biomni_ui.store import versioning

    return {"app_version": versioning.app_version(), "python": sys.version.split()[0], "platform": platform.platform(), "machine": platform.machine(),
            "packages": _package_versions(), "r": _r_version()}


def switches() -> dict[str, str]:
    """The BIOMNI_UI_* environment switches that are set (never a name that looks like a secret)."""
    return {k: v for k, v in sorted(os.environ.items()) if k.startswith("BIOMNI_UI_") and not _SECRET.search(k)}


def build(task: Any, *, model: str, effort: str, ceiling: str, provider: dict[str, Any], roles: dict[str, Any], instructions: str,
          style: str = "") -> dict[str, Any]:
    """The recipe of a task, from what the runner knows when it starts it. `provider` is {"kind", "host", "protocol"} and holds no key."""
    from biomni_ui.agent import action_rules, verify
    from biomni_ui.core import network_policy, permissions

    network = network_policy.load()
    return {
        "schema": SCHEMA,
        "task_id": getattr(task, "id", ""),
        "conversation_id": getattr(task, "conversation_id", ""),
        "created": time.time(),
        "created_text": time.strftime("%Y-%m-%d %H:%M:%S"),
        "prompt": getattr(task, "prompt", ""),
        "task": {"mode": getattr(task, "mode", ""), "delegation": getattr(task, "delegation", ""), "delegate_count": getattr(task, "delegate_count", None),
                 "tools_off": list(getattr(task, "tools_off", []) or []), "origin": getattr(task, "origin", ""),
                 "effort_override": getattr(task, "effort_override", None), "allow_ask": getattr(task, "allow_ask", None)},
        "model": {"name": model, "effort": effort, "effort_ceiling": ceiling, **provider},
        "roles": {k: v for k, v in (roles or {}).items() if not _SECRET.search(str(k)) and isinstance(v, (str, int, float, bool, type(None)))},
        "permissions": {
            "action_tier": action_rules.current_tier(),
            "network": {"mode": network["mode"], "hosts": network["hosts"]},
            "grants": permissions.listing(),
            "answer_checks": {"verify": verify.enabled()},
        },
        "switches": switches(),
        "style": style,
        "instructions": fingerprint(instructions),
        "environment": environment(),
    }


def write(conv_dir: Path, recipe: dict[str, Any]) -> Path | None:
    """Keep the recipe. Returns its path, or None when this task already has one (a recipe is never rewritten)."""
    path = _dir(conv_dir) / f"{_safe(recipe.get('task_id', ''))}.json"
    try:
        with _LOCK, open(path, "x", encoding="utf-8") as fh:
            fh.write(json.dumps(recipe, ensure_ascii=False, indent=2))
    except FileExistsError:
        return None
    return path


def finish(conv_dir: Path, task_id: str, outcome: dict[str, Any]) -> Path:
    """Keep what is known at the end of the task, beside the recipe (which stays as it was). Written once; a second call is ignored."""
    path = _dir(conv_dir) / f"{_safe(task_id)}.end.json"
    try:
        with _LOCK, open(path, "x", encoding="utf-8") as fh:
            fh.write(json.dumps({"schema": SCHEMA, "task_id": task_id, "ended": time.time(), "ended_text": time.strftime("%Y-%m-%d %H:%M:%S"), **outcome}, ensure_ascii=False, indent=2))
    except FileExistsError:
        pass
    return path


def read(conv_dir: Path, task_id: str) -> dict[str, Any] | None:
    """{"recipe", "end"} for a task, or None when it has no recipe (a task from before recipes were kept)."""
    base = _dir(conv_dir) / _safe(task_id)
    try:
        recipe = json.loads(base.with_suffix(".json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    try:
        end = json.loads(Path(str(base) + ".end.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        end = None
    return {"recipe": recipe, "end": end}


def listing(conv_dir: Path) -> list[dict[str, Any]]:
    """One line per recipe of the conversation, newest first: which task, when, model, effort, tier."""
    rows = []
    for p in _dir(conv_dir).glob("*.json"):
        if p.name.endswith(".end.json"):
            continue
        try:
            r = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        rows.append({"task_id": r.get("task_id"), "created": r.get("created"), "created_text": r.get("created_text"), "prompt": (r.get("prompt") or "")[:120],
                     "model": (r.get("model") or {}).get("name"), "effort": (r.get("model") or {}).get("effort"),
                     "action_tier": (r.get("permissions") or {}).get("action_tier"), "finished": p.with_suffix("").with_name(p.stem + ".end.json").exists()})
    return sorted(rows, key=lambda r: -(r.get("created") or 0))


def differences(recipe: dict[str, Any], now: dict[str, Any]) -> list[str]:
    """What is different between a stored recipe and the settings in force now, as plain lines (for the page: 'this run used X, now it is Y')."""
    lines = []
    for label, a, b in (("model", (recipe.get("model") or {}).get("name"), (now.get("model") or {}).get("name")),
                        ("effort", (recipe.get("model") or {}).get("effort"), (now.get("model") or {}).get("effort")),
                        ("action tier", (recipe.get("permissions") or {}).get("action_tier"), (now.get("permissions") or {}).get("action_tier")),
                        ("network mode", ((recipe.get("permissions") or {}).get("network") or {}).get("mode"), ((now.get("permissions") or {}).get("network") or {}).get("mode")),
                        ("Python", (recipe.get("environment") or {}).get("python"), (now.get("environment") or {}).get("python")),
                        ("app version", (recipe.get("environment") or {}).get("app_version"), (now.get("environment") or {}).get("app_version"))):
        if a != b:
            lines.append(f"{label}: {a} then, {b} now")
    return lines
