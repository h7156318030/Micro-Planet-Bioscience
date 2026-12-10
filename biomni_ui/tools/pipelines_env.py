"""Can a Nextflow pipeline run here, and what is missing: the checks behind the Pipelines page.

Nextflow runs on Linux and macOS. On Windows it runs inside WSL2, so the question is whether WSL has a working Linux distribution; Java 17 or newer is the other requirement.
Docker is only one of the ways to get a pipeline's tools: Conda/Mamba (`-profile conda`) and Singularity/Apptainer (`-profile singularity`) work without it, and a pipeline can
also use programs already installed (`-profile test` style local runs). So Docker is listed as one choice, not as a requirement.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from typing import Any

TIMEOUT = 25
PROFILES = [
    {"id": "conda", "label": "Conda / Mamba", "needs": "conda, mamba or micromamba inside WSL (about 100 MB for micromamba); each pipeline builds its own environments the first time", "docker": False},
    {"id": "singularity", "label": "Singularity / Apptainer", "needs": "apptainer inside WSL (needs root to install); runs the same containers as Docker, without a service", "docker": False},
    {"id": "docker", "label": "Docker", "needs": "Docker Desktop with WSL integration, or Docker inside WSL", "docker": True},
    {"id": "local", "label": "Programs already installed", "needs": "every tool the pipeline calls must be on the PATH inside WSL; only for a pipeline you know", "docker": False},
]


def _run(args: list[str], text: bool = True) -> tuple[int, str]:
    try:
        r = subprocess.run(args, capture_output=True, timeout=TIMEOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError) as e:
        return 1, type(e).__name__
    raw = (r.stdout or b"") + (r.stderr or b"")
    # wsl.exe talks in UTF-16 for its own messages and UTF-8 for what runs inside
    out = raw.decode("utf-16-le", errors="replace") if b"\x00" in raw[:40] else raw.decode("utf-8", errors="replace")
    return r.returncode, out.replace("\x00", "").strip()


def wsl_status() -> dict[str, Any]:
    """{installed, distros, default, usable, problem, tools}: whether WSL has a distribution that starts, and what is in it."""
    if sys.platform != "win32":
        return {"installed": False, "distros": [], "default": "", "usable": False, "problem": "", "tools": {}}
    if not shutil.which("wsl"):
        return {"installed": False, "distros": [], "default": "", "usable": False, "problem": "WSL is not installed.", "tools": {}}
    code, listing = _run(["wsl", "-l", "-q"])
    distros = [d.strip() for d in listing.splitlines() if d.strip() and "Windows" not in d and code == 0]
    if not distros:
        return {"installed": True, "distros": [], "default": "", "usable": False, "problem": "WSL has no Linux distribution. Install one: wsl --install -d Ubuntu-24.04", "tools": {}}
    name = distros[0]
    code, out = _run(["wsl", "-d", name, "-e", "bash", "-lc", "echo ok"])
    if code != 0 or not out.endswith("ok"):
        return {"installed": True, "distros": distros, "default": name, "usable": False, "problem": f"The distribution {name} does not start: {out[:240]}", "tools": {}}
    probe = "for t in java nextflow docker conda mamba micromamba apptainer singularity curl; do command -v $t >/dev/null 2>&1 && echo $t=1 || echo $t=0; done; java -version 2>&1 | head -1"
    _, found = _run(["wsl", "-d", name, "-e", "bash", "-lc", probe])
    tools = {line.split("=")[0]: line.endswith("=1") for line in found.splitlines() if "=" in line}
    tools["java_version"] = next((line for line in found.splitlines() if "version" in line), "")  # type: ignore[assignment]
    return {"installed": True, "distros": distros, "default": name, "usable": True, "problem": "", "tools": tools}


def windows_java() -> str:
    exe = shutil.which("java")
    if not exe:
        return ""
    _, out = _run([exe, "-version"])
    return out.splitlines()[0] if out else exe


def check() -> dict[str, Any]:
    """Everything the page shows: the platform, WSL, Java, Nextflow and the container choices, and the one sentence that says what to do next."""
    windows = sys.platform == "win32"
    wsl = wsl_status() if windows else {"installed": True, "usable": True, "tools": {}, "distros": [], "default": "", "problem": ""}
    native = bool(shutil.which("nextflow"))
    tools = wsl.get("tools") or {}
    if windows:
        runnable = bool(wsl["usable"] and tools.get("nextflow"))
    else:
        runnable = native
    if windows and not wsl["installed"]:
        nxt = "Nextflow does not run natively on Windows. Install WSL2 first: open PowerShell as administrator and run `wsl --install -d Ubuntu-24.04`, then restart."
    elif windows and not wsl["usable"]:
        nxt = "WSL is there but its Linux distribution does not start (see the reason). It has to be repaired or installed again before Nextflow can run; this app does not change WSL itself."
    elif windows and not tools.get("java"):
        nxt = "Inside WSL: install Java 17 or newer (`sudo apt install -y openjdk-17-jre-headless`), then Nextflow (`curl -s https://get.nextflow.io | bash`, about 20 MB)."
    elif windows and not tools.get("nextflow"):
        nxt = "Inside WSL: install Nextflow (`curl -s https://get.nextflow.io | bash && mv nextflow ~/bin/`, about 20 MB)."
    elif not runnable and not windows:
        nxt = "Install Java 17 or newer and Nextflow (`curl -s https://get.nextflow.io | bash`)."
    else:
        nxt = "Nextflow is ready. Choose how the pipeline gets its tools below; Docker is not required."
    have = {"conda": bool(tools.get("conda") or tools.get("mamba") or tools.get("micromamba")) if windows else bool(shutil.which("conda") or shutil.which("mamba") or shutil.which("micromamba")),
            "singularity": bool(tools.get("apptainer") or tools.get("singularity")) if windows else bool(shutil.which("apptainer") or shutil.which("singularity")),
            "docker": bool(tools.get("docker")) if windows else bool(shutil.which("docker")), "local": True}
    return {"platform": "windows" if windows else sys.platform, "wsl": wsl, "windows_java": windows_java() if windows else "", "runnable": runnable, "next": nxt,
            "profiles": [{**p, "available": have[p["id"]]} for p in PROFILES], "c_drive_free_gb": round(shutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\").free / 2**30, 1) if windows else None}


def _config_path():
    from pathlib import Path

    from biomni_ui.store import notes

    return Path(notes.STORE).parent / "pipelines.json"


def chosen_profile() -> str:
    """How the person wants a pipeline to get its tools (conda, singularity, docker or local); conda when nothing was chosen, because it needs no service and no root."""
    try:
        value = json.loads(_config_path().read_text(encoding="utf-8")).get("profile", "")
    except (OSError, ValueError):
        value = ""
    return value if value in {p["id"] for p in PROFILES} else "conda"


def choose_profile(profile: str) -> None:
    if profile not in {p["id"] for p in PROFILES}:
        raise ValueError("Unknown profile")
    path = _config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"profile": profile}), encoding="utf-8")
