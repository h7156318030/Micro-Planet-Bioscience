"""The proactive agent: a chat of its own, separate from the tasks, that can also be given commands and that works in the background.

It has its own threads (one current thread per project, plus earlier ones), kept in the app database. Each reply is one call to the 主动模型
(the model chosen for that role in Settings). The model is given a picture of the project (its progress, approved notes, questions, papers to
read, unseen inbox items, recent tasks) and a fixed list of actions it may take. It cannot take any other action: it does not edit files or
notes directly, does not start tasks on its own, and does not see the screen.

Every action has a permission, set by the researcher in the agent's settings:
- "auto": it runs at once, and the result shows in the chat;
- "ask": it waits for a click (or a "yes") before it runs;
- "off": it is not offered at all.
Searching outside this computer (digest) is always "ask": its words leave the computer. The scope limits the projects the agent may act in.
A note the researcher commands is kept as approved; a note the agent suggests is only proposed, for the researcher to approve.

A chat turn runs when the researcher writes, so it is not held back by the background budget (idle.py); it is recorded in the activity log.
The background work of the agent is listed by activity() with the tasks of the project; nothing here runs when the app is closed.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from pathlib import Path
from collections import Counter
from typing import Any

from biomni_ui.agent import activity as live
from biomni_ui.store import notes

MAX_TEXT = 2000  # characters of one message the researcher may send
HISTORY = 12  # earlier messages of the thread the model is given with each turn
DIRECT_HISTORY = 6  # earlier messages given to the direct answer (P1-1): short, so the first words come quickly
DIRECT_MARK = "[[TASK]]"  # the direct answer's way of saying: this needs the app's tools, the full agent answers
WRITE_EVERY = 0.4  # seconds between two writes of a streaming answer into the chat
SHOWN = 80  # messages a thread returns to the page
RUNNING_TASK = ("running", "queued")
TASK_ACTIONS = ("task", "nudge", "restart")  # the actions that act on tasks: they need no project and are allowed in Quick tasks

# The actions the agent may take. "args": the only arguments an action takes; anything else is dropped.
ACTIONS: dict[str, dict[str, Any]] = {
    "files": {"label": "Index the project's files", "args": []},
    "progress": {"label": "Report the project's progress", "args": []},
    "reading": {"label": "Order the saved papers to read", "args": []},
    "lessons": {"label": "Propose lessons from recent work", "args": []},
    "note": {"label": "Write a note for the project", "args": ["text"]},
    "digest": {"label": "Search for new papers", "args": ["query"]},
    "task": {"label": "Start a task in the project", "args": ["prompt"]},
    "nudge": {"label": "Remind a task that has gone quiet", "args": ["task_id"]},
    "restart": {"label": "Restart a task that is stuck", "args": ["task_id"]},
    "plan": {"label": "Report the project's plan", "args": []},
    "plan_update": {"label": "Change a plan item's status or progress", "args": ["item", "status", "progress"]},
    "plan_add": {"label": "Add a milestone or task to the plan", "args": ["title", "kind", "parent", "due"]},
    "connect": {"label": "Connect a catalog connector", "args": ["entry_id"]},  # P1-5: an app change, always asked in the chat first
    "mcp_write": {"label": "Run a change in a connected app", "args": ["server", "tool", "arguments"]},  # P3-2: a write, asked in the chat first
    "classify": {"label": "File papers into a collection", "args": ["collection_id", "name", "paper_ids"]},  # P8: filed only after a yes
    "screen": {"label": "Look at the screen", "args": ["question"]},  # senses.py: a picture of the screen, deleted after the description
    "media": {"label": "Read a picture, video or sound file", "args": ["path", "question"]},  # the app's own folders only
    "desktop": {"label": "Do one step on this computer", "args": ["kind", "value"]},  # open, type, key or click, one per yes
    "draft": {"label": "Save a draft", "args": ["title", "body"]},  # a text the agent prepared; it is saved to the drafts folder only after a yes
    "handoff": {"label": "Hand off to workspace or draft", "args": ["target", "prompt"]},  # M5: session bridge handoff (respects ALWAYS_ASK)
}
ARG_LIMITS = {"prompt": 2000, "query": 300, "text": 300, "item": 200, "title": 200, "parent": 200, "status": 12, "progress": 4,
              "kind": 12, "due": 10, "entry_id": 80, "server": 80, "tool": 120, "arguments": 4000,
              "collection_id": 40, "name": 80, "paper_ids": 6000, "question": 500, "path": 400, "value": 300,
              "body": 8000, "target": 32}  # characters kept for each argument

LEVELS = ("auto", "ask", "off")
DEFAULT_PERMISSIONS = {"files": "auto", "progress": "auto", "reading": "auto", "lessons": "auto", "note": "auto", "digest": "ask", "task": "ask",
                       "nudge": "auto", "restart": "ask", "plan": "auto", "plan_update": "ask", "plan_add": "ask", "connect": "ask", "mcp_write": "ask", "classify": "ask",
                       "screen": "ask", "media": "ask", "desktop": "ask", "draft": "ask", "handoff": "ask"}
ALWAYS_ASK = {"digest", "connect", "mcp_write", "screen", "desktop", "draft", "handoff"}  # the screen and the desktop are never automatic  # sends words outside this computer, or changes a connected app: never automatic (P3-2)
NO_ASK = {"nudge"}  # a reminder to a task is either sent or off: it is never proposed for a yes
STUCK_ACTIONS = {"nudge", "restart"}  # set together by the option for stuck tasks

# A sentence that starts with one of these is a command, not a question: it goes straight to the action, without a model call. The prefixes
# are the ones the chat's quick buttons write in (Chinese or English).
COMMAND_PREFIXES: list[tuple[tuple[str, ...], str, str]] = [
    (("开一个任务：", "开一个任务:", "Start a task:"), "task", "prompt"),
    (("记一条：", "记一条:", "Note:"), "note", "text"),
    (("查找关于以下内容的新文献：", "查找关于以下内容的新文献:", "Find new papers about:"), "digest", "query"),
]

# A reply that says yes to the action the agent just proposed. It runs that action; the model is not asked to say it did.
CONFIRM_WORDS = {"开始", "开始吧", "确认", "好", "好的", "是", "是的", "可以", "行", "ok", "yes", "start", "go"}

# The jobs of the background work, as the activity list names them. Some runs are not about one project and show for every project.
RUN_LABELS = {
    "watch": "Question watch", "files": "File index", "reading": "Reading plan", "experience": "Project lessons", "progress": "Progress report",
    "digest": "Literature digest", "review": "Low-rating review", "prepare": "Preparation", "learn": "Learning", "dream": "Memory tidy",
    "brief": "Morning brief", "dates": "Dates in messages",
}
GLOBAL_RUN_KINDS = ("brief", "learn", "dream")

# The server sets this: it starts a task in a project the same way the page does (see create_task in server.py).
TASK_STARTER: Any = None
SUMMARIZER: Any = None  # (title, answer, state) -> the proactive agent's own report of a finished task; set by the server (it holds the model)


def set_task_starter(fn: Any) -> None:
    global TASK_STARTER
    TASK_STARTER = fn


# ---- the agent's own turns: a message to the proactive agent is answered by the full agent, as a task of the project ---------------------

PROACTIVE = "proactive"  # the origin of a turn's task: its conversation is kept out of the session list
AGENT_STARTER: Any = None  # the server sets this: starts a task (prompt, project_id, conversation_id, origin, extra) -> {"id", "conversation_id"}


def set_agent_starter(fn: Any) -> None:
    global AGENT_STARTER
    AGENT_STARTER = fn


def _set_conversation(thread_id: str, conversation_id: str) -> None:
    db = _db()
    try:
        db.execute("UPDATE assistant_threads SET conversation_id = ? WHERE id = ?", (conversation_id, thread_id))
        db.commit()
    finally:
        db.close()


# P1-7: how long and how structured an answer is. The researcher picks one in Settings; concise is the default.
ANSWER_STYLES = ("concise", "standard", "detailed")
STYLE_LINES = {
    "concise": "Answer briefly, with the result first. Give more only when the researcher asks for detail.",
    "standard": "Lead with the result. When the answer has several parts, use a short structure: a few bullets or one small table.",
    "detailed": "Give a complete answer: the result first, then the steps taken, the sources, and what is still open, in short sections.",
}


def get_answer_style() -> str:
    from biomni_ui.agent import idle

    value = idle._meta("agent.answer_style", "concise")
    return value if value in ANSWER_STYLES else "concise"


def set_answer_style(value: str) -> str:
    from biomni_ui.agent import idle

    if value not in ANSWER_STYLES:
        raise ValueError(f"The answer style must be one of: {', '.join(ANSWER_STYLES)}.")
    idle._set_meta("agent.answer_style", value)
    return value


APP_QUESTION = re.compile(r"连接器|插件|邮箱|邮件|设置|能用哪些|connector|plugin|mailbox|settings", re.I)


def _today_block(now: float, full: bool = False) -> str:
    """What is on the researcher's day, in a few lines: dates coming up, what the app noticed since they last looked, and the proposals that
    wait for a yes. Each part is optional; one that cannot be read is left out, so the turn never fails because of it."""
    from datetime import datetime

    lines: list[str] = []
    try:
        from biomni_ui.core import profile

        base = datetime.fromtimestamp(now).date()
        soon: list[str] = []
        for d in profile.load().get("deadlines", []):
            try:
                days = (datetime.strptime(d["date"], "%Y-%m-%d").date() - base).days
            except (KeyError, ValueError):
                continue
            if -3 <= days <= (30 if full else 14):
                when = "today" if days == 0 else (f"in {days} days" if days > 0 else f"{-days} days ago")
                soon.append(f"- {d['date']} ({when}): {d.get('what', '')}")
        if soon:
            lines += ["Dates:"] + soon[: 10 if full else 4]
    except Exception:
        pass
    try:
        from biomni_ui.automation import proactive

        unseen = proactive.items(50, unseen_only=True, now=now)
        if unseen:
            shown = unseen[: 6 if full else 3]
            lines.append(f"Inbox: {len(unseen)} unread. Newest: " + "; ".join(f"{i['title']} (id {i['id']})" for i in shown)
                         + ". inbox_read gives an item's text.")
    except Exception:
        pass
    try:
        waiting = waiting_proposals(now)
        if waiting:
            lines.append(f"Waiting for the researcher's yes: {len(waiting)}" + (". " + "; ".join(w["text"][:80] for w in waiting) if full else ""))
    except Exception:
        pass
    return "\n".join(lines)


def _turn_context(project_id: str, now: float, text: str = "") -> str:
    """What the agent is told about its role for one turn, with the project's plan and the work running now as they stand."""
    from biomni_ui.agent import action_rules
    from biomni_ui.store import plans

    sys_op = action_rules.is_system_operator()
    tier = action_rules.current_tier()
    lines = [
        (
            "You are Micro-Planet Bioscience's OS-level Proactive System Agent (System Operator mode ACTIVE — highest computer authority). "
            "You act directly across the operating system, desktop applications, files, terminal, browser, and biomedical research workspace."
            if sys_op
            else "You are Micro-Planet Bioscience's OS-level Proactive Agent, working in the floating orb and chat window. "
            f"Active permission tier: '{tier}'. You work directly for the user across their computer and research projects."
        ),
        "",
        "How you work:",
        "1. Execute directly. When the request can be carried out with your OS tools, file tools, hybrid UIA/Vision desktop tools, browser tools, "
        "or parallel biomedical SDK (`mpb.parallel`), execute it right now and report concrete results. Never describe how you would do it.",
        "2. Know the user. Their saved profile, notes, active windows, and earlier work are part of this turn. Never ask for what you already have.",
        "3. Lead with the result, then give concise evidence or next steps (at most two lines starting with 'Next:' when truly helpful).",
        (
            "4. Full OS Operator Authority: You may inspect system telemetry (`os_system_info`), manage windows (`os_windows`), inspect/launch/stop "
            "processes (`os_processes`), read/write the clipboard (`os_clipboard`), send desktop notifications (`os_notify`), run OS PowerShell/shell "
            "commands (`os_shell`), and control desktop apps via Windows UI Automation (`ui_tree`, `ui_click`, `ui_set_text`) or vision/mouse/keyboard. "
            "Every action is automatically audit-logged."
            if sys_op
            else "4. Respect the active permission tier ('" + tier + "'): read-only OS inspection (`os_system_info`, `os_windows list`, `os_processes list`, "
            "`os_clipboard read`) always works; if a privileged system action is blocked, name the permission and tell the user they can enable "
            "'System Operator' mode in Settings → Proactive OS Agent or Permissions."
        ),
        "5. Be exact about what actually ran. Never claim a file edit, system action, or task launch unless the tool output confirms it.",
        "",
        "Your direct tools: os_system_info, os_windows, os_processes, os_clipboard, os_notify, os_shell, today_read, plan_read, plan_update, "
        "plan_add, task_start, task_status, task_steer, task_cancel, draft_propose, read_fulltext, discuss, history_search, history_list, "
        "history_read, inbox_read, and app_status.",
        STYLE_LINES[get_answer_style()],
        "Answer in the user's language. For questions about this app's connectors, plugins, settings, or features, call app_status first.",
    ]
    today = _today_block(now)
    if today:
        lines += ["", "On the researcher's day now:", today]
    if project_id != "quick":
        lines += ["", "The project's plan now:", plans.brief(project_id) or "no plan yet."]
    if APP_QUESTION.search(text or ""):  # P1-4: a question about the app is answered from app_status, so the first step is that lookup
        lines += ["", "This message asks about the app itself. Call app_status before you answer."]
    running = live_state(now)
    if running:
        lines += ["", "Running now, in the projects you may act in:"] + running
    try:
        from biomni_ui.agent import session_bridge

        snap = session_bridge.build_bridge_snapshot(project_id=None if project_id == "quick" else project_id)
        bridge_block = session_bridge.render_bridge_prompt(snap)
        if bridge_block:
            lines += ["", bridge_block]
    except Exception:
        pass
    return "\n".join(lines)


def _text_of(part: Any) -> str:
    content = getattr(part, "content", part)
    if isinstance(content, list):  # a model that returns blocks of text
        return "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)
    return content if isinstance(content, str) else str(content or "")


def _chunks(llm: Any, msgs: list[Any]):
    """The model's words as they come. A model without streaming answers in one piece."""
    try:
        stream = llm.stream(msgs)
    except (AttributeError, NotImplementedError):
        stream = None
    if stream is None:
        yield _text_of(llm.invoke(msgs))
        return
    for part in stream:
        t = _text_of(part)
        if t:
            yield t


def _set_text(message_id: str, text: str, streaming: bool) -> None:
    db = _db()
    try:
        row = db.execute("SELECT meta FROM assistant_messages WHERE id = ?", (message_id,)).fetchone()
        meta = json.loads(row["meta"] or "{}") if row else {}
        meta["streaming"] = streaming
        db.execute("UPDATE assistant_messages SET text = ?, meta = ? WHERE id = ?", (text, json.dumps(meta, ensure_ascii=False), message_id))
        db.commit()
    finally:
        db.close()


def _delete_messages(ids: list[str]) -> None:
    db = _db()
    try:
        db.execute(f"DELETE FROM assistant_messages WHERE id IN ({','.join('?' for _ in ids)})", ids)
        db.commit()
    finally:
        db.close()


RECENT_CHARS = 900  # the earlier work of the project, given to a direct answer (the most relevant entries first)
NOTES_CHARS = 700  # the things the researcher asked to remember, given to a direct answer
RECENT_PAPERS = 5  # the newest saved papers, named in a direct answer


