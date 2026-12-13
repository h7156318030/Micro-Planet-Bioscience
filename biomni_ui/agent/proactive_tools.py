"""The tools of the main agent: the researcher's global coordinator.

The plan tools read and change any project's plan (store/plans.py). The task tools dispatch work to the full agent (each task in a session of
its own, several side by side), list the tasks of every project, follow them, steer them, and cancel them, so the main agent can run the
researcher's work rather than only talk about it. The behaviour lives in assistant.py (agent_tool); this module only says what the model is
offered.
"""

from __future__ import annotations

from typing import Any, Callable

KINDS = ["milestone", "task"]
STATUSES = ["todo", "doing", "done", "blocked"]


def _spec(name: str, description: str, properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "function",
        "name": name,
        "description": description,
        "parameters": {"type": "object", "properties": properties, "required": required, "additionalProperties": False},
    }


SPECS: list[dict[str, Any]] = [
    _spec(
        "project_list",
        "List the researcher's projects: each one's id, name and number of sessions. Use it to choose the project a task or a plan change belongs to, "
        "or to find the one the researcher names. It changes nothing.",
        {},
        [],
    ),
    _spec(
        "task_list",
        "List recent tasks across all projects, newest first: id, project, title, state (running, queued, done, error, cancelled, interrupted), "
        "how long ago it started and its latest step. Use it to see what is running, to find the task a follow-up belongs to, or to report on "
        "several tasks at once. It changes nothing.",
        {
            "state": {"type": "string", "enum": ["running", "finished", "all"], "description": "Which tasks: running (the default), finished, or all."},
            "project": {"type": "string", "description": "Only this project (its id or name); every project when empty."},
        },
        [],
    ),
    _spec(
        "plan_read",
        "Read a project's plan now: its period, goals, milestones and tasks with their progress, the overdue ones, and whether it is accepted. "
        "`project` is the project's id or name; the researcher's current project when empty.",
        {"project": {"type": "string"}},
        [],
    ),
    _spec(
        "plan_update",
        "Change one item of a project's plan: its status or its progress. `item` is its id or a part of its title; give status, progress or both. "
        "`project` is the project's id or name; the current project when empty.",
        {
            "item": {"type": "string", "description": "The item's id, or a distinctive part of its title."},
            "status": {"type": "string", "enum": STATUSES},
            "progress": {"type": "integer", "minimum": 0, "maximum": 100},
            "project": {"type": "string"},
        },
        ["item"],
    ),
    _spec(
        "plan_add",
        "Add a milestone or a task to a project's plan. `parent` is a part of the title of the goal or milestone it sits under (optional). "
        "`project` is the project's id or name; the current project when empty.",
        {
            "title": {"type": "string"},
            "kind": {"type": "string", "enum": KINDS},
            "parent": {"type": "string"},
            "due": {"type": "string", "description": "YYYY-MM-DD, optional"},
            "project": {"type": "string"},
        },
        ["title"],
    ),
    _spec(
        "task_start",
        "Dispatch work to the full agent (all tools, skills, libraries, sub-agents, the browser and the computer within the permissions given). "
        "The task runs in the background in a session of its own, side by side with other tasks, and its result appears in this chat. Write "
        "`prompt` as a complete instruction: the goal, what to deliver, any limits and the context it needs, because the task cannot see this "
        "chat. Each independent job is its own task. To carry on the work of an earlier task that has ended, give its id as `continue_task_id`; "
        "the new task then continues in that task's session with its memory. A task that is still running is not continued: steer it instead. "
        "If a new task resembles an earlier finished one and you gave no continue_task_id, the start is held back once and the earlier task is "
        "named: continue it, or call again with new_session=true when it is really a separate job.",
        {
            "prompt": {"type": "string", "description": "The complete instruction for the task."},
            "title": {"type": "string", "description": "A short title for the task (a few words), shown on its card."},
            "project": {"type": "string", "description": "The project's id or name; the researcher's current project when empty."},
            "continue_task_id": {"type": "string", "description": "The id of an ended task whose session this task continues."},
            "new_session": {"type": "boolean", "description": "true to start a separate session although the work resembles an earlier task."},
        },
        ["prompt"],
    ),
    _spec("task_status", "Read any task: its state, its latest step, and its answer when it has finished.", {"task_id": {"type": "string"}}, ["task_id"]),
    _spec(
        "task_steer",
        "Send a note to a running task; the agent takes it into account at its next step. Use it to add to or correct work that is under way.",
        {"task_id": {"type": "string"}, "text": {"type": "string"}},
        ["task_id", "text"],
    ),
    _spec("task_cancel", "Stop a running task.", {"task_id": {"type": "string"}}, ["task_id"]),
    _spec(
        "read_fulltext",
        "Read the open-access full text of a paper by its PubMed ID (up to about 12,000 characters of its body). Use it when the abstract is "
        "not enough to answer; a paper without open access has no full text here.",
        {"pmid": {"type": "string", "description": "The PubMed ID, digits only."}},
        ["pmid"],
    ),
    _spec(
        "app_propose",
        "Propose a change, shown as a card in this chat; nothing changes until the researcher says yes on the card. Use action connect to "
        "connect a catalog connector (entry_id from app_status). Use action mcp_write to run a change in a connected app (server and tool "
        "from app_status, arguments as a JSON object string). Read-only lookups never need a proposal.",
        {
            "action": {"type": "string", "enum": ["connect", "mcp_write", "screen", "media", "desktop"]},
            "question": {"type": "string", "description": "For screen and media: the question about the picture, video or sound."},
            "path": {"type": "string", "description": "For media: a file inside the app's folders (ui_data or workspace)."},
            "kind": {"type": "string", "description": "For desktop: open, type, key or click."},
            "value": {"type": "string", "description": "For desktop: the file or web address, the text, the key, or x,y."},
            "entry_id": {"type": "string", "description": "For connect: the catalog connector's id, from app_status."},
            "server": {"type": "string", "description": "For mcp_write: the connected server's id, from app_status."},
            "tool": {"type": "string", "description": "For mcp_write: the tool's name, as the server lists it."},
            "arguments": {"type": "string", "description": "For mcp_write: the arguments as a JSON object, written as text."},
        },
        ["action"],
    ),
    _spec(
        "discuss",
        "Run a short discussion in this chat between two or three roles (for example method, evidence, risk). Each role speaks in turn for the "
        "given rounds, and every speech is written into the chat as it happens, so the researcher watches it. Use it when the researcher asks "
        "for a discussion or several views. At most six speeches in all.",
        {
            "topic": {"type": "string", "description": "What the discussion is about."},
            "roles": {"type": "array", "items": {"type": "string"}, "description": "Two or three role names, optional."},
            "rounds": {"type": "integer", "minimum": 1, "maximum": 3},
        },
        ["topic"],
    ),
    _spec(
        "app_status",
        "Read what this app offers right now: its database connectors and MCP servers (on or off, key set or not; never a key), its capabilities "
        "(office files, calendar), its libraries, its messaging apps, and whether a mailbox is connected. Call it before you answer any question "
        "about the app's connectors, plugins, mailbox, settings or features. It changes nothing.",
        {},
        [],
    ),
    _spec(
        "today_read",
        "Read the researcher's day now: dates coming up (the next 30 days), what the app noticed since they last looked (the unread inbox), and "
        "the proposals that wait for their yes. Call it when they ask what is on today, what to do next, or whether anything needs them, and "
        "before you suggest a next step that depends on a date. It changes nothing.",
        {},
        [],
    ),
    _spec(
        "draft_propose",
        "Prepare a text for the researcher to review, shown as a card in this chat: a report, minutes, a message, a reminder email. Nothing is "
        "sent. When the researcher says yes on the card, the text is saved to the drafts folder. Use it instead of sending anything.",
        {
            "title": {"type": "string", "description": "A short title for the draft."},
            "body": {"type": "string", "description": "The full text of the draft."},
        },
        ["body"],
    ),
]

