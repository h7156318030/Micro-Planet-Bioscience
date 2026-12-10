"""P2-4: the review of a finished answer: do the cited identifiers exist, and do the reported statistics agree with each other.

    report = review(answer)        # {"citations": [...], "statistics": [...], "problems": [...], "checked": {...}}
    request_text(report)           # the one request sent back to the agent when there are problems
    final_note(report)             # the line added to the answer if a problem is still there after that

The review reads the answer text only. It never changes the answer, and it says what it could not check ("unchecked") rather than passing it.
BIOMNI_UI_VERIFY=0 turns it off.
"""

from __future__ import annotations

import os
from typing import Any

from biomni_ui.agent import citation_check, methods, statcheck


def _saved_choice() -> bool:
    """The switch in Settings → Agent → Answer review (ui_data/prefs.json, "verify_answers"); on when nothing is saved."""
    import json

    from biomni_ui.agent import action_rules

    try:
        return bool(json.loads(action_rules.PREFS.read_text(encoding="utf-8-sig")).get("prefs", {}).get("verify_answers", True))
    except (OSError, ValueError, AttributeError):
        return True


def enabled() -> bool:
    """The environment variable BIOMNI_UI_VERIFY wins when it is set (0 off, anything else on); otherwise the setting in the app."""
    env = os.environ.get("BIOMNI_UI_VERIFY")
    if env is not None and env != "":
        return env != "0"
    return _saved_choice()


def review(answer: str, events: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """With the task's events, also whether the answer discloses the statistical methods really used (methods.py, P0-4)."""
    citations = citation_check.check(answer) if answer else []
    stats = statcheck.check(answer) if answer else []
    problems: list[str] = []
    method_report = methods.review(events, answer) if events else {"found": {}, "problems": []}
    problems.extend(method_report["problems"])
    for c in citation_check.problems(citations):
        label = "DOI" if c["kind"] == "doi" else "PMID"
        if c["status"] == "not_found":
            problems.append(f"{label} {c['id']} does not exist in its registry.")
        else:
            problems.append(f"{label} {c['id']}: {c['why']}.")
    for s in statcheck.problems(stats):
        problems.append(f"“{s['quote']}”: reported {s['reported']}, recomputed p {s['recomputed']}; {s['note']}." if s["recomputed"] and s["reported"].startswith("p")
                        else f"“{s['quote']}”: {s['note']}.")
    return {"citations": citations, "statistics": stats, "methods": method_report["found"], "problems": problems,
            "checked": {"identifiers": len(citations), "unchecked": sum(1 for c in citations if c["status"] == "unchecked"), "statistics": len(stats),
                        "methods": len(method_report["found"].get("methods", {})) if method_report["found"] else 0}}


def request_text(report: dict[str, Any]) -> str:
    """The request sent back to the agent once, when the review found problems."""
    lines = "\n".join(f"- {p}" for p in report["problems"])
    text = ("A check of your answer found these problems:\n" + lines + "\nFor an identifier: look the paper up with a search tool and give the right "
            "identifier, or remove it if you cannot confirm it; never write an identifier you have not seen in a tool result. For a statistic: recompute it from "
            "the data with code and correct the number, or report the values as the software printed them.")
    if any(p.startswith("Methods:") for p in report["problems"]):
        text += "\n" + methods.request_text([p for p in report["problems"] if p.startswith("Methods:")])
    return text + "\nThen give the complete answer again, keeping what was right."


def final_note(report: dict[str, Any]) -> str:
    """A short note for the end of the answer when problems remain after the send-back; empty when there are none."""
    if not report["problems"]:
        return ""
    return "\n\nWorth a second look:\n" + "\n".join(f"- {p}" for p in report["problems"])
