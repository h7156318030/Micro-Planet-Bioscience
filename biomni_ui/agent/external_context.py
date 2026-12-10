"""What an external framework is told about the user's own resources before it starts.

The Self-Bioscience Agent is given the skills, library hits and standing preferences that match a question. An external framework (Codex, Claude Code, Hermes, ...) has none of
that, so the same things are written at the head of its prompt: the user's standing instructions, the one or two skills that fit, the library items that match (with the
local path of each, so a framework with file tools can read them) and the library-first rule for regulatory questions. The framework can look further through the MCP bridge
(bridge_mcp.py) where it supports MCP.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

SKILLS = 2
SKILL_CHARS = 3500
HITS = 6
SNIPPET = 220
TOTAL = 12000


def _local_path(item_id: str) -> str:
    """Where an item's text lives on this computer: a library file, a saved paper's text or PDF; empty for the rest."""
    try:
        from biomni_ui.store import kb

        kind, ident, rel = kb.parse_item(item_id)
        if kind == "file":
            from biomni_ui.store import libraries

            p = libraries.file_path(ident, rel)
            return str(p) if p else ""
        if kind == "paper":
            from biomni_ui.papers import papers

            p = papers.text_file(ident) or papers.pdf_file(ident)
            return str(p) if p else ""
    except Exception:  # noqa: BLE001 - a path is an extra
        return ""
    return ""


def library_block(question: str) -> str:
    from biomni_ui.store import kb

    try:
        rows = kb.search(question, limit=HITS)
    except Exception:  # noqa: BLE001
        return ""
    if not rows:
        return ""
    lines = []
    for r in rows:
        where = {"paper": "saved paper", "file": "library file", "page": "Notion page", "site": "important website"}.get(r["kind"], r["kind"])
        path = _local_path(r["id"])
        snippet = f" — …{r['snippet'][:SNIPPET]}…" if r.get("snippet") else ""
        lines.append(f"- {r['title']} ({where}; {r['subtitle']}){snippet}" + (f"\n  Local file: {path}" if path else "") + (f"\n  Address: {r['subtitle']}" if r["kind"] == "site" else ""))
    return "From the user's library (read the local file before you rely on it):\n" + "\n".join(lines)


def skills_block(question: str, skill_store: Any) -> str:
    if skill_store is None:
        return ""
    from biomni_ui.agent import relevant
    from biomni_ui.skills import skill_tools

    try:
        from biomni_ui.store import mounts

        items = mounts.keep_active("skill", [s for s in skill_store.list() if s.get("enabled", True)])
        picks = relevant.skills_for(question, items)[:SKILLS]
    except Exception:  # noqa: BLE001
        return ""
    parts = []
    for item in picks:
        text = skill_tools.load(skill_store, str(item.get("id")), SKILL_CHARS)
        if text:
            parts.append(f"### Skill: {item.get('title') or item.get('id')}\n{text}")
    return ("The user's skills that fit this question (follow them where they apply):\n\n" + "\n\n".join(parts)) if parts else ""


def regulation_block(question: str) -> str:
    try:
        from biomni_ui.agent import relevant
        from biomni_ui.store import libraries

        return relevant.regulation_hint(question, [x for x in libraries.libraries() if x.get("category") == "regulations"])
    except Exception:  # noqa: BLE001
        return ""


def preface(question: str, skill_store: Any = None, briefing: str = "", bridge: bool = False) -> str:
    """The text placed before the question. Empty when the user has nothing that fits."""
    parts = []
    if briefing.strip():
        parts.append("About the user and their standing instructions:\n" + briefing.strip()[:2500])
    for block in (skills_block(question, skill_store), library_block(question), regulation_block(question)):
        if block:
            parts.append(block)
    if bridge:
        parts.append("You also have the tools of the MCP server \"biomni\": library_search and library_read (the user's library and important websites), find_skills and use_skill, "
                     "list_papers, memory_search, tooluniverse_search (database and analysis tools) and mcp_* (apps the user connected). Look in the user's own resources before the web.")
    text = "\n\n".join(parts)
    return text[:TOTAL]