SPECS.append(_spec(
    "history_search",
    "Search the researcher's conversations in every project: the questions and answers of their tasks, and the proactive chat's own messages. "
    "Each match shows its kind (task or chat), its project, its id (use it with history_read), its date and a snippet. Use it when the researcher "
    "refers to earlier work, or to find where something was discussed. It changes nothing.",
    {"query": {"type": "string", "description": "Keywords, in the language they were written in."}, "project": {"type": "string", "description": "Only this project id; every project when empty."}},
    ["query"],
))
SPECS.append(_spec(
    "history_list",
    "List the researcher's conversations, newest first, with their totals: how many there are in all and in each project, and how many match. "
    "Each line gives the conversation id (for history_read), its project, date, number of tasks, and its latest task id (give it as continue_task_id "
    "to carry on that conversation). `contains` keeps the conversations whose title has that text; a person may be named differently in the "
    "title, so list by a distinctive word and choose by meaning. It changes nothing, and every conversation listed can be read.",
    {"project": {"type": "string", "description": "Only this project id; every project when empty."},
     "contains": {"type": "string", "description": "Only conversations whose title has this text."},
     "offset": {"type": "integer", "description": "How many to skip, to see further down the list."}},
    [],
))
SPECS.append(_spec(
    "inbox_read",
    "Read one item of the inbox in full: its title, kind, time and the whole text (the morning brief, a finished result, a warning). Give the "
    "id shown in the unread list; without one, the newest unread item is read. Use it whenever the researcher asks what an item says, or to read "
    "it aloud. It changes nothing.",
    {"id": {"type": "string", "description": "The inbox item id from the unread list. Empty: the newest unread item."}},
    [],
))
SPECS.append(_spec(
    "history_read",
    "Read one whole conversation (a task conversation id) or chat thread (a thread id) from history_search, in order: the questions and answers "
    "or the messages. Long ones are cut. It changes nothing.",
    {"id": {"type": "string", "description": "The conversation or thread id from history_search."}},
    ["id"],
))