def _memory_context(project_id: str | None, question: str) -> str:
    """The earlier work of the project, what the researcher asked the app to remember, and the newest saved papers. A direct answer needs
    these to say what was done recently, without starting a task. Each part is optional: a part that cannot be read is left out."""
    parts: list[str] = []
    try:
        from biomni_ui.store import worklog

        work = worklog.block(project_id or "quick", query=question, budget=RECENT_CHARS)
        if work:
            parts.append(work)
    except Exception:  # the work log is optional
        pass
    try:
        from biomni_ui.store import notes as user_notes

        scope = None if project_id in (None, "", "quick") else project_id
        chosen = user_notes.pick(question, scope, enabled=True, budget=NOTES_CHARS)
        text = user_notes.format_block(chosen)
        if text:
            parts.append(text)
    except Exception:  # the notes are optional
        pass
    try:
        db = _db()
        try:
            rows = db.execute("SELECT title FROM papers WHERE trashed = 0 ORDER BY rowid DESC LIMIT ?", (RECENT_PAPERS,)).fetchall()
        finally:
            db.close()
        titles = [" ".join(str(r["title"] or "").split())[:140] for r in rows if r["title"]]
        if titles:
            parts.append("## Newest saved papers\n" + "\n".join(f"- {t}" for t in titles))
    except Exception:  # the papers are optional
        pass
    try:
        from biomni_ui.agent import session_bridge

        scope = None if project_id in (None, "", "quick") else project_id
        bridge_block = session_bridge.render_bridge_prompt(session_bridge.build_bridge_snapshot(project_id=scope))
        if bridge_block:
            parts.append(bridge_block)
    except Exception:
        pass
    return "\n\n".join(parts)


def _researcher_context(project_id: str | None = None, question: str = "") -> str:
    """The researcher's saved background (name, field, interests, goals, first publications) and the size of the library: what a direct answer
    needs to know about them. Empty when nothing is saved; a file that cannot be read gives nothing rather than an error."""
    from biomni_ui.core import prefs as ui_prefs

    lines: list[str] = []
    try:
        brief = ui_prefs.briefing(ui_prefs.PrefsStore(PREFS_FILE).load(), None, None)
    except (OSError, ValueError, KeyError):
        brief = ""
    if brief:
        lines.append(brief[:BACKGROUND_CHARS])
    try:
        from biomni_ui.papers import collections as paper_collections

        names = [c["name"] for c in paper_collections.list_collections()][:8]
        db = _db()
        try:
            count = db.execute("SELECT COUNT(*) AS n FROM papers WHERE trashed = 0").fetchone()["n"]
        finally:
            db.close()
        lines.append(f"Library: {count} saved paper(s)" + (f"; collections: {', '.join(names)}." if names else "."))
    except Exception:  # the library line is optional: the answer goes on without it
        pass
    memory = _memory_context(project_id, question)
    if memory:
        lines.append(memory)
    return "\n".join(lines)


def _earlier_result(thread: dict[str, Any]) -> str:
    """The answer of the last task in this chat (the full agent's result), cut to a size a direct answer can read quickly."""
    db = _db()
    try:
        rows = db.execute("SELECT text, meta FROM assistant_messages WHERE thread_id = ? AND role = 'assistant' ORDER BY created DESC LIMIT 12",
                          (thread["id"],)).fetchall()
    finally:
        db.close()
    for r in rows:
        try:
            meta = json.loads(r["meta"] or "{}")
        except ValueError:
            continue
        answer = ((meta.get("task") or {}).get("answer") or "").strip()
        if answer:
            return answer[:EARLIER_CHARS]
    return ""


def _direct_turn(llm: Any, project_id: str, text: str, thread: dict[str, Any] | None, now: float) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """(thread, view): the model answers the message in one call, and its words go into the chat as they arrive (P1-1), so the first text
    comes in seconds, not after a whole task. When the model says [[TASK]] the question needs the app's tools: the message is taken back
    out of the chat and (thread, None) is returned, and the full agent answers it. Returns (thread, view) when it answered."""
    from biomni_ui.agent import claim_check, idle

    history = messages(thread["id"], limit=DIRECT_HISTORY) if thread else []
    name = _project_name(project_id)
    made_here = thread is None
    if thread is None:
        thread = new_thread(project_id, now)
    uid = _append(thread["id"], "user", text, {}, now)
    record(thread["id"], "input", {"text": text, "project": project_id, "source": "chat"})
    mid = _append(thread["id"], "assistant", "", {"action": None, "status": "none", "result": "", "streaming": True}, now + 0.001)
    background = _researcher_context(project_id, text)
    earlier = _earlier_result(thread) if thread else ""
    system = DIRECT_SYSTEM + f"\n\nThe project: {name}"
    if background:
        system += f"\n\nAbout the researcher:\n{background}"
    if earlier:  # the last result of this chat: a follow-up is judged against it (the model decides, not a list of words)
        system += f"\n\nEarlier in this chat, the full agent answered:\n{earlier}"
    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

    msgs: list[Any] = [SystemMessage(content=system)]
    msgs += [HumanMessage(content=m["text"]) if m["role"] == "user" else AIMessage(content=m["text"]) for m in history]
    msgs.append(HumanMessage(content=text))
    record(thread["id"], "route", {"route": "direct", "model": type(llm).__name__, "earlier_result": bool(earlier),
                                   "background": bool(background)})
    raw, decided, last_write = "", False, 0.0
    try:
        for part in _chunks(llm, msgs):
            raw += part
            head = raw.lstrip()
            if not decided:
                if head.startswith(DIRECT_MARK):
                    _delete_messages([mid, uid])
                    record(thread["id"], "route", {"route": "task", "reason": "the model asked for the app's tools"})
                    return thread, None
                if DIRECT_MARK.startswith(head):  # not enough words yet to tell the answer from the mark
                    continue
                decided = True
            if time.time() - last_write >= WRITE_EVERY:
                _set_text(mid, raw.strip(), streaming=True)
                last_write = time.time()
    except Exception as e:  # nothing is kept for a failed answer, not even a thread made for it; the researcher can send it again
        _delete_messages([mid, uid])
        if made_here:
            db = _db()
            try:
                db.execute("DELETE FROM assistant_threads WHERE id = ?", (thread["id"],))
                db.commit()
            finally:
                db.close()
        raise RuntimeError(f"The agent could not answer: {type(e).__name__}") from e
    head = raw.lstrip()
    if head.startswith(DIRECT_MARK):  # the mark came in one piece at the very end
        _delete_messages([mid, uid])
        return thread, None
    answer = raw.strip()
    if not answer:
        _delete_messages([mid, uid])
        raise RuntimeError("The agent gave no answer.")
    answer = claim_check.annotate(answer, [])  # an answer that says an action was done, with no run behind it, gets a note
    _set_text(mid, answer, streaming=False)
    idle._log("assistant", project_id, "replied", now)
    record(thread["id"], "reply", {"text": answer, "seconds": round(time.time() - now, 2)})
    return thread, _thread_view(project_id, _touch(thread, text, now))


def _agent_turn(project_id: str, text: str, thread: dict[str, Any] | None, now: float) -> dict[str, Any]:
    """A message to the proactive agent, answered by the full agent: a task of this project in the thread's own conversation, so the next
    message carries on from it. The chat shows the task at once; its answer is written into the message when the task ends (_refresh_tasks)."""
    if thread is None:
        thread = new_thread(project_id, now)
    _append(thread["id"], "user", text, {}, now)
    record(thread["id"], "input", {"text": text, "project": project_id, "source": "chat"})
    try:
        started = AGENT_STARTER(text, project_id, thread.get("conversation_id") or None, PROACTIVE, _turn_context(project_id, now, text))
    except RuntimeError as e:  # no task could start (one at a time, or no model): the chat says why
        _append(thread["id"], "assistant", str(e), {"action": None, "status": "none", "result": ""}, now + 0.001)
        return _thread_view(project_id, _touch(thread, text, now))
    _set_conversation(thread["id"], started["conversation_id"])
    record(thread["id"], "route", {"route": "task", "task": started["id"], "conversation": started["conversation_id"]})
    thread = {**thread, "conversation_id": started["conversation_id"]}
    # the task is a conversation of its own: the card links to it while it runs, so the researcher can open the steps and the files
    meta = {"action": None, "status": "none", "result": "", "link": f"/?open={started['conversation_id']}",
            "task": {"id": started["id"], "conversation_id": started["conversation_id"], "state": "running"}}
    _append(thread["id"], "assistant", "正在处理。过程和结果会显示在这里。", meta, now + 0.001)
    return _thread_view(project_id, _touch(thread, text, now))


def _task_project(task_id: str) -> str | None:
    db = notes._connect()
    try:
        row = db.execute("SELECT c.project_id FROM tasks t JOIN conversations c ON c.id = t.conversation_id WHERE t.id = ?", (task_id,)).fetchone()
    finally:
        db.close()
    return row["project_id"] if row else None


def task_result(task_id: str) -> tuple[str, str]:
    """(state, answer) of a task: its state as the tasks table has it, and the answer it has given ('' until it has one)."""
    from biomni_ui.automation import proactive

    db = notes._connect()
    try:
        row = db.execute("SELECT status FROM tasks WHERE id = ?", (task_id,)).fetchone()
    finally:
        db.close()
    if row is None:
        return "", ""
    return row["status"], proactive.answer_of(task_id)


SHORT_ANSWER = 300  # an answer this short goes to the phone as it is; a longer one goes as the agent's own short report of it


def concise_report(title: str, answer: str, state: str = "done") -> str:
    """What the phone gets for a finished task: the same short report the chat shows (the agent's second summary of the answer, or, with no model to call, the plain lead),
    not the task's full answer, which stays in the task. A short answer is sent as it is."""
    clean = LOCAL_LINK.sub(lambda mm: mm.group(1), answer or "").strip()
    if len(clean) <= SHORT_ANSWER:
        return clean
    text = ""
    if SUMMARIZER is not None:
        try:
            text = str(SUMMARIZER(title, clean, state) or "").strip()
        except Exception:  # noqa: BLE001 - the plain lead below
            text = ""
    if not text:
        from biomni_ui.agent import assist

        text = assist.lead_summary(clean, title)
        if text:
            text += "\n（完整结果在电脑上的这个任务里。）"
    return text or clean[:SHORT_ANSWER]


def watch_task(task_id: str, on_done: Any, every: float = 3.0, limit: float = 7200.0, on_files: Any = None, concise: bool = False, title: str = "") -> None:
    """Follows a task in the background and hands its answer to on_done once it has ended (used where the answer goes out of the chat, to
    the phone). Nothing is written into the chat by this; the chat's own message settles through _refresh_tasks. With `concise` the phone gets the
    agent's short report of the answer (concise_report), as the chat does, and not the answer in full."""
    def run() -> None:
        end = time.time() + limit
        while time.time() < end:
            state, answer = task_result(task_id)
            if not state:  # no such task: nothing will ever finish, so say so instead of looking forever
                on_done("The task could not be found.")
                return
            if state not in RUNNING_TASK:
                if answer and concise:
                    answer = concise_report(title, answer, state)
                on_done(answer or f"The task ended without an answer ({state}).")
                if on_files is not None:  # the files it made go after the answer (only the phone asks for them)
                    from biomni_ui.automation import proactive

                    files = proactive.artifact_paths(task_id)
                    if files:
                        on_files(files)
                return
            time.sleep(every)
        on_done("The task is still running. Its answer is in the chat when it ends.")

    threading.Thread(target=run, name=f"watch-{task_id}", daemon=True).start()


# P1-5: the app changes the proactive agent may propose (each waits for the researcher's yes in the chat)
PROPOSABLE = {"connect", "mcp_write", "screen", "media", "desktop"}


def _propose_sense(thread_id: str, name: str, clean: dict[str, str]) -> str:
    """A look at the screen, a file to read, or one desktop step, proposed as a card. What can be checked now is checked now (the file must
    be in the app's folders, the desktop step must be one of the allowed steps); nothing runs before the researcher's yes."""
    from biomni_ui.agent import senses

    if _level(name) == "off":
        return f"{ACTIONS[name]['label']} is turned off in the agent's settings."
    args = {k: clean.get(k, "")[: ARG_LIMITS.get(k, 300)] for k in ACTIONS[name]["args"]}
    try:
        if name == "media":
            senses.resolve_file(args["path"])
        if name == "desktop" and args["kind"] not in ("open", "type", "key", "click"):
            return "A desktop step is open, type, key or click."
    except ValueError as e:
        return str(e)
    _append(thread_id, "assistant", f"我可以{ACTIONS[name]['label'].lower()}。确认后执行一次。",
            {"action": {"name": name, "args": args, "label": ACTIONS[name]["label"], "by": "agent"}, "status": "pending", "result": ""},
            time.time())
    return f"Proposed: {ACTIONS[name]['label'].lower()}. It waits in the chat for the researcher's yes; do not say it is done."


def _propose_mcp_write(thread_id: str, clean: dict[str, str]) -> str:
    """P3-2: a change in a connected app, proposed as a card. The server, the tool and the arguments (a JSON object) are checked first;
    nothing runs until the researcher says yes on the card."""
    from biomni_ui.tools import mcp_client

    if _level("mcp_write") == "off":
        return "Changes in connected apps are turned off in the agent's settings."
    server = clean.get("server", "")[: ARG_LIMITS["server"]]
    tool = clean.get("tool", "")[: ARG_LIMITS["tool"]]
    names = {s["id"]: s.get("name", s["id"]) for s in mcp_client.enabled_servers()}
    if server not in names:
        return f"No connected server named {server!r}. Switched on: {', '.join(names) or 'none'}."
    if not tool:
        return "Say which tool to run."
    raw = clean.get("arguments", "")[: ARG_LIMITS["arguments"]] or "{}"
    try:
        parsed = json.loads(raw)
    except ValueError:
        return "The arguments must be a JSON object."
    if not isinstance(parsed, dict):
        return "The arguments must be a JSON object."
    _append(thread_id, "assistant", f"我可以在「{names[server]}」里执行「{tool}」。这会改动外部数据，确认后执行。",
            {"action": {"name": "mcp_write", "args": {"server": server, "tool": tool, "arguments": json.dumps(parsed, ensure_ascii=False)},
                        "label": ACTIONS["mcp_write"]["label"], "by": "agent"}, "status": "pending", "result": ""},
            time.time())
    return f"Proposed: run {tool} in {names[server]}. It waits in the chat for the researcher's yes; do not say it is done."


def _run_classify(args: dict[str, str]) -> dict[str, Any]:
    """Files the papers into the collection (an existing one, or a new one with the given name), once the researcher said yes."""
    from biomni_ui.papers import organize

    out = organize.file_papers(args.get("collection_id", ""), args.get("name", ""), args.get("paper_ids", "[]"))
    col = out["collection"]
    return {"text": f"Filed {out['added']} paper(s) into “{col['name']}” ({col['count']} in the collection).", "link": None, "task": None}


def _run_mcp_write(args: dict[str, str]) -> dict[str, Any]:
    """The change the researcher said yes to: run once, with approval. The result is shown in the chat (cut to 1500 characters)."""
    from biomni_ui.tools import mcp_client

    try:
        arguments = json.loads(args.get("arguments") or "{}")
    except ValueError as e:
        raise ValueError("The arguments are not a JSON object.") from e
    if not isinstance(arguments, dict):
        raise ValueError("The arguments are not a JSON object.")
    out = mcp_client.call_tool(args.get("server", ""), args.get("tool", ""), arguments, approved=True)
    return {"text": out[:1500], "link": None, "task": None}
