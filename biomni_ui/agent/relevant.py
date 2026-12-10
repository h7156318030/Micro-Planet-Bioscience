"""The Biomni functions and skills that a question calls for, listed in the task's instructions (the way the official A1 lists its
function dictionary and know-how for each task).

Chosen on this machine by keyword overlap (English words and the Chinese terms in agent_retrieval), so it costs no model call and adds a
few hundred characters per task. Only functions whose status is usable ("available" or "conditional") are offered. The model still reaches the rest
through find_tools and the full skill manuals through use_skill.

A function is offered when at least MIN_HITS of the question's words are in its name, module or description, and a word that most
functions share (cell, gene, data) does not count as a hit. One word, even in a name (rna, structure), is not a reason.
"""

from __future__ import annotations

import math
import os
import re
from pathlib import Path
from typing import Any

from biomni_ui.skills import skill_find
from biomni_ui.tools.agent_retrieval import _tokens, query_tokens

TOP_FUNCTIONS = 6
TOP_SKILLS = 2
MIN_SKILL_IDF = 0.99  # a skill is offered only when its match is at least as strong as one word that no other skill has in its notes (or a title word of moderate rarity)
USABLE = ("available", "conditional")
MIN_HITS = 2  # words of the question that a function must share with it
GENERIC_SHARE = 0.08  # a word in more than this share of the usable functions is not a hit (cell, gene, data)
GENERIC_MIN = 3  # ...and only when more than this many functions share it
SWITCH = Path(__file__).resolve().parent.parent.parent / "ui_data" / "relevant_switch.txt"


def enabled() -> bool:
    """On by default. Off when BIOMNI_UI_RELEVANT=0, or when ui_data/relevant_switch.txt says 0 (read per task: no restart)."""
    if os.environ.get("BIOMNI_UI_RELEVANT", "1") == "0":
        return False
    try:
        return SWITCH.read_text(encoding="utf-8").strip() != "0"
    except OSError:
        return True


def _params(required: str) -> list[str]:
    return re.findall(r"\('(\w+)'", str(required or ""))


def _words(f: dict[str, Any]) -> tuple[set[str], set[str], set[str]]:
    name_w = _tokens(str(f.get("name", "")).replace("_", " "))
    mod_w = _tokens(str(f.get("import", "")).split(".")[-1])
    desc_w = _tokens(str(f.get("description", "")))
    return name_w, mod_w, desc_w


def functions_for(question: str, catalog: list[dict[str, Any]], k: int = TOP_FUNCTIONS) -> list[dict[str, Any]]:
    q = query_tokens(question)
    if not q:
        return []
    words = [(f, _words(f)) for f in catalog if f.get("status") in USABLE]
    n = len(words)
    if not n:
        return []
    df = {t: sum(1 for _, (a, b, c) in words if t in a or t in b or t in c) for t in q}
    generic = {t for t in q if df[t] > max(GENERIC_SHARE * n, GENERIC_MIN)}  # a small catalogue has no generic words
    scored: list[tuple[float, dict[str, Any]]] = []
    for f, (name_w, mod_w, desc_w) in words:
        hits = [t for t in q if t not in generic and (t in name_w or t in mod_w or t in desc_w)]
        if len(hits) < MIN_HITS:
            continue
        score = 0.0
        for t in hits:
            weight = 3 if t in name_w else 2 if t in mod_w else 1
            score += weight * math.log((n + 1) / (df[t] + 0.5))  # a rarer word counts for more
        scored.append((score, f))
    scored.sort(key=lambda x: -x[0])
    return [f for _, f in scored[:k]]


