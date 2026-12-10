"""P2-5: Slurm jobs on a cluster you reach over SSH: submit, follow, cancel, and bring the results back.

Until now a remote host could only run a command and wait for it (`sbatch --wait`), which ties up the connection and loses the job if the
app stops. Here the job is handed to the scheduler and the app lets go:

    submit(host, command, ...)   writes job.sh in a fresh folder on the cluster (the script goes over ssh's standard input, so no quoting
                                 reaches the shell), runs `sbatch --parsable`, and records the job locally with its Slurm id
    refresh(job_id)              asks the scheduler where the job is: squeue while it is queued or running, then sacct, then scontrol
    tail_log(job_id)             the end of the job's log on the cluster
    fetch_results(job_id)        the job's folder, as a tar stream over ssh, unpacked next to the conversation's files (nothing outside the
                                 destination can be written; a stream over the size limit is stopped)
    cancel(job_id)               scancel, then refresh

Every command passes the action rules first, as for any job. The host is a profile from remote.py (the user's own key, batch mode, no
password held here). Resource options are checked against fixed patterns before they reach a script.

Not tested against a real cluster in this repository (there is none here): the tests drive these functions through a stand-in that
behaves like sbatch, squeue, sacct, scontrol and scancel. Sites differ (accounting may be off, partitions are named differently), so the first
real use should be a one-minute test job.
"""

from __future__ import annotations

import io
import re
import shlex
import subprocess
import tarfile
import time
import uuid
from pathlib import Path
from typing import Any

from biomni_ui.automation import jobs, remote

MAX_RESULT_BYTES = 500 * 1024 * 1024
REFRESH_EVERY = 10  # seconds: a status asked for again sooner is answered from the record
_NAME = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")
_PARTITION = re.compile(r"^[A-Za-z0-9_.,-]{1,60}$")
_TIME = re.compile(r"^(?:\d{1,3}-)?\d{1,2}(?::\d{2}){0,2}$")
_MEM = re.compile(r"^\d{1,6}[KMGT]?$")
_ID = re.compile(r"^\d{1,12}$")

# Slurm job states -> the job record's states (jobs.TERMINAL are the final ones)
STATES = {"PENDING": "queued", "CONFIGURING": "queued", "RUNNING": "running", "COMPLETING": "running", "SUSPENDED": "running", "REQUEUED": "queued",
          "COMPLETED": "done", "FAILED": "failed", "TIMEOUT": "failed", "OUT_OF_MEMORY": "failed", "NODE_FAIL": "failed", "BOOT_FAIL": "failed",
          "DEADLINE": "failed", "PREEMPTED": "failed", "CANCELLED": "cancelled"}


class SlurmError(RuntimeError):
    """The scheduler or the connection said no; the text is what to tell the researcher."""


