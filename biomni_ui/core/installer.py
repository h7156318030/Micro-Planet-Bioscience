"""Installs Python packages into the Biomni environment, in the background, one install at a time. The names must come from the
diagnostics report (doctor.installable_names), so nothing else can be installed from here."""

from __future__ import annotations

import importlib
import re
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
USER_PACKAGES_DIR = ROOT / "ui_data" / "packages"

_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
_QUICK_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

IMPORT_TO_PYPI: dict[str, str] = {
    "bio": "biopython",
    "cv2": "opencv-python",
    "pil": "pillow",
    "yaml": "pyyaml",
    "bs4": "beautifulsoup4",
    "skimage": "scikit-image",
    "sklearn": "scikit-learn",
    "umap": "umap-learn",
    "igraph": "python-igraph",
    "docx": "python-docx",
    "pptx": "python-pptx",
    "fitz": "pymupdf",
    "dateutil": "python-dateutil",
    "dotenv": "python-dotenv",
    "edge_tts": "edge-tts",
    "primer3": "primer3-py",
    "tdc": "PyTDC",
}

MIRROR_URLS: dict[str, str] = {
    "official": "",
    "tuna": "https://pypi.tuna.tsinghua.edu.cn/simple",
    "tsinghua": "https://pypi.tuna.tsinghua.edu.cn/simple",
    "aliyun": "https://mirrors.aliyun.com/pypi/simple/",
}

_lock = threading.Lock()
_job: dict[str, Any] = {"id": None, "running": False, "returncode": None, "log": [], "packages": []}
_quick_lock = threading.Lock()
_quick_jobs: dict[str, dict[str, Any]] = {}


def resolve_pypi_name(raw_name: str) -> str:
    """Map common Python import names to PyPI package names and validate safety."""
    name = str(raw_name or "").strip().split(".")[0]
    if not name or name.startswith("-") or not _QUICK_NAME.match(name):
        raise ValueError(f"Invalid package name: {raw_name!r}")
    return IMPORT_TO_PYPI.get(name.lower(), name)


def _refresh_import_paths() -> None:
    pkg_dir = str(USER_PACKAGES_DIR)
    if USER_PACKAGES_DIR.is_dir() and pkg_dir not in sys.path:
        sys.path.insert(0, pkg_dir)
    importlib.invalidate_caches()


def start_quick_install(package: str, mirror: str = "official") -> dict[str, Any]:
    """Install one PyPI package into ui_data/packages/ in a background thread."""
    pypi_pkg = resolve_pypi_name(package)
    mirror_key = str(mirror or "official").strip().lower()
    index_url = MIRROR_URLS.get(mirror_key, "")
    USER_PACKAGES_DIR.mkdir(parents=True, exist_ok=True)
    job_id = f"pkg_{uuid.uuid4().hex[:10]}"
    entry: dict[str, Any] = {
        "job_id": job_id,
        "package": pypi_pkg,
        "mirror": mirror_key if mirror_key in MIRROR_URLS else "official",
        "status": "running",
        "returncode": None,
        "log_tail": [],
        "error": "",
        "target": str(USER_PACKAGES_DIR),
    }
    with _quick_lock:
        _quick_jobs[job_id] = entry
        # Keep only most recent 50 quick-install job records
        if len(_quick_jobs) > 50:
            for old_key in list(_quick_jobs.keys())[:-50]:
                _quick_jobs.pop(old_key, None)

    threading.Thread(target=_run_quick, args=(job_id, pypi_pkg, index_url), daemon=True).start()
    return get_quick_install(job_id)


def get_quick_install(job_id: str) -> dict[str, Any]:
    with _quick_lock:
        item = _quick_jobs.get(str(job_id or ""))
        if item is None:
            raise KeyError(f"Unknown quick-install job: {job_id}")
        return {**item, "log_tail": list(item["log_tail"][-40:])}


def _run_quick(job_id: str, pypi_pkg: str, index_url: str) -> None:
    cmd = [sys.executable, "-m", "pip", "install", "--target", str(USER_PACKAGES_DIR), "--upgrade", "--no-input", pypi_pkg]
    if index_url:
        cmd.extend(["-i", index_url])
    rc = -1
    err = ""
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            clean = line.rstrip()
            if not clean:
                continue
            with _quick_lock:
                job = _quick_jobs.get(job_id)
                if job is not None:
                    job["log_tail"].append(clean)
                    del job["log_tail"][:-200]
        rc = proc.wait()
        if rc == 0:
            _refresh_import_paths()
        else:
            with _quick_lock:
                job = _quick_jobs.get(job_id)
                err = "\n".join((job or {}).get("log_tail", [])[-6:]) or f"pip exited with code {rc}"
    except Exception as e:
        err = f"{type(e).__name__}: {e}"
        with _quick_lock:
            job = _quick_jobs.get(job_id)
            if job is not None:
                job["log_tail"].append(err)
    finally:
        with _quick_lock:
            job = _quick_jobs.get(job_id)
            if job is not None:
                job["returncode"] = rc
                job["status"] = "done" if rc == 0 else "failed"
                job["error"] = err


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
