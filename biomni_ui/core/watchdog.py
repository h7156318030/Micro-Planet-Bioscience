"""S5-3: keeps the local backend answering (docs/UPGRADE_MASTER_PLAN_2026-11-13.md, S5-3).

The backend has been seen to stay up with its port open but no longer answering. This watchdog asks the health route every
INTERVAL seconds, with a TIMEOUT for each answer. After FAILS_BEFORE_RESTART misses in a row it restarts the server it started
(its PID is kept in ui_data/server.pid), and writes every step to ui_data/watchdog.log. A restart marks the tasks that were
running as interrupted (the server does that at its start), so the history shows them and they can be run again.

Limits: it restarts only a server it started itself. A server started by hand is reported and left alone, because the watchdog
cannot tell it apart from another program on the port. After MAX_RESTARTS_PER_HOUR restarts it stops restarting and asks a person
to look (a server that keeps hanging needs a fix, not more restarts).

Run it with:  python -m biomni_ui.core.watchdog   (from the project folder, with the project's Python)
"""

from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parent.parent.parent
DATA = ROOT / "ui_data"
LOG = DATA / "watchdog.log"
PID_FILE = DATA / "server.pid"
SERVER_LOG = DATA / "server.log"
HEALTH = "http://127.0.0.1:8765/api/health"
INTERVAL = 15.0  # seconds between checks
TIMEOUT = 5.0  # seconds to wait for each answer
FAILS_BEFORE_RESTART = 3  # three misses in a row: about 60 seconds to notice, then the restart itself
MAX_RESTARTS_PER_HOUR = 3


@dataclass
class Watchdog:
    """The decisions only (no clock, no processes): what to do after each check."""

    fails_before_restart: int = FAILS_BEFORE_RESTART
    max_restarts: int = MAX_RESTARTS_PER_HOUR
    fails: int = 0
    restarts: list[float] = field(default_factory=list)

    def observe(self, healthy: bool, now: float) -> str:
        """'ok', 'warn' (a miss, not yet enough), 'restart', or 'give_up' (too many restarts in the last hour)."""
        if healthy:
            self.fails = 0
            return "ok"
        self.fails += 1
        if self.fails < self.fails_before_restart:
            return "warn"
        recent = [t for t in self.restarts if now - t < 3600]
        if len(recent) >= self.max_restarts:
            self.restarts = recent
            return "give_up"
        self.restarts = recent + [now]
        self.fails = 0
        return "restart"


def healthy(url: str = HEALTH, timeout: float = TIMEOUT) -> bool:
    """True when the health route answers in time with {"ok": true}. Any error, a timeout included, counts as a miss."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status == 200 and bool(json.loads(r.read(65536).decode("utf-8")).get("ok"))
    except Exception:
        return False


def log(message: str, path: Path = LOG) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(f"{datetime.now().isoformat(timespec='seconds')} {message}\n")


def _python() -> str:
    venv = ROOT / ".venv"
    return str(venv / "Scripts" / "python.exe") if os.name == "nt" else str(venv / "bin" / "python")


def stop_tree(pid: int) -> None:
    """Stop the server and the processes it started (the venv launcher has a child that holds the port)."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True)
    else:
        try:
            os.kill(pid, 9)
        except ProcessLookupError:
            pass


def start_server(python: str | None = None) -> int:
    """Start the backend in the background, its output in ui_data/server.log, and remember its PID."""
    DATA.mkdir(parents=True, exist_ok=True)
    out = open(SERVER_LOG, "ab")
    proc = subprocess.Popen([python or _python(), "-m", "biomni_ui.server"], cwd=str(ROOT), stdout=out, stderr=subprocess.STDOUT)
    PID_FILE.write_text(str(proc.pid), encoding="utf-8")
    return proc.pid


def _restart(python: str | None = None) -> str:
    """Restart the server this watchdog started. Returns a line for the log."""
    if not PID_FILE.exists():
        return "not restarted: the server was not started by the watchdog (restart it by hand)"
    try:
        old = int(PID_FILE.read_text(encoding="utf-8").strip())
    except ValueError:
        return "not restarted: the PID file is unreadable"
    stop_tree(old)
    time.sleep(2)  # let the port close before the new server binds it
    pid = start_server(python)
    return f"restarted: stopped {old}, started {pid}; tasks that were running are marked interrupted"


def run(
    interval: float = INTERVAL,
    timeout: float = TIMEOUT,
    *,
    probe: Callable[[str, float], bool] = healthy,
    on_restart: Callable[[], str] = _restart,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.time,
    max_checks: int | None = None,
    dog: Watchdog | None = None,
    log_path: Path = LOG,
) -> Watchdog:
    """The loop. Returns the watchdog when `max_checks` is reached (tests); otherwise runs until stopped."""
    dog = dog or Watchdog()
    checks = 0
    while max_checks is None or checks < max_checks:
        ok = probe(HEALTH, timeout)
        action = dog.observe(ok, clock())
        if action == "warn":
            log(f"no answer from the server ({dog.fails} of {dog.fails_before_restart})", log_path)
        elif action == "restart":
            log(f"no answer for {dog.fails_before_restart} checks in a row; restarting", log_path)
            log(on_restart(), log_path)
        elif action == "give_up":
            log("still no answer, and the restart limit for this hour is reached; check the server log by hand", log_path)
        checks += 1
        if max_checks is None or checks < max_checks:
            sleep(interval)
    return dog


if __name__ == "__main__":
    run()
