"""Goal mode in the proactive agent's chat: the work the researcher ordered in goal mode is kept going until it is done.

Goal mode is the researcher's to order, never the app's to assume: it applies only to the tasks dispatched for a message that asks for it by name ("目标模式：…",
"用目标模式…", "/goal …", "use goal mode"; see `ordered`). Every other task runs once, as asked, and nothing is started by itself after it.

When a task ordered in goal mode ends:

- stopped by a restart, or failed for a passing reason (the connection, the model service, a worker process): it is carried on in its own session ("continue"), at most
  RETRIES times;
- finished: the helper model judges the answer against what the task was asked to do; when something is missing, a follow-up task in the same session does what is
  left, at most ROUNDS rounds in all;
- when none of the chat's tasks is running any more, the main agent takes a turn of its own: it reports what came back and starts the next step that was waiting for
  those results. At most WAKES such turns follow one message of the researcher.

Nothing here widens what a task may do: the follow-ups run as the first task did (a step that sends, publishes, pays or deletes is still refused or asked), and a task
the researcher stopped is left stopped. Each model call counts against the day's budget.
"""

from __future__ import annotations

import re
import threading
import time
from typing import Any, Callable

ROUNDS = 3  # runs of one dispatched piece of work: the first and the follow-ups that finish it
RETRIES = 2  # times a run that a passing fault ended is carried on
WAKES = 3  # turns the main agent takes by itself after one message of the researcher
RETRY_AFTER = 45.0  # seconds before a failed run is carried on (a service that is briefly unavailable is not asked again at once)
RECENT = 6 * 3600  # a task that ended longer ago than this is left as it is (the app was closed for a long time: the researcher decides)
STARTUP_WAIT = 90.0  # seconds after a start before the tasks a restart cut short are carried on
PASSING = re.compile(r"timeout|timed out|connect|connection|network|remoteprotocol|temporar|unavailable|overload|rate.?limit|\b429\b|\b50[0234]\b|"
                     r"worker process|reset by peer|stalled|did not answer|超时|网络|连接", re.IGNORECASE)
# An order for goal mode: the message begins with it ("/goal …", "目标模式：…") or says to use it. Talking about the mode ("你启动了goal模式", "什么是目标模式") is not one.
_ORDER = re.compile(r"^\s*(?:\[语音\]\s*)?(?:/goal\b|(?:目标|goal)\s*模式(?!\s*(?:是|有|怎|吗|么|\?|？)))"
                    r"|(?:请用|用|使用|开启|启用|打开|进入|启动|切换到|切到|按照|按)\s*(?:目标|goal)\s*模式"
                    r"|\b(?:use|start|enable|turn on|switch to|in)\s+goal\s+mode\b", re.IGNORECASE)
_NOT = re.compile(r"(?:不要|不用|不需要|无需|不必|别|勿|取消|关闭|关掉|停止|没让你|不是要|don'?t|do not|not|stop|without)\s*(?:再|要|去|给我|帮我)?\s*$", re.IGNORECASE)


def ordered(message: str) -> bool:
    """Whether the researcher's message orders goal mode: it names the mode as something to do now, and does not refuse it."""
    text = str(message or "")
    return any(not _NOT.search(text[: m.start()]) for m in _ORDER.finditer(text))


def ordered_in(thread_id: str) -> bool:
    """Whether the researcher's latest message in this chat orders goal mode: the tasks dispatched for it are the ones kept going."""
    from biomni_ui.agent import assistant

    last = next((m for m in reversed(assistant.messages(thread_id)) if m["role"] == "user"), None)
    return bool(last) and ordered(last["text"])

# Set by the server: START(prompt, project_id, conversation_id) -> {"id", "conversation_id"}; JUDGE(goal, answer) -> {"met", "missing"} or {};
# WAKE(thread_id, note) runs a turn of the main agent by itself; LATER(seconds, fn) runs fn after a while.
START: Callable[[str, str, str], dict[str, Any]] | None = None
JUDGE: Callable[[str, str], dict[str, Any]] | None = None
WAKE: Callable[[str, str], Any] | None = None
LATER: Callable[[float, Callable[[], None]], Any] = lambda seconds, fn: threading.Timer(seconds, fn).start()
_lock = threading.Lock()  # one task's end is handled at a time: two tasks ending together wake the agent once


def enabled() -> bool:
    from biomni_ui.core import profile

    return profile.proactive_on()


