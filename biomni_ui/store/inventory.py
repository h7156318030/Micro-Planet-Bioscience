"""What this app has right now, checked on the machine when it is asked: the one answer to "what tools do we have?".

Before this, the model answered such a question from its instructions (and had to say "not verified"), or probed one package at a time with the shell: slow, partly wrong (a shell does
not see the app's add-ons) and never complete. Here everything is looked at in one call, and every line says how it was checked:

    [tested]   it was started or connected just now and answered
    [found]    it is on this computer (a program, a file, a registered app) but was not run just now
    [off]      present, switched off in Settings
    [failed]   it is there, and the test just now did not succeed (the reason follows)
    [missing]  not on this computer

Nothing here changes anything, and nothing calls a model (a test that would cost model calls is not made, and the line says so).
"""

from __future__ import annotations

import os
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent.parent
TTL = 600  # seconds one report is reused
CHECK_SECONDS = 90  # the longest one check may take before it is reported as not finished
TITLE = "App inventory,"  # how every report begins (the loop keeps such a result whole)

SPEC: dict[str, Any] = {
    "type": "function", "name": "app_inventory",
    "description": ("What this app and computer really have, checked now: code environments, add-ons (PaperQA2, ToolUniverse), connected apps (live connection test), databases, "
                    "browser, computer and Office control, installed and missing software and data, skills. Use it for any question about what this system has, can do or has installed, "
                    "instead of probing with the shell."),
    "parameters": {"type": "object", "properties": {"title": {"type": "string", "description": "A short human title of this step, in the user's language."},
                                                    "refresh": {"type": "boolean", "description": "Check again even if a report from the last minutes exists."}},
                   "required": ["title"], "additionalProperties": False},
}

HOW_TO_ANSWER = ("How to answer from this report: in the user's language, as a short overview. Group it as: what works (tested), what is there but was not tested just now, what is "
                 "switched off or failed, what is missing (and that it can be installed or downloaded in Resource center → Tools → Packages). Do not check these again with the shell or "
                 "Python, do not add anything the report does not name, and do not hedge a line marked tested.")

skills_source: Callable[[], list[dict[str, Any]]] | None = None  # set by the server: the skills the app holds
_lock = threading.Lock()
_cache: dict[str, tuple[float, str]] = {}


def _switch(key: str) -> bool:
    from biomni_ui.core import settings

    try:
        return bool(settings.get(ROOT / "ui_data" / "settings.json", key))
    except Exception:  # noqa: BLE001
        return False


def _first_line(text: str) -> str:
    return (text.strip().splitlines() or [""])[-1][:160]


def python_env() -> list[str]:
    from biomni_ui.core import interpreters

    p = subprocess.run([interpreters.selected_python(), "-X", "utf8", "-c", "import sys, numpy, pandas; print(sys.version.split()[0])"], capture_output=True, text=True, timeout=CHECK_SECONDS)
    if p.returncode:
        return [f"[failed] Python (the python tool): {_first_line(p.stderr)}"]
    return [f"[tested] Python {p.stdout.strip()} (the python tool; numpy and pandas load)"]


