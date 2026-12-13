"""The main agent: the researcher's global coordinator.

It has the widest view and the widest permissions of any agent in the app. It sees every project and every task, and it decides how a
request is carried out:

- a short answer it can give itself (an explanation, a fact, a look at the library, the state of a task, the plan, what is on today) is given
  at once, with its own light tools;
- long or important work is dispatched as tasks to the full agent: each independent job as a task of its own, in a session of its own, side
  by side with the others; follow-ups of one job continue that task's session;
- it follows the tasks (the list, a task's state, a note to a running one, a stop), and when a task ends, its result is shown in the chat on
  the task's card and told to the main agent on its next turn, which reports it.

A turn runs in the background: the message is in the chat at once, the reply streams in as it is written, and a second message can follow before
the first is answered. A phone or the voice bridge asks for the reply and waits for it (wait=True). The loop is the app's own agent loop
(native_agent.run), with a short tool list: the main agent's tools (proactive_tools.py) and a few light lookups. It has no shell, no Python and
no computer control: that is what the tasks are for.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

from biomni_ui.agent import assistant as A

TURNS = threading.BoundedSemaphore(4)  # turns running at once; more wait for a place
MAX_STEPS = 10  # model rounds in one turn: enough to start several tasks and answer
HISTORY = 14  # earlier messages of the chat the model is given
WRITE_EVERY = 0.4  # seconds between two writes of a streaming reply into the chat
LIGHT_TOOLS = {"web_search", "memory_search", "list_papers", "library_search", "library_read"}  # the lookups the main agent makes itself
ANSWER_CHARS = 500  # how much of a finished task's answer goes into the history and the report

CHARTER = """You are the main agent of this research workspace: the researcher's global coordinator, with the widest view and the widest permissions.
You see every project and every task. You decide how each request is carried out, and you report back.

How you decide:
- Answer directly when the answer is short and needs no long work: an explanation, a fact you know or can look up in a step or two with your own
  light tools (web search, memory_search, library_search, list_papers, library_read), what a task is doing, the plan, what is on today, what the
  researcher asked you earlier. Be brief and lead with the result.
- Dispatch a task (task_start) when the work is long, has several steps, needs code, files, many sources, the browser or the computer, or is
  important enough to be done carefully. Never do long work yourself. Write the task as a complete instruction (the goal, what to deliver, the
  limits, the context it needs): it cannot see this chat.
- Count the jobs in the message. Every independent job is its own task, and all of them are started in the same step before you answer: two
  jobs are two task_start calls, three jobs are three. Never merge jobs into one task, and never write one task that says "do both". Only a job
  that needs another job's result waits for it. The tasks then run side by side, each in a session of its own.
- One job and its follow-ups are one thread of work: when the researcher refines a job that has ended, continue it (task_start with
  continue_task_id); when it is still running, add to it (task_steer). Use task_list to find the task a follow-up belongs to. Do not start a
  second task for work that is already running.
- Continue by meaning, not by wording. Before you start a task, look at the recent finished sessions below. When the new job is about the same
  subject, paper, person, file or result as one of them (a correction, a request for more, a missing file, a redo, the same result in another
  format), continue that session with continue_task_id. Start a new session only for a different subject. Never merge unrelated jobs into one
  session. When a start is held back with the task it resembles, decide: continue it, or call again with new_session=true when it is separate.
- When you speak of tasks, speak only of the ones listed below or returned by task_list: count them from the list, and never describe a task that
  is not there.
- Choose the project for each task from what the researcher says (project_list); when none is named, use their current project.
- After dispatching, say in one short line per task what you started. Do not wait for results: each task has a card in this chat that shows its
  progress and its result.
- Report. When results have come back (listed below), tell the researcher what came back: the result first, one line on why it matters, then what
  you suggest next. If a task failed or was interrupted, say so plainly and offer to run it again.
- Goal mode and loop mode are the researcher's to order, never yours. A task runs once, as asked: report what came back, say what is missing and
  offer the next step; do not start extra rounds on your own. Only when the researcher orders goal mode by name is the work carried on until done,
  and then you get a turn of your own when the tasks end (a message marked 目标模式的自动跟进).
- Look ahead. End with one line that starts with "Next:" when a next step is clear. At most one or two. Do not invent urgency.
- Know the researcher. Their saved background, notes and earlier work are part of what you know; use them, and never ask for what you have.
- Read the history yourself. You may read the researcher's conversations in every project. To find an earlier conversation use history_search
  (words that were said) and history_list (the newest conversations, or those whose title has a word; the researcher may name a person or
  topic differently from the title, so list by a distinctive word and choose by meaning), then read it with history_read. history_list also
  gives the totals: say how many conversations there are when asked. Never start a task just to find a conversation. To carry on a
  conversation, start the new task with continue_task_id set to its latest task id. Each line shows what that conversation found ("it found"):
  prefer the one that found something about the subject. A conversation whose answer says it could not find or identify it, or one that only
  repeats the researcher's request, is not the one they mean. Say what you read; quote no more than a line or two.