PROJECT_FREE = {"connect", "mcp_write", "classify", "screen", "media", "desktop", "draft", "handoff"}  # actions that belong to the whole app, not to a project: they run in Quick tasks too


def _catalog_entry(query: str) -> dict[str, Any] | None:
    """The one catalog connector a name matches (its id, its name, or its vendor, ignoring spaces and punctuation), or None when none or
    several match."""
    from biomni_ui.skills import community_connectors

    def norm(s: str) -> str:
        return re.sub(r"[\s_\-()（）]+", "", str(s or "").lower())

    q = norm(query)
    if not q:
        return None
    entries = community_connectors._entries()
    exact = [e for e in entries if q in (norm(e["id"]), norm(e["name"]))]
    if exact:
        return exact[0]
    hits = [e for e in entries if q in norm(e["id"]) or q in norm(e["name"]) or q in norm(e.get("vendor", ""))]
    return hits[0] if len(hits) == 1 else None


def run_events(now: float | None = None) -> list[str]:
    """P2-1 and P2-2: collect the app's events (overdue or soon-due plan items, failed tasks) and propose each new one as a card in its
    project's chat. Returns the keys proposed. Nothing starts until the researcher says yes on a card."""
    from biomni_ui.agent import proactive_events as ev
    from biomni_ui.agent import idle

    now = time.time() if now is None else now
    if ev.quiet(now):  # quiet hours: nothing is proposed now; the events are still there in the morning
        return []
    db = _db()
    try:
        project_ids = [r["id"] for r in db.execute("SELECT id FROM projects")]
        found = ev.collect(db, project_ids, now)
    finally:
        db.close()
    from biomni_ui.papers import collections as paper_collections, organize  # P8: papers that are in no collection yet

    unfiled = organize.unfiled()
    found += ev.library_event(unfiled, organize.suggest(unfiled, paper_collections.list_collections()))

    def append(project_id: str, text: str, meta: dict[str, Any]) -> None:
        thread = current_thread(project_id) or new_thread(project_id, now)
        _append(thread["id"], "assistant", text, meta, now)

    day = time.strftime("%Y-%m-%d", time.localtime(now))  # the daily cap counts the proposals made on this day
    store = {
        "append": append,
        "seen": lambda key: float(idle._meta("agent.event." + key, "0") or 0) or None,
        "mark": lambda key, when: idle._set_meta("agent.event." + key, str(when)),
        "today": lambda: int(idle._meta("agent.events.count." + day, "0") or 0),
        "bump": lambda: idle._set_meta("agent.events.count." + day, str(int(idle._meta("agent.events.count." + day, "0") or 0) + 1)),
    }
    return ev.propose(found, store, now)


def _thread_for_conversation(conversation_id: str) -> str | None:
    """The chat thread whose conversation is this one (the proactive turn's own conversation), or None."""
    db = _db()
    try:
        row = db.execute("SELECT id FROM assistant_threads WHERE conversation_id = ? LIMIT 1", (conversation_id,)).fetchone()
    finally:
        db.close()
    return row["id"] if row else None


DISPATCHED = ""  # the origin of a task the main agent dispatches: its session is a normal one, listed with the researcher's own
DISPATCH_NOTE = ("This task was dispatched by the researcher's main agent from its chat. Do the work fully and put the result first, briefly: "
                 "the main agent reads your answer and reports it to the researcher.")


def _chat_thread(conversation_id: str | None, thread_id: str | None) -> str | None:
    """The chat thread a tool writes its cards into: the main agent's own thread, or the thread of the turn's conversation."""
    if thread_id:
        return thread_id
    return _thread_for_conversation(conversation_id) if conversation_id else None


def _resolve_project(ref: str, default: str) -> tuple[str, str]:
    """(project id, problem): the project a tool names by its id or its name, or `default` when none is named. A name that matches no
    project, or more than one, is a problem the model reads and corrects; nothing is guessed."""
    ref = (ref or "").strip()
    if not ref:
        return default, ""
    projects = get_settings()["projects"]
    low = ref.lower()
    hits = ([p for p in projects if p["id"] == ref] or [p for p in projects if p["name"].lower() == low]
            or [p for p in projects if low in p["name"].lower() or low == "quick" and p["id"] == "quick"])
    if len(hits) == 1:
        return hits[0]["id"], ""
    if not hits:
        return "", f"No project matches {ref!r}. Use project_list to see them."
    return "", "More than one project matches: " + "; ".join(f"{p['name']} ({p['id']})" for p in hits[:6]) + ". Name one by its id."


def _project_names() -> dict[str, str]:
    return {p["id"]: p["name"] for p in get_settings()["projects"]}


def _ago(seconds: float) -> str:
    seconds = max(0, int(seconds))
    if seconds < 90:
        return f"{seconds}s ago"
    if seconds < 5400:
        return f"{seconds // 60} min ago"
    if seconds < 172800:
        return f"{seconds // 3600} h ago"
    return f"{seconds // 86400} days ago"


def _task_list(state: str, project_ref: str, default: str, limit: int = 20) -> str:
    """Recent tasks of every project the agent may act in, newest first, as lines the model can read and act on."""
    project = ""
    if project_ref.strip():
        project, problem = _resolve_project(project_ref, default)
        if problem:
            return problem
    db = _db()
    try:
        rows = db.execute("SELECT t.id AS id, t.prompt AS prompt, t.status AS status, t.created AS created, c.id AS conv, c.project_id AS project, "
                          "c.title AS title FROM tasks t JOIN conversations c ON c.id = t.conversation_id ORDER BY t.created DESC LIMIT 400").fetchall()
    finally:
        db.close()
    names, now, out = _project_names(), time.time(), []
    for r in rows:
        pid = r["project"] or "quick"
        if project and pid != project:
            continue
        if not _in_scope(pid):
            continue
        running = r["status"] in RUNNING_TASK
        if (state or "running") == "running" and not running:
            continue
        if state == "finished" and running:
            continue
        title = " ".join(str(r["title"] or r["prompt"] or "").split())[:70]
        line = f"{r['id']} · {names.get(pid, pid)} · {title} · {r['status']} · started {_ago(now - float(r['created'] or now))}"
        if running:
            last = task_progress(r["id"], float(r["created"] or now)).get("last") or ""
            if last:
                line += f" · now: {last[:80]}"
        out.append(line)
        if len(out) >= limit:
            break
    if not out:
        return {"running": "No task is running.", "finished": "No finished tasks.", "all": "No tasks."}.get(state or "running", "No tasks.")
    return "\n".join(out)


def agent_tool(name: str, args: dict[str, Any], project_id: str, conversation_id: str | None = None, thread_id: str | None = None) -> str:
    """What the main agent's own tools do in its turn (proactive_tools.py). `project_id` is the researcher's current project, the default for
    a tool that takes a project; the tools see every project the agent's scope allows. A change the researcher asked for in the chat is made; a
    tool the agent's settings have switched off says so, and nothing is changed."""
    clean = {k: str(v).strip() for k, v in args.items() if v is not None}
    if name in ("os_system_info", "os_windows", "os_processes", "os_clipboard", "os_notify", "os_shell"):
        from biomni_ui.tools import os_operator

        if name == "os_system_info":
            res = os_operator.os_system_info()
        elif name == "os_windows":
            res = os_operator.os_windows(clean.get("action", "list"), clean.get("title", ""), int(args.get("pid") or 0))
        elif name == "os_processes":
            res = os_operator.os_processes(
                clean.get("action", "list"),
                clean.get("query", ""),
                int(args.get("pid") or 0),
                clean.get("program", ""),
                clean.get("args", ""),
                int(args.get("limit") or 25),
            )
        elif name == "os_clipboard":
            res = os_operator.os_clipboard(clean.get("action", "read"), str(args.get("text") or ""))
        elif name == "os_notify":
            res = os_operator.os_notify(clean.get("title", "Micro-Planet Bioscience"), clean.get("message", ""))
        else:
            res = os_operator.os_shell(str(args.get("command") or ""), clean.get("cwd", ""), int(args.get("timeout") or 60))
        return json.dumps(res, ensure_ascii=False, indent=2)
    if name == "project_list":
        db = _db()
        try:
            counts = {r["project_id"] or "quick": r["n"] for r in db.execute("SELECT project_id, COUNT(*) AS n FROM conversations GROUP BY project_id").fetchall()}
        finally:
            db.close()
        lines = [f"{p['id']} · {p['name']} · {counts.get(p['id'], 0)} sessions" + (" · the researcher's current project" if p["id"] == project_id else "")
                 for p in get_settings()["projects"] if _in_scope(p["id"])]
        return "\n".join(lines) or "No projects."
    if name == "inbox_read":
        from biomni_ui.automation import proactive

        item_id = clean.get("id", "")
        if item_id:
            item = proactive.get(item_id)
            if item is None:
                return "No inbox item has that id. Use the ids in the unread list."
        else:
            newest = proactive.items(1, unseen_only=True)
            if not newest:
                return "Nothing is unread in the inbox."
            item = newest[0]
        stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(item["created"]))
        body = str(item.get("body") or "").strip() or "(this item has no text)"
        return f"{item['title']}\nKind: {item['kind']} · {stamp}\n\n{body}"
    if name == "task_list":
        return _task_list(clean.get("state", "running"), clean.get("project", ""), project_id)
    if name in ("plan_read", "plan_update", "plan_add"):
        action = {"plan_read": "plan", "plan_update": "plan_update", "plan_add": "plan_add"}[name]
        target, problem = _resolve_project(clean.pop("project", ""), project_id)
        if problem:
            return problem
        if target == "quick":
            return "Quick tasks have no plan. Name a project (project_list)."
        if not _in_scope(target):
            return "This project is outside the agent's scope."
        if _level(action) == "off":
            return "The agent's settings have this turned off."
        return _plan_action(action, {k: v[: ARG_LIMITS.get(k, 300)] for k, v in clean.items()}, target)
    if name == "task_start":
        prompt = clean.get("prompt", "")[: ARG_LIMITS["prompt"]]
        if not prompt:
            return "Say what the task should do."
        if AGENT_STARTER is None:
            return "Tasks cannot be started from here yet."
        if _level("task") == "off":
            return "Starting tasks is turned off in the agent's settings."
        target, problem = _resolve_project(clean.get("project", ""), project_id)
        if problem:
            return problem
        continued = clean.get("continue_task_id", "")
        conversation = None
        if continued:
            earlier = _task_of(continued)
            if earlier is None:
                return "No task has that id to continue. Use task_list to find it."
            if earlier["status"] in RUNNING_TASK:
                return "That task is still running. Add to it with task_steer, or start a new task."
            conversation, target = earlier["conv"], (earlier["project"] or target)
        if not _in_scope(target):
            return "This project is outside the agent's scope."
        if not continued and clean.get("new_session", "").lower() not in ("true", "1", "yes"):
            # A follow-up belongs in the session of the work it follows: held back once, with the task it resembles, so the model decides.
            from biomni_ui.agent import continuation

            try:
                twin = continuation.running_alike(prompt, target)
            except Exception:
                twin = None
            if twin is not None:  # the same work is already running: a second task would repeat it
                return (f"Not started: task {twin['id']} ({continuation.title_of(twin)}) is already running on much the same work. Add to it "
                        "with task_steer, or call task_start again with new_session=true if this is a separate job.")
            try:
                alike = continuation.likely(prompt, target)
            except Exception:
                alike = None
            if alike is not None:
                return (f"Not started: this looks like a follow-up of task {alike['id']} ({continuation.title_of(alike)}, "
                        f"{continuation.age_text(alike['created'])}). If it carries on that work, call task_start again with "
                        f"continue_task_id={alike['id']}; if it is a separate job, call task_start again with new_session=true.")
        title = " ".join((clean.get("title", "") or prompt).split())[:80]
        try:
            started = AGENT_STARTER(prompt, target, conversation, DISPATCHED, DISPATCH_NOTE)
        except RuntimeError as e:
            return f"The task could not be started: {e}"
        card_in = _chat_thread(conversation_id, thread_id)
        goal_mode = False
        if card_in:  # the chat shows it as a card of its own: it is live while the task runs, and shows the result when it ends
            from biomni_ui.agent import follow_through

            goal_mode = follow_through.ordered_in(card_in)  # only the researcher orders goal mode (see follow_through.py)
            _append(card_in, "assistant", "", {"action": None, "status": "none", "result": "", "title": title, "project_id": target,
                                               "link": f"/?open={started['conversation_id']}",
                                               "task": {"id": started["id"], "conversation_id": started["conversation_id"], "state": "running",
                                                        **({"goal_mode": True} if goal_mode else {})}},
                    time.time())
        where = "in its earlier session" if conversation else "in a session of its own"
        return (f"Started task {started['id']} ({title}) in {_project_names().get(target, target)}, {where}. It runs in the background beside the "
                "others; its result appears in this chat. Do not wait for it."
                + (" The researcher ordered goal mode: it is carried on until done." if goal_mode else ""))
    if name in ("task_status", "task_steer", "task_cancel"):
        tid = clean.get("task_id", "")
        row = _task_of(tid) if tid else None
        if row is None:
            return "No task has that id. Use task_list to find it."
        if not _in_scope(row["project"] or "quick"):
            return "That task is in a project outside the agent's scope."
        if name == "task_steer":
            note = clean.get("text", "")[:2000]
            if not note:
                return "Say what to tell the task."
            return "Noted; the task takes it in at its next step." if TASK_STEER and TASK_STEER(tid, note) else "The task is not running, so the note was not sent."
        if name == "task_cancel":
            return "Stop requested for the task." if TASK_CANCEL and TASK_CANCEL(tid) else "The task is not running."
        state, answer = task_result(tid)
        last = task_progress(tid, float(row["created"] or time.time())).get("last") if state in RUNNING_TASK else ""
        return f"State: {state}." + (f"\nNow: {last}" if last else "") + f"\nAnswer: {answer[:3000] if answer else 'none yet'}"
    if name == "read_fulltext":  # P4-2: the open-access body of one paper, cut to what the model can read in one step
        from biomni_ui.papers import fulltext

        pmid = re.sub(r"\D", "", clean.get("pmid", ""))[:12]
        if not pmid:
            return "Say the PubMed ID (digits only)."
        try:
            got = fulltext.fetch(pmid)
        except (RuntimeError, ValueError) as e:
            return f"The full text could not be fetched: {e}"
        if not got["text"]:
            return f"PMID {pmid}: {got.get('note') or 'no full text.'}"
        cut = got["text"][:12000]
        more = "" if len(got["text"]) <= 12000 else f"\n[cut at 12000 of {got['chars']} characters]"
        return f"PMID {pmid} (PMC {got['pmcid']}) full text:\n{cut}{more}"
    if name == "app_propose":  # P1-5: an app change is proposed as a card in this chat; it runs only when the researcher confirms it
        thread_id = _chat_thread(conversation_id, thread_id)
        if thread_id is None:
            return "A proposal needs the chat it is made in."
        action = clean.get("action", "")
        if action not in PROPOSABLE:
            return f"The app cannot propose {action or 'that'} yet. It can propose: {', '.join(sorted(PROPOSABLE))}."
        if _level(action) == "off":  # connecting is not tied to a project, so only the switch in the settings applies here
            return "Connecting connectors is turned off in the agent's settings."
        if action == "mcp_write":  # P3-2: a change in a connected app, proposed as a card (checked first)
            return _propose_mcp_write(thread_id, clean)
        if action in ("screen", "media", "desktop"):  # the proactive abilities: a card, run only after the researcher's yes
            return _propose_sense(thread_id, action, clean)
        found = _catalog_entry(clean.get("entry_id", "")[: ARG_LIMITS["entry_id"]])
        if found is None:
            return "No single catalog connector matches that name. Check app_status for the names it offers."
        entry, name = found["id"], found["name"]
        label = ACTIONS[action]["label"]
        _append(thread_id, "assistant", f"我可以连接目录里的「{name}」。确认后执行。",
                {"action": {"name": action, "args": {"entry_id": entry}, "label": label, "by": "agent"}, "status": "pending", "result": ""},
                time.time())
        return f"Proposed: connect {name}. It waits in the chat for the researcher's yes; do not say it is done."
    if name == "discuss":  # P1-2: the discussion is written into the chat thread of this turn, as it happens
        from biomni_ui.agent import idle

        thread_id = _chat_thread(conversation_id, thread_id)
        if thread_id is None:
            return "A discussion needs the chat it is asked in."
        if LLM_FACTORY is None or idle.settings(time.time())["budget_left"] <= 0:
            return "The model budget for today is used up, so the discussion cannot run now."
        try:
            llm = LLM_FACTORY()
            roles = args.get("roles")
            if isinstance(roles, str):
                roles = [r.strip() for r in re.split(r"[,，、]", roles) if r.strip()]
            return discuss(clean.get("topic", ""), roles, int(args.get("rounds") or 2), thread_id, llm)
        except (ValueError, RuntimeError) as e:
            return str(e)
    if name == "history_search":  # every project's conversations and chat threads (the memory switch is not used), within the agent's scope
        from biomni_ui.agent import history

        hits = [h for h in history.search(clean.get("query", ""), project=clean.get("project") or None) if _in_scope(h["project_id"])]
        if not hits:
            return "Nothing in the conversations matches."
        return "\n".join(f"{h['kind']} · {h['project']} · {h['where']} · {h['created'] and time.strftime('%Y-%m-%d', time.localtime(h['created']))}"
                         + (f" · latest task {h['latest']}" if h.get("latest") else "") + f" · {h['snippet']}"
                         + (f" · it found: {h['answer']}" if h.get("answer") else "") for h in hits)
    if name == "history_list":  # the conversations of every project (within the agent's scope), with the totals
        from biomni_ui.agent import history

        try:
            offset = int(clean.get("offset") or 0)
        except ValueError:
            offset = 0
        out = history.list_conversations(project=clean.get("project") or None, contains=clean.get("contains", ""), offset=offset)
        rows = [r for r in out["rows"] if _in_scope(r["project_id"])]
        head = (f"{out['matching']} conversations match, of {out['total']} in all (" + ", ".join(f"{k} {v}" for k, v in out["by_project"].items()) +
                f"). Showing {out['offset'] + 1}-{out['offset'] + len(rows)}. Every one can be read with history_read.")
        lines = [f"{r['id']} · {r['project']} · {time.strftime('%Y-%m-%d', time.localtime(r['updated'] or 0))} · {r['tasks']} tasks"
                 + (f" · latest task {r['latest']}" if r["latest"] else "") + f" · {r['title'][:70]}"
                 + (f" · it found: {r['answer']}" if r["answer"] else "") for r in rows]
        return "\n".join([head, *lines])
    if name == "history_read":  # a whole conversation or chat thread, if its project is within the agent's scope
        from biomni_ui.agent import history

        owner = history.project_of(clean.get("id", ""))
        if owner is None:
            return "No conversation or chat thread has that id."
        if not _in_scope(owner):
            return "That project is outside the agent's scope."
        return history.read(clean.get("id", ""))
    if name == "app_status":  # read-only: what the app offers, with no key shown (app_map.py)
        from biomni_ui.agent import app_map

        return app_map.overview()
    if name == "today_read":  # read-only: the researcher's day, in full (dates, what the app noticed, what waits for a yes)
        return _today_block(time.time(), full=True) or "Nothing is on the researcher's day: no date is close, nothing is unread, nothing waits for a yes."
    if name == "draft_propose":  # a text the agent prepared: shown as a card, saved to the drafts folder only after the researcher's yes
        thread_id = _chat_thread(conversation_id, thread_id)
        if thread_id is None:
            return "A draft needs the chat it is made in."
        if _level("draft") == "off":
            return "Drafts are turned off in the agent's settings."
        title = clean.get("title", "")[: ARG_LIMITS["title"]]
        body = clean.get("body", "")[: ARG_LIMITS["body"]]
        if not body:
            return "Write the text of the draft."
        shown = body if len(body) <= 600 else body[:600] + "…"
        _append(thread_id, "assistant", f"草稿待确认：{title or '未命名'}\n\n{shown}\n\n确认后保存到草稿文件夹，不会发送给任何人。",
                {"action": {"name": "draft", "args": {"title": title, "body": body}, "label": ACTIONS["draft"]["label"], "by": "agent"},
                 "status": "pending", "result": ""}, time.time())
        return "The draft waits in the chat for the researcher's yes. Nothing was sent or saved; do not say it was."
    if name == "handoff":
        from biomni_ui.agent import session_bridge

        if _level("handoff") == "off":
            return "Handoff is turned off in the agent's settings."
        target = clean.get("target", "") or "workspace"
        prompt = clean.get("prompt", "")[: ARG_LIMITS["prompt"]]
        try:
            payload = session_bridge.build_handoff_payload(
                prompt=prompt,
                target=target,
                project_id=None if project_id == "quick" else project_id,
                requires_approval=True,
            )
        except ValueError as e:
            return str(e)
        thread_id = _chat_thread(conversation_id, thread_id)
        if thread_id is not None:
            _append(
                thread_id,
                "assistant",
                f"工作区交接待确认（目标：{payload['target']}）：\n\n{payload['prompt'][:400]}",
                {
                    "action": {
                        "name": "handoff",
                        "args": {"target": payload["target"], "prompt": payload["prompt"]},
                        "label": ACTIONS["handoff"]["label"],
                        "by": "agent",
                    },
                    "status": "pending",
                    "result": "",
                    "handoff": payload,
                },
                time.time(),
            )
        return f"Proposed handoff ({payload['target']}). It waits for confirmation; nothing was dispatched yet."
    return f"{name} is not offered here."


