"""Background jobs: one shell command run in a conversation's folder while the app keeps going (2026-11-13, the local part of the compute
layer). A job keeps its own folder under ui_data/jobs: job.json (its state) and log.txt (what it printed). Every command passes the
action rules first (biomni_ui/action_rules.py), the same as the agent's shell; a refused command is not started.

What this is not: it runs on this computer only. Submitting to a cluster over SSH needs the user's own account and is not here.
A job that was running when the app stopped is marked 'lost' the next time the jobs are read (its process is gone).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
JOBS = ROOT / "ui_data" / "jobs"
_LOCK = threading.Lock()
_PROCS: dict[str, subprocess.Popen] = {}
TERMINAL = ("done", "failed", "cancelled", "lost")
LOG_TAIL = 20000  # characters of the log returned with a job


class Refused(ValueError):
    """The action rules did not allow the command; the text says why and what to do."""


def _dir(job_id: str) -> Path:
    if not job_id or not all(c in "0123456789abcdef" for c in job_id):
        raise ValueError("bad job id")
    return JOBS / job_id


def _write(job: dict[str, Any]) -> None:
    d = _dir(job["id"])
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "job.json.tmp"
    tmp.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(d / "job.json")


def _read(job_id: str) -> dict[str, Any] | None:
    try:
        return json.loads((_dir(job_id) / "job.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _bash() -> str | None:
    from biomni_ui.agent.native_agent import bash_path

    return bash_path()


def start(command: str, cwd: Path | str, title: str = "", conversation_id: str = "", host: dict[str, Any] | None = None) -> dict[str, Any]:
    """Start the command in the background, here or on a remote host (`host`, a profile from remote.py). Raises Refused when the action
    rules stop it, and RuntimeError when bash (or ssh, for a host) is missing."""
    from biomni_ui.agent import action_rules

    command = (command or "").strip()
    if not command:
        raise ValueError("a job needs a command")
    held = action_rules.gate(command, cwd)
    if held:
        raise Refused(held["text"])
    if host is None:
        exe = _bash()
        if exe is None:
            raise RuntimeError("bash was not found on this computer (Git for Windows needs to be installed).")
        from biomni_ui.core.secrets_store import child_environment  # credentials stay out of jobs, as they do for the agent's shell

        argv = [exe, "-c", command]
        env = {**child_environment(), "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    else:
        from biomni_ui.automation import remote

        if shutil.which(remote.ssh_exe()) is None:
            raise RuntimeError("ssh was not found on this computer (install the OpenSSH client, or Git for Windows).")
        argv = remote.command_for(host, command)
        env = remote.ssh_environment()  # only what ssh needs: no model keys
    job_id = uuid.uuid4().hex[:12]
    d = _dir(job_id)
    d.mkdir(parents=True, exist_ok=True)
    log = d / "log.txt"
    job = {"id": job_id, "title": (title or command)[:120], "command": command, "cwd": str(Path(cwd)), "conversation_id": conversation_id,
           "status": "running", "pid": None, "exit_code": None, "started": time.time(), "ended": None,
           "host": (host or {}).get("name", "")}
    out = open(log, "wb")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.Popen(argv, cwd=str(cwd), env=env, stdout=out, stderr=subprocess.STDOUT, creationflags=flags)
    except OSError as e:
        out.close()
        job.update(status="failed", ended=time.time(), exit_code=None)
        _write(job)
        raise RuntimeError(f"Could not start the job: {e}")
    job["pid"] = proc.pid
    with _LOCK:
        _PROCS[job_id] = proc
    _write(job)
    threading.Thread(target=_wait, args=(job_id, proc, out), daemon=True).start()
    return job


def _wait(job_id: str, proc: subprocess.Popen, out) -> None:
    code = proc.wait()
    out.close()
    job = _read(job_id) or {"id": job_id}
    if job.get("status") == "cancelled":
        job["exit_code"] = code
    else:
        job.update(status="done" if code == 0 else "failed", exit_code=code)
    job["ended"] = time.time()
    # the final state is written before the process leaves _PROCS, so no reader can see a finished job as 'lost' in between
    with _LOCK:
        _write(job)
        _PROCS.pop(job_id, None)


def cancel(job_id: str) -> dict[str, Any] | None:
    """Stop a running job and its child processes. Returns the job, or None when it does not exist or already ended."""
    job = _read(job_id)
    if job is None or job.get("status") in TERMINAL:
        return job
    if job.get("kind") == "slurm":  # P2-5: a job on a cluster is stopped at the scheduler, not by a local process
        from biomni_ui.automation import slurm

        return slurm.cancel(job_id)
    with _LOCK:
        proc = _PROCS.get(job_id)
    job["status"] = "cancelled"
    _write(job)
    if proc is not None:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
        else:
            proc.kill()
    return job


def _alive(pid: int | None) -> bool:
    if not pid:
        return False
    if os.name == "nt":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
        return str(pid) in out
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _settle(job: dict[str, Any]) -> dict[str, Any]:
    """A job whose process is gone without a recorded end is 'lost' (the app stopped while it ran). The check and the write happen under
    the lock, and a job the wait thread is still finishing is left alone. A Slurm job has no local process: the scheduler is asked instead."""
    if job.get("kind") == "slurm" or job.get("status") != "running" or _alive(job.get("pid")):
        return job
    with _LOCK:
        if job["id"] in _PROCS:
            return job
        current = _read(job["id"]) or job
        if current.get("status") != "running":
            return current
        current.update(status="lost", ended=current.get("ended") or time.time())
        _write(current)
        return current


def listing(conversation_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if JOBS.exists():
        for d in JOBS.iterdir():
            job = _read(d.name)
            if job is None:
                continue
            if conversation_id is not None and job.get("conversation_id") != conversation_id:
                continue
            rows.append(_settle(job))
    rows.sort(key=lambda j: j.get("started") or 0, reverse=True)
    return rows[:limit]


def get(job_id: str) -> dict[str, Any] | None:
    job = _read(job_id)
    if job is None:
        return None
    job = _settle(job)
    try:
        text = (_dir(job_id) / "log.txt").read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    job["log"] = text[-LOG_TAIL:]
    return job