def ssh_run(host: dict[str, Any], command: str, input_bytes: bytes | None = None, timeout: int = 60) -> tuple[int, bytes, str]:
    """(exit code, stdout, stderr text) of a command on the host. Replaced by a stand-in in the tests."""
    try:
        proc = subprocess.run(remote.command_for(host, command), input=input_bytes, capture_output=True, timeout=timeout, env=remote.ssh_environment(),
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except FileNotFoundError as e:
        raise SlurmError("ssh was not found on this computer (install the OpenSSH client, or Git for Windows).") from e
    except subprocess.TimeoutExpired as e:
        raise SlurmError(f"The cluster did not answer within {timeout} seconds.") from e
    return proc.returncode, proc.stdout, proc.stderr.decode("utf-8", errors="replace")


def _run(host: dict[str, Any], command: str, input_bytes: bytes | None = None, timeout: int = 60) -> str:
    code, out, err = ssh_run(host, command, input_bytes, timeout)
    if code != 0:
        raise SlurmError(_explain(err or out.decode("utf-8", errors="replace"), command))
    return out.decode("utf-8", errors="replace")


def _explain(message: str, command: str) -> str:
    text = " ".join(message.split())[:300]
    low = text.lower()
    if "command not found" in low or "not found" in low and ("sbatch" in low or "squeue" in low):
        return f"This host has no Slurm commands in its login shell ({text})."
    if "permission denied" in low or "host key verification failed" in low:
        return f"The connection was refused ({text}). Run `ssh <host> true` once in a terminal to trust the host and check the key."
    return text or f"The command failed: {command[:80]}"


def _check_options(name: str, partition: str, time_limit: str, cpus: int, mem: str, gpus: int) -> None:
    if not _NAME.match(name or ""):
        raise ValueError("The job name may use letters, digits, dot, dash and underscore (1 to 40).")
    if partition and not _PARTITION.match(partition):
        raise ValueError("The partition name is not valid.")
    if time_limit and not _TIME.match(time_limit):
        raise ValueError("The time limit is written as minutes, HH:MM:SS or D-HH:MM:SS.")
    if not 1 <= int(cpus) <= 512:
        raise ValueError("CPUs must be between 1 and 512.")
    if mem and not _MEM.match(mem):
        raise ValueError("Memory is a number with an optional K, M, G or T (for example 16G).")
    if not 0 <= int(gpus) <= 16:
        raise ValueError("GPUs must be between 0 and 16.")


def build_script(command: str, name: str, partition: str = "", time_limit: str = "", cpus: int = 1, mem: str = "", gpus: int = 0) -> str:
    """The batch script: the #SBATCH lines for the options that are set, then the command."""
    _check_options(name, partition, time_limit, cpus, mem, gpus)
    lines = ["#!/bin/bash", f"#SBATCH --job-name={name}", "#SBATCH --output=slurm-%j.log", f"#SBATCH --cpus-per-task={int(cpus)}"]
    if partition:
        lines.append(f"#SBATCH --partition={partition}")
    if time_limit:
        lines.append(f"#SBATCH --time={time_limit}")
    if mem:
        lines.append(f"#SBATCH --mem={mem}")
    if gpus:
        lines.append(f"#SBATCH --gres=gpu:{int(gpus)}")
    return "\n".join(lines) + "\n\nset -e\n" + command.rstrip() + "\n"


def _remote_dir(host: dict[str, Any]) -> str:
    base = (host.get("base_dir") or "~").rstrip("/")
    return f"{base}/biomni-jobs/{uuid.uuid4().hex[:10]}"


def _q(path: str) -> str:
    """A path quoted for the remote shell, a leading ~ left for the shell to expand."""
    if path == "~":
        return "~"
    if path.startswith("~/"):
        return "~/" + shlex.quote(path[2:])
    return shlex.quote(path)


def submit(host: dict[str, Any], command: str, cwd: Path | str, title: str = "", conversation_id: str = "", *, name: str = "biomni",
           partition: str = "", time_limit: str = "", cpus: int = 1, mem: str = "", gpus: int = 0) -> dict[str, Any]:
    """Hand the command to Slurm on the host. Returns the local job record (kind "slurm", status "queued"). Raises jobs.Refused when the
    action rules stop the command, ValueError for a bad option, and SlurmError when the cluster refuses."""
    from biomni_ui.agent import action_rules

    command = (command or "").strip()
    if not command:
        raise ValueError("a job needs a command")
    held = action_rules.gate(command, cwd)
    if held:
        raise jobs.Refused(held["text"])
    script = build_script(command, name, partition, time_limit, cpus, mem, gpus)
    folder = _remote_dir(host)
    _run(host, f"mkdir -p {_q(folder)} && cat > {_q(folder)}/job.sh", script.encode("utf-8"))
    out = _run(host, f"cd {_q(folder)} && sbatch --parsable job.sh")
    slurm_id = out.strip().split(";")[0].strip()
    if not _ID.match(slurm_id):
        raise SlurmError(f"Slurm did not give a job number (it said: {out.strip()[:120]!r}).")
    job_id = uuid.uuid4().hex[:12]
    job = {"id": job_id, "kind": "slurm", "title": (title or command)[:120], "command": command, "cwd": str(Path(cwd)), "conversation_id": conversation_id,
           "status": "queued", "pid": None, "exit_code": None, "started": time.time(), "ended": None, "host": host.get("name", ""), "host_id": host.get("id", ""),
           "slurm_id": slurm_id, "remote_dir": folder, "slurm_state": "PENDING", "checked": 0.0,
           "options": {"name": name, "partition": partition, "time": time_limit, "cpus": int(cpus), "mem": mem, "gpus": int(gpus)}}
    jobs._write(job)
    return job


def _load(job_id: str) -> dict[str, Any]:
    job = jobs._read(job_id)
    if job is None or job.get("kind") != "slurm":
        raise LookupError("No such Slurm job.")
    return job


def _host_of(job: dict[str, Any]) -> dict[str, Any]:
    host = remote.get_host(job.get("host_id", ""))
    if host is None:
        raise SlurmError("The host of this job is no longer set up. Add it again to follow the job.")
    return host


def _ask(host: dict[str, Any], command: str) -> tuple[int, str]:
    """(exit code, stdout) of a scheduler query. A command that fails is an answer (the job is not known there); a lost connection is an error."""
    code, out, err = ssh_run(host, command)
    if code == 255:  # ssh's own failure: no answer was obtained, and nothing must be concluded from it
        raise SlurmError(_explain(err, command))
    return code, out.decode("utf-8", errors="replace")


def _state_text(host: dict[str, Any], slurm_id: str) -> tuple[str, str]:
    """(Slurm state, exit code text) from the first source that knows the job: squeue, then sacct, then scontrol."""
    code, out = _ask(host, f"squeue -h -j {slurm_id} -o %T")
    state = out.strip().split("\n")[0].strip() if code == 0 else ""
    if state:
        return state.upper(), ""
    code, out = _ask(host, f"sacct -j {slurm_id} -n -P -X -o State,ExitCode")
    rows = [r for r in out.strip().splitlines() if r.strip()] if code == 0 else []
    if rows:
        fields = rows[0].split("|")
        return fields[0].split()[0].upper(), fields[1] if len(fields) > 1 else ""
    code, text = _ask(host, f"scontrol show job {slurm_id}")
    text = text if code == 0 else ""
    m = re.search(r"JobState=(\w+)", text)
    if m:
        e = re.search(r"ExitCode=(\d+:\d+)", text)
        return m.group(1).upper(), e.group(1) if e else ""
    return "", ""


def refresh(job_id: str, force: bool = False) -> dict[str, Any]:
    """Ask the scheduler where the job is and update the record. A status asked for again within REFRESH_EVERY seconds is not asked twice."""
    job = _load(job_id)
    if job["status"] in jobs.TERMINAL or (not force and time.time() - float(job.get("checked") or 0) < REFRESH_EVERY):
        return job
    host = _host_of(job)
    state, exit_text = _state_text(host, job["slurm_id"])
    job["checked"] = time.time()
    if not state:
        # the scheduler has forgotten the job and keeps no accounting: if its log is there it ended, else it is unknown
        code, _ = _ask(host, f"test -s {_q(job['remote_dir'])}/slurm-{job['slurm_id']}.log")
        if code == 0:
            job.update(status="done", slurm_state="UNKNOWN (finished, no accounting)", ended=job.get("ended") or time.time())
        else:
            job.update(slurm_state="UNKNOWN")
    else:
        job["slurm_state"] = state
        status = STATES.get(state.split("+")[0], job["status"])  # "CANCELLED+" is cancelled
        job["status"] = status
        if status in jobs.TERMINAL:
            job["ended"] = job.get("ended") or time.time()
            m = re.match(r"(\d+):\d+", exit_text or "")
            job["exit_code"] = int(m.group(1)) if m else (0 if status == "done" else None)
    jobs._write(job)
    return job


def tail_log(job_id: str, lines: int = 200) -> str:
    """The last lines of the job's log on the cluster ('' while it has not written one yet)."""
    job = _load(job_id)
    host = _host_of(job)
    path = f"{_q(job['remote_dir'])}/slurm-{job['slurm_id']}.log"
    code, out, _ = ssh_run(host, f"test -f {path} && tail -n {int(max(1, min(lines, 2000)))} {path}")
    return out.decode("utf-8", errors="replace") if code == 0 else ""


def cancel(job_id: str) -> dict[str, Any]:
    job = _load(job_id)
    if job["status"] in jobs.TERMINAL:
        return job
    host = _host_of(job)
    _run(host, f"scancel {job['slurm_id']}")
    job["status"] = "cancelled"
    job["slurm_state"] = "CANCELLED"
    job["ended"] = time.time()
    jobs._write(job)
    return job


def _safe_extract(data: bytes, dest: Path) -> list[str]:
    """Unpack a tar.gz stream into dest. Absolute paths, '..', links and devices are refused; the total size is limited."""
    dest.mkdir(parents=True, exist_ok=True)
    root = dest.resolve()
    written, total = [], 0
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for member in tar:
            target = (dest / member.name).resolve()
            if root != target and root not in target.parents:
                raise SlurmError(f"The result archive holds a path outside the destination ({member.name}); nothing was unpacked.")
            if member.issym() or member.islnk() or member.isdev():
                continue
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            total += member.size
            if total > MAX_RESULT_BYTES:
                raise SlurmError("The results are larger than 500 MB. Copy them from the cluster yourself.")
            target.parent.mkdir(parents=True, exist_ok=True)
            src = tar.extractfile(member)
            if src is not None:
                target.write_bytes(src.read())
                written.append(str(target.relative_to(root)).replace("\\", "/"))
    return written


def fetch_results(job_id: str) -> dict[str, Any]:
    """Bring the job's folder back (the script and the log included) into <conversation folder>/slurm-<id>/. Returns the files written."""
    job = _load(job_id)
    host = _host_of(job)
    code, out, err = ssh_run(host, f"cd {_q(job['remote_dir'])} && tar -czf - .", timeout=600)
    if code != 0:
        raise SlurmError(_explain(err, "tar"))
    if len(out) > MAX_RESULT_BYTES:
        raise SlurmError("The results are larger than 500 MB. Copy them from the cluster yourself.")
    dest = Path(job["cwd"]) / f"slurm-{job['slurm_id']}"
    files = _safe_extract(out, dest)
    job["results"] = {"folder": str(dest), "files": files[:200], "fetched": time.time()}
    jobs._write(job)
    return job


def probe(host: dict[str, Any]) -> dict[str, Any]:
    """Does this host have Slurm, and which partitions: {"ok", "partitions": [{"name", "state", "limit", "nodes"}], "message"}."""
    try:
        out = _run(host, 'sinfo -h -o "%P|%a|%l|%D"', timeout=30)
    except SlurmError as e:
        return {"ok": False, "partitions": [], "message": str(e)}
    parts = []
    for line in out.strip().splitlines():
        f = line.split("|")
        if len(f) >= 4:
            parts.append({"name": f[0].rstrip("*"), "default": f[0].endswith("*"), "state": f[1], "limit": f[2], "nodes": f[3]})
    return {"ok": True, "partitions": parts, "message": ""}
