"""Where the classification service (Jev, models/jev.py) is used: the lane of a task, and the capabilities a request needs.

Both are fixed-answer judgments made before any work starts, which is what Jev is for (TypeSafe's own examples are routing and screening). Both keep
the built-in rules as the fallback: no key, the switch off, the breaker open, a timeout, a refusal or an unsure answer all end in the rules' answer,
so a task never waits on the service for long and never depends on it. Neither can widen what the agent may do: a lane only changes how much
planning and tooling a task gets, and a selection only decides what is listed in the instructions.
"""

from __future__ import annotations

from typing import Any

from biomni_ui.agent import lane as lanes
from biomni_ui.core import classification
from biomni_ui.models import jev

MIN_LANE_P = 0.5  # the top lane must have at least this probability, else the rules decide
DIRECT_MAX_FRESH = 0.35  # a "direct" answer needs the chance that it depends on today's information to be below this
DIRECT_MAX_ENTITY = 0.35  # ...and the chance that it depends on identifying a named company, paper or record
PICK_MIN_P = 0.55  # a candidate function or skill is listed when the service thinks the request needs it at least this much
MAX_CANDIDATES = 14

LANE_OPTIONS = {
    "direct": "A short question about what something is or does, or a definition, that general knowledge answers without looking anything up.",
    "standard": "A question that needs something looked up: a specific named company, product, paper, trial, person or record, current information, or a short summary of a few sources.",
    "deep": "A task with several parts, data or file analysis, a report or other deliverable, a systematic review, or many sources to cross-check.",
}


def route_questions() -> dict[str, dict[str, Any]]:
    return {
        "lane": jev.choice("Which kind of work does the current message ask for?", LANE_OPTIONS),
        "fresh": jev.noul("Does a correct answer depend on current or recent information, such as news, a recent result, a status or a price?"),
        "entity": jev.noul("Does a correct answer depend on identifying a specific named company, product, paper, trial, person or database record?"),
    }


def _probabilities(answer: Any) -> dict[str, float]:
    probs = answer.get("probabilities") if isinstance(answer, dict) else None
    if not isinstance(probs, dict):
        return {}
    out: dict[str, float] = {}
    for k, v in probs.items():
        if isinstance(v, (int, float)):
            out[str(k)] = float(v)
    return out


def _noul(answers: dict[str, Any], key: str) -> float:
    a = answers.get(key)
    return float(a["noul"]) if isinstance(a, dict) and isinstance(a.get("noul"), (int, float)) else 0.0


def decide(rule_lane: str, answers: dict[str, Any], hard_deep: bool) -> tuple[str, str]:
    """(lane, source) from the service's answers. Pure. `hard_deep`: the wording alone already says deep (files, a deliverable, several parts): the service cannot lower that."""
    if hard_deep:
        return "deep", "rules"
    probs = _probabilities(answers.get("lane"))
    probs = {k: v for k, v in probs.items() if k in LANE_OPTIONS}
    if not probs:
        return rule_lane, "rules-unreadable"
    top = max(probs, key=lambda k: probs[k])
    if probs[top] < MIN_LANE_P:
        return rule_lane, "rules-unsure"
    if top == "direct" and (_noul(answers, "fresh") >= DIRECT_MAX_FRESH or _noul(answers, "entity") >= DIRECT_MAX_ENTITY):
        return "standard", "jev"  # it says "direct" but the question leans on today's facts or a named thing: it is looked up
    return top, "jev"


def routing() -> bool:
    return jev.available() and classification.use_for("route")


def route(question: str, has_files: bool, rule_lane: str, previous: str = "") -> tuple[str, str]:
    """The lane of a task: (lane, source). A task with files is never sent to the service: it is deep by the rules."""
    if has_files:
        return "deep", "rules"
    if not routing():
        return rule_lane, "rules"
    state = f"Earlier question in this conversation: {previous[:300]}\nCurrent message: {question}" if previous else question
    try:
        answers = jev.classify(state, route_questions(), purpose="route")
    except jev.JevError:
        jev.note_fallback()
        jev.mark_decision("route", rule_lane, "rules-after-failure")
        return rule_lane, "rules-after-failure"
    lane, source = decide(rule_lane, answers, lanes.hard_deep(question, False))
    if source != "jev":
        jev.note_fallback()
    jev.mark_decision("route", lane, source)
    return lane, source


def selecting() -> bool:
    return jev.available() and classification.use_for("select")


def select(question: str, candidates: list[tuple[str, str]]) -> list[str] | None:
    """Of the candidate (id, text) pairs, the ids the request needs; None when the service could not say (the caller then keeps its own ranking)."""
    if not candidates or not selecting():
        return None
    pool = candidates[:MAX_CANDIDATES]
    questions = {f"c{i}": jev.noul(f"Does answering the request need this tool or skill? {text[:240]}") for i, (_id, text) in enumerate(pool)}
    try:
        answers = jev.classify(question, questions, purpose="select")
    except jev.JevError:
        jev.note_fallback()
        jev.mark_decision("select", f"{len(pool)} candidates", "rules-after-failure")
        return None
    kept = [cid for i, (cid, _t) in enumerate(pool) if _noul(answers, f"c{i}") >= PICK_MIN_P]
    jev.mark_decision("select", f"{len(kept)} of {len(pool)}", "jev")
    return kept
