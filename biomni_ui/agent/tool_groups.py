"""The agent's own tools, in the groups a project mounts them by.

The Resource center lists the tools as groups (a shell and Python, web and literature, the paper library, Paper Q&A, skills, Biomni functions, ToolUniverse, MCP apps, memory,
browser and computer control, Office control, sub-agents). A group is a resource like a skill: base (on every project) or optional (on only where a project mounts it), and a
project can take it off. The group's tools are offered to the agent only while it is mounted (native_agent.offered). ToolUniverse starts as optional: it is an extension for
finding a rare tool, not part of everyday work; the agent reaches it through find_tools when an everyday tool does not do the job (mounts.allow).
"""

from __future__ import annotations

from typing import Any

# id, title, description, category, member tools (a trailing * is a prefix), protected (cannot be taken off), base (on every project)
GROUPS: list[dict[str, Any]] = [
    {"id": "code", "title": "Shell, Python and plan", "category": "Code", "protected": True, "base": True,
     "description": "Run commands and Python, keep the plan, ask the user a question. The agent cannot work without these.",
     "tools": ["bash", "python", "todo", "ask_user", "hypothesis_tree", "read_file", "search_files", "edit_file", "write_file"]},
    {"id": "r", "title": "R", "category": "Code", "protected": False, "base": True,
     "description": "A persistent R session for Bioconductor, Seurat, survival and ggplot2 work. Offered only where R is installed.", "tools": ["r"]},
    {"id": "web", "title": "Web search and pages", "category": "Web and literature", "protected": False, "base": True,
     "description": "Search the web, read a page, search the literature.", "tools": ["web_search", "read_webpage", "search_literature"]},
    {"id": "library", "title": "Library files", "category": "Papers and library", "protected": False, "base": True,
     "description": "Search and read the files of the library (regulations, guidance, documents) and add files to it.", "tools": ["library_search", "library_read", "library_import"]},
    {"id": "papers", "title": "Paper library", "category": "Papers and library", "protected": False, "base": True,
     "description": "Save papers and sites, list the saved papers, screen papers, verify DOIs, expand citations, and read PDF sections.",
     "tools": ["save_paper", "list_papers", "save_site", "expand_citations", "verify_dois", "pdf_section_read", "screen_papers"]},
    {"id": "paperqa", "title": "Paper Q&A (PaperQA2)", "category": "Papers and library", "protected": False, "base": True,
     "description": "Answer a question from the full text of the papers and the library files that have text, with the papers it drew on. Takes a minute or more.", "tools": ["ask_papers"]},
    {"id": "skills", "title": "Skills", "category": "Skills and functions", "protected": False, "base": True,
     "description": "Find a skill and load its manual.", "tools": ["find_skills", "use_skill"]},
    {"id": "functions", "title": "Biomni functions", "category": "Skills and functions", "protected": False, "base": True,
     "description": "Find and run the ready-made specialist functions (about 250) and fast built-in connectors.", "tools": ["find_tools", "run_tool", "fast_connector"]},
    {"id": "tooluniverse", "title": "ToolUniverse (extension)", "category": "Extensions", "protected": False, "base": False,
     "description": "About 2,700 more database and API tools. An extension: the agent reaches it on demand through find_tools, not in everyday work.", "tools": ["tooluniverse_search", "tooluniverse_run"]},
    {"id": "mcp", "title": "MCP apps", "category": "Extensions", "protected": False, "base": True,
     "description": "Use the tools of the connected MCP servers.", "tools": ["mcp_search", "mcp_list", "mcp_call"]},
    {"id": "agents", "title": "Sub-agents", "category": "Agents", "protected": False, "base": True,
     "description": "Hand a long job to a sub-agent and wait for its result (the rules are in the composer's sub-agent setting).", "tools": ["delegate_task", "wait_subagents"]},
    {"id": "jobs", "title": "Background jobs", "category": "Agents", "protected": False, "base": True,
     "description": "Run a long command in the background, keep working, and be told when it ends (what the agent does for downloads, alignments and pipeline runs).", "tools": ["job_start", "job_status", "job_stop"]},
    {"id": "memory", "title": "Memory", "category": "Memory", "protected": False, "base": True,
     "description": "Search earlier tasks and notes, propose a note, update the profile.", "tools": ["memory_search", "propose_memory", "update_profile"]},
    {"id": "browser", "title": "Browser control", "category": "Browser and computer", "protected": False, "base": True,
     "description": "Open and drive the built-in browser (also needs the switch in Settings).", "tools": ["browser_*"]},
    {"id": "computer", "title": "Computer control", "category": "Browser and computer", "protected": False, "base": True,
     "description": "Screenshots, clicks and typing on this computer (also needs the switch in Settings).", "tools": ["computer_*", "ui_*"]},
    {"id": "office", "title": "Office documents", "category": "Browser and computer", "protected": False, "base": True,
     "description": "Read and edit open Word, Excel and PowerPoint documents.", "tools": ["word_*", "excel_*", "ppt_*"]},
]
BY_ID = {g["id"]: g for g in GROUPS}
_EXACT = {t: g["id"] for g in GROUPS for t in g["tools"] if not t.endswith("*")}
_PREFIX = [(t[:-1], g["id"]) for g in GROUPS for t in g["tools"] if t.endswith("*")]
DEFAULT_OFF = {g["id"] for g in GROUPS if not g["base"]}


def group_of(tool: str) -> str | None:
    """The group a tool belongs to, or None for a tool outside the groups (the database tools, which the connectors cover, and the small helpers)."""
    gid = _EXACT.get(tool)
    if gid:
        return gid
    for prefix, g in _PREFIX:
        if tool.startswith(prefix):
            return g
    return None


def members(group_id: str, names: list[str]) -> list[str]:
    """Which of the given tool names belong to a group."""
    return [n for n in names if group_of(n) == group_id]


def keep_mounted(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The tools of the list that the current task's project has mounted (a tool in no group is always kept)."""
    from biomni_ui.store import mounts

    return [t for t in tools if (g := group_of(str(t.get("name") or ""))) is None or g in _PROTECTED or mounts.active_on("tool", g)]


_PROTECTED = {g["id"] for g in GROUPS if g["protected"]}


def refusal(tool: str) -> str | None:
    """What a call to a tool of an unmounted group gets back instead of running (None: it may run)."""
    from biomni_ui.store import mounts

    g = group_of(tool)
    if g is None or g in _PROTECTED or mounts.active_on("tool", g):
        return None
    title = BY_ID[g]["title"]
    return f"“{title}” is not mounted on this project, so {tool} did not run. It can be mounted in Resource center → Tools."