def skills_for(question: str, skills: list[dict[str, Any]], k: int = TOP_SKILLS) -> list[dict[str, Any]]:
    """The skills a question calls for: matched on whole words and the English words its Chinese terms stand for, never on chance character pairs,
    and only when the match is strong. A question no skill fits is offered none (the model can still ask with find_skills)."""
    enabled = sum(1 for s in skills if s.get("enabled", True))
    floor = MIN_SKILL_IDF * math.log((enabled + 1) / 1.5) if enabled else 0.0  # scales with the catalogue: a word's weight is how rare it is in it
    return [s for score, s in skill_find.scored(question, skills, pairs=False) if score >= floor][:k]


def regulation_hint(question: str, folders: list[dict[str, Any]]) -> str:
    """For a question about a regulation or guideline, when the user keeps a regulations library with files in it: search it first. The
    agent's tools and its skills hold no regulation text, and a rule is cited from the rule itself, not from memory. Empty otherwise."""
    from biomni_ui.agent import lane

    files = sum(int(f.get("files") or 0) for f in folders)
    if not files or not lane.is_regulatory(question):
        return ""
    names = ", ".join(str(f.get("name") or "") for f in folders[:4] if f.get("files"))
    return (f"## The user's regulations library ({files} files in {names}) holds this kind of document\n"
            "- This question is about a regulation or guideline. Search the user's library first with `library_search` (the guidelines are mostly in English: search with English "
            "keywords such as the guideline number and topic; the Chinese ones with Chinese terms), read the matching file with `library_read`, and cite it by file name and section. "
            "Then check the agency's own site for what has changed since, and say which parts come from the library and which from the web. Do not state a requirement from memory. "
            "A file you read with `library_read` is evidence by itself: if fetching the same document again from the agency's site fails or gives a broken file, the library copy still stands "
            "(cite it by file name), and the failed download is deleted, not left among the results. A document that is already in the library is not downloaded again or copied into the "
            "task's results folder unless the user asks for a copy.")


def block(question: str, catalog: list[dict[str, Any]], skills: list[dict[str, Any]], picker: Any = None) -> str:
    """The text for the task's instructions: the functions and skills this question calls for, or nothing when there are none.
    With a `picker` (the classification service, see jev_use.select) the keyword ranking proposes a wider list of candidates and the picker keeps the ones
    the request needs; when the picker cannot say, the keyword ranking's own top entries are used, as without it."""
    wide = picker is not None
    funcs = functions_for(question, catalog, TOP_FUNCTIONS * 2 if wide else TOP_FUNCTIONS)
    picked = skills_for(question, skills, TOP_SKILLS * 3 if wide else TOP_SKILLS)
    if wide and (funcs or picked):
        candidates = [(f"f:{f['name']}", f"{f['name']}: {' '.join(str(f.get('description', '')).split())[:150]}") for f in funcs]
        candidates += [(f"s:{s['id']}", f"{s.get('title') or s['id']}: {' '.join(str(s.get('when_to_use') or s.get('description') or '').split())[:150]}") for s in picked]
        kept = picker(question, candidates)
        if kept is not None:
            funcs = [f for f in funcs if f"f:{f['name']}" in kept]
            picked = [s for s in picked if f"s:{s['id']}" in kept]
        funcs, picked = funcs[:TOP_FUNCTIONS], picked[:TOP_SKILLS]
    if not funcs and not picked:
        return ""
    lines: list[str] = []
    if funcs:
        lines.append("## Biomni functions relevant to this question (call them directly first: import, assign the result and print it)")
        for f in funcs:
            params = _params(f.get("required", ""))
            desc = " ".join(str(f.get("description", "")).split())[:140]
            lines.append(f"- {f['name']}: {desc}")
            lines.append(f"  from {f['import']} import {f['name']}; required parameters: {', '.join(params) or 'none'}")
    if picked:
        lines.append("## Skills relevant to this question (load the full text by number with use_skill)")
        for s in picked:
            when = " ".join(str(s.get("when_to_use") or s.get("description") or "").split())[:120]
            lines.append(f"- {s['id']}: {' '.join(str(s.get('title') or s['id']).split())[:50]}. Use when: {when}")
    return "\n".join(lines)
