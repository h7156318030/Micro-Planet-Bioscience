"""Installs Python packages into the Biomni environment, in the background, one install at a time. The names must come from the
diagnostics report (doctor.installable_names), so nothing else can be installed from here."""

from __future__ import annotations

import re
import subprocess
import sys
import threading
import time
from typing import Any

_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
_lock = threading.Lock()
_job: dict[str, Any] = {"id": None, "running": False, "returncode": None, "log": [], "packages": []}


def status() -> dict[str, Any]:
    with _lock:
        return {**_job, "log": list(_job["log"][-200:]), "packages": list(_job["packages"])}


def start(packages: list[str], allowed: set[str]) -> dict[str, Any]:
    for name in packages:
        if name not in allowed or not _NAME.match(name):
            raise ValueError(f"{name} is not a package this report checks.")
    with _lock:
        if _job["running"]:
            raise RuntimeError("An install is already running. Wait for it to finish.")
        _job.update(id=str(time.time_ns()), running=True, returncode=None, log=[], packages=list(packages))
    threading.Thread(target=_run, args=(list(packages),), daemon=True).start()
    return status()


def _run(packages: list[str]) -> None:
    returncode = -1
    try:
        proc = subprocess.Popen([sys.executable, "-m", "pip", "install", *packages], stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        assert proc.stdout is not None
        for line in proc.stdout:
            with _lock:
                _job["log"].append(line.rstrip())
                del _job["log"][:-400]
        returncode = proc.wait()
    except Exception as e:  # pip could not start: the page shows why
        with _lock:
            _job["log"].append(f"{type(e).__name__}: {e}")
    finally:
        with _lock:
            _job.update(running=False, returncode=returncode)
