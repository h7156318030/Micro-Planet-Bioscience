"""A gateway to the ToolUniverse collection (public package `tooluniverse`): find a tool by keywords, then run it.

Two functions for the agent: `tooluniverse_search` lists matching tool names with what they do; `tooluniverse_run` calls one
with its arguments. The collection is loaded once per process (about 1–2 s); each call goes to the tool's own public API.
"""

from __future__ import annotations

import contextlib
import io
import json
import threading
from typing import Any

_LOCK = threading.Lock()
_TU: Any = None


def _engine() -> Any:
    global _TU
    with _LOCK:
        if _TU is None:
            from tooluniverse import ToolUniverse

            with contextlib.redirect_stdout(io.StringIO()):  # the package prints its own loading lines; they are not part of any answer
                tu = ToolUniverse()
                tu.load_tools()
            _TU = tu
        return _TU


RUN_TIMEOUT_SECONDS = 45  # one outside call; the slowest ones took 30 to 50 seconds and failed anyway


def _tools() -> list[dict[str, Any]]:
    tu = _engine()
    return list(getattr(tu, "all_tools", []) or [])


def tooluniverse_search(query: str, limit: int = 10) -> str:
    """Tools in the ToolUniverse collection whose name or description contains every word of the query."""
    words = [w.lower() for w in (query or "").split() if w.strip()]
    if not words:
        return "Give a keyword, for example pubmed, clinvar or chembl."
    n = max(1, min(int(limit or 10), 50))
    scored = []
    for t in _tools():
        name = str(t.get("name", "")).lower()
        text = f"{name} {t.get('description', '')}".lower()
        found = [w for w in words if w in text]
        if found and (len(found) == len(words) or len(found) * 2 >= len(words)):  # every word, or at least half of them: a long query no longer finds nothing
            scored.append((len(found) / len(words) * 10 + sum(3 for w in found if w in name), t))
    scored.sort(key=lambda x: -x[0])
    hits = [t for _, t in scored]
    if not hits:
        return f"No ToolUniverse tool matches “{query}”."
    lines = [f"ToolUniverse tools matching “{query}” ({len(hits)} in all, first {min(n, len(hits))} listed):"]
    for t in hits[:n]:
        # 1.x lists required arguments as plain names; 0.x as {name: ...} objects. Both are read here.
        req = [(p.get("name") if isinstance(p, dict) else str(p)) for p in (t.get("parameter", {}) or {}).get("required", [])] if isinstance(t.get("parameter"), dict) else []
        lines.append(f"- {t.get('name')}: {' '.join(str(t.get('description', '')).split())[:160]}" + (f"(required parameters: {', '.join(req)})" if req else ""))
    return "\n".join(lines)


def parameter_help(name: str) -> str:
    """The arguments a tool accepts, for the message after a failed call: "Valid arguments: query (string, required), limit (integer)". Empty when the tool is unknown."""
    for t in _tools():
        if t.get("name") != name:
            continue
        p = t.get("parameter") if isinstance(t.get("parameter"), dict) else {}
        props = p.get("properties") if isinstance(p.get("properties"), dict) else {}
        required = {(r.get("name") if isinstance(r, dict) else str(r)) for r in (p.get("required") or [])}
        parts = []
        for key, spec in props.items():
            kind = spec.get("type") if isinstance(spec, dict) else ""
            parts.append(f"{key} ({kind or 'any'}{', required' if key in required else ''})")
        return f"\nValid arguments for {name}: " + ", ".join(parts) + "." if parts else ""
    return ""


def tooluniverse_run(name: str, arguments: dict[str, Any] | None = None) -> str:
    """Run one ToolUniverse tool by its exact name with its arguments; returns the JSON result (truncated)."""
    tool = (name or "").strip()
    if not tool:
        return "Give the tool name (find it with tooluniverse_search first)."
    args = arguments if isinstance(arguments, dict) else {}

    def _exec_live() -> str:
        import concurrent.futures as _cf

        def call() -> Any:
            with contextlib.redirect_stdout(io.StringIO()):
                return _engine().run({"name": tool, "arguments": args})

        pool = _cf.ThreadPoolExecutor(max_workers=1)
        try:
            out = pool.submit(call).result(timeout=RUN_TIMEOUT_SECONDS)
        except _cf.TimeoutError:  # a slow outside service must not hold the whole task: the agent is told, and tries another source
            return f"ToolUniverse tool {tool} did not answer within {RUN_TIMEOUT_SECONDS} seconds. Try another tool or source."
        except Exception as e:  # reported to the model like any failed step
            return f"ToolUniverse failed to run {tool}: {type(e).__name__}: {str(e)[:300]}"
        finally:
            pool.shutdown(wait=False)
        text = out if isinstance(out, str) else json.dumps(out, ensure_ascii=False, default=str)
        if isinstance(out, dict) and str(out.get("status")) == "error":
            text += parameter_help(tool)  # a wrong argument name is fixed in one retry instead of several guesses
        if len(text) > 30000:
            text = text[:29500] + f"\n... ({len(text) - 29500} characters omitted)"
        return text

    from biomni_ui.core import tool_cache

    return tool_cache.get_or_run("tooluniverse", tool, args, _exec_live)


def status() -> dict[str, Any]:
    """The installed ToolUniverse version, how many tools the collection holds, and its largest families (for the app to show)."""
    from collections import Counter
    from importlib import metadata

    try:
        version = metadata.version("tooluniverse")
    except metadata.PackageNotFoundError:
        version = "not installed"
    tools = _tools()
    families = Counter(str(t.get("name", "")).split("_")[0] for t in tools).most_common(12)
    return {"version": version, "count": len(tools), "families": [{"name": n, "count": c} for n, c in families]}


def catalogue(query: str = "", offset: int = 0, limit: int = 50) -> dict[str, Any]:
    """A page of the collection, for the app to list: every tool whose name or description contains every word of the query, with its
    short description and required arguments. `total` counts the matches, so the page can show how many there are."""
    words = [w.lower() for w in (query or "").split() if w.strip()]
    matches = []
    for t in _tools():
        name = str(t.get("name", ""))
        text = f"{name} {t.get('description', '')}".lower()
        if all(w in text for w in words):
            p = t.get("parameter") if isinstance(t.get("parameter"), dict) else {}
            req = [(r.get("name") if isinstance(r, dict) else str(r)) for r in (p.get("required") or [])]
            matches.append({"name": name, "description": " ".join(str(t.get("description", "")).split())[:240], "required": req})
    off = max(0, int(offset or 0))
    lim = max(1, min(int(limit or 50), 100))
    return {"total": len(matches), "offset": off, "items": matches[off:off + lim]}