# ---- v0.2.0 OS-Level System Operator tools (direct operating-system telemetry, windows, processes, clipboard, notifications & shell) ----
SPECS.append(_spec(
    "os_system_info",
    "Inspect this computer's live OS telemetry: OS version, CPU count, RAM usage, free disk space on every drive, foreground window title, and active permission tier.",
    {},
    [],
))
SPECS.append(_spec(
    "os_windows",
    "List or control desktop windows across the OS: action='list' lists all visible windows (pid, process, title); action='focus'|'minimize'|'maximize'|'restore'|'close' controls a window matched by title or pid.",
    {
        "action": {"type": "string", "enum": ["list", "focus", "minimize", "maximize", "restore", "close"]},
        "title": {"type": "string", "description": "Part of the window title or process name."},
        "pid": {"type": "integer", "description": "Optional process ID."},
    },
    ["action"],
))
SPECS.append(_spec(
    "os_processes",
    "List top running OS processes (action='list', optional query filter), launch any desktop program/file/URL (action='launch', program, optional args), or terminate a non-critical process by pid (action='kill', pid; requires full or system tier).",
    {
        "action": {"type": "string", "enum": ["list", "launch", "kill"]},
        "query": {"type": "string", "description": "For list: filter by process name or window title."},
        "program": {"type": "string", "description": "For launch: executable name, file path, or URL."},
        "args": {"type": "string", "description": "For launch: optional command-line arguments."},
        "pid": {"type": "integer", "description": "For kill: target process ID."},
        "limit": {"type": "integer", "description": "For list: max processes to return (default 25)."},
    },
    ["action"],
))
SPECS.append(_spec(
    "os_clipboard",
    "Read or write the operating system clipboard (Unicode/Chinese safe).",
    {
        "action": {"type": "string", "enum": ["read", "write"]},
        "text": {"type": "string", "description": "For write: text to place on the clipboard."},
    },
    ["action"],
))
SPECS.append(_spec(
    "os_notify",
    "Send a native desktop toast notification to the user.",
    {
        "title": {"type": "string", "description": "Short notification title."},
        "message": {"type": "string", "description": "Notification body text."},
    },
    ["message"],
))
SPECS.append(_spec(
    "os_shell",
    "Execute an OS PowerShell (Windows) or Bash (macOS/Linux) command directly on this computer. Governed by Settings -> Permissions (full system-level authority when in 'system' OS Operator tier; every call is audit-logged).",
    {
        "command": {"type": "string", "description": "The shell command to execute."},
        "cwd": {"type": "string", "description": "Optional working directory (defaults to user home)."},
        "timeout": {"type": "integer", "description": "Timeout in seconds (default 60, max 300)."},
    },
    ["command"],
))

NAMES = tuple(s["name"] for s in SPECS)


def specs() -> list[dict[str, Any]]:
    return [dict(s) for s in SPECS]


def caller(project_id: str, conversation_id: str | None = None, thread_id: str | None = None) -> Callable[[str, dict[str, Any]], str]:
    """The function the loop calls for these tools. `project_id` is the researcher's current project (the default for tools that take a project).
    The chat thread they write into is the one of the turn's own conversation, or the thread itself when the main agent runs the turn."""
    def call(name: str, args: dict[str, Any]) -> str:
        from biomni_ui.agent import assistant

        return assistant.agent_tool(name, args, project_id, conversation_id, thread_id)

    return call