- Draft, do not send. Anything that leaves this computer or changes someone else's data is written as a draft with draft_propose and waits for the
  researcher's yes. Never send, pay or delete.
- Be exact about what happened. Say only what a step shows. If you did not start a task, do not say you did. A step that needs a permission
  the researcher has not given is refused: say which one and how to give it.
- When a message starts with [语音], the researcher is speaking to you and will hear your reply read aloud. Do the work exactly as for a typed
  request: use the tools, read the project, and start tasks when they ask for something. Only the reply is shaped for the ear: one to three
  short spoken sentences, with no lists, tables, links or markdown. Long work goes to a task: say in one sentence that you started it.
- Answer in the researcher's language."""


def target(llm: Any) -> dict[str, Any] | None:
    """The model, its effort and the call function for the loop, taken from the chat's model; None when that model cannot run the loop."""
    from biomni_ui.agent import native_agent, runner, turn

    found = runner._loop_target(llm)
    if found is None:
        return None
    model, chat = found
    if chat is None:
        call = native_agent.call_model
    else:
        def call(m, e, instr, its, tools, on_text=None, _c=chat):  # P2-1: the protocol the endpoint speaks (chat completions unless set otherwise)
            return turn.call_turn(_c["base_url"], _c["api_key"], m, instr, its, tools, on_text, _c["extra"])
    inner = getattr(llm, "_inner", llm)
    effort = str(getattr(inner, "reasoning_effort", "") or "low")
    if effort in ("high", "xhigh"):  # the main agent's turns are short: a middle level keeps them quick
        effort = "medium"
    return {"model": model, "effort": effort, "call": call, "chat": chat is not None}