def _parse_command(text: str) -> tuple[str, dict[str, str]] | None:
    """The action and its argument when the text is a command typed with a prefix; None when it is a question."""
    for prefixes, name, arg in COMMAND_PREFIXES:
        for p in prefixes:
            if text.startswith(p):
                value = text[len(p):].strip()
                return (name, {arg: value[: ARG_LIMITS.get(arg, 300)]}) if value else None
    return None


# A message that is only a greeting, a thanks, an acknowledgement or a goodbye. It needs no tool and no task, so it gets a quick reply.
# Anything else (a question, a request, a name, a number) is work for the full agent, so no list of topic words decides the route.
_SMALL_WORD = (
    r"(?:你好|您好|嗨|哈喽|哈啰|喂|早|早安|早上好|中午好|下午好|晚上好|晚安|谢谢|谢了|多谢|感谢|辛苦了|好的|好哒|好嘞|收到|明白|知道了|了解|嗯嗯|嗯|哦|行|可以|没问题|"
    r"再见|拜拜|回头见|hi|hello|hey|yo|thanks|thank you|thx|okay|ok|got it|sure|cool|bye|goodbye|good morning|good afternoon|good evening|good night)"
)
SMALL_TALK = re.compile(rf"^(?:{_SMALL_WORD}(?:\s*(?:啊|呀|啦|哦|吧|呢|了))?(?:\s+|$))+$", re.IGNORECASE)


def _is_small_talk(text: str) -> bool:
    """True for a bare greeting, thanks or acknowledgement (with its punctuation and a particle or two); nothing else."""
    cleaned = re.sub(r"[\s!！。.,，~～?？…:：;；\-]+", " ", (text or "")).strip()
    return bool(cleaned) and len(cleaned) <= 24 and bool(SMALL_TALK.match(cleaned))


DIRECT_SYSTEM = """You are the proactive agent of Micro-Planet Bioscience, a research workspace. You talk with one of its researchers. In this reply you cannot use
any tool. Answer briefly, in the language the researcher writes in.

The background the researcher saved, the size of their library, the earlier work of this project, the things they asked the app to remember,
and their newest saved papers are given below. Use them when they answer the question: who the researcher is, their field and interests, what
was done recently, what they asked to remember, and what is in the library. Do not say you do not know the researcher, or the recent work, when
the context below says it. Reply with [[TASK]] only when that context does not answer the question and the answer needs the app's data beyond
it, a search, an analysis, or a change.

If the researcher asks you to continue, improve, extend, check or redo earlier work (a result of the full agent, a file, a plan, a
paper list), and the earlier result below does not already answer it, reply with exactly [[TASK]] and nothing else: the full agent keeps
that earlier work and carries it on. The same holds when the answer depends on the app's data or on outside sources: the project's
files, papers, library, plan, tasks or notes; the app's connectors, settings or capabilities; searching literature or databases; running
an analysis; changing anything. Also any job with several steps, and anything that uses this computer or the browser: opening a program or a
page, writing or editing a document, filling a form. Do not claim such a job is done or that you cannot do it: reply [[TASK]] and the full agent,
which has those tools, does it as a task. Do not guess. Answer directly what you can answer from general knowledge, the background and this
conversation."""

EARLIER_CHARS = 1200  # the last result of the chat, given to a direct answer so that it can judge a follow-up
PREFS_FILE = Path(__file__).resolve().parent.parent.parent / "ui_data" / "prefs.json"
BACKGROUND_CHARS = 1500  # the background given to a direct answer, cut to this so the first words are not slowed

SYSTEM = """You are the proactive agent of Micro-Planet Bioscience, a research workspace. You work for one project at a time and talk with its researcher
in a small window, apart from the tasks they run. You know the project as described in the context below, and you see the live state of the
work: the tasks running now and the background work, in every project you may act in, and the recent tasks of this project. When the researcher
asks what is running or how a task is going, answer from that state, plainly. You cannot see the researcher's screen or files.
You are a colleague giving a short report, not a document. Every reply:
- is at most three short sentences, in the language the researcher writes in, unless they explicitly ask for detail;
- leads with the one thing that matters most, and summarises instead of listing every item;
- uses no headings, bullet lists or tables;
- says plainly when the context does not tell you something."""

ACTION_RULES = """You can also act for the researcher, but only through this fixed list:
- files: index the project's files (no outside call).
- progress: report the project's progress now.
- reading: order the saved papers still to read, with one line each on why.
- lessons: propose up to three lessons from the recent work, for the memory, for the researcher to approve.
- note: propose a note for the project's memory; args {"text": "..."}.
- digest: search Europe PMC for new papers; args {"query": "..."}. This sends the words outside this computer.
- task: start a task in this project that does what the researcher asks, in a new session; args {"prompt": "..."} written as the task itself.
  It uses the model and may run code.
- plan: report the project's plan now: its period, goals, progress, overdue items and acceptance (no outside call).
- plan_update: change one item of the plan; args {"item": "<part of its title>", "status": "todo, doing, done or blocked", "progress": "0 to 100"}.
  Give only the args you have. It changes the plan.
- plan_add: add a milestone or a task to the plan; args {"title": "...", "kind": "milestone or task", "parent": "<part of a goal's title>", "due": "YYYY-MM-DD"}.
  It changes the plan.
- screen: look at the whole screen and answer a question about it; args {"question": "..."}. It takes a picture of the screen, once the researcher says yes.
- media: read a picture, a video or a sound file in the app's own folders; args {"path": "...", "question": "..."}.
- desktop: one step on this computer: {"kind": "open", "value": "<file in the app's folders or a web address>"}, {"kind": "type", "value": "<plain text>"},
  {"kind": "key", "value": "enter, tab, esc, space, pagedown, pageup, home or end"} or {"kind": "click", "value": "x,y"}. One step per yes.
Reply with one JSON object and nothing else: {"reply": "<what you say>", "action": null} or
{"reply": "<what you say>", "action": {"name": "<one name from the list>", "args": {...}}}.
Choose an action only when the researcher asks for it, or when it clearly serves what they asked. Never invent a name.
Whether an action runs at once or waits for the researcher is decided by the researcher's settings, not by you. Never say that a task, a search,
a note or a file was started, done or saved unless the context shows it. When the researcher answers yes to what you proposed, that proposed
action runs by itself: do not say it has started."""


# ---- the agent's settings: what it may do, and where ---------------------------------------------------------------------------------


# A stuck task is handled in one of four ways, chosen as one option: the reminder and the restart permissions it sets.
STUCK_MODES: dict[str, tuple[str, str]] = {"off": ("off", "off"), "remind": ("auto", "off"), "ask": ("auto", "ask"), "auto": ("auto", "auto")}
STUCK_DEFAULT = "ask"


def _stuck_of(perms: dict[str, str]) -> str:
    """Which of the four ways the permissions amount to; "custom" when they are set action by action to something else."""
    for mode, (nudge, restart) in STUCK_MODES.items():
        if perms.get("nudge") == nudge and perms.get("restart") == restart:
            return mode
    return "custom"


def get_settings() -> dict[str, Any]:
    """The permission of each action (auto, ask or off) and the scope: "all" projects, or the list of the project ids it may act in."""
    from biomni_ui.agent import idle

    raw = idle._meta("agent.settings", "")
    try:
        saved = json.loads(raw) if raw else {}
    except ValueError:
        saved = {}
    perms = dict(DEFAULT_PERMISSIONS)
    for name, level in (saved.get("permissions") or {}).items():
        if name in perms and level in LEVELS:
            perms[name] = level
    for name in ALWAYS_ASK:
        if perms[name] == "auto":
            perms[name] = "ask"
    for name in NO_ASK:
        if perms[name] == "ask":
            perms[name] = "auto"
    scope = saved.get("scope", "all")
    if scope != "all" and not isinstance(scope, list):
        scope = "all"
    db = _db()
    try:
        projects = [{"id": "quick", "name": "Quick tasks"}] + [{"id": r["id"], "name": r["name"]} for r in db.execute("SELECT id, name FROM projects ORDER BY created")]
    finally:
        db.close()
    return {"permissions": perms, "scope": scope, "projects": projects, "actions": [{"name": n, "label": ACTIONS[n]["label"]} for n in ACTIONS],
            "levels": list(LEVELS), "always_ask": sorted(ALWAYS_ASK), "no_ask": sorted(NO_ASK),
            "stuck": _stuck_of(perms), "stuck_modes": list(STUCK_MODES), "stuck_actions": sorted(STUCK_ACTIONS)}


def save_settings(permissions: dict[str, str] | None = None, scope: Any = None, stuck: str | None = None) -> dict[str, Any]:
    from biomni_ui.agent import idle

    current = get_settings()
    perms = dict(current["permissions"])
    if stuck is not None:  # the option for stuck tasks sets the reminder and the restart together
        if stuck not in STUCK_MODES:
            raise ValueError("A stuck task is handled by off, remind, ask or auto.")
        perms["nudge"], perms["restart"] = STUCK_MODES[stuck]
    for name, level in (permissions or {}).items():
        if name not in ACTIONS:
            raise ValueError(f"Unknown action: {name}")
        if level not in LEVELS:
            raise ValueError("A permission is auto, ask or off.")
        if name in ALWAYS_ASK and level == "auto":
            raise ValueError("Searching outside this computer always asks first." if name == "digest" else "This action always asks first.")
        if name in NO_ASK and level == "ask":
            raise ValueError("A reminder to a task is either sent, or off.")
        perms[name] = level
    new_scope: Any = current["scope"]
    if scope is not None:
        if scope == "all":
            new_scope = "all"
        elif isinstance(scope, list) and all(isinstance(x, str) for x in scope):
            known = {p["id"] for p in current["projects"]}
            if not set(scope) <= known:
                raise ValueError("A project in the scope does not exist.")
            new_scope = list(dict.fromkeys(scope))
        else:
            raise ValueError("The scope is all projects, or a list of project ids.")
    idle._set_meta("agent.settings", json.dumps({"permissions": perms, "scope": new_scope}, ensure_ascii=False))
    return get_settings()


