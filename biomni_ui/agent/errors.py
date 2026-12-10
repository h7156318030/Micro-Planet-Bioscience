"""Sort a task error into a kind the user can act on (T20). A text check on the message; no model is involved.

Kinds: quota (usage used up or rate limit), login (sign-in needed), provider (the model or its provider is not available),
stalled (the model stopped answering in time), network (the connection broke), internal (a bug in the app), unknown.
The title and advice are short keys; the web app translates them.
"""

from __future__ import annotations

import re
from typing import Any

_RULES: list[tuple[str, re.Pattern[str], str, str]] = [
    ("quota", re.compile(r"usage limit|used up|rate.?limit|\b429\b|quota", re.I),
     "Usage is used up or rate-limited", "Wait and try again, or use another model in Settings."),
    ("login", re.compile(r"not logged in|no longer valid|\b401\b|log in again|login has expired", re.I),
     "The sign-in is needed again", "Log in again in Settings → Models and providers."),
    ("provider", re.compile(r"\b40[34]\b|only available on|no longer available|not available|does not support function calls", re.I),
     "This model or its provider is not available", "Pick another model in Settings → Models and providers. Free models can be limited."),
    ("stalled", re.compile(r"not finished this step|ModelStalled|timed out|ReadTimeout|ConnectTimeout", re.I),
     "The model did not answer in time", "Try again. If it keeps happening, use a faster model."),
    ("network", re.compile(r"ConnectError|SSL|UNEXPECTED_EOF|RemoteProtocolError|could not be reached|connection", re.I),
     "The connection was interrupted", "Check the network and try again."),
    ("internal", re.compile(r"AttributeError|TypeError|KeyError|NameError|IndexError|Traceback|has no attribute", re.I),
     "The app hit an internal error", "This is a bug in the app. Send the error text to the developer."),
]
_DEFAULT = ("unknown", "The task failed", "Try again. If it keeps happening, read the error details.")


def classify(message: str) -> tuple[str, str, str]:
    """(kind, title, advice) for an error message."""
    text = message or ""
    for kind, pattern, title, advice in _RULES:
        if pattern.search(text):
            return kind, title, advice
    return _DEFAULT


def describe(message: str) -> dict[str, Any]:
    """The fields added to an error event: kind, title and advice."""
    kind, title, advice = classify(message)
    return {"kind": kind, "title": title, "advice": advice}