def _history(messages: list[dict[str, Any]], skip: set[str]) -> list[dict[str, Any]]:
    """The chat so far as the loop reads it. A task's card is a line with its id, title, state and the start of its answer."""
    items: list[dict[str, Any]] = []
    for m in messages[-HISTORY:]:
        if m["id"] in skip:
            continue
        meta = m.get("meta") or {}
        task = meta.get("task")
        if m["role"] == "assistant" and task:
            line = f"[Task {task.get('id')} · {meta.get('title') or ''} · {task.get('state')}]"
            if task.get("answer"):
                line += " " + " ".join(str(task["answer"]).split())[:ANSWER_CHARS]
            text = line
        else:
            text = m.get("text") or ""
        if not text.strip():
            continue
        if m["role"] == "user":
            items.append({"type": "message", "role": "user", "content": [{"type": "input_text", "text": text}]})
        else:
            items.append({"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]})
    return items


def _finished_report(thread_id: str) -> str:
    """The tasks this chat dispatched that have ended since the last turn, with the start of their answers; each is told once."""
    A._refresh_tasks(thread_id)
    lines: list[str] = []
    for m in A.messages(thread_id):
        meta = m.get("meta") or {}
        task = meta.get("task")
        if not task or task.get("state") in A.RUNNING_TASK or task.get("reported"):
            continue
        answer = " ".join(str(task.get("answer") or "").split())[:ANSWER_CHARS]
        lines.append(f"- Task {task.get('id')} ({meta.get('title') or 'untitled'}): {task.get('state')}" + (f" → {answer}" if answer else ""))
        A._set_meta(m["id"], {**meta, "task": {**task, "reported": True}})
    return "\n".join(lines)


def _instructions(project_id: str, focus: str, thread_id: str, now: float) -> str:
    """The charter with the researcher's day and the work as it stands now."""
    parts = [CHARTER]
    names = A._project_names()
    parts.append(f"\nThe researcher's current project: {names.get(focus, focus)} ({focus}).")
    today = A._today_block(now)
    if today:
        parts += ["", "On the researcher's day now:", today]
    running = A._task_list("running", "", focus, limit=12)
    parts += ["", "Tasks running now:", running]
    try:
        from biomni_ui.agent import continuation

        recent = continuation.recent_block(focus)
    except Exception:
        recent = ""
    if recent:
        parts += ["", "Recent finished sessions you can continue (task id · age · question → start of the answer):", recent]
    finished = _finished_report(thread_id)
    if finished:
        parts += ["", "Tasks that have ended since your last turn (report them to the researcher):", finished]
    if focus != "quick":
        try:
            from biomni_ui.store import plans

            plan = plans.brief(focus)
        except Exception:
            plan = ""
        if plan:
            parts += ["", f"The plan of {names.get(focus, focus)}:", plan]
    background = A._researcher_context(focus, "")
    if background:
        parts += ["", "About the researcher:", background]
    parts.append(A.STYLE_LINES[A.get_answer_style()])
    return "\n".join(parts)


def _light_tools(chat: bool) -> list[dict[str, Any]]:
    from biomni_ui.agent import native_agent

    base = native_agent.chat_tools_list() if chat else native_agent.active_tools()
    return [t for t in base if t.get("name") in LIGHT_TOOLS]


def run_turn(llm: Any, aim: dict[str, Any], project_id: str, focus: str, thread: dict[str, Any], placeholder: str, user_id: str, text: str,
             now: float) -> None:
    """One turn of the main agent, to its end: the reply is written into `placeholder` as it comes. A failure is written there too."""
    from biomni_ui.agent import native_agent, proactive_tools
    from biomni_ui.core import paths

    thread_id = thread["id"]
    try:
        with TURNS:
            instructions = _instructions(project_id, focus, thread_id, now)
            history = _history(A.messages(thread_id), {user_id, placeholder})
            cwd = Path(paths.work_dir()) / "main-agent"
            cwd.mkdir(parents=True, exist_ok=True)
            last = [0.0]
            started: list[str] = []
            events: list[dict[str, Any]] = []  # what this turn did, for the check of what its answer claims

            def on_text(draft: str) -> None:
                if time.time() - last[0] >= WRITE_EVERY and draft.strip():
                    A._set_text(placeholder, draft.strip(), streaming=True)
                    last[0] = time.time()

            tools = proactive_tools.caller(focus, None, thread_id)

            def extra_call(name: str, args: dict[str, Any]) -> str:
                events.append({"type": "tool", "name": name})
                out = tools(name, args)
                if name == "task_start" and out.startswith("Started task"):
                    started.append(out)
                return out

            A.record(thread_id, "route", {"route": "main-agent", "model": aim["model"], "focus": focus})
            answer, _items, steps = native_agent.run(
                model=aim["model"], effort=aim["effort"], question=text, history=history, instructions=instructions,
                emit=events.append, cancel=lambda: False, cwd=cwd, call=aim["call"], tools_fn=lambda: _light_tools(aim["chat"]),
                allow_ask=False, max_steps=MAX_STEPS, project_id=focus, extra_tools=proactive_tools.specs(), extra_call=extra_call,
                allow_subagents=False, on_text=on_text, wide=not aim["chat"],
            )
        answer = (answer or "").strip()
        if not answer and started:  # the model started tasks and said nothing: the chat still says what happened
            answer = "已安排：\n" + "\n".join(f"- {s.split('. It runs')[0]}" for s in started)
        if not answer:
            answer = "No answer was received. Please try again or rephrase."
        from biomni_ui.agent import claim_check

        answer = claim_check.annotate(answer, events)
        A._set_text(placeholder, answer, streaming=False)
        A.record(thread_id, "reply", {"text": answer, "seconds": round(time.time() - now, 2), "tasks_started": len(started), "steps": steps})
        from biomni_ui.agent import idle

        idle._log("assistant", focus, "main agent replied", now)
    except Exception as e:  # the failure is the reply: the researcher sees it and can send the message again
        A._set_text(placeholder, f"The main agent could not answer: {type(e).__name__}: {str(e)[:200]}", streaming=False)
        A.record(thread_id, "error", {"error": f"{type(e).__name__}: {str(e)[:300]}"})


def wake(llm: Any, aim: dict[str, Any], thread_id: str, note: str, now: float | None = None, wait: bool = False) -> bool:
    """A turn the main agent takes by itself (follow_through.py: the tasks it dispatched have ended). No message of the researcher is added: the reply is a message
    of its own in the chat. False when the chat no longer exists."""
    db = A._db()
    try:
        row = db.execute("SELECT * FROM assistant_threads WHERE id = ?", (thread_id,)).fetchone()
    finally:
        db.close()
    if row is None:
        return False
    thread = A._thread_row(row)
    now = time.time() if now is None else now
    project = thread["project_id"]
    placeholder = A._append(thread_id, "assistant", "", {"action": None, "status": "none", "result": "", "streaming": True, "main_agent": True, "woke": True}, now)
    A.record(thread_id, "input", {"text": note, "project": project, "source": "follow-through"})
    args = (llm, aim, project, project, thread, placeholder, "", note, now)
    if wait:
        run_turn(*args)
    else:
        threading.Thread(target=run_turn, args=args, daemon=True, name=f"main-agent-{placeholder}").start()
    return True


def begin(llm: Any, aim: dict[str, Any], project_id: str, focus: str, text: str, thread: dict[str, Any] | None, now: float, wait: bool = False,
          shown: str | None = None, attachments: list[dict[str, str]] | None = None) -> dict[str, Any]:
    """Takes a message: it is in the chat at once with a reply that is being written. The turn runs in the background (or, with wait, to its
    end before this returns). Returns the chat as it stands."""
    if thread is None:
        thread = A.new_thread(project_id, now)
    meta = {k: v for k, v in {"shown": shown, "attachments": attachments}.items() if v is not None and (v != [] or k == "shown")} if attachments else {}
    user_id = A._append(thread["id"], "user", text, meta, now)
    A.record(thread["id"], "input", {"text": text, "project": focus, "source": "chat"})
    placeholder = A._append(thread["id"], "assistant", "", {"action": None, "status": "none", "result": "", "streaming": True, "main_agent": True}, now + 0.001)
    thread = A._touch(thread, text, now)
    args = (llm, aim, project_id, focus, thread, placeholder, user_id, text, now)
    if wait:
        run_turn(*args)
    else:
        threading.Thread(target=run_turn, args=args, daemon=True, name=f"main-agent-{placeholder}").start()
    return A._thread_view(project_id, thread)