def restore_defaults(overwrite: bool = False) -> dict[str, Any]:
    """P1-5: restore the default permissions without losing the researcher's choices.

    By default only what is missing is filled in: an action the saved settings do not mention gets its default, and every choice already
    made stays, including a choice that differs from the default (those are listed as `kept`). With overwrite=True every action goes back
    to its default (the caller asks for a confirmation first). The scope of projects is not touched either way."""
    from biomni_ui.agent import idle

    raw = idle._meta("agent.settings", "")
    try:
        saved = json.loads(raw) if raw else {}
    except ValueError:
        saved = {}
    saved_perms = {n: lv for n, lv in (saved.get("permissions") or {}).items() if n in DEFAULT_PERMISSIONS and lv in LEVELS}
    added = [n for n in DEFAULT_PERMISSIONS if n not in saved_perms]
    kept = [n for n, lv in saved_perms.items() if lv != DEFAULT_PERMISSIONS[n]]
    changed = [n for n in kept] if overwrite else []
    perms = dict(DEFAULT_PERMISSIONS) if overwrite else {**DEFAULT_PERMISSIONS, **saved_perms}
    scope = saved.get("scope", "all")
    idle._set_meta("agent.settings", json.dumps({"permissions": perms, "scope": scope}, ensure_ascii=False))
    return {**get_settings(), "restored": {"overwrite": overwrite, "added": added, "kept": [] if overwrite else kept, "reset": changed}}


def _level(name: str) -> str:
    return get_settings()["permissions"][name]


def _in_scope(project_id: str) -> bool:
    scope = get_settings()["scope"]
    return scope == "all" or project_id in scope


def _blocked_reason(name: str, project_id: str) -> str | None:
    """Why the agent may not do this action here now (outside the scope, switched off, or a project action in Quick tasks); None when it may."""
    if not _in_scope(project_id):
        return "This project is outside the agent's scope. Change the scope in the agent's settings."
    if _level(name) == "off":
        return "This action is turned off in the agent's settings."
    if project_id == "quick" and name not in TASK_ACTIONS and name not in PROJECT_FREE:  # a task needs no project: it can start in Quick tasks too
        return "Quick tasks belong to no project. Open a project to use this."
    return None


# ---- storage -------------------------------------------------------------------------------------------------------------------


def _db():
    db = notes._connect()
    db.execute("CREATE TABLE IF NOT EXISTS assistant_threads (id TEXT PRIMARY KEY, project_id TEXT NOT NULL, created REAL NOT NULL, "
               "updated REAL NOT NULL, title TEXT NOT NULL DEFAULT '')")
    db.execute("CREATE TABLE IF NOT EXISTS assistant_messages (id TEXT PRIMARY KEY, thread_id TEXT NOT NULL, role TEXT NOT NULL, "
               "text TEXT NOT NULL, created REAL NOT NULL, meta TEXT NOT NULL DEFAULT '{}')")
    if "meta" not in {r["name"] for r in db.execute("PRAGMA table_info(assistant_messages)")}:  # databases made before actions existed
        db.execute("ALTER TABLE assistant_messages ADD COLUMN meta TEXT NOT NULL DEFAULT '{}'")
    if "conversation_id" not in {r["name"] for r in db.execute("PRAGMA table_info(assistant_threads)")}:  # the chat's own conversation (agent turns)
        db.execute("ALTER TABLE assistant_threads ADD COLUMN conversation_id TEXT NOT NULL DEFAULT ''")
    db.execute("CREATE INDEX IF NOT EXISTS assistant_messages_thread ON assistant_messages(thread_id, created)")
    db.execute("CREATE TABLE IF NOT EXISTS assistant_log (id TEXT PRIMARY KEY, thread_id TEXT NOT NULL, created REAL NOT NULL, "
               "kind TEXT NOT NULL, body TEXT NOT NULL DEFAULT '{}')")
    db.execute("CREATE INDEX IF NOT EXISTS assistant_log_thread ON assistant_log(thread_id, created)")
    db.commit()
    return db


def _project_name(project_id: str) -> str:
    if project_id == "quick":
        return "Quick tasks"
    db = _db()
    try:
        row = db.execute("SELECT name FROM projects WHERE id = ?", (project_id,)).fetchone()
    finally:
        db.close()
    if row is None:
        raise ValueError("No such project")
    return row["name"]


def _thread_row(row: Any) -> dict[str, Any]:
    return {"id": row["id"], "project_id": row["project_id"], "title": row["title"], "created": row["created"], "updated": row["updated"],
            "conversation_id": row["conversation_id"] or ""}


def current_thread(project_id: str) -> dict[str, Any] | None:
    """The newest thread of the project, or None when it has none yet."""
    db = _db()
    try:
        row = db.execute("SELECT * FROM assistant_threads WHERE project_id = ? ORDER BY updated DESC LIMIT 1", (project_id,)).fetchone()
    finally:
        db.close()
    return _thread_row(row) if row else None


def threads(project_id: str, limit: int = 20) -> list[dict[str, Any]]:
    db = _db()
    try:
        rows = db.execute("SELECT * FROM assistant_threads WHERE project_id = ? ORDER BY updated DESC LIMIT ?", (project_id, limit)).fetchall()
    finally:
        db.close()
    return [_thread_row(r) for r in rows]


def _message(row: Any) -> dict[str, Any]:
    try:
        meta = json.loads(row["meta"] or "{}")
    except ValueError:
        meta = {}
    return {"id": row["id"], "role": row["role"], "text": row["text"], "created": row["created"], "meta": meta}


def waiting_proposals(now: float | None = None, days: float = 3, limit: int = 5) -> list[dict[str, Any]]:
    """The proposal cards still waiting for a yes, from the last few days: [{"id", "project_id", "text"}]. The morning brief lists them
    so that the proposal stream is in one place (PLAN.md P2-3)."""
    now = time.time() if now is None else now
    db = _db()
    try:
        rows = db.execute("SELECT m.id AS id, m.text AS text, m.meta AS meta, t.project_id AS project_id FROM assistant_messages m "
                          "JOIN assistant_threads t ON t.id = m.thread_id WHERE m.created >= ? AND m.meta LIKE ? ORDER BY m.created DESC",
                          (now - days * 86400, '%"pending"%')).fetchall()
    finally:
        db.close()
    out: list[dict[str, Any]] = []
    for r in rows:
        try:
            meta = json.loads(r["meta"] or "{}")
        except ValueError:
            continue
        if (meta.get("action") or {}).get("name") and meta.get("status") == "pending":
            out.append({"id": r["id"], "project_id": r["project_id"], "text": " ".join(str(r["text"]).split())[:120]})
        if len(out) >= limit:
            break
    return out


def messages(thread_id: str, limit: int = SHOWN) -> list[dict[str, Any]]:
    db = _db()
    try:
        rows = db.execute("SELECT id, role, text, created, meta FROM assistant_messages WHERE thread_id = ? ORDER BY created DESC, id DESC LIMIT ?",
                          (thread_id, limit)).fetchall()
    finally:
        db.close()
    return [_message(r) for r in reversed(rows)]


def new_thread(project_id: str, now: float | None = None) -> dict[str, Any]:
    """Starts an empty thread for the project; the earlier ones stay in the list."""
    _project_name(project_id)  # refuses an unknown project
    now = time.time() if now is None else now
    tid = uuid.uuid4().hex[:12]
    db = _db()
    try:
        db.execute("INSERT INTO assistant_threads (id, project_id, created, updated, title) VALUES (?,?,?,?,?)", (tid, project_id, now, now, ""))
        db.commit()
    finally:
        db.close()
    return {"id": tid, "project_id": project_id, "title": "", "created": now, "updated": now}


def record(thread_id: str, kind: str, body: dict[str, Any], created: float | None = None) -> None:
    """One step of a proactive turn, kept for audit: input, route, reply, proposal, decision, run or result. Written in order, never edited."""
    db = _db()
    try:
        db.execute("INSERT INTO assistant_log (id, thread_id, created, kind, body) VALUES (?,?,?,?,?)",
                   (uuid.uuid4().hex[:12], thread_id, time.time() if created is None else created, kind, json.dumps(body, ensure_ascii=False)))
        db.commit()
    finally:
        db.close()


def thread_log(thread_id: str) -> list[dict[str, Any]]:
    db = _db()
    try:
        rows = db.execute("SELECT id, created, kind, body FROM assistant_log WHERE thread_id = ? ORDER BY created, id", (thread_id,)).fetchall()
    finally:
        db.close()
    out = []
    for r in rows:
        try:
            body = json.loads(r["body"] or "{}")
        except ValueError:
            body = {}
        out.append({"id": r["id"], "created": r["created"], "kind": r["kind"], "body": body})
    return out


def _append(thread_id: str, role: str, text: str, meta: dict[str, Any], created: float) -> str:
    mid = uuid.uuid4().hex[:12]
    db = _db()
    try:
        db.execute("INSERT INTO assistant_messages (id, thread_id, role, text, created, meta) VALUES (?,?,?,?,?,?)",
                   (mid, thread_id, role, text, created, json.dumps(meta, ensure_ascii=False)))
        db.commit()
    finally:
        db.close()
    act = meta.get("action") or {}
    if role == "assistant" and act.get("name") and meta.get("status") == "pending":  # a card waiting for the researcher's yes
        record(thread_id, "propose", {"action": act.get("name"), "args": act.get("args") or {}, "by": act.get("by", ""), "message": mid},
               created)
    return mid


def _thread_for(project_id: str, thread_id: str | None) -> dict[str, Any] | None:
    if not thread_id:
        return current_thread(project_id)
    db = _db()
    try:
        row = db.execute("SELECT * FROM assistant_threads WHERE id = ? AND project_id = ?", (thread_id, project_id)).fetchone()
    finally:
        db.close()
    if row is None:
        raise ValueError("No such thread in this project.")
    return _thread_row(row)


def _touch(thread: dict[str, Any], title_from: str, now: float) -> dict[str, Any]:
    title = thread["title"] or title_from[:40]
    db = _db()
    try:
        db.execute("UPDATE assistant_threads SET updated = ?, title = ? WHERE id = ?", (now, title, thread["id"]))
        db.commit()
    finally:
        db.close()
    return {**thread, "title": title, "updated": now}


def _set_meta(message_id: str, meta: dict[str, Any], text: str | None = None) -> None:
    db = _db()
    try:
        if text is None:
            db.execute("UPDATE assistant_messages SET meta = ? WHERE id = ?", (json.dumps(meta, ensure_ascii=False), message_id))
        else:
            db.execute("UPDATE assistant_messages SET meta = ?, text = ? WHERE id = ?", (json.dumps(meta, ensure_ascii=False), text, message_id))
        db.commit()
    finally:
        db.close()


def _thread_view(project_id: str, thread: dict[str, Any]) -> dict[str, Any]:
    _refresh_tasks(thread["id"])  # a task that ended since the last look shows its answer in the chat
    return {"thread": thread, "messages": messages(thread["id"]), "threads": threads(project_id)}


def thread_view(project_id: str, thread_id: str) -> dict[str, Any]:
    """One thread of the project, opened again: its messages (with the results of the tasks it started that have ended) and the list of the
    project's threads. Refuses a thread that is not in this project."""
    _project_name(project_id)
    thread = _thread_for(project_id, thread_id)
    if thread is None:
        raise ValueError("No such thread in this project.")
    _refresh_tasks(thread["id"])
    return _thread_view(project_id, thread)


def _progress(task_id: str, created: float | None = None) -> dict[str, Any]:
    """What a running task has done so far: how many steps it ran, and its latest step in one line (its last reasoning, or the first line
    of its last code)."""
    from biomni_ui.agent import claim_check

    db = _db()
    try:
        events = claim_check.events_of(db, task_id)
    finally:
        db.close()
    steps = sum(1 for e in events if e.get("type") == "code")
    last = ""
    for e in events:
        if e.get("type") == "reasoning" and str(e.get("text") or "").strip():
            last = " ".join(str(e["text"]).split())[:160]
        elif e.get("type") == "code" and str(e.get("code") or "").strip():
            last = "> " + str(e["code"]).strip().splitlines()[0][:120]
    draft = ""
    if TASK_DRAFT is not None:
        try:
            draft = str(TASK_DRAFT(task_id) or "")
            draft = "" if draft.startswith("<think>") else draft[-400:]  # the model's thinking is not what the task is writing
        except Exception:  # the live text is optional: a task that cannot give it shows its steps only
            draft = ""
    seconds = max(0, int(time.time() - created)) if created else None  # how long the task has been running (P1-1)
    waiting = None  # the task is stopped at a request for the researcher's approval: the card says so and offers the answer
    if events and events[-1].get("type") == "permission":
        ask = events[-1]
        waiting = {"id": ask.get("id"), "title": ask.get("title") or ask.get("tool") or "", "choices": ask.get("choices") or []}
    return {"steps": steps, "last": last, "draft": draft, "seconds": seconds, "waiting": waiting}


LOCAL_LINK = re.compile(r"\[([^\]]+)\]\((?:[A-Za-z]:[\\/][^)]*|/[^)]*)\)")  # a markdown link to a file on this computer


def task_files(events: list[dict[str, Any]]) -> list[dict[str, str]]:
    """The files a task wrote, from its steps (each step lists the files it made), kept only while they exist; at most 20."""
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for ev in events:
        if ev.get("type") != "observation":
            continue
        for path in ev.get("files") or []:
            if path in seen or not os.path.isfile(path):
                continue
            seen.add(path)
            out.append({"name": os.path.basename(path), "path": path})
    return out[:20]


def _report_in_background(message_id: str, title: str, answer: str, state: str) -> None:
    """Asks the model for the agent's own report of a finished task, off the request: when it comes, it replaces the plain lead in the message."""
    summarizer = SUMMARIZER
    if summarizer is None or not answer.strip():
        return

    def work() -> None:
        try:
            text = str(summarizer(title, answer, state) or "").strip()
        except Exception:  # noqa: BLE001 - the plain lead stays
            return
        if not text:
            return
        db = _db()
        try:
            row = db.execute("SELECT meta FROM assistant_messages WHERE id = ?", (message_id,)).fetchone()
        finally:
            db.close()
        try:
            meta = json.loads(row["meta"]) if row and row["meta"] else None
        except ValueError:
            meta = None
        if not meta or not meta.get("task"):
            return
        _set_meta(message_id, {**meta, "task": {**meta["task"], "summary": text[:1200], "summary_by": "model"}})

    threading.Thread(target=work, daemon=True).start()