def r_env() -> list[str]:
    from biomni_ui.tools import pykernel

    rscript = pykernel.locate_rscript()
    if not rscript:
        return ["[missing] R (Rscript not found)"]
    p = subprocess.run([rscript, "--vanilla", "-e", "cat(R.version.string)"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=CHECK_SECONDS)
    return [f"[tested] {p.stdout.strip()} (the r tool)" if not p.returncode else f"[failed] R: {_first_line(p.stderr)}"]


def paperqa() -> list[str]:
    from biomni_ui.papers import papers, papers_qa

    if not papers_qa.installed():
        return ["[missing] PaperQA2 (question answering over saved papers)"]
    p = subprocess.run([str(papers_qa.PYTHON), "-I", "-c", "import paperqa, importlib.metadata as m; print(m.version('paper-qa'))"], capture_output=True, text=True, timeout=CHECK_SECONDS)
    if p.returncode:
        return [f"[failed] PaperQA2: installed in ui_data/paperqa_venv but does not load: {_first_line(p.stderr)}"]
    version = _first_line(p.stdout)
    if not papers.load_config()["paperqa"].get("enabled"):
        return [f"[off] PaperQA2 {version}: loads, switched off in the paper library settings"]
    ep = papers_qa.endpoint()
    if ep is None:
        return [f"[failed] PaperQA2 {version}: loads, but has no model endpoint (paper library settings)"]
    return [f"[tested] PaperQA2 {version} (tool ask_papers: answers questions from the full text of the saved papers, with citations): loads in its own environment, switched on, model endpoint set ({ep['model']}). A trial question was not asked (it costs model calls)."]


def tooluniverse() -> list[str]:
    import importlib.util

    if importlib.util.find_spec("tooluniverse") is None:
        return ["[missing] ToolUniverse"]
    from biomni_ui.tools import tooluniverse_gateway

    return [f"[tested] ToolUniverse: loads, {len(tooluniverse_gateway._tools())} database tools listed (single services were not called now)"]


def desktop() -> list[str]:
    out = []
    from biomni_ui.tools import browser_tool

    browser = browser_tool._edge()
    if not browser:
        out.append("[missing] Browser for the browser tools (Edge or Chrome not found)")
    elif not _switch("browser_control"):
        out.append("[off] Browser control (Settings switch); the browser is installed")
    else:
        out.append("[found] Browser control: switched on, browser installed (not opened for this check)")
    out.append("[found] Computer control (screen, mouse, keyboard): switched on" if _switch("computer_control") else "[off] Computer control (Settings switch)")
    if os.name == "nt":
        import winreg

        for label, progid in (("Word", "Word.Application"), ("Excel", "Excel.Application"), ("PowerPoint", "PowerPoint.Application")):
            try:
                winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, progid + r"\CLSID"))
                out.append(f"[found] {label}: installed (the {label} tools work on files open in it" + ("" if _switch("computer_control") else "; they need computer control switched on") + ")")
            except OSError:
                out.append(f"[missing] {label}")
    return out


def connected_apps() -> list[str]:
    """Every connected app (MCP server), connected to now."""
    from biomni_ui.tools import mcp_client

    rows = mcp_client.listing()
    results: dict[str, str] = {}

    def one(server: dict[str, Any]) -> None:
        try:
            n = len(mcp_client.test_server(server["id"])["tools"])
            results[server["id"]] = f"[tested] {server['name']}: connected, {n} tools"
        except Exception as e:  # noqa: BLE001
            reason = mcp_client.scrub(str(e), "") if hasattr(mcp_client, "scrub") else str(e)
            results[server["id"]] = f"[failed] {server['name']}: {reason[:140]}"

    threads = [threading.Thread(target=one, args=(s,), daemon=True) for s in rows if s["enabled"]]
    for t in threads:
        t.start()
    end = time.time() + 30
    for t in threads:
        t.join(max(0.1, end - time.time()))
    out = [results.get(s["id"], f"[failed] {s['name']}: no answer within 30 seconds") for s in rows if s["enabled"]]
    off = [s["name"] for s in rows if not s["enabled"]]
    if off:
        out.append("[off] " + ", ".join(off))
    return out or ["No connected app is set up."]


def databases() -> list[str]:
    from biomni_ui.store import capabilities, connectors

    rows = connectors.listing()
    on = [r for r in rows if r["enabled"]]
    used, unused = [], []
    for r in on:
        record = capabilities.summary("database", names=list(r["tools"])) or capabilities.summary("tool", names=list(r["tools"]))
        if record and record.get("calls"):
            rate = record.get("success_rate")
            used.append(f"{r['title']} ({record['calls']} calls, {round((rate or 0) * 100)}% worked)")
        else:
            unused.append(r["title"])
    out = [f"{len(on)} of {len(rows)} database connectors are switched on. They are web services; none was called for this check."]
    if used:
        out.append("[found] Used here in the last 90 days, with how often the calls worked: " + "; ".join(used))
    if unused:
        out.append("[found] Switched on, not used here yet: " + "; ".join(unused))
    off = [r["title"] for r in rows if not r["enabled"]]
    if off:
        out.append("[off] " + "; ".join(off))
    return out


