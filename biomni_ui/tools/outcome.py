"""Whether a device step happened. The step tools answer in words, good and bad alike; the code that runs steps without asking the model in
between (agent/step_runner.py) and the choice of model for the next step need to know which it was.

A tool that fails in its own wrapper returns Failed(text): an ordinary string to everything else. The other failures are the tools' own
refusals, known by how they begin, and a combined step (a form, a batch, several edits) that stopped part way.
"""

from __future__ import annotations

import re

_BEGINS = ("Refused", "The browser step failed", "The browser did not answer", "Nothing was done", "Nothing to ", "Could not", "Error", "Give ", "No element",
           "No window", "No open ", "No control matches", "More than one", "There is no", "No such", "Word is not open", "Excel is not open", "PowerPoint is not open",
           "The text is too long", "That is ", "That position", "No program", "No tracked revision")
_FIRST_LINE = re.compile(r"^[A-Za-z_ ]{1,40}(?: failed|could not do this|did not answer)\b", re.IGNORECASE)
_PART_WAY = re.compile(r"^(?:Stopped at (?:action|the first failure)|Did not click “)", re.MULTILINE)
_SOME_OF = re.compile(r"^(\d+) of (\d+) (?:edits|replies) done\.")


class Failed(str):
    """A tool result that says the step did not happen (or may not have)."""


def failed(result: str) -> bool:
    if isinstance(result, Failed):
        return True
    text = str(result or "")
    head = text.split("\nPage now:\n", 1)[0]  # the page read after a step is the site's text, not the step's report
    some = _SOME_OF.match(head)
    if some:
        return some.group(1) != some.group(2)
    return head.startswith(_BEGINS) or bool(_FIRST_LINE.match(head)) or bool(_PART_WAY.search(head)) or "Not filled (the researcher types these)" in head
