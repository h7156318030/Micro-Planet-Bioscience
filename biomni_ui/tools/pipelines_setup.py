"""The buttons of the Pipelines page: install what a Nextflow pipeline needs and is missing, step by step, with the commands shown before anything runs.

Nothing here runs by itself. Each action is a short list of commands that the page shows in full; it runs only when the person confirms that action, one at a time, in the background, with
the output kept for the page to show. Installing a program is the person's decision, so every action says how much it downloads and what it changes. WSL is changed only by the two
actions that say so (they ask for a second confirmation in the page): the app never repairs WSL on its own.

Actions (each is offered only when it is needed and possible):
  wsl-fresh     a Linux distribution that starts: removes a registration whose disk is missing, installs Ubuntu-24.04 into a folder (default ~/WSL/Ubuntu-24.04), about 400 MB
  wsl-java      Java 17 inside WSL (apt, root), about 200 MB
  wsl-nextflow  Nextflow inside WSL, about 20 MB
  wsl-micromamba  micromamba inside WSL (the Conda/Mamba choice), about 100 MB
"""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

DEFAULT_FOLDER = str(Path.home() / "WSL" / "Ubuntu-24.04")
_lock = threading.Lock()
_jobs: dict[str, dict[str, Any]] = {}  # action id -> {state: running|done|failed, log: [..], started, finished}


def _wsl_user_root(distro: str, script: str) -> list[str]:
    return ["wsl", "-d", distro, "-u", "root", "-e", "bash", "-lc", script]


def actions(env: dict[str, Any], folder: str = "") -> list[dict[str, Any]]:
    """The actions for the environment that `pipelines_env.check()` returned: id, what it does, the exact commands, the download size, whether it needs the second confirmation, and whether it can run now."""
    wsl = env.get("wsl") or {}
    tools = wsl.get("tools") or {}
    distro = wsl.get("default") or "Ubuntu-24.04"
    usable = bool(wsl.get("usable"))
    broken_disk = (not usable) and any(k in str(wsl.get("problem") or "") for k in ("ERROR_PATH_NOT_FOUND", "找不到指定的路径", "MountDisk", "ext4.vhdx"))
    target = folder.strip() or DEFAULT_FOLDER
    out: list[dict[str, Any]] = []
    if sys.platform == "win32" and not usable:
        steps: list[list[str]] = []
        if wsl.get("distros"):
            steps.append(["wsl", "--unregister", distro])
        steps.append(["wsl", "--install", "Ubuntu-24.04", "--location", target, "--no-launch", "--web-download"])
        out.append({"id": "wsl-fresh", "title": "Install a Linux distribution that starts (Ubuntu 24.04)", "needs_second_confirm": True, "download_mb": 400, "changes_wsl": True,
                    "what": (("Removes the registration of the distribution that does not start (its disk file is missing, so nothing can be recovered from it), then installs a fresh Ubuntu 24.04 into the folder below. Takes several minutes."
                              if broken_disk else
                              "Removes the registration of the distribution that does not start (anything inside it is deleted), then installs a fresh Ubuntu 24.04 into the folder below. Takes several minutes.")
                             if wsl.get("distros") else "Installs Ubuntu 24.04 into the folder below. Takes several minutes."),
                    "commands": [" ".join(s) for s in steps], "steps": steps, "available": True, "unregisters": bool(wsl.get("distros"))})
    if sys.platform == "win32" and usable:
        if not tools.get("java"):
            out.append({"id": "wsl-java", "title": "Install Java 17 inside WSL", "needs_second_confirm": False, "download_mb": 200, "changes_wsl": False,
                        "what": "apt installs openjdk-17-jre-headless, curl and unzip inside the Linux distribution.",
                        "commands": ["apt-get update", "apt-get install -y openjdk-17-jre-headless curl unzip"],
                        "steps": [_wsl_user_root(distro, "apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y openjdk-17-jre-headless curl unzip")], "available": True})
        if not tools.get("nextflow"):
            ready = bool(tools.get("java"))
            out.append({"id": "wsl-nextflow", "title": "Install Nextflow inside WSL", "needs_second_confirm": False, "download_mb": 20, "changes_wsl": False,
                        "what": "Downloads Nextflow from get.nextflow.io and puts it in /usr/local/bin." + ("" if ready else " Install Java first."),
                        "commands": ["curl -s https://get.nextflow.io | bash", "install -m755 nextflow /usr/local/bin/nextflow"],
                        "steps": [_wsl_user_root(distro, "cd /tmp && curl -fsSL https://get.nextflow.io | bash && install -m755 nextflow /usr/local/bin/nextflow && nextflow -version | head -3")], "available": ready})
        if not (tools.get("conda") or tools.get("mamba") or tools.get("micromamba")):
            out.append({"id": "wsl-micromamba", "title": "Install micromamba inside WSL (Conda/Mamba choice)", "needs_second_confirm": False, "download_mb": 100, "changes_wsl": False,
                        "what": "Downloads micromamba from micro.mamba.pm into /usr/local/bin. Each pipeline then builds its own environments the first time it runs.",
                        "commands": ["curl -Ls https://micro.mamba.pm/api/micromamba/linux-64/latest | tar -xvj bin/micromamba", "install -m755 bin/micromamba /usr/local/bin/micromamba"],
                        "steps": [_wsl_user_root(distro, "cd /tmp && curl -fsSL https://micro.mamba.pm/api/micromamba/linux-64/latest | tar -xvj bin/micromamba && install -m755 bin/micromamba /usr/local/bin/micromamba && micromamba --version")],
                        "available": bool(tools.get("curl", True))})
    return out