def software() -> list[str]:
    from biomni_ui.store import availability

    rows = availability.rows()
    out = []
    for kind, label in (("python", "Python packages"), ("r", "R packages"), ("cli", "Command-line programs"), ("data", "Data files")):
        mine = [r for r in rows if r["kind"] == kind]
        have = [r["name"] for r in mine if r["installed"]]
        gone = [r["name"] for r in mine if not r["installed"]]
        line = f"[found] {label}: {len(have)} of {len(mine)} listed ones are installed"
        if kind != "data" and have:  # a few names only: the report is read whole when it stays short
            line += f" (such as {', '.join(have[:5])})"
        out.append(line)
        if gone:
            out.append(f"[missing] {label}: " + ", ".join(gone))
    return out


def built_in() -> list[str]:
    from biomni_ui.tools import tool_health

    out = []
    try:
        counts = tool_health.summary(tool_health.load(ROOT / "ui_data" / "tool_health.json"))
        total = sum(counts.values())
        out.append(f"[found] Built-in specialist functions (find_tools / run_tool): {total}; by a reading of their code, {counts.get('available', 0)} can run here, "
                   + ", ".join(f"{n} {k}" for k, n in counts.items() if k != "available") + ". They were not run for this check.")
    except Exception as e:  # noqa: BLE001
        out.append(f"[failed] Built-in specialist functions could not be listed: {type(e).__name__}")
    if skills_source is not None:
        try:
            out.append(f"[found] Skills (method manuals, find_skills / use_skill): {len(skills_source())}")
        except Exception:  # noqa: BLE001
            pass
    try:
        from biomni_ui.store import local_apps

        apps = local_apps.listing("")
        if apps:
            out.append(f"[found] Programs on this computer the app can start: {len(apps)}")
    except Exception:  # noqa: BLE001
        pass
    out.append("Always there: shell commands, Python, web search and page reading, literature search, the paper and file library, plans, sub-agents, background jobs.")
    return out


SECTIONS: tuple[tuple[str, Callable[[], list[str]]], ...] = (
    ("Code environments", python_env), ("Code environments", r_env), ("Add-ons", paperqa), ("Add-ons", tooluniverse), ("Browser, computer and Office", desktop),
    ("Connected apps (MCP)", connected_apps), ("Database connectors", databases), ("Software and data", software), ("Built-in functions and skills", built_in),
)


def collect() -> str:
    """Run every check side by side and put the answers under their headings."""
    found: list[list[str] | None] = [None] * len(SECTIONS)

    def run(i: int, check: Callable[[], list[str]]) -> None:
        try:
            found[i] = check()
        except subprocess.TimeoutExpired:
            found[i] = [f"[failed] {check.__name__}: the check did not finish in {CHECK_SECONDS} seconds"]
        except Exception as e:  # noqa: BLE001 - one broken check does not take the report with it
            found[i] = [f"[failed] {check.__name__}: {type(e).__name__}: {str(e)[:120]}"]

    threads = [threading.Thread(target=run, args=(i, check), daemon=True) for i, (_, check) in enumerate(SECTIONS)]
    for t in threads:
        t.start()
    end = time.time() + CHECK_SECONDS + 10
    for t in threads:
        t.join(max(0.1, end - time.time()))
    lines = [f"{TITLE} checked {time.strftime('%Y-%m-%d %H:%M')} on this computer.", HOW_TO_ANSWER]
    heading = ""
    for i, (title, check) in enumerate(SECTIONS):
        if title != heading:
            heading = title
            lines.append(f"\n## {title}")
        lines.extend(f"- {x}" for x in (found[i] if found[i] is not None else [f"[failed] {check.__name__}: no result in time"]))
    return "\n".join(lines)


def report(refresh: bool = False) -> str:
    """The inventory as text, reused for a few minutes unless `refresh`."""
    with _lock:
        kept = _cache.get("report")
        if kept and not refresh and time.time() - kept[0] < TTL:
            return kept[1]
        text = collect()
        _cache["report"] = (time.time(), text)
        return text
