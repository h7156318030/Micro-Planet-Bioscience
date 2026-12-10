"""Background jobs: a long command the agent starts, keeps working beside, and hears from when it ends.

A shell command that takes minutes (a download, an alignment, a pipeline, a long script) used to hold the whole task: the agent could do nothing else until it came back or
timed out. `job_start` starts the command detached and returns at once with a job id; the agent carries on with other steps, looks at `job_status` when it wants to (its latest
output, how long it has run), and `job_stop` ends it. The agent is told when the job ends:

- while the task that started it is still running, the next round of that task gets the result as a message;
- when that task has already ended, a follow-up task starts in the same conversation with the result, so the answer to "what did it find" is never lost (the server's
  clock does this: `tick`, the same way a goal's next round is started, see automation/run_styles.py).

Each job is a small file in `ui_data/background_jobs/` (a task may run in a worker process, the clock runs in the server: they meet in the files). The output goes to a log file in the
task's own folder, under `jobs/`. A job that was running when the app stopped is marked lost: its output so far is kept.
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from biomni_ui.store import notes

MAX_PER_CONVERSATION = 4  # running at once in one conversation
MAX_TOTAL = 12  # running at once in the whole app
TAIL_CHARS = 3000  # how much of the output's end a status or a notice carries
MAX_WAIT = 60.0  # the longest a job_status may wait for the job to end
TICK = 15.0
KEEP_SECONDS = 14 * 86400  # finished job files older than this are removed

_lock = threading.RLock()
_procs: dict[str, subprocess.Popen] = {}  # the jobs this process started


def _dir() -> Path:
    d = Path(notes.STORE).parent / "background_jobs"  # not "jobs": that folder holds other kinds of job
    d.mkdir(parents=True, exist_ok=True)
    return d


def _path(job_id: str) -> Path:
    return _dir() / f"{job_id}.json"


def _read(job_id: str) -> dict[str, Any] | None:
    try:
        return json.loads(_path(job_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write(job: dict[str, Any]) -> None:
    p = _path(job["id"])
    text = json.dumps(job, ensure_ascii=False)
    tmp = p.with_name(f"{p.stem}.{os.getpid()}.{threading.get_ident()}.tmp")  # the runner thread and the status calls both write: each gets its own temp file
    tmp.write_text(text, encoding="utf-8")
    for attempt in range(12):
        try:
            os.replace(tmp, p)
            return
        except PermissionError:  # Windows: a scanner or the indexer holds the file for a moment
            time.sleep(0.05 * (attempt + 1))
    try:
        p.write_text(text, encoding="utf-8")
    finally:
        tmp.unlink(missing_ok=True)


def _update(job_id: str, **patch: Any) -> dict[str, Any] | None:
    with _lock:
        job = _read(job_id)
        if job is None:
            return None
        job.update(patch)
        _write(job)
        return job


def listing(conversation_id: str | None = None, limit: int = 40) -> list[dict[str, Any]]:
    """The jobs, newest first (those of one conversation when it is given)."""
    jobs = []
    for f in _dir().glob("*.json"):
        job = _read(f.stem)
        if job and (conversation_id is None or job.get("conversation") == conversation_id):
            jobs.append(job)
    jobs.sort(key=lambda j: j.get("started", 0), reverse=True)
    return jobs[:limit]


def running(conversation_id: str | None = None) -> list[dict[str, Any]]:
    return [j for j in listing(conversation_id, 200) if j.get("status") == "running"]


def get(job_id: str) -> dict[str, Any] | None:
    return _read(job_id)


def tail(job: dict[str, Any], chars: int = TAIL_CHARS) -> str:
    try:
        data = Path(job["log"]).read_bytes()
    except (OSError, KeyError):
        return ""
    text = data.decode("utf-8", errors="replace")
    return text[-chars:] if len(text) > chars else text


def _watch(job_id: str, proc: subprocess.Popen) -> None:
    code = proc.wait()
    with _lock:
        _procs.pop(job_id, None)
        job = _read(job_id)
        if job is None or job.get("status") != "running":
            return  # stopped by the person or the agent: that already said how it ended
        _update(job_id, status="done" if code == 0 else "failed", exit=code, ended=time.time())


def start(conversation_id: str, project_id: str, title: str, command: str, cwd: Path) -> dict[str, Any] | str:
    """Start the command in the background. Returns the job, or the reason it was not started (text)."""
    from biomni_ui.agent import native_agent

    refusal = native_agent.command_refusal(command, cwd)
    if refusal:
        return refusal
    exe = native_agent.bash_path()
    if exe is None:
        return "bash was not found on this computer (Git for Windows needs to be installed)."
    with _lock:
        if len(running(conversation_id)) >= MAX_PER_CONVERSATION:
            return f"{MAX_PER_CONVERSATION} background jobs are already running in this conversation. Wait for one to end, or stop one with job_stop."
        if len(running()) >= MAX_TOTAL:
            return "Too many background jobs are running in the app. Try again when one has ended."
        job_id = uuid.uuid4().hex[:8]
        log_dir = Path(cwd) / "jobs"
        log_dir.mkdir(parents=True, exist_ok=True)
        log = log_dir / f"{job_id}.log"
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        try:
            out = open(log, "wb")  # noqa: SIM115 - handed to the child; closed below
            proc = subprocess.Popen([exe, "-c", command], cwd=str(cwd), env=native_agent.shell_environment(), stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, creationflags=flags)
        except OSError as e:
            return f"Could not start the command: {e}"
        finally:
            try:
                out.close()
            except Exception:  # noqa: BLE001
                pass
        job = {"id": job_id, "conversation": conversation_id, "project": project_id, "title": (title or command)[:120], "command": command[:4000], "cwd": str(cwd), "log": str(log),
               "pid": proc.pid, "status": "running", "started": time.time(), "ended": 0, "exit": None, "noticed": False}
        _write(job)
        _procs[job_id] = proc
    threading.Thread(target=_watch, args=(job_id, proc), name=f"job-{job_id}", daemon=True).start()
    return job


def stop(job_id: str) -> bool:
    """End a running job (its whole process tree). False when there is no such running job."""
    with _lock:
        job = _read(job_id)
        if job is None or job.get("status") != "running":
            return False
        _update(job_id, status="stopped", ended=time.time(), noticed=True)  # stopped on purpose: nobody needs telling
    _kill(int(job.get("pid") or 0), _procs.get(job_id))
    return True


def _kill(pid: int, proc: subprocess.Popen | None) -> None:
    if os.name == "nt" and pid:
        try:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True, timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return
        except (OSError, subprocess.SubprocessError):
            pass
    if proc is not None:
        proc.kill()
    elif pid:
        try:
            os.kill(pid, 9)
        except OSError:
            pass


def _alive(pid: int) -> bool:
    if not pid:
        return False
    try:
        import psutil

        return psutil.pid_exists(pid)
    except ImportError:
        return True  # cannot tell: leave it running


def describe(job: dict[str, Any], chars: int = TAIL_CHARS) -> str:
    """One job as the agent reads it: its state, how long it ran, and the end of its output."""
    end = job.get("ended") or time.time()
    seconds = int(max(0, end - float(job.get("started") or end)))
    state = job.get("status", "")
    if state in ("done", "failed"):
        state += f" (exit code {job.get('exit')})"
    head = f"Job {job['id']} \"{job.get('title', '')}\": {state}, {seconds // 60} min {seconds % 60} s. Log: {job.get('log', '')}"
    out = tail(job, chars).strip()
    return head + ("\nLatest output:\n" + out if out else "\n(no output yet)")


def status_text(conversation_id: str, job_id: str = "", wait: float = 0.0, cancel: Callable[[], bool] = lambda: False) -> str:
    """The text of job_status: one job (waiting up to `wait` seconds for it to end), or every job of the conversation."""
    if job_id:
        job = get(job_id)
        if job is None or job.get("conversation") != conversation_id:
            return f"No job {job_id} in this conversation."
        deadline = time.time() + max(0.0, min(wait, MAX_WAIT))
        while job and job.get("status") == "running" and time.time() < deadline and not cancel():
            time.sleep(1.0)
            job = get(job_id)
        if job and job.get("status") != "running":
            _update(job_id, noticed=True)  # the agent has read how it ended
        return describe(job or {"id": job_id})
    jobs = listing(conversation_id, 20)
    if not jobs:
        return "No background jobs in this conversation."
    for j in jobs:
        if j.get("status") != "running" and not j.get("noticed"):
            _update(j["id"], noticed=True)
    return "\n\n".join(describe(j, 800) for j in jobs)


def take_finished(conversation_id: str) -> list[dict[str, Any]]:
    """The jobs of the conversation that ended and that the agent has not been told about. They are marked as told."""
    out = []
    with _lock:
        for j in listing(conversation_id, 50):
            if j.get("status") in ("done", "failed") and not j.get("noticed"):
                _update(j["id"], noticed=True)
                out.append(j)
    return out


def notice_text(jobs: list[dict[str, Any]]) -> str:
    return ("Background job(s) you started have ended. Take the result into account from here on; do not start the same work again.\n\n" + "\n\n".join(describe(j) for j in jobs))


def follow_up_prompt(jobs: list[dict[str, Any]]) -> str:
    return ("Background job(s) started earlier in this conversation have ended. Read the result, finish what the job was for, and tell the user what it found or what went wrong.\n\n"
            + "\n\n".join(describe(j) for j in jobs))


# Set by the server (the same hooks goal mode uses): START(prompt, conversation_id) starts a task, RUNNING(conversation_id) says whether one is running there.
START: Callable[[str, str], Any] | None = None
RUNNING: Callable[[str], bool] | None = None


def tick(now: float | None = None) -> int:
    """The server's clock. A job that was running but whose process is gone is marked lost; a finished job nobody was told about, in a conversation with no task running,
    starts a follow-up task that carries its result. Returns how many follow-ups started."""
    now = time.time() if now is None else now
    for j in running():
        pid = int(j.get("pid") or 0)
        if j["id"] not in _procs and not _alive(pid):
            _update(j["id"], status="lost", ended=now)
    started = 0
    by_conversation: dict[str, list[dict[str, Any]]] = {}
    for j in listing(None, 200):
        if j.get("status") in ("done", "failed", "lost") and not j.get("noticed") and now - float(j.get("ended") or now) >= 2:
            by_conversation.setdefault(j["conversation"], []).append(j)
    for conversation_id, jobs in by_conversation.items():
        if START is None or (RUNNING is not None and RUNNING(conversation_id)):
            continue  # the task is still running: its next round takes the notice
        try:
            START(follow_up_prompt(jobs), conversation_id)
        except Exception:  # noqa: BLE001 - busy: the next look tries again
            continue
        for j in jobs:
            _update(j["id"], noticed=True)
        started += 1
    for f in _dir().glob("*.json"):  # old finished jobs are removed
        job = _read(f.stem)
        if job and job.get("status") != "running" and now - float(job.get("ended") or now) > KEEP_SECONDS:
            try:
                f.unlink()
            except OSError:
                pass
    return started


def stop_all_on_exit() -> None:
    """The app is stopping: what this process started is marked lost (it may go on; the output so far stays)."""
    for job_id in list(_procs):
        _update(job_id, status="lost", ended=time.time())


def loop(stop_event: threading.Event) -> None:
    while not stop_event.wait(TICK):
        try:
            tick()
        except Exception:  # noqa: BLE001 - the clock keeps going
            continue


def start_clock(stop_event: threading.Event) -> None:
    threading.Thread(target=loop, args=(stop_event,), name="jobs-clock", daemon=True).start()
