"""Biomni's specialist tools for the general loop: find them by keyword, run them by name.

The loop's model has a shell and a web search. Biomni also ships 225 stock tools (database queries, genomics, pharmacology,
immunology ...) and we added fast ones (author papers, trial registry, database lookups, charts, reports). Putting 250 schemas
in front of the model costs a round trip and drowns the prompt, so the model asks for them: `find_tools` ranks the catalog by
the words of a query and prints name, parameters and a one-line description; `run_tool` calls one by name with a JSON
object of arguments. They run inside this process, where the tools that need a model (the `query_*` family) are bound to ours.
"""

from __future__ import annotations

import contextlib
import importlib
import io
import json
import pkgutil
import re
import threading
from pathlib import Path
from typing import Any

HEALTH_FILE = Path(__file__).resolve().parent.parent.parent / "ui_data" / "tool_health.json"
_BAD = ("restricted", "missing-deps", "not-found", "unimportable")  # M0 Zero-Facade: quarantine ALL non-runnable tools so find_tools/run_tool never waste turns
_CACHE: list[dict[str, Any]] = []
_LOCK = threading.Lock()
OUTPUT_LIMIT = 30000


def _health() -> dict[str, str]:
    try:
        from biomni_ui.tools.tool_health import LEGACY_STATUS  # cache files written before the status tokens were English

        rows = json.loads(HEALTH_FILE.read_text(encoding="utf-8")).get("rows", [])
        return {r["name"]: LEGACY_STATUS.get(r.get("status", ""), r.get("status", "")) for r in rows}
    except Exception:
        return {}


def catalog() -> list[dict[str, Any]]:
    """Every tool as {name, import (module path), description, required [(name, type)], optional [(name, type)], status}."""
    with _LOCK:
        if _CACHE:
            return _CACHE
        health = _health()
        items: list[dict[str, Any]] = []
        try:
            import biomni.tool.tool_description as td

            for m in pkgutil.iter_modules(td.__path__):
                try:
                    mod = importlib.import_module(f"biomni.tool.tool_description.{m.name}")
                except Exception:
                    continue
                for d in getattr(mod, "description", []) or []:
                    items.append(_entry(d, f"biomni.tool.{m.name}", health.get(d.get("name", ""), "available")))
        except Exception:
            pass
        try:
            from biomni_ui.agent import fast_tools

            for d in fast_tools.SCHEMAS:
                items.append(_entry({"module": fast_tools.MODULE, **d}, d.get("module") or fast_tools.MODULE, "available"))
        except Exception:
            pass
        _CACHE.extend(items)
        return _CACHE


def _entry(d: dict[str, Any], module: str, status: str) -> dict[str, Any]:
    return {
        "name": d.get("name", ""), "import": module, "description": " ".join(str(d.get("description", "")).split()),
        "required": [(p.get("name"), p.get("type", "")) for p in d.get("required_parameters", [])],
        "optional": [(p.get("name"), p.get("type", ""), p.get("default")) for p in d.get("optional_parameters", [])], "status": status,
    }


def health_summary() -> dict[str, Any]:
    """Structured truth summary of Biomni specialist tools (usable vs quarantined)."""
    tools = catalog()
    by_status: dict[str, int] = {}
    quarantined: list[dict[str, str]] = []
    for t in tools:
        st = str(t.get("status") or "unknown")
        by_status[st] = by_status.get(st, 0) + 1
        if any(b in st for b in _BAD):
            quarantined.append({"name": str(t.get("name") or ""), "module": str(t.get("import") or ""), "status": st})
    total = len(tools)
    q_count = len(quarantined)
    return {
        "total": total,
        "usable": total - q_count,
        "quarantined": q_count,
        "usable_pct": round(100.0 * (total - q_count) / total, 1) if total else 0.0,
        "by_status": by_status,
        "quarantined_sample": quarantined[:25],
    }


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) >= 2]


def find_tools(query: str, limit: int = 8) -> str:
    """The best matches for a keyword query (English words work best), with how to call each. When none of the everyday tools fits, the extension tools (ToolUniverse) that do are listed
    after them: run_tool runs one of those too, and mounts the extension for the task."""
    out = _find_local(query, limit)
    try:
        from biomni_ui.store import mounts

        if mounts.auto_enabled():
            from biomni_ui.tools import tooluniverse_gateway as tug

            ext = tug.tooluniverse_search(query, 5)
            if ext.startswith("ToolUniverse tools matching"):
                out += "\n\nExtension tools (ToolUniverse), run them with run_tool(name, arguments) like the others:\n" + ext.split("\n", 1)[1]
    except Exception:  # noqa: BLE001 - the extension is an extra
        pass
    return out


