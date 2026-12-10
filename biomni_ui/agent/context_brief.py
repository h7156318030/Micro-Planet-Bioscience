"""The conversation brief: what this conversation has done so far, kept by the system and put at the top of every task's instructions.

Why: the model's history is a window of the last items. A long task (dozens of tool steps) pushes the question it began with out of that window, and a
short follow-up ("continue", "what was our original question?") was then answered from whatever else was in the prompt: another conversation's work
in the same project, which the work log used to present as "earlier work". The brief fixes that without a model call:

- the original request, word for word, always;
- every earlier exchange in order (the question, how it ended, the start of its answer), the middle elided when there are many;
- an unfinished or failed task is named as such, because that is what "continue" refers to;
- a short rule for follow-ups: references mean THIS conversation, not other sessions.

Pure functions over a list of exchanges ({prompt, status, answer}), so they can be tested. The store provides the exchanges (store.exchanges).
"""

from __future__ import annotations

import os
import re
from typing import Any

ORIGINAL_CHARS = 700
QUESTION_CHARS = 220
ANSWER_CHARS = 260
KEEP_FIRST = 3
KEEP_LAST = 12

# A message that leans on what was said before: it cannot be understood without this conversation.
_FOLLOWUP = re.compile(
    r"^\s*(?:继续|接着|然后|再|还有|好的?，?继续|go on|continue|carry on|and then|next)\b|"
    r"刚才|刚刚|上面|上述|前面|之前|先前|此前|这个|那个|它们?|这些|那些|我们的?(?:任务|对话|问题)|最初|最开始|原始问题|第一个问题|重试|重新|再来|再试|"
    r"\b(?:above|previous(?:ly)?|earlier|the first|original (?:question|request)|our (?:task|conversation)|that one|this one|try again|retry|redo)\b",
    re.IGNORECASE,
)
FOLLOWUP_MAX_CHARS = 60


def enabled() -> bool:
    return os.environ.get("BIOMNI_UI_CONTEXT_BRIEF", "1") != "0"


def is_followup(message: str) -> bool:
    """True for a short message that refers back to the conversation."""
    m = (message or "").strip()
    return bool(m) and len(m) <= FOLLOWUP_MAX_CHARS and bool(_FOLLOWUP.search(m))


def _clip(text: str, limit: int) -> str:
    t = " ".join((text or "").split())
    return t if len(t) <= limit else t[: limit - 1] + "…"


def _ending(ex: dict[str, Any]) -> str:
    status = str(ex.get("status") or "")
    if ex.get("answer"):
        return ""
    return {"error": "unfinished: it stopped with an error", "cancelled": "unfinished: it was stopped", "running": "still running"}.get(status, "no answer was given")


def block(exchanges: list[dict[str, Any]]) -> str:
    """The brief for the instructions. Empty when the conversation has no earlier exchange."""
    if not exchanges or not enabled():
        return ""
    first = exchanges[0]
    lines = [
        "## This conversation so far (kept by the system: it is the context of the user's next message)",
        f"Original request: {_clip(first.get('prompt', ''), ORIGINAL_CHARS)}",
        "Exchanges, oldest first:",
    ]
    n = len(exchanges)
    shown: list[tuple[int, dict[str, Any]]] = list(enumerate(exchanges, 1))
    omitted = 0
    if n > KEEP_FIRST + KEEP_LAST:
        omitted = n - KEEP_FIRST - KEEP_LAST
        shown = shown[:KEEP_FIRST] + shown[-KEEP_LAST:]
    for i, ex in shown:
        if omitted and i == n - KEEP_LAST + 1:
            lines.append(f"… ({omitted} exchanges in between are left out here)")
        end = _ending(ex)
        answer = _clip(ex.get("answer", ""), ANSWER_CHARS)
        lines.append(f"{i}. Q: {_clip(ex.get('prompt', ''), QUESTION_CHARS)}" + (f" → A: {answer}" if answer else "") + (f" [{end}]" if end else ""))
    lines.append(
        "Words such as \"continue\", \"it\", \"the above\", \"our task\" or \"the original question\" refer to THIS conversation, as listed here."
    )
    return "\n".join(lines)


FOLLOWUP_HINT = (
    "The user's message leans on this conversation. Resolve it against the exchanges listed above, not against other sessions or the project's work log. "
    "If the latest exchange is unfinished or failed, \"continue\" or \"try again\" means finish exactly that task, using what was already found; "
    "if it finished, say in one line what it covered, then extend that same subject. Do not start a new broad search for a different topic."
)