def card_of(task_id: str) -> dict[str, Any] | None:
    """The chat message that carries this task's card: {"message", "thread", "project", "meta"}; None for a task the agent did not dispatch."""
    import json

    from biomni_ui.agent import assistant

    db = assistant._db()
    try:
        rows = db.execute("SELECT m.id AS id, m.thread_id AS thread, m.meta AS meta, t.project_id AS project FROM assistant_messages m "
                          "JOIN assistant_threads t ON t.id = m.thread_id WHERE m.meta LIKE ?", (f'%"id": "{task_id}"%',)).fetchall()
    finally:
        db.close()
    for row in rows:
        try:
            meta = json.loads(row["meta"] or "{}")
        except ValueError:
            continue
        if (meta.get("task") or {}).get("id") == task_id:
            return {"message": row["id"], "thread": row["thread"], "project": row["project"], "meta": meta}
    return None


def takes_care_of(task_id: str, status: str) -> bool:
    """Whether goal mode is dealing with this ended task, so the stuck-task watch does not offer to restart it as well: it was already carried on, or it is about to be."""
    from biomni_ui.agent import assistant

    if not enabled():
        return False
    db = assistant._db()
    try:
        moved_on = db.execute("SELECT 1 FROM assistant_messages WHERE meta LIKE ? AND meta LIKE '%\"goal_mode\": true%' AND meta LIKE '%\"earlier\"%' LIMIT 1",
                              (f'%"{task_id}"%',)).fetchone()
    finally:
        db.close()
    card = card_of(task_id)
    if card is None:
        return moved_on is not None
    task = card["meta"]["task"]
    if not task.get("goal_mode"):
        return False
    return status in ("error", "interrupted") and int(task.get("retries") or 0) < RETRIES and (status == "interrupted" or bool(PASSING.search(_error_of(task_id))))


def _carry_on(card: dict[str, Any], prompt: str, project: str, why: str, **count: int) -> bool:
    """Start the next run of a card's work in the same session; the card then follows the new run. False when it could not be started."""
    from biomni_ui.agent import assistant

    task = card["meta"]["task"]
    if START is None:
        return False
    try:
        started = START(prompt, project, str(task.get("conversation_id") or ""))
    except RuntimeError as e:  # the app cannot take it now (busy, no model): said on the card, not tried again
        assistant._set_meta(card["message"], {**card["meta"], "task": {**task, "followed": f"Not carried on: {str(e)[:160]}"}})
        return False
    goal = task.get("goal") or card.get("prompt", "")
    new = {"id": started["id"], "conversation_id": started["conversation_id"], "state": "running", "goal": goal, "followed": why, "goal_mode": True,
           "round": count.get("round", int(task.get("round") or 1)), "retries": count.get("retries", int(task.get("retries") or 0)),
           "earlier": [*(task.get("earlier") or []), task["id"]][-10:]}
    assistant._set_meta(card["message"], {**card["meta"], "task": new})
    assistant.record(card["thread"], "follow", {"from": task["id"], "to": started["id"], "why": why})
    return True


def _error_of(task_id: str) -> str:
    from biomni_ui.agent import assistant

    db = assistant._db()
    try:
        rows = db.execute("SELECT body FROM events WHERE task_id = ? ORDER BY seq DESC LIMIT 6", (task_id,)).fetchall()
    finally:
        db.close()
    import json

    for r in rows:
        try:
            body = json.loads(r["body"])
        except ValueError:
            continue
        if body.get("type") == "error":
            return str(body.get("message") or "")
    return ""


def _working(thread_id: str) -> bool:
    """Whether a task of this chat is still running or about to run."""
    from biomni_ui.agent import assistant

    for m in assistant.messages(thread_id):
        task = (m.get("meta") or {}).get("task") or {}
        if task.get("state") in assistant.RUNNING_TASK:
            return True
    return False