def _find_local(query: str, limit: int = 8) -> str:
    """The best matches among the everyday specialist tools."""
    words = _words(query)
    tools = catalog()
    usable = [t for t in tools if not any(b in t["status"] for b in _BAD)]
    if not usable:
        return "No specialist tool catalogue is available."
    from biomni_ui.core import usage

    scored = []
    for t in usable:
        name_words = set(_words(t["name"].replace("_", " ")))
        desc = t["description"].lower()
        score = sum(3 for w in words if w in name_words) + sum(1 for w in words if w in desc)
        if score and "PREFERRED" in t["description"]:
            score += 2
        if score:  # a function used before ranks above an equal match
            score += usage.store().bonus("func", t["name"])
            scored.append((score, t))
    scored.sort(key=lambda x: -x[0])
    if not scored:
        hint = "" if words else " (the query has no English keywords; use English keywords such as 'clinical trials', 'protein', 'variant', 'pathway')"
        preferred = [t for t in usable if "PREFERRED" in t["description"]][:limit]
        if not preferred:
            return f"No matching specialist tool.{hint}"
        picked = preferred
        head = f"No tool matched the keywords{hint}; these common quick tools are listed instead:\n"
    else:
        picked = [t for _, t in scored[:limit]]
        head = f"{len(scored)} tools matched; the first {len(picked)} are listed (call with run_tool(name, arguments); arguments is a JSON object):\n"
    lines = [head]
    for t in picked:
        req = ", ".join(f"{n}: {ty}" for n, ty in t["required"]) or "none"
        opt = ", ".join(f"{n}: {ty}" + (f" = {d!r}" if d is not None else "") for n, ty, d in t["optional"]) or "none"
        lines.append(f"- {t['name']}  ({t['import']})\n  {t['description'][:260]}\n  Required parameters: {req}\n  Optional parameters: {opt}")
    lines.append(f"\n({len(usable)} usable tools in all; the {len(tools) - len(usable)} that cannot run on this machine are not listed)")
    return "\n".join(lines)


def _run_extension(name: str, arguments: dict[str, Any] | None) -> str | None:
    """Run a ToolUniverse tool the agent found with find_tools: the extension is mounted for the task on demand. None when there is no such tool (or on-demand mounting is off)."""
    try:
        from biomni_ui.store import mounts
        from biomni_ui.tools import tooluniverse_gateway as tug

        if not any(t.get("name") == name for t in tug._tools()):
            return None
        if not mounts.allow("tool", "tooluniverse"):
            return "The extension tools (ToolUniverse) are not mounted on this project and on-demand mounting is off."
        return tug.tooluniverse_run(name, arguments)
    except Exception:  # noqa: BLE001
        return None


def run_tool(name: str, arguments: dict[str, Any] | None = None, timeout: int = 60) -> str:
    """Call one tool by name with keyword arguments; returns what it printed and returned, or why it failed."""
    from biomni_ui.store import connectors

    if not connectors.enabled(name):
        return connectors.off_message(name)
    entry = next((t for t in catalog() if t["name"] == name), None)
    if entry is None:
        extension = _run_extension(name, arguments)
        if extension is not None:
            return extension
        return f"No tool named {name}. Look it up with find_tools first."
    if any(b in entry["status"] for b in _BAD):
        return f"Tool {name} cannot run on this computer ({entry['status']})."
    try:
        fn = getattr(importlib.import_module(entry["import"]), name)
    except Exception as e:
        return f"Could not load tool {name}: {type(e).__name__}: {str(e)[:200]}"
    args = arguments if isinstance(arguments, dict) else {}
    # Safe parameter alias normalization (I-23): only remaps known synonyms when the
    # tool's signature actually accepts the target name and does not already have it.
    try:
        import inspect as _inspect

        _params = _inspect.signature(fn).parameters
        _has_kw = any(p.kind == _inspect.Parameter.VAR_KEYWORD for p in _params.values())
        if not _has_kw:
            _SYNONYMS = {
                "gene": ("gene_symbol", "gene_name", "symbol"),
                "gene_symbol": ("gene_name", "gene", "symbol"),
                "gene_name": ("gene_symbol", "gene", "symbol"),
                "symbol": ("gene_symbol", "gene_name", "gene"),
                "limit": ("max_results", "top_k", "size"),
                "max_results": ("limit", "top_k", "size"),
                "query": ("search_term", "term"),
            }
            normalized: dict[str, Any] = {}
            for k, v in args.items():
                if k in _params:
                    normalized[k] = v
                else:
                    mapped = next((cand for cand in _SYNONYMS.get(k, ()) if cand in _params and cand not in args and cand not in normalized), None)
                    normalized[mapped if mapped else k] = v
            args = normalized
    except Exception:
        pass
    from biomni_ui.tools import registry  # P2-2: a wrong argument is refused here, with the reason, before the tool is called

    try:
        args, problems = registry.check_arguments(entry, args, fn)
    except Exception:  # the check is an extra: if it cannot run, the call goes ahead as it always did
        problems = []
    if problems:
        return registry.refusal(name, entry, problems)

    def _exec_live() -> str:
        box: dict[str, Any] = {}
        buf = io.StringIO()

        def work() -> None:
            try:
                with contextlib.redirect_stdout(buf):
                    box["value"] = fn(**args)
            except Exception as e:  # reported to the model, which may fix the arguments and retry
                box["error"] = e

        th = threading.Thread(target=work, daemon=True)
        th.start()
        th.join(timeout)
        if th.is_alive():
            return f"Tool {name} did not return within {timeout} seconds, so the wait was abandoned. Try different parameters or another tool."
        if "error" in box:
            e = box["error"]
            req = ", ".join(n for n, _ in entry["required"]) or "none"
            return f"Tool {name} failed: {type(e).__name__}: {str(e)[:300]}\nRequired parameters of this tool: {req}"
        printed = buf.getvalue().strip()
        value = box.get("value")
        text = "\n".join(x for x in (printed, "" if value is None else (value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str))) if x).strip()
        if len(text) > OUTPUT_LIMIT:
            text = text[: OUTPUT_LIMIT - 5000] + f"\n... ({len(text) - OUTPUT_LIMIT} characters omitted in the middle) ...\n" + text[-5000:]
        return text or "(the tool gave no output)"

    from biomni_ui.core import tool_cache

    return tool_cache.get_or_run("biomni", name, args, _exec_live)
