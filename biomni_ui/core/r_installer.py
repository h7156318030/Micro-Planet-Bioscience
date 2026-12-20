"""Installs R (Rscript) in the background on user confirmation, with honest fallback if winget/brew is missing."""

from __future__ import annotations

import shutil
import subprocess
import sys
import threading
import time
from typing import Any

CRAN_URL = "https://cran.r-project.org/"

_lock = threading.Lock()
_job: dict[str, Any] = {
    "id": None,
    "running": False,
    "returncode": None,
    "ok": None,
    "method": "",
    "log": [],
    "fallback_url": CRAN_URL,
}


def detect_command() -> tuple[str | None, list[str] | str]:
    """Return `(method, argv)` for installing R on this OS, or `(None, reason)` if unavailable."""
    if sys.platform == "win32":
        winget = shutil.which("winget")
        if winget:
            return "winget", [
                winget,
                "install",
                "--id",
                "RProject.R",
                "--silent",
                "--accept-package-agreements",
                "--accept-source-agreements",
            ]
        return None, f"winget is not installed on this Windows system. Download R manually from {CRAN_URL}"
    if sys.platform == "darwin":
        brew = shutil.which("brew")
        if brew:
            return "brew", [brew, "install", "r"]
        return None, f"Homebrew (brew) is not installed on this Mac. Download R manually from {CRAN_URL}"
    return None, f"Automatic R installation is not supported on {sys.platform}. Download R from {CRAN_URL}"


def status() -> dict[str, Any]:
    with _lock:
        return {**_job, "log": list(_job["log"][-200:])}


def start() -> dict[str, Any]:
    with _lock:
        if _job["running"]:
            raise RuntimeError("An R installation is already running. Wait for it to finish.")
        method, cmd_or_reason = detect_command()
        if method is None:
            _job.update(
                id=str(time.time_ns()),
                running=False,
                returncode=-1,
                ok=False,
                method="manual",
                log=[str(cmd_or_reason)],
                fallback_url=CRAN_URL,
            )
            return {**_job, "log": list(_job["log"][-200:])}
        cmd = list(cmd_or_reason)
        _job.update(
            id=str(time.time_ns()),
            running=True,
            returncode=None,
            ok=None,
            method=method,
            log=[f"Running: {' '.join(cmd)}"],
            fallback_url=CRAN_URL,
        )
    threading.Thread(target=_run, args=(cmd,), daemon=True, name="mpb-r-install").start()
    return status()


def _refresh_r_cache() -> None:
    try:
        from biomni_ui.tools import pykernel

        pykernel._RSCRIPT_SEEN = (0.0, None)
    except Exception:
        pass
    try:
        from biomni_ui.core import environment

        environment.refresh_r()
    except Exception:
        pass


def _run(cmd: list[str]) -> None:
    returncode = -1
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            with _lock:
                _job["log"].append(line.rstrip())
                del _job["log"][:-400]
        returncode = proc.wait()
        if returncode != 0:
            with _lock:
                _job["log"].append(f"Installer exited with code {returncode}. You can also install R from {CRAN_URL}")
                del _job["log"][:-400]
    except Exception as e:
        with _lock:
            _job["log"].append(f"{type(e).__name__}: {e}")
            _job["log"].append(f"You can install R manually from {CRAN_URL}")
            del _job["log"][:-400]
    finally:
        if returncode == 0:
            _refresh_r_cache()
        with _lock:
            _job.update(running=False, returncode=returncode, ok=(returncode == 0))
