"""Audit, export and replay of a proactive chat thread (the same idea as a task conversation's audit zip, PLAN.md P-audit).

What is kept for a thread, in the order it happened: the researcher's words, how each message was routed (answered directly, or handed to the
full agent as a task, with the task's id), the answer, every card the agent proposed, whether the researcher said yes or cancelled it, and
what the run did. The thread's own record is the messages and the step log; the tasks it started are included as their own audit zips.

The export is one zip: README.txt (what is inside), thread.json (the messages), log.jsonl (the steps in order), transcript.md (for reading),
replay.html (a timeline to open in any browser), and tasks/<conversation>.zip for every task the thread started.
"""

from __future__ import annotations

import html
import io
import json
import time
import zipfile
from typing import Any

WHO = {"user": "研究者", "assistant": "代理"}


def task_conversations(log: list[dict[str, Any]], thread_conversation: str = "") -> list[str]:
    """The conversations of the tasks this thread started, in order, without repeats."""
    seen: list[str] = []
    for conv in [thread_conversation] + [step["body"].get("conversation", "") for step in log if step["kind"] in ("route", "run")]:
        if conv and conv not in seen:
            seen.append(conv)
    return seen


def _stamp(ts: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts))


def _describe(step: dict[str, Any]) -> str:
    """One logged step as a line for a reader."""
    body = step["body"]
    kind = step["kind"]
    if kind == "input":
        return f"input ({body.get('source', 'chat')}): {body.get('text', '')}"
    if kind == "route":
        if body.get("route") == "direct":
            return f"route: answered directly by {body.get('model', 'the model')}"
        return f"route: handed to the full agent as task {body.get('task', '')}" + (f" in conversation {body.get('conversation', '')}" if body.get("conversation") else "")
    if kind == "reply":
        return f"reply ({body.get('seconds', '?')} s): {body.get('text', '')}"
    if kind == "propose":
        return f"proposed {body.get('action', '')} {json.dumps(body.get('args', {}), ensure_ascii=False)} (waiting for the researcher)"
    if kind == "decide":
        return f"decision on {body.get('action', '')}: {body.get('decision', '')} by {body.get('by', '')}"
    if kind == "run":
        return f"run of {body.get('action', '')}: {body.get('status', '')}; {body.get('result', '')}"
    return json.dumps(body, ensure_ascii=False)


def timeline(messages: list[dict[str, Any]], log: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Messages and logged steps in one order, each with a time and a short line: what the replay shows."""
    items: list[dict[str, Any]] = []
    for m in messages:
        meta = m.get("meta") or {}
        task = meta.get("task") or {}
        text = (task.get("answer") or m.get("text") or "").strip()
        items.append({"at": m["created"], "kind": "message", "who": WHO.get(m.get("role", ""), m.get("role", "")), "text": text})
    for step in log:
        items.append({"at": step["created"], "kind": step["kind"], "who": "log", "text": _describe(step)})
    items.sort(key=lambda it: it["at"])
    return items


def transcript(thread: dict[str, Any], items: list[dict[str, Any]], exported: float) -> str:
    lines = [f"# {thread.get('title') or 'Proactive chat'}", "", f"Exported {_stamp(exported)}", ""]
    for it in items:
        when = _stamp(it["at"])
        if it["kind"] == "message":
            lines.append(f"**{it['who']}** ({when}): {it['text']}")
        else:
            lines.append(f"*{when} · {it['kind']}* — {it['text']}")
        lines.append("")
    return "\n".join(lines)


def replay_page(thread: dict[str, Any], items: list[dict[str, Any]], exported: float) -> str:
    """A timeline to open in any browser: every step in order, with its time. Nothing runs from it."""
    rows = []
    for it in items:
        cls = "msg" if it["kind"] == "message" else "step"
        rows.append(f'<li class="{cls}"><span class="t">{html.escape(_stamp(it["at"]))}</span> '
                    f'<span class="k">{html.escape(it["kind"])}</span> <b>{html.escape(it["who"])}</b> '
                    f'<span class="x">{html.escape(it["text"])}</span></li>')
    title = html.escape(str(thread.get("title") or "Proactive chat"))
    return ("<!doctype html><html lang='zh'><head><meta charset='utf-8'><title>" + title + " · replay</title>"
            "<style>body{font:14px/1.6 'Microsoft YaHei',system-ui,sans-serif;max-width:900px;margin:2rem auto;padding:0 1rem;color:#1e1c17}"
            "h1{font-size:20px}ol{list-style:none;padding:0}li{border-bottom:1px solid #e5e2da;padding:6px 0}"
            ".t{color:#8a8677;font-size:12px}.k{color:#2b6b5a;font-size:12px;margin:0 4px}.step{background:#faf9f6}"
            ".x{white-space:pre-wrap}</style></head><body>"
            f"<h1>{title}</h1><p>Exported {html.escape(_stamp(exported))}. Every step of this chat, in order.</p><ol>"
            + "".join(rows) + "</ol></body></html>")


def build_zip(thread: dict[str, Any], messages: list[dict[str, Any]], log: list[dict[str, Any]],
              task_zips: dict[str, bytes], exported: float | None = None) -> bytes:
    """The export of a thread as one zip. task_zips maps a conversation id to that task's own audit zip (when it is finished)."""
    exported = exported or time.time()
    items = timeline(messages, log)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        skipped = [c for c in task_conversations(log, thread.get("conversation_id", "")) if c not in task_zips]
        z.writestr("README.txt", "\n".join([
            "Proactive chat audit",
            f"Thread: {thread.get('id', '')}",
            f"Exported: {_stamp(exported)}",
            "thread.json: the messages, with their routing and card status.",
            "log.jsonl: every step in order (input, route, reply, proposal, decision, run).",
            "transcript.md: the chat for reading. replay.html: the same timeline, opened in a browser.",
            "tasks/: the audit zip of each task the chat started (" + (", ".join(skipped) + " not included: still running or missing" if skipped else "all included") + ").",
            "",
        ]))
        z.writestr("thread.json", json.dumps({"thread": thread, "messages": messages}, ensure_ascii=False, indent=2))
        z.writestr("log.jsonl", "".join(json.dumps(s, ensure_ascii=False) + "\n" for s in log))
        z.writestr("transcript.md", transcript(thread, items, exported))
        z.writestr("replay.html", replay_page(thread, items, exported))
        for conv, data in task_zips.items():
            z.writestr(f"tasks/{conv}.zip", data)
    return buf.getvalue()
