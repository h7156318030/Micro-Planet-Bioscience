"""Checks that a finished answer does not claim an action the run never took (PLAN.md P1-3).

An answer that says "已启动 / 已发送 / 已保存" (or the English equivalents) is compared with the run's own events: the tools it called, the
code it ran and the sub-agents it started. A claim with no matching action is not removed; a note is added under the answer, so the
researcher sees the record rather than the claim. Plain text checks, no model call.
"""

from __future__ import annotations

import json
import re
from typing import Any

# claim pattern -> (label, the actions that would support it)
CLAIMS: list[tuple[re.Pattern[str], str, frozenset[str]]] = [
    (re.compile(r"已(经)?(启动|开始|安排|组织|发起)|started (a |the |two |three )?(task|discussion|bot)", re.I),
     "启动或安排",
     frozenset({"task_start", "delegate_task", "subagent", "discuss"})),
    # a file claimed as made or checked: the run must have produced a file (an observation that lists one) or made it with a document tool
    (re.compile(r"生成并|已在.{0,12}生成|已(经)?(生成|创建|导出)|核验通过|已(经)?整理好|saved the file|created the file|generated", re.I),
     "生成文件",
     frozenset({"files", "make_docx", "make_pdf", "make_xlsx", "make_ics", "make_video", "fill_docx"})),
    (re.compile(r"已(经)?(发送|发出|寄出)|has been sent|sent the (email|message)", re.I),
     "发送",
     frozenset({"send_email", "gmail_send", "send_message", "send"})),
    # "已保存论文" or "已保存 7 篇" describes what is there; "已保存到 …" or "已保存。" claims a save
    (re.compile(r"已(经)?(保存(?!的|论文|文献|文章|篇|条|项|个|\s*\d)|写入|存入|记入|添加到)|saved to|written to", re.I),
     "保存",
     frozenset({"save_paper", "propose_memory", "note", "plan_add", "plan_update", "make_docx", "make_pdf", "make_xlsx", "make_ics",
                "make_video", "fill_docx", "bash", "python"})),
]

CODE_CALL = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(")


def evidence(events: list[dict[str, Any]]) -> set[str]:
    """The action names the run shows: tool calls by name, functions called in its code, and sub-agents started."""
    names: set[str] = set()
    for e in events:
        kind = e.get("type")
        if kind == "tool" and e.get("name"):
            names.add(str(e["name"]))
        elif kind == "code":
            names.update(CODE_CALL.findall(str(e.get("code") or "")))
        elif kind in ("subagent", "delegate"):
            names.update({"subagent", "delegate_task"})
        elif kind == "plan":
            names.update({"plan_update", "plan_add"})
        elif kind == "observation" and e.get("files"):  # the step lists the files it wrote
            names.add("files")
    return names


def unsupported(answer: str, events: list[dict[str, Any]]) -> list[str]:
    """The labels of the claims in the answer that no action in the run supports (each label once)."""
    seen = evidence(events)
    out: list[str] = []
    for pattern, label, actions in CLAIMS:
        if pattern.search(answer or "") and not (seen & actions) and label not in out:
            out.append(label)
    return out


def annotate(answer: str, events: list[dict[str, Any]]) -> str:
    """The answer, with a note under it when a claim has no matching action. An answer that is fine comes back unchanged."""
    labels = unsupported(answer, events)
    if not labels:
        return answer
    note = f"【核对】回答里的「{'、'.join(labels)}」说法，在本轮记录中找不到对应的动作。以本轮记录为准。"
    return f"{answer}\n\n{note}".strip()


def events_of(db: Any, task_id: str) -> list[dict[str, Any]]:
    """The events of one task, in order, as dictionaries. A row that is not JSON is skipped."""
    out: list[dict[str, Any]] = []
    for (body,) in db.execute("SELECT body FROM events WHERE task_id = ? ORDER BY seq", (task_id,)).fetchall():
        try:
            out.append(json.loads(body))
        except (TypeError, ValueError):
            continue
    return out