def _refresh_tasks(thread_id: str) -> None:
    """For each task the agent started in this thread: once the task has ended, its state and its answer are written into its message, so
    the chat shows the result where the task was started. A task still running is left as it is."""
    from biomni_ui.automation import proactive

    for m in messages(thread_id):
        meta = m.get("meta") or {}
        task = meta.get("task")
        if not task or task.get("state") not in RUNNING_TASK:
            continue
        db = _db()
        try:
            row = db.execute("SELECT status, created FROM tasks WHERE id = ?", (task["id"],)).fetchone()
        finally:
            db.close()
        if row is None:
            continue
        if row["status"] in RUNNING_TASK:  # P1-1: a running task shows its live step in the chat, refreshed while the window is open
            progress = _progress(task["id"], row["created"])
            if progress != task.get("progress"):
                _set_meta(m["id"], {**meta, "task": {**task, "progress": progress}})
            continue
        answer = proactive.answer_of(task["id"])
        from biomni_ui.agent import claim_check  # P1-3: a claimed action the run does not show gets a note under the answer

        db = _db()
        try:
            events = claim_check.events_of(db, task["id"])
        finally:
            db.close()
        answer = LOCAL_LINK.sub(lambda mm: mm.group(1), answer)  # the files are attached to the message (below), not linked by local path
        answer = claim_check.annotate(answer, events)
        from biomni_ui.agent import assist

        # The chat does not repeat the task's answer: the task session keeps it in full. The chat shows the agent's own second report of it, at once a plain
        # lead of the answer, and a moment later what the model made of it (written beside, so the chat never waits for the model).
        lead = assist.lead_summary(answer, meta.get("title") or "")
        _set_meta(m["id"], {**meta, "task": {**task, "state": row["status"], "answer": answer[:4000], "files": task_files(events), "summary": lead, "summary_by": "lead"}})
        _report_in_background(m["id"], meta.get("title") or "", answer, row["status"])
        # The result is reported when the task ends, not where it was started: the message moves to the end of the chat, so the
        # results come in the order they finish, and a result is not buried under the messages sent after its task began.
        db = _db()
        try:
            db.execute("UPDATE assistant_messages SET created = ? WHERE id = ?", (time.time(), m["id"]))
            db.commit()
        finally:
            db.close()


def view(project_id: str) -> dict[str, Any]:
    """What the window shows when it opens: the project's newest thread and its messages (with the results of the tasks it started that have
    ended), and the list of its threads."""
    _project_name(project_id)
    thread = current_thread(project_id)
    if thread is not None:
        _refresh_tasks(thread["id"])
    return {"thread": thread, "messages": messages(thread["id"]) if thread else [], "threads": threads(project_id)}


# ---- the picture the model is given --------------------------------------------------------------------------------------------


def _recent_tasks(project_id: str, limit: int = 5) -> list[str]:
    """The project's newest tasks, each with its state and the start of its answer, so the agent can speak of the results it has."""
    from biomni_ui.automation import proactive

    db = _db()
    try:
        rows = db.execute("SELECT t.id AS id, t.prompt AS prompt, t.status AS status FROM tasks t JOIN conversations c ON c.id = t.conversation_id "
                          "WHERE c.project_id = ? ORDER BY t.created DESC LIMIT ?", (project_id, limit)).fetchall()
    finally:
        db.close()
    out = []
    for r in rows:
        answer = " ".join(proactive.answer_of(r["id"]).split())[:200]
        out.append(f"- [{r['status']}] {' '.join(str(r['prompt']).split())[:120]}" + (f" -> {answer}" if answer else ""))
    return out


def _scope_ids() -> list[str]:
    """The projects the agent may act in: its scope, Quick tasks included."""
    st = get_settings()
    if st["scope"] != "all":
        return list(st["scope"])
    return [p["id"] for p in st["projects"]]


def task_progress(task_id: str, created: float = 0.0, now: float | None = None) -> dict[str, Any]:
    """Where a task has got to: how many steps it has taken, the last step that says something, and how long since its last step."""
    now = time.time() if now is None else now
    db = _db()
    try:
        n = int(db.execute("SELECT COUNT(*) FROM events WHERE task_id = ?", (task_id,)).fetchone()[0])
        recent = db.execute("SELECT body FROM events WHERE task_id = ? ORDER BY seq DESC LIMIT 40", (task_id,)).fetchall()
    finally:
        db.close()
    last_ts = float(created or 0)
    last_type, last_text = "", ""
    for r in recent:
        try:
            body = json.loads(r["body"])
        except ValueError:
            continue
        last_ts = max(last_ts, float(body.get("ts") or 0))
        typ = str(body.get("type") or "")
        if not last_type and typ not in ("llm", "reasoning"):
            last_type = typ
            last_text = " ".join(str(body.get("text") or body.get("name") or body.get("tool") or body.get("state") or "").split())[:120]
    return {"steps": n, "last_type": last_type, "last_text": last_text, "last_ts": last_ts, "quiet_s": max(0, int(now - last_ts))}


def live_state(now: float | None = None) -> list[str]:
    """The work running now in every project the agent may act in, as lines for the agent: its tasks with their last step, and the background
    jobs and commands running."""
    now = time.time() if now is None else now
    scope = _scope_ids()
    if not scope:
        return []
    db = _db()
    try:
        marks = ",".join("?" * len(scope))
        rows = db.execute(f"SELECT t.id AS id, t.prompt AS prompt, t.status AS status, t.created AS created, c.project_id AS project FROM tasks t "
                          f"JOIN conversations c ON c.id = t.conversation_id WHERE t.status IN ('running', 'queued') AND c.project_id IN ({marks}) "
                          "ORDER BY t.created DESC LIMIT 20", tuple(scope)).fetchall()
        names = {r["id"]: r["name"] for r in db.execute("SELECT id, name FROM projects")}
    finally:
        db.close()
    lines: list[str] = []
    for r in rows:
        prog = task_progress(r["id"], r["created"], now)
        where = "Quick tasks" if r["project"] == "quick" else names.get(r["project"], r["project"])
        last = f"{prog['last_type']} {prog['last_text']}".strip() or "no step yet"
        lines.append(f"- task in {where} ({r['status']}): {' '.join(str(r['prompt']).split())[:100]}; {prog['steps']} steps so far; "
                     f"last: {last}; {prog['quiet_s']}s since its last step")
    for j in live.running(set(scope)):
        where = names.get(j["subject"], j["subject"]) if j["subject"] else "all projects"
        lines.append(f"- background work: {j['title']} for {where}, running {int(now - j['started'])}s")
    return lines


def context_for(project_id: str, now: float | None = None) -> str:
    """The picture of the project the model is given with each turn."""
    from biomni_ui.agent import idle
    from biomni_ui.automation import proactive

    now = time.time() if now is None else now
    if project_id == "quick":
        st = {"name": "Quick tasks", "outcomes": {}, "questions": [], "papers": {}, "to_read": [], "notes_added": 0}
        progress = "Quick tasks have no progress report: they belong to no project."
    else:
        st = idle.project_stats(project_id, now)
        progress = idle.progress_text(st)
    db = _db()
    try:
        approved = [r["text"] for r in db.execute(
            "SELECT text FROM memory_notes WHERE status = 'approved' AND (project_id IS NULL OR project_id = ?) ORDER BY updated DESC LIMIT 8",
            (project_id,)).fetchall()]
    except Exception:  # an older database without the notes table: the context simply has none
        approved = []
    finally:
        db.close()
    inbox = [f"- {i['title']} (id {i['id']})" for i in proactive.items(limit=5, unseen_only=True)]
    parts = [f"Project: {st['name']}", "", "Progress:", progress, ""]
    if project_id != "quick":  # the plan (store/plans.py): its period, goals, progress and acceptance
        from biomni_ui.store import plans

        parts += ["The project's plan:", plans.brief(project_id) or "no plan yet.", ""]
    parts += ["Approved notes for this project:"] + ([f"- {x[:200]}" for x in approved] or ["none."]) + [""]
    parts += ["Unseen inbox items:"] + (inbox or ["none."]) + [""]
    parts += ["Running now, in the projects you may act in:"] + (live_state(now) or ["nothing is running."]) + [""]
    parts += ["Recent tasks in this project (newest first):"] + (_recent_tasks(project_id) or ["none."])
    return "\n".join(parts)


def parse_reply(raw: str) -> tuple[str, dict[str, Any] | None]:
    """The reply text and the action the model asked for (None when it asked for none). A reply that is not the JSON object is kept as text."""
    text = (raw or "").strip()
    body = text
    if body.startswith("```"):  # a fenced block around the JSON
        body = body.strip("`").strip()
        if body[:4].lower() == "json":
            body = body[4:].strip()
    start = body.find("{")
    if start < 0:
        return text, None
    try:  # the first JSON object; anything the model wrote after it is ignored
        data, _end = json.JSONDecoder().raw_decode(body[start:])
    except ValueError:
        return text, None
    if not isinstance(data, dict) or "reply" not in data:
        return text, None
    reply = str(data.get("reply") or "").strip()
    act = data.get("action")
    if not isinstance(act, dict) or act.get("name") not in ACTIONS:
        return reply, None
    name = act["name"]
    args = act.get("args") if isinstance(act.get("args"), dict) else {}
    return reply, {"name": name, "args": _clean_args(name, args)}


def _clean_args(name: str, args: dict[str, Any]) -> dict[str, str]:
    return {k: str(args.get(k, "") or "").strip()[: ARG_LIMITS.get(k, 300)] for k in ACTIONS[name]["args"]}


# ---- running an action -----------------------------------------------------------------------------------------------------------


def _connect(args: dict[str, str]) -> dict[str, Any]:
    """Connects one community connector: adds it if it is not in the MCP list yet, then tries it. The text says what happened."""
    from biomni_ui.skills import community_connectors

    entry = (args.get("entry_id") or "").strip()
    if not entry:
        raise ValueError("Say which connector to connect.")
    found = _catalog_entry(entry)  # a name or an id; the catalog id is what the MCP list uses
    if found is not None:
        entry = found["id"]
    try:
        community_connectors.add(entry)
    except KeyError as e:
        raise ValueError("That connector is not in the catalog.") from e
    except ValueError:  # already in the MCP list: connect it again
        pass
    res = community_connectors.connect(entry)
    if res["connected"]:
        text = f"已连接「{entry}」，它提供 {res.get('tools', 0)} 个工具。"
    elif res["needs_key"]:
        text = f"「{entry}」需要密钥。请到「资料库 → 远程服务器」里输入一次。"
    else:
        text = f"没有连上「{entry}」：{res.get('error') or '未知原因'}"
    return {"text": text, "link": "/skills", "task": None}


def run_action(name: str, args: dict[str, str], project_id: str, llm: Any, by: str = "user", now: float | None = None,
               conversation_id: str | None = None) -> dict[str, Any]:
    """Runs one action for the project. Returns {"text": what the chat says, "link": where to open it, or None}. `by` is "user" for a command the
    researcher gave, "agent" for one the agent suggested: a note the agent suggests is only proposed."""
    now = time.time() if now is None else now
    if name not in ACTIONS:
        raise ValueError("That action is not offered.")
    if name == "task":
        return _start_task(args, project_id, conversation_id)
    if name == "nudge":
        return _nudge(args, project_id)
    if name == "restart":
        return _restart(args, project_id)
    if name == "connect":  # P1-5: one catalog connector: add it if needed, then try it (the same steps as the one-click button)
        return _connect(args)
    if name == "mcp_write":  # P3-2: a change in a connected app that the researcher said yes to
        return _run_mcp_write(args)
    if name == "classify":  # P8: the papers the researcher said yes to file go into the collection
        return _run_classify(args)
    if name in ("screen", "media", "desktop"):  # senses.py: one look or one step on this computer, after the researcher's yes
        from biomni_ui.agent import senses

        if name == "screen":
            said = senses.look_screen(args.get("question", ""))
        elif name == "media":
            said = senses.describe_media(args.get("path", ""), args.get("question", ""))
        else:
            said = senses.desktop(args.get("kind", ""), args.get("value", ""))
        return {"text": said, "link": None, "task": None}
    if name == "draft":  # a draft the researcher said yes to: saved to the drafts folder, never sent
        return _save_draft(args, project_id)
    if name == "handoff":
        return _run_handoff(args, project_id, conversation_id)
    if project_id == "quick" and name not in TASK_ACTIONS:
        raise ValueError("Quick tasks belong to no project. Open a project to use this.")
    with live.track("command", ACTIONS[name]["label"], project_id):  # listed in the activity while it runs
        return {"text": _do_action(name, args, project_id, llm, by, now), "link": None}


def _save_draft(args: dict[str, str], project_id: str) -> dict[str, Any]:
    """The draft the researcher said yes to, written as a Markdown file in the drafts folder of the app's data (one folder per project).
    Nothing is sent anywhere; the file is the researcher's to open, edit and send themselves."""
    from biomni_ui.core import paths

    title = (args.get("title") or "").strip()
    body = (args.get("body") or "").strip()
    if not body:
        raise ValueError("The draft has no text.")
    slug = re.sub(r"[^\w一-鿿-]+", "-", title or "draft").strip("-")[:40] or "draft"
    folder = paths.data_dir() / "drafts" / (project_id or "quick")
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M")
    path = folder / f"{stamp}-{slug}.md"
    n = 2
    while path.exists():
        path = folder / f"{stamp}-{slug}-{n}.md"
        n += 1
    path.write_text((f"# {title}\n\n" if title else "") + body + "\n", encoding="utf-8")
    return {"text": f"Saved the draft: {path}", "link": None, "task": None}


def _run_handoff(args: dict[str, str], project_id: str, conversation_id: str | None = None) -> dict[str, Any]:
    """Execute a confirmed handoff between the proactive agent and the workspace or draft queue."""
    from biomni_ui.agent import session_bridge

    target = (args.get("target") or "workspace").strip()
    prompt = (args.get("prompt") or "").strip()
    payload = session_bridge.build_handoff_payload(
        prompt=prompt,
        target=target,
        project_id=None if project_id == "quick" else project_id,
        requires_approval=(target == "draft_propose"),
    )
    if payload["target"] == "draft_propose":
        out = _save_draft({"title": "Handoff draft", "body": payload["prompt"]}, project_id)
        return {**out, "handoff": payload}
    if TASK_STARTER is not None:
        started = TASK_STARTER(payload["prompt"], project_id, conversation_id) if conversation_id else TASK_STARTER(payload["prompt"], project_id)
        return {
            "text": "Handed off to workspace task.",
            "link": f"/?open={started['conversation_id']}",
            "task": {"id": started["id"], "conversation_id": started["conversation_id"], "state": "running"},
            "handoff": payload,
        }
    return {"text": f"Workspace handoff queued: {payload['prompt'][:200]}", "link": "/", "task": None, "handoff": payload}


def _start_task(args: dict[str, str], project_id: str, conversation_id: str | None = None) -> dict[str, Any]:
    """Starts the task in the project, in a new session, through the same path the page uses. The task runs beside the researcher's own
    tasks (the workers run several at once); when the app runs one task at a time and another is running, the start is refused and says so."""
    prompt = args.get("prompt", "")
    if not prompt:
        raise ValueError("Say what the task should do.")
    if TASK_STARTER is None:
        raise RuntimeError("Tasks cannot be started from here yet.")
    # in the thread's own conversation when it has one, so that a follow-up in the same thread carries on from this task
    started = TASK_STARTER(prompt, project_id, conversation_id) if conversation_id else TASK_STARTER(prompt, project_id)
    return {"text": "Started a task.", "link": f"/?open={started['conversation_id']}",
            "task": {"id": started["id"], "conversation_id": started["conversation_id"], "state": "running"}}


# ---- the project's plan (store/plans.py): read it, change one item, add one ----------------------------------------------------------

PLAN_STATUSES = ("todo", "doing", "done", "blocked")