def handle(task_id: str, status: str) -> str:
    """What follows the end of one task. Returns what was done: "off", "other", "left", "retry", "round", "waiting" or "woke" (for the tests and the log)."""
    from biomni_ui.agent import assistant, idle

    if not enabled():
        return "off"
    with _lock:
        card = card_of(task_id)
        if card is None:
            return "other"
        task = card["meta"]["task"]
        if not task.get("goal_mode"):
            return "other"  # not ordered in goal mode: it ran as asked, and nothing follows by itself
        created = assistant._task_of(task_id)
        if created is None or not assistant._in_scope(created["project"]) or time.time() - float(created["created"] or 0) > RECENT:
            return "left"
        card["prompt"] = created["prompt"]
        project = created["project"]
        if status == "cancelled":
            return "left"  # the researcher stopped it
        if status in ("error", "interrupted"):
            passing = status == "interrupted" or bool(PASSING.search(_error_of(task_id)))
            tried = int(task.get("retries") or 0)
            if passing and tried < RETRIES:
                note = "继续：上一次运行被中断（" + ("应用重启" if status == "interrupted" else "临时故障") + "）。先查看已经完成的部分和任务文件夹，只做还没完成的部分，不要重复已经做过的有影响的步骤。"
                return "retry" if _carry_on(card, note, project, "interrupted" if status == "interrupted" else "passing fault", retries=tried + 1) else "left"
        if status == "done":
            rounds = int(task.get("round") or 1)
            goal = str(task.get("goal") or created["prompt"])
            if JUDGE is not None and rounds < ROUNDS and idle.settings(time.time())["budget_left"] > 0:
                from biomni_ui.automation import proactive, run_styles

                try:
                    verdict = JUDGE(goal, proactive.answer_of(task_id)) or {}
                except Exception as e:  # noqa: BLE001 - no verdict: the result stands as it is
                    verdict = {}
                    print(f"follow-through could not judge {task_id}: {type(e).__name__}: {e}")
                idle._log("review", task_id, "follow-through", time.time())
                if verdict and not verdict.get("met"):
                    prompt = run_styles.follow_up_prompt(goal, str(verdict.get("missing") or "")[:600])
                    if _carry_on(card, prompt, project, "not finished", round=rounds + 1):
                        return "round"
        assistant._refresh_tasks(card["thread"])  # the card takes the final state and answer
        if _working(card["thread"]):
            return "waiting"
        return _wake(card["thread"])


def _wake(thread_id: str) -> str:
    """The main agent's own turn, when the chat's tasks have all ended: at most WAKES after one message of the researcher."""
    from biomni_ui.agent import assistant, idle

    if WAKE is None or idle.settings(time.time())["budget_left"] <= 0:
        return "left"
    since_user = 0
    for m in reversed(assistant.messages(thread_id)):
        if m["role"] == "user":
            break
        if (m.get("meta") or {}).get("woke"):
            since_user += 1
    if since_user >= WAKES:
        return "left"
    WAKE(thread_id, NOTE)
    idle._log("review", thread_id, "follow-through turn", time.time())
    return "woke"


NOTE = ("[目标模式的自动跟进，不是研究者发来的消息] 研究者用目标模式交代的任务已经结束（见下方列出的结果）。请：1) 用研究者的语言简要汇报结果，说清哪些完成了、哪些没有；"
        "2) 如果研究者最初的要求里还有依赖这些结果、尚未开始的下一步，现在就开始（task_start，能接续的用 continue_task_id）；"
        "3) 没有下一步就说明已经全部完成。不要重复已经做完的工作，不要自行增加研究者没有要求的任务；发送、发布、付款、删除一律只起草，等研究者同意。")


def task_finished(task_id: str, status: str) -> None:
    """The status hook (a task stored its end): handled on a thread of its own, after a pause when the run failed."""
    if status not in ("done", "error", "cancelled", "interrupted"):
        return

    def run() -> None:
        try:
            handle(task_id, status)
        except Exception as e:  # noqa: BLE001 - follow-through is an extra: the task's own result stands
            print(f"follow-through failed for {task_id}: {type(e).__name__}: {e}")

    LATER(RETRY_AFTER if status == "error" else 2.0, run)


def resume_interrupted(task_ids: list[str], after: float = STARTUP_WAIT) -> None:
    """At start-up: the tasks a restart cut short are looked at as if they had just ended (only those the agent dispatched, and only recent ones), once the agent
    has had time to load."""
    def run() -> None:
        for task_id in task_ids:
            try:
                handle(task_id, "interrupted")
            except Exception as e:  # noqa: BLE001 - one task that cannot be carried on must not stop the others
                print(f"follow-through failed for {task_id}: {type(e).__name__}: {e}")

    if task_ids:
        LATER(after, run)


def recently_interrupted(now: float | None = None) -> list[str]:
    """The tasks stored as cut short that are recent enough to carry on."""
    from biomni_ui.agent import assistant

    db = assistant._db()
    try:
        rows = db.execute("SELECT id FROM tasks WHERE status = 'interrupted' AND created > ? ORDER BY created", ((now or time.time()) - RECENT,)).fetchall()
    finally:
        db.close()
    return [r["id"] for r in rows]
