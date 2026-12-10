"""The app's own resources, offered to an external agent framework as an MCP server.

A framework such as Codex or Claude Code runs in its own process with its own tools. This server, started by the framework for the length of one task, gives it what the
Self-Bioscience Agent has: the user's library (papers, files of the folders, Notion pages and the directory of important websites), the skills, the saved papers, the databases
of ToolUniverse, the apps the user connected, and the user's memory. The tools are the same functions the built-in agent calls (native_agent.py), so a result is the same
whichever engine asks.

What it may do follows the action tier, passed in BIOMNI_BRIDGE_LEVEL by the app: in "manual" only the tools that read are offered; in "auto" and "full" the tools that change
something (keeping a site, running a database tool or a connector's tool that has effects) are offered too.

Started with: python -c "from biomni_ui.agent.bridge_mcp import main; main()" (the app writes the exact command into the framework's settings for the task).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
READ_TOOLS = ("library_search", "library_read", "list_papers", "find_skills", "use_skill", "memory_search", "tooluniverse_search", "mcp_search", "mcp_list")
WRITE_TOOLS = ("save_site", "tooluniverse_run", "mcp_call")


def level() -> str:
    value = os.environ.get("BIOMNI_BRIDGE_LEVEL", "manual")
    return value if value in ("manual", "auto", "full") else "manual"


def _skill_store() -> Any:
    from biomni_ui.skills.skills import SkillStore

    return SkillStore(ROOT / "skills", ROOT / "ui_data" / "skills_state.json")


def tool_functions() -> dict[str, Any]:
    """name -> function, for the tools this level offers. Each returns text, as the built-in agent's tools do."""
    from biomni_ui.agent import native_agent as na

    def library_search(query: str) -> str:
        """Search the user's library: saved papers, the files of their folders, Notion pages and the directory of important websites. Returns item ids with snippets."""
        return na._lib_call("library_search", {"query": query})

    def library_read(item: str) -> str:
        """Read one library item by the id library_search printed (paper:…, file:…, page:…, site:…). A site gives its address and what it is for."""
        return na._lib_call("library_read", {"item": item})

    def list_papers(status: str = "", query: str = "") -> str:
        """List the papers in the user's paper library, newest first; optionally one reading status (to_read, reading, done) or words to match."""
        return na._paper_call("list_papers", {"status": status, "query": query})

    def find_skills(query: str) -> str:
        """Find the user's skills (written procedures for a kind of analysis or lookup) that match keywords. Load one with use_skill."""
        from biomni_ui.skills import skill_tools

        return skill_tools.find(_skill_store(), query)

    def use_skill(name: str) -> str:
        """Load the full text of a skill by its id (from find_skills) and follow it."""
        from biomni_ui.skills import skill_tools

        return skill_tools.load(_skill_store(), name) or f"No such skill: {name}."

    def memory_search(query: str) -> str:
        """Search the user's memory: the notes they asked to be remembered, and what earlier work found."""
        return na._memory_call({"query": query}, lambda _project: True, False)

    def tooluniverse_search(query: str, limit: int = 10) -> str:
        """Search about 2,700 maintained database and analysis tools (genes, variants, drugs, trials, expression, pathways). Use English keywords."""
        return na._tooluniverse_call("tooluniverse_search", {"query": query, "limit": limit})

    def mcp_search(query: str, server: str = "") -> str:
        """Search the tools of the apps the user connected (MCP servers) by keywords."""
        return na._mcp_call("mcp_search", {"query": query, "server": server})

    def mcp_list(server: str = "", query: str = "") -> str:
        """List the connected apps, or one app's tools."""
        return na._mcp_call("mcp_list", {"server": server, "query": query})

    def save_site(url: str, title_of_site: str, note: str, kind: str = "other", tags: str = "", why: str = "") -> str:
        """Keep a website in the user's directory of important websites. The note says what it is for and what was found there."""
        return na._paper_call("save_site", {"url": url, "title_of_site": title_of_site, "note": note, "kind": kind, "tags": tags, "why": why})

    def tooluniverse_run(name: str, arguments: dict[str, Any] | None = None) -> str:
        """Run one ToolUniverse tool by the exact name tooluniverse_search printed, with its arguments as an object."""
        return na._tooluniverse_call("tooluniverse_run", {"name": name, "arguments": arguments or {}})

    def mcp_call(server: str, tool: str, arguments: dict[str, Any] | None = None) -> str:
        """Call one tool of a connected app (the server id and the tool name as mcp_list printed them), with its arguments as an object."""
        return na._mcp_call("mcp_call", {"server": server, "tool": tool, "arguments": arguments or {}})

    every = {f.__name__: f for f in (library_search, library_read, list_papers, find_skills, use_skill, memory_search, tooluniverse_search, mcp_search, mcp_list,
                                     save_site, tooluniverse_run, mcp_call)}
    names = READ_TOOLS + (WRITE_TOOLS if level() in ("auto", "full") else ())
    return {n: every[n] for n in names}


def build() -> Any:
    from mcp.server.fastmcp import FastMCP

    server = FastMCP("biomni")
    for name, fn in tool_functions().items():
        server.tool(name=name)(fn)
    return server


def main() -> None:
    os.chdir(ROOT)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from biomni_ui.store import mounts

    mounts.activate(os.environ.get("BIOMNI_BRIDGE_PROJECT", "quick"))  # what the project has mounted is all this server offers
    build().run()  # stdio


def launch_command(python: str | None = None) -> list[str]:
    """The command a framework starts this server with: the app's own Python, moved to the app's folder first (the frameworks start a server in the task's folder)."""
    py = python or sys.executable
    code = f"import os,sys; os.chdir({str(ROOT)!r}); sys.path.insert(0,{str(ROOT)!r}); from biomni_ui.agent.bridge_mcp import main; main()"
    return [py, "-X", "utf8", "-c", code]


if __name__ == "__main__":
    main()