def _plan_flat(project_id: str) -> list[dict[str, Any]]:
    """Every item of the plan, each before its parts."""
    from biomni_ui.store import plans

    out: list[dict[str, Any]] = []
    pending = list(plans.plan(project_id)["items"])
    while pending:
        node = pending.pop(0)
        out.append(node)
        pending[0:0] = node["children"]
    return out


def _plan_item(project_id: str, ref: str) -> dict[str, Any]:
    """The one item the researcher named: its id, or a part of its title. Refused when none, or more than one, match."""
    ref = (ref or "").strip().lower()
    if not ref:
        raise ValueError("Say which item of the plan it is.")
    items = _plan_flat(project_id)
    hits = [i for i in items if i["id"] == ref] or [i for i in items if ref in i["title"].lower()]
    if not hits:
        raise ValueError(f'No item of the plan matches "{ref}".')
    if len(hits) > 1:
        raise ValueError("More than one item matches: " + "; ".join(i["title"] for i in hits[:5]) + ". Say which one.")
    return hits[0]


def _plan_action(name: str, args: dict[str, str], project_id: str) -> str:
    from biomni_ui.store import plans

    if name == "plan":
        return plans.brief(project_id) or "This project has no plan yet. Goals are added in its Project management section."
    if name == "plan_update":
        item = _plan_item(project_id, args.get("item", ""))
        changes: dict[str, Any] = {}
        if args.get("status"):
            if args["status"].lower() not in PLAN_STATUSES:
                raise ValueError("The status is one of: " + ", ".join(PLAN_STATUSES) + ".")
            changes["status"] = args["status"].lower()
        if args.get("progress"):
            try:
                changes["progress"] = int(args["progress"])
            except ValueError as e:
                raise ValueError("The progress is a whole number from 0 to 100.") from e
        if not changes:
            raise ValueError("Say what changes: a status, or a progress.")
        plans.update_item(project_id, item["id"], **changes)
        after = next(i for i in _plan_flat(project_id) if i["id"] == item["id"])
        return f'Updated "{item["title"]}": {after["status"]}, {after["effective"]}% done.'
    # plan_add
    title = args.get("title", "")
    if not title:
        raise ValueError("Say what the milestone or task is.")
    kind = (args.get("kind") or "task").lower()
    parent = _plan_item(project_id, args["parent"])["id"] if args.get("parent") else ""
    plans.add_item(project_id, kind, title, parent_id=parent, due=args.get("due", ""))
    return f'Added the {kind} "{title}" to the plan.'


def _do_action(name: str, args: dict[str, str], project_id: str, llm: Any, by: str, now: float) -> str:
    from biomni_ui.agent import idle

    if name in ("plan", "plan_update", "plan_add"):
        return _plan_action(name, args, project_id)
    if name == "files":
        r = idle.file_index(project_id, now)
        return r.get("text") or "The file index is not available here."
    if name == "progress":
        return idle.progress_text(idle.project_stats(project_id, now))
    if name == "reading":
        if llm is None:
            raise RuntimeError("No model is connected. Connect one in Settings → Models.")
        r = idle.reading_plan(llm, project_id, now)
        if r["status"] == "done":
            return r["text"]
        return {"nothing to read": "There are no saved papers to read in this project.", "no model connected": "No model is connected."}.get(
            r.get("reason", ""), f"The reading plan did not run ({r.get('reason', r['status'])}).")
    if name == "lessons":
        if llm is None:
            raise RuntimeError("No model is connected. Connect one in Settings → Models.")
        r = idle.project_experience(llm, project_id, now)
        if r["status"] != "done":
            return f"No lessons yet ({r.get('reason', r['status'])})."
        if not r["lessons"]:
            return "The recent work gives no lesson worth keeping."
        return r["text"] + "\n\nThey wait in the memory for your approval."
    if name == "note":
        text = args.get("text", "")
        if not text:
            raise ValueError("Say what the note should say.")
        if by == "user":
            notes.add(text, project_id, status=notes.APPROVED, category="General", source="you")
            return "Noted in this project's memory."
        notes.add(text, project_id, status=notes.PROPOSED, category="General", source="agent")
        return "Proposed to this project's memory. It waits for your approval."
    # digest
    query = args.get("query", "")
    if not query:
        raise ValueError("Say which papers to search for.")
    r = idle.digest(project_id, query, now)
    if r["status"] == "done":
        return f"Searched Europe PMC for “{query}”: {r['found']} found, {r['new']} new. The new ones are in the inbox."
    return f"The search did not run ({r.get('reason', r['status'])})."


def _ask(llm: Any, system: str, history: list[dict[str, Any]], text: str) -> str:
    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

    msgs: list[Any] = [SystemMessage(content=system)]
    for m in history[-HISTORY:]:
        msgs.append(HumanMessage(content=m["text"]) if m["role"] == "user" else AIMessage(content=m["text"]))
    msgs.append(HumanMessage(content=text))
    out = llm.invoke(msgs)
    return out.content if isinstance(out.content, str) else str(out.content)


# P1-2: a short discussion run in the chat. Every speech is written into the thread as it is made, so the researcher watches it happen.
DISCUSS_MAX_SPEECHES = 6
DISCUSS_DEFAULT_ROLES = ["方法学", "证据", "风险与转化"]


def discuss(topic: str, roles: list[str] | None, rounds: int, thread_id: str, llm: Any, now: float | None = None) -> str:
    """Runs the discussion: each role speaks in turn for `rounds` rounds, then a summary. Returns the summary for the agent's answer."""
    now = time.time() if now is None else now
    topic = (topic or "").strip()
    if not topic:
        raise ValueError("Say what the discussion is about.")
    names = [str(r).strip() for r in (roles or DISCUSS_DEFAULT_ROLES) if str(r).strip()]
    if not 2 <= len(names) <= 3:
        raise ValueError("A discussion has two or three roles.")
    if not 1 <= int(rounds) <= 3:
        raise ValueError("A discussion has one to three rounds.")
    if len(names) * int(rounds) > DISCUSS_MAX_SPEECHES:
        raise ValueError(f"A discussion has at most {DISCUSS_MAX_SPEECHES} speeches.")
    if llm is None:
        raise RuntimeError("No model is connected. Connect one in Settings → Models.")
    said: list[tuple[str, str]] = []
    for turn in range(int(rounds) * len(names)):
        role = names[turn % len(names)]
        so_far = "\n".join(f"{who}: {what}" for who, what in said[-6:]) or "(none yet)"
        system = (f"You are the {role} member of a short expert discussion on: {topic}. Speak in the language of the topic's question, in at most "
                  "four sentences. Build on what was said before, and name one disagreement or one open point.")
        speech = _ask(llm, system, [], f"Discussion so far:\n{so_far}\n\nYour turn, as {role}.").strip()
        said.append((role, speech))
        _append(thread_id, "assistant", f"【{role}】{speech}", {"action": None, "status": "none", "result": "", "speaker": role}, time.time())
    transcript = "\n".join(f"{who}: {what}" for who, what in said)
    summary = _ask(llm, "Summarise a discussion in at most three short bullets: the consensus, the disagreements, and the open points.", [],
                   transcript).strip()
    _append(thread_id, "assistant", f"【汇总】{summary}", {"action": None, "status": "none", "result": "", "speaker": "汇总"}, time.time())
    return f"Discussion finished: {len(said)} speeches are in the chat. Summary: {summary}"


def _waiting_text(name: str, args: dict[str, str]) -> str:
    """What the chat says before an action that waits for the researcher's yes."""
    if name == "digest":
        return f"This sends the words “{args.get('query', '')}” outside this computer, to Europe PMC. Confirm to run it."
    if name == "task":
        return f"This starts a task in this project: “{args.get('prompt', '')}”. It uses the model and may run code. Confirm to start it."
    if name == "restart":
        return "This cancels the stuck task and starts the same question again in a new session. Its earlier steps stay in the old session. Confirm to restart it."
    return "Confirm to run it."


def _waiting_action_message(thread: dict[str, Any]) -> dict[str, Any] | None:
    """The newest action the agent proposed in this thread, when it is still waiting for the researcher or failed and can be tried again.
    None when that action already ran or was cancelled, or when no action was proposed."""
    for m in reversed(messages(thread["id"], limit=20)):
        meta = m.get("meta") or {}
        if m.get("role") != "assistant" or not meta.get("action"):
            continue
        return m if meta.get("status") in ("pending", "failed") else None
    return None


def chat(llm: Any, project_id: str, text: str, thread_id: str | None = None, now: float | None = None, focus: str | None = None,
         wait: bool = False, shown: str | None = None, attachments: list[dict[str, str]] | None = None) -> dict[str, Any]:
    """One turn: the researcher's message and the main agent's reply (see orchestrator.py). The message is in the chat when this returns, and
    the reply is being written in the background; with `wait` this returns when the reply is complete (a phone, the voice bridge). `focus` is
    the project the researcher is working in: the default for the tasks and the plan the agent touches; the thread itself is `project_id`'s.
    An action the agent suggests runs at once when its permission is auto, waits for a yes when it is ask, and is not offered when it is off."""
    from biomni_ui.agent import idle

    now = time.time() if now is None else now
    text = (text or "").strip()
    if not text:
        raise ValueError("Write a message first.")
    if len(text) > MAX_TEXT:
        raise ValueError(f"A message is at most {MAX_TEXT} characters.")
    _project_name(project_id)
    hit = _parse_command(text)
    if hit is not None:  # a command written with its prefix: it runs as the button would, with no model call
        name, args = hit
        return command(llm, project_id, name, args, thread_id, now, shown=text, focus=focus)
    thread = _thread_for(project_id, thread_id)
    if thread is not None and text.lower() in CONFIRM_WORDS:
        waiting = _waiting_action_message(thread)
        if waiting is not None:  # "yes" to a proposed action: that action runs (or runs again), as its button would run it
            if waiting["meta"]["status"] == "pending":
                return confirm(waiting["id"], llm, now)
            act = waiting["meta"]["action"]
            out = command(llm, project_id, act["name"], act.get("args") or {}, thread["id"], now, shown=text, focus=act.get("project") or focus)
            last = out["messages"][-1]
            if last["meta"].get("status") == "pending":
                return confirm(last["id"], llm, now)
            return out
    if AGENT_STARTER is not None:
        # The main agent decides what each message needs (orchestrator.py): a short answer it gives itself, long or important work it dispatches
        # as tasks of their own, several side by side. A greeting or a thanks is answered at once, in one short model call, with no task.
        if llm is None:  # no model: the full agent answers, as a task of the project (see _agent_turn)
            return _agent_turn(project_id, text, thread, now)
        if _is_small_talk(text):
            thread, answered = _direct_turn(llm, project_id, text, thread, now)  # the model's first words go into the chat as they come
            if answered is not None:
                return answered
        from biomni_ui.agent import orchestrator

        aim = orchestrator.target(llm)
        if aim is None:  # a model that cannot run the loop: the full agent answers, as a task of the project
            return _agent_turn(project_id, text, thread, now)
        return orchestrator.begin(llm, aim, project_id, focus or project_id, text, thread, now, wait=wait, shown=shown, attachments=attachments)
    if llm is None:
        raise RuntimeError("No model is connected. Connect one in Settings → Models.")
    history = messages(thread["id"], limit=HISTORY) if thread else []
    try:
        raw = _ask(llm, SYSTEM + "\n\n" + ACTION_RULES + "\n\n" + context_for(project_id, now), history, text)
    except Exception as e:  # nothing is stored for a failed turn, not even an empty thread; the researcher can send it again
        raise RuntimeError(f"The agent could not answer: {type(e).__name__}") from e
    reply, action = parse_reply(raw)
    meta: dict[str, Any] = {"action": None, "status": "none", "result": ""}
    auto = False
    if action is not None:
        blocked = _blocked_reason(action["name"], project_id)
        label = ACTIONS[action["name"]]["label"]
        if blocked:  # the settings do not allow it: the reply says so, and nothing is offered
            reply = f"{reply}\n\n{blocked}".strip()
        else:
            auto = _level(action["name"]) == "auto"
            meta = {"action": {**action, "label": label, "by": "agent"}, "status": "pending", "result": ""}
            reply = reply or ("Doing it now." if auto else "I can do this for you. Confirm to run it.")
    if thread is None:  # the thread is made only once there is an answer to keep in it
        thread = new_thread(project_id, now)
    _append(thread["id"], "user", text, {}, now)
    mid = _append(thread["id"], "assistant", reply, meta, now + 0.001)
    thread = _touch(thread, text, now)
    idle._log("assistant", project_id, "replied", now)  # recorded in the activity log; not part of the background budget
    if auto:  # auto: the action runs now, and its result is written into the same message
        return confirm(mid, llm, now)
    return _thread_view(project_id, thread)


def command(llm: Any, project_id: str, name: str, args: dict[str, Any] | None = None, thread_id: str | None = None, now: float | None = None,
            shown: str | None = None, focus: str | None = None) -> dict[str, Any]:
    """A command the researcher gave (a button, or a sentence with its prefix). It runs at once when its permission is auto; when it is ask it
    waits for a yes; when it is off, or outside the scope, the chat says why. It acts on `focus` (the project the researcher is working in),
    and its result is written into the thread of `project_id`. A task it starts is a session of its own."""
    from biomni_ui.agent import idle

    now = time.time() if now is None else now
    if name not in ACTIONS:
        raise ValueError("That action is not offered.")
    target = focus or project_id
    _project_name(project_id)
    _project_name(target)
    clean = _clean_args(name, args or {})
    thread = _thread_for(project_id, thread_id) or new_thread(project_id, now)
    label = ACTIONS[name]["label"]
    _append(thread["id"], "user", shown or label, {}, now)  # what the researcher wrote, or the name of the button they pressed
    blocked = _blocked_reason(name, target)
    by_user = {"name": name, "args": clean, "label": label, "by": "user", "project": target}
    if blocked:
        _append(thread["id"], "assistant", blocked, {"action": by_user, "status": "failed", "result": blocked}, now + 0.001)
    elif _level(name) == "ask":
        _append(thread["id"], "assistant", _waiting_text(name, clean), {"action": by_user, "status": "pending", "result": ""}, now + 0.001)
    else:
        try:
            out = run_action(name, clean, target, llm, by="user", now=now, conversation_id=None)  # a task is a session of its own
            meta = {"action": by_user, "status": "done", "result": out["text"], "link": out["link"], "task": out.get("task")}
            text = out["text"]
        except (ValueError, RuntimeError) as e:
            text = str(e)
            meta = {"action": by_user, "status": "failed", "result": text}
        _append(thread["id"], "assistant", text, meta, now + 0.001)
    idle._log("assistant", target, f"command {name}", now)
    thread = _touch(thread, shown or label, now)
    return _thread_view(project_id, thread)


