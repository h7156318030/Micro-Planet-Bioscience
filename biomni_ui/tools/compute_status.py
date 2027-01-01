"""What this computer is doing for the notebooks: its load, and the kernels (the persistent Python and R sessions of the conversations) that are running.

A kernel is a child process of whichever worker process ran the task, so the server's own list of kernels (pykernel.POOL) cannot see the ones in the workers. They are found
from the operating system instead: the processes that run the kernel servers, with their memory, their share of the processor, the conversation they belong to (the kernel is
started with BIOMNI_KERNEL_SESSION) and when they started. A kernel can be stopped from here; the conversation's next step starts a fresh one.
"""

from __future__ import annotations

import os
import platform
import time
from pathlib import Path
from typing import Any

MARKERS = ("pykernel_server.py", "rkernel_server.R")


def machine() -> dict[str, Any]:
    """The computer's name and load: processor share, memory in use, and the committed memory (what the system has promised, against what it can promise)."""
    try:
        import psutil
    except ImportError:
        return {"name": platform.node(), "system": platform.system().lower(), "cpus": os.cpu_count() or 1, "cpu_percent": 0.0,
                "memory_used": 0, "memory_total": 0, "commit_used": None, "commit_limit": None, "psutil_available": False}

    vm = psutil.virtual_memory()
    out: dict[str, Any] = {"name": platform.node(), "system": platform.system().lower(), "cpus": psutil.cpu_count(logical=True), "cpu_percent": psutil.cpu_percent(interval=None),
                           "memory_used": vm.used, "memory_total": vm.total, "commit_used": None, "commit_limit": None}
    try:
        if os.name == "nt":
            import ctypes

            class _Mem(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                            ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

            m = _Mem()
            m.dwLength = ctypes.sizeof(_Mem)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):  # type: ignore[attr-defined]
                out["commit_limit"], out["commit_used"] = int(m.ullTotalPageFile), int(m.ullTotalPageFile - m.ullAvailPageFile)
        else:
            sw = psutil.swap_memory()
            out["commit_limit"], out["commit_used"] = int(vm.total + sw.total), int(vm.used + sw.used)
    except Exception:  # noqa: BLE001 - the committed figure is an extra
        pass
    return out


def _is_kernel(cmdline: list[str]) -> str | None:
    text = " ".join(cmdline)
    if MARKERS[0] in text:
        return "python"
    if MARKERS[1] in text:
        return "r"
    return None


def kernels(titles: dict[str, tuple[str, str]] | None = None) -> list[dict[str, Any]]:
    """The running kernels, newest first: {pid, language, session, title, project_id, memory, cpu_percent, started, cwd}. `titles` maps a conversation id to (title, project id)."""
    try:
        import psutil
    except ImportError:
        return []

    found: list[tuple[Any, str]] = []
    for p in psutil.process_iter(["pid", "cmdline", "create_time"]):
        try:
            lang = _is_kernel(p.info.get("cmdline") or [])
        except Exception:  # noqa: BLE001
            continue
        if lang:
            found.append((p, lang))
    for p, _ in found:
        try:
            p.cpu_percent(None)
        except Exception:  # noqa: BLE001
            pass
    if found:
        time.sleep(0.05)
    out: list[dict[str, Any]] = []
    for p, lang in found:
        try:
            env = p.environ()
            session = env.get("BIOMNI_KERNEL_SESSION", "")
            title, project = (titles or {}).get(session, ("", ""))
            out.append({"pid": p.pid, "language": lang, "session": session, "title": title, "project_id": project, "memory": p.memory_info().rss,
                        "cpu_percent": round(p.cpu_percent(None) / max(1, psutil.cpu_count(logical=True) or 1) * 100, 1), "started": p.info.get("create_time") or 0.0,
                        "cwd": env.get("BIOMNI_KERNEL_CWD", ""), "cores": round(p.cpu_percent(None) / 100, 2)})
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    out.sort(key=lambda k: -k["started"])
    return out


def stop(pid: int) -> bool:
    """Stop one kernel (only a process that is a kernel server: no other process can be stopped from here). True when it was stopped."""
    import psutil

    try:
        p = psutil.Process(int(pid))
        if _is_kernel(p.cmdline()) is None:
            return False
        p.kill()
        return True
    except (psutil.NoSuchProcess, psutil.AccessDenied, ValueError):
        return False


def summary(project_id: str = "", titles: dict[str, tuple[str, str]] | None = None) -> dict[str, Any]:
    """The whole screen in one read: the machine, all the kernels, and the number of conversations they serve (in the project, when one is given)."""
    ks = kernels(titles)
    mine = [k for k in ks if not project_id or k["project_id"] == project_id]
    return {"machine": machine(), "kernels": ks, "project_sessions": len({k["session"] for k in mine}), "project_id": project_id, "r_installed": Path(os.environ.get("BIOMNI_RSCRIPT", "") or "x").is_file() or _r_here()}


def _r_here() -> bool:
    try:
        from biomni_ui.tools import pykernel

        return pykernel.r_available()
    except Exception:  # noqa: BLE001
        return False