def _decode(raw: bytes) -> str:
    text = raw.decode("utf-16-le", errors="replace") if b"\x00" in raw[:60] else raw.decode("utf-8", errors="replace")
    return text.replace("\x00", "")


def _run_steps(job_id: str, steps: list[list[str]], runner: Callable[[list[str]], tuple[int, str]]) -> None:
    job = _jobs[job_id]
    try:
        for step in steps:
            with _lock:
                job["log"].append("$ " + " ".join(step)[:220])
            code, out = runner(step)
            with _lock:
                job["log"].extend(line for line in out.splitlines()[-30:] if line.strip())
            if code != 0:
                with _lock:
                    job["state"], job["finished"] = "failed", time.time()
                    job["log"].append(f"The step failed (exit code {code}). Nothing after it was run.")
                return
        with _lock:
            job["state"], job["finished"] = "done", time.time()
            job["log"].append("Done. Press Check again.")
    except Exception as e:  # noqa: BLE001
        with _lock:
            job["state"], job["finished"] = "failed", time.time()
            job["log"].append(f"{type(e).__name__}: {str(e)[:200]}")


def _real_runner(step: list[str]) -> tuple[int, str]:
    r = subprocess.run(step, capture_output=True, timeout=1800, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.returncode, _decode((r.stdout or b"") + (r.stderr or b""))


def start(action_id: str, env: dict[str, Any], confirmed: bool, second_confirmed: bool = False, folder: str = "",
          runner: Callable[[list[str]], tuple[int, str]] | None = None, wait: bool = False) -> dict[str, Any]:
    """Run one action in the background. Raises ValueError with a readable reason when it is unknown, not possible now, not confirmed, or already running."""
    acts = {a["id"]: a for a in actions(env, folder)}
    act = acts.get(action_id)
    if act is None:
        raise ValueError("This step is not needed or not possible right now. Press Check again.")
    if not act["available"]:
        raise ValueError("Do the step before it first (see the order on the page).")
    if not confirmed:
        raise ValueError("Confirm the commands first.")
    if act["needs_second_confirm"] and not second_confirmed:
        raise ValueError("This step changes WSL itself: confirm a second time.")
    with _lock:
        if _jobs.get(action_id, {}).get("state") == "running":
            raise ValueError("This step is already running.")
        _jobs[action_id] = {"state": "running", "log": [], "started": time.time(), "finished": 0.0}
    t = threading.Thread(target=_run_steps, args=(action_id, act["steps"], runner or _real_runner), daemon=True, name=f"pipelines-{action_id}")
    t.start()
    if wait:
        t.join(30)
    return status(action_id)


def status(action_id: str = "") -> dict[str, Any]:
    with _lock:
        if action_id:
            j = _jobs.get(action_id)
            return {"id": action_id, "state": j["state"] if j else "idle", "log": list(j["log"]) if j else []}
        return {k: {"state": v["state"], "log": list(v["log"])} for k, v in _jobs.items()}