def _pending(message_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """The message holding a pending action, and its thread's project. Raises when it is not waiting any more."""
    db = _db()
    try:
        row = db.execute("SELECT m.*, t.project_id AS project_id, t.id AS thread_id FROM assistant_messages m JOIN assistant_threads t "
                         "ON t.id = m.thread_id WHERE m.id = ?", (message_id,)).fetchone()
    finally:
        db.close()
    if row is None:
        raise ValueError("No such message.")
    msg = _message(row)
    if msg["meta"].get("status") != "pending" or not msg["meta"].get("action"):
        raise ValueError("This action is no longer waiting for an answer.")
    return {**msg, "project_id": row["project_id"], "thread_id": row["thread_id"]}, msg["meta"]


def _link_conversation(thread: dict[str, Any] | None, out: dict[str, Any]) -> None:
    """A thread that has no conversation yet takes the one of the task it started, so the next message in it carries on from that task."""
    task = out.get("task") or {}
    if thread and not thread.get("conversation_id") and task.get("conversation_id"):
        _set_conversation(thread["id"], task["conversation_id"])
        thread["conversation_id"] = task["conversation_id"]


def confirm(message_id: str, llm: Any, now: float | None = None) -> dict[str, Any]:
    """The researcher says yes to a waiting action (or the agent runs an auto action): it runs, and the message keeps what it did."""
    now = time.time() if now is None else now
    msg, meta = _pending(message_id)
    act = meta["action"]
    thread = _thread_for(msg["project_id"], msg["thread_id"])
    target = act.get("project") or msg["project_id"]  # the project the action was meant for (the researcher's current one), not the thread's
    try:
        blocked = _blocked_reason(act["name"], target)  # the settings may have changed since it was offered
        if blocked:
            raise ValueError(blocked)
        out = run_action(act["name"], _clean_args(act["name"], act.get("args") or {}), target, llm, by=act.get("by", "agent"), now=now,
                         conversation_id=None)  # a task is a session of its own
        meta = {**meta, "status": "done", "result": out["text"], "link": out["link"], "task": out.get("task")}
    except (ValueError, RuntimeError) as e:
        meta = {**meta, "status": "failed", "result": str(e)}
    record(msg["thread_id"], "decide", {"message": message_id, "decision": "yes", "action": act["name"], "by": "user"})
    record(msg["thread_id"], "run", {"message": message_id, "action": act["name"], "status": meta["status"], "result": str(meta.get("result", ""))[:600],
                                     "task": (meta.get("task") or {}).get("id", ""), "conversation": (meta.get("task") or {}).get("conversation_id", "")})
    _set_meta(message_id, meta)
    thread = _thread_for(msg["project_id"], msg["thread_id"])
    return _thread_view(msg["project_id"], thread)


def cancel(message_id: str) -> dict[str, Any]:
    msg, meta = _pending(message_id)
    record(msg["thread_id"], "decide", {"message": message_id, "decision": "cancel", "action": meta["action"]["name"], "by": "user"})
    _set_meta(message_id, {**meta, "status": "cancelled"})
    return _thread_view(msg["project_id"], _thread_for(msg["project_id"], msg["thread_id"]))


# ---- stuck and failed tasks: a reminder, then a restart (the researcher decides, unless the settings say the agent may) -----------

QUIET_S = 10 * 60  # seconds without a new step before a running task is treated as stuck (the monitor reports at the same time)
NUDGE_WAIT_S = 10 * 60  # seconds a reminded task has to show a new step before a restart is offered
NUDGE_TEXT = "你已经一段时间没有新进展。如果卡住了，请用一句话说明原因，然后换一种办法继续。"
FAILED_WINDOW_S = 24 * 3600  # a task that ended with an error is offered a restart for this long after it ended
DIAGNOSIS_SYSTEM = """A task of a research assistant has stopped making progress. From its last steps, say in one short sentence the most likely
reason it stopped. Reply in the language of the task. No lists, no headings."""

# The server sets these: steer a running task, cancel one, and the 主动模型 for the one-line diagnosis (see server.py).
TASK_STEER: Any = None
TASK_CANCEL: Any = None
TASK_DRAFT: Any = None  # what a running task is writing right now (its live text), read by the chat while the window is open
LLM_FACTORY: Any = None


def set_task_hooks(steer: Any = None, cancel: Any = None, draft: Any = None) -> None:
    global TASK_STEER, TASK_CANCEL, TASK_DRAFT
    TASK_STEER, TASK_CANCEL, TASK_DRAFT = steer, cancel, draft


def set_llm_factory(fn: Any) -> None:
    global LLM_FACTORY
    LLM_FACTORY = fn


def _intervene_state(task_id: str) -> dict[str, Any]:
    """What has been done for a task: when it was reminded and whether the reminder was sent, the restart offer, and the new task if restarted."""
    from biomni_ui.agent import idle

    raw = idle._meta(f"intervene:{task_id}", "")
    try:
        return json.loads(raw) if raw else {}
    except ValueError:
        return {}


def _save_intervene_state(task_id: str, state: dict[str, Any]) -> None:
    from biomni_ui.agent import idle

    idle._set_meta(f"intervene:{task_id}", json.dumps(state, ensure_ascii=False))


def _task_of(task_id: str) -> dict[str, Any] | None:
    db = _db()
    try:
        row = db.execute("SELECT t.id AS id, t.prompt AS prompt, t.status AS status, t.created AS created, c.id AS conv, c.project_id AS project "
                         "FROM tasks t JOIN conversations c ON c.id = t.conversation_id WHERE t.id = ?", (task_id,)).fetchone()
    finally:
        db.close()
    return dict(row) if row else None


def _diagnose(task: dict[str, Any], now: float) -> str:
    """One sentence on the likely reason the task stopped, from its last steps. The 主动模型 writes it when it is connected and the day's model
    budget allows; otherwise there is no diagnosis, and the offer says so."""
    from biomni_ui.agent import idle

    if LLM_FACTORY is None or idle.settings(now)["budget_left"] <= 0:
        return ""
    try:
        llm = LLM_FACTORY()
    except Exception:
        return ""
    if llm is None:
        return ""
    db = _db()
    try:
        events = db.execute("SELECT body FROM events WHERE task_id = ? ORDER BY seq DESC LIMIT 12", (task["id"],)).fetchall()
    finally:
        db.close()
    steps: list[str] = []
    for r in reversed(events):
        try:
            body = json.loads(r["body"])
        except ValueError:
            continue
        if body.get("type") in ("llm", "reasoning"):
            continue
        label = " ".join(str(body.get("text") or body.get("name") or body.get("tool") or "").split())[:160]
        steps.append(f"{body.get('type')}: {label}")
    material = f"Task: {' '.join(str(task['prompt']).split())[:300]}\nStatus: {task['status']}\nLast steps:\n" + "\n".join(steps[-8:] or ["(none)"])
    try:
        text = str(_ask(llm, DIAGNOSIS_SYSTEM, [], material))
    except Exception:
        return ""
    idle._log("review", task["id"], "diagnosis", now)  # counts against the day's model budget, like the other model calls
    return " ".join(text.split())[:300]


def _propose(task: dict[str, Any], name: str, reason: str, now: float) -> str:
    """A waiting action for the researcher, in the project's current chat: the reason, the diagnosis when there is one, and the question."""
    project = task["project"]
    diagnosis = _diagnose(task, now) if name == "restart" else ""
    question = " ".join(str(task["prompt"]).split())[:120]
    lines = [reason, diagnosis] if diagnosis else [reason]
    if name == "restart":
        lines.append(f"Task: “{question}”. Restart it? It starts the same question again in a new session.")
    text = "\n".join(x for x in lines if x)
    thread = current_thread(project) or new_thread(project, now)
    meta = {"action": {"name": name, "args": {"task_id": task["id"]}, "label": ACTIONS[name]["label"], "by": "agent"}, "status": "pending", "result": ""}
    mid = _append(thread["id"], "assistant", text, meta, now)
    _touch(thread, "", now)
    return mid


def _restart_or_offer(task: dict[str, Any], reason: str, now: float, state: dict[str, Any]) -> list[str]:
    """The restart permission decides: off does nothing; ask offers it in the chat; auto runs it now. Offered or run once per task."""
    level = _level("restart")
    if level == "off":
        return []
    mid = _propose(task, "restart", reason, now)
    state["proposed"] = mid
    _save_intervene_state(task["id"], state)
    if level == "auto":
        confirm(mid, None, now)  # the restart runs now; its result is kept in the same message
        return ["restarted"]
    return ["proposed"]


def intervene(task_id: str, now: float | None = None) -> list[str]:
    """Acts on one task that needs it: a running task that has gone quiet gets a reminder; if it stays quiet after the reminder, a restart is
    offered (or run, when the restart permission is auto). A task that ended with an error gets a restart offer. Each task gets one reminder and
    at most one restart; a task that moves on after its reminder is left alone. Nothing outside the agent's scope is touched. Returns what was done:
    "nudged", "waiting" (the reminder is off: the wait for a restart has started), "proposed", "restarted"."""
    now = time.time() if now is None else now
    task = _task_of(task_id)
    if task is None or not _in_scope(task["project"]):
        return []
    state = _intervene_state(task_id)
    if state.get("restarted_as") or state.get("proposed"):
        return []
    if task["status"] == "running":
        prog = task_progress(task_id, task["created"], now)
        if prog["quiet_s"] < QUIET_S:
            return []
        if not state.get("nudged_at"):
            if _level("nudge") == "auto" and TASK_STEER is not None:
                sent = bool(TASK_STEER(task_id, NUDGE_TEXT))
                state.update(nudged_at=now, nudge_sent=sent)
                _save_intervene_state(task_id, state)
                return ["nudged" if sent else "waiting"]
            state.update(nudged_at=now, nudge_sent=False)  # the reminder is off: the wait for a restart still starts
            _save_intervene_state(task_id, state)
            return ["waiting"]
        if now - float(state["nudged_at"]) < NUDGE_WAIT_S:
            return []
        if float(prog["last_ts"]) > float(state["nudged_at"]):  # it moved on after the reminder: start over if it stops again
            state.pop("nudged_at", None)
            state.pop("nudge_sent", None)
            _save_intervene_state(task_id, state)
            return []
        reason = ("The task has had no new step since the reminder." if state.get("nudge_sent")
                  else "The task has had no new step for a long time.")
        return _restart_or_offer(task, reason, now, state)
    if task["status"] in ("error", "interrupted"):
        if now - float(task["created"] or 0) > FAILED_WINDOW_S:
            return []
        from biomni_ui.agent import follow_through

        if follow_through.takes_care_of(task_id, task["status"]):  # it is carried on in its own session: no restart is offered beside that
            return []
        return _restart_or_offer(task, "The task ended with an error.", now, state)
    return []


def _nudge(args: dict[str, str], project_id: str) -> dict[str, Any]:
    tid = args.get("task_id", "")
    task = _task_of(tid)
    if task is None or task["project"] != project_id:
        raise ValueError("No such task in this project.")
    if TASK_STEER is None:
        raise RuntimeError("A task cannot be reminded from here yet.")
    sent = bool(TASK_STEER(tid, NUDGE_TEXT))
    state = _intervene_state(tid)
    state.update(nudged_at=time.time(), nudge_sent=sent)
    _save_intervene_state(tid, state)
    return {"text": "Sent a reminder to the task." if sent else "The task is not taking messages right now.", "link": None}


def _restart(args: dict[str, str], project_id: str) -> dict[str, Any]:
    """Cancels the stuck task (if it is still running) and starts the same question again in a new session. Once per task."""
    tid = args.get("task_id", "")
    task = _task_of(tid)
    if task is None or task["project"] != project_id:
        raise ValueError("No such task in this project.")
    state = _intervene_state(tid)
    if state.get("restarted_as"):
        raise ValueError("This task was already restarted.")
    if task["status"] in RUNNING_TASK and TASK_CANCEL is not None:
        TASK_CANCEL(tid)
    if TASK_STARTER is None:
        raise RuntimeError("Tasks cannot be started from here yet.")
    started = TASK_STARTER(task["prompt"], project_id)
    state["restarted_as"] = started["id"]
    _save_intervene_state(tid, state)
    return {"text": "Restarted the task.", "link": f"/?open={started['conversation_id']}",
            "task": {"id": started["id"], "conversation_id": started["conversation_id"], "state": "running"}}


# ---- activity: what is active now, and the details of one item -------------------------------------------------------------------


def _intervention(task_id: str) -> dict[str, Any]:
    st = _intervene_state(task_id)
    return {"nudged": bool(st.get("nudged_at")), "nudge_sent": bool(st.get("nudge_sent")), "proposed": bool(st.get("proposed")),
            "restarted_as": st.get("restarted_as")}


def activity(project_id: str, limit: int = 30) -> dict[str, Any]:
    """What is active for a project right now: its tasks that are running or queued, with their progress, and the background jobs and commands
    running for it (or for no project). Finished work is not listed; it is in the chat, the inbox and the memory."""
    _project_name(project_id)
    db = _db()
    try:
        rows = db.execute("SELECT t.id AS id, t.prompt AS prompt, t.status AS status, t.created AS created, c.id AS conv FROM tasks t "
                          "JOIN conversations c ON c.id = t.conversation_id WHERE c.project_id = ? AND t.status IN ('running', 'queued') "
                          "ORDER BY t.created DESC LIMIT ?", (project_id, limit)).fetchall()
    finally:
        db.close()
    now = time.time()
    items: list[dict[str, Any]] = [
        {"id": r["id"], "kind": "task", "title": " ".join(str(r["prompt"]).split())[:90], "state": r["status"], "started": r["created"],
         "running": True, "conversation_id": r["conv"], "progress": task_progress(r["id"], r["created"], now), "intervention": _intervention(r["id"])}
        for r in rows
    ]
    for j in live.running({project_id}):
        items.append({"id": j["id"], "kind": "job", "source": j["kind"], "title": j["title"], "state": "running", "started": j["started"],
                      "running": True, "elapsed": int(now - j["started"])})
    items.sort(key=lambda x: -float(x["started"] or 0))
    items = items[:limit]
    return {"items": items, "running": len(items)}


def activity_detail(project_id: str, kind: str, item_id: str) -> dict[str, Any]:
    """One active item in detail. A task: its prompt, state, its steps so far (counts and the latest), how long since its last step, and its
    answer once it has ended. A job or command: what it is and how long it has run."""
    from biomni_ui.automation import proactive

    _project_name(project_id)
    if kind == "job":
        j = live.get(item_id)
        if j is None or j["subject"] not in (project_id, ""):
            raise ValueError("That job is not running any more.")
        return {"id": item_id, "kind": "job", "source": j["kind"], "title": j["title"], "started": j["started"],
                "elapsed": int(time.time() - j["started"]), "subject": j["subject"]}
    if kind != "task":
        raise ValueError("Unknown kind of item.")
    db = _db()
    try:
        row = db.execute("SELECT t.id AS id, t.prompt AS prompt, t.status AS status, t.created AS created, c.id AS conv, c.project_id AS project_id "
                         "FROM tasks t JOIN conversations c ON c.id = t.conversation_id WHERE t.id = ?", (item_id,)).fetchone()
        if row is None or row["project_id"] != project_id:
            raise ValueError("No such task in this project.")
        events = db.execute("SELECT body FROM events WHERE task_id = ? ORDER BY seq", (item_id,)).fetchall()
    finally:
        db.close()
    counts: Counter = Counter()
    steps: list[dict[str, str]] = []
    for ev in events:
        try:
            body = json.loads(ev["body"])
        except ValueError:
            continue
        typ = str(body.get("type") or "")
        counts[typ] += 1
        if typ in ("tool", "code", "plan", "status", "notice", "done", "cancelled"):
            label = str(body.get("text") or body.get("name") or body.get("tool") or body.get("state") or typ)
            steps.append({"type": typ, "text": " ".join(label.split())[:160]})
    return {"id": item_id, "kind": "task", "title": " ".join(str(row["prompt"]).split())[:200], "state": row["status"],
            "started": row["created"], "conversation_id": row["conv"], "answer": proactive.answer_of(item_id)[:800],
            "counts": {"steps": sum(counts.values()), "tools": counts["tool"] + counts["tools"], "code": counts["code"]},
            "recent": steps[-8:], "progress": task_progress(item_id, row["created"])}
