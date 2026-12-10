"""Key-facts cards: what a paper is read for, written once from its full text and kept with the paper.

A card has six short fields (question, method, data, results, limitations, takeaway). It is made from the article text the app has saved
(a PubMed Central text or a PDF); a paper with no full text cannot have one, because the abstract is not kept. The model writes it, the
user can correct any field (then the card says so), and it is searchable and readable by the agent together with the paper (kb.py).
"""

from __future__ import annotations

import json
import re
import time
from typing import Any

from biomni_ui.store import notes

FIELDS = ("question", "method", "data", "results", "limitations", "takeaway")
LABELS = {
    "question": "Question",
    "method": "Method",
    "data": "Data and sample",
    "results": "Main results",
    "limitations": "Limitations",
    "takeaway": "Why it matters",
}
MAX_FIELD = 700  # characters per field
HEAD_CHARS = 16000  # the start of the article: abstract, introduction, methods
TAIL_CHARS = 8000  # the end: results and discussion, when the article is long
NOT_STATED = "Not stated in the text."

SYSTEM = """You write a key-facts card for a scientific paper, from its full text. Output only one JSON object with exactly these keys:
"question": the research question or hypothesis, in one or two sentences.
"method": the design and main methods (assays, models, cohort design, software), in one or two sentences.
"data": the data, sample or cohort (size, species, tissue or population, source), in one or two sentences.
"results": the main findings, with the numbers exactly as the paper reports them (effect sizes, p-values, sample sizes).
"limitations": the limitations the authors state, or that are clear from the design.
"takeaway": one sentence on what this paper means for a researcher, and what they could check or reuse from it.
Rules: use only what the text says; copy numbers exactly; if a field is not in the text, write "Not stated in the text."; keep each field
to two sentences at most. Write in English. Output nothing except the JSON object."""


def _db():
    return notes._connect()


def clean_facts(data: Any) -> dict[str, str]:
    """Only the six fields, as short strings. Anything else is dropped."""
    if not isinstance(data, dict):
        return {}
    out: dict[str, str] = {}
    for key in FIELDS:
        value = data.get(key)
        if isinstance(value, list):
            value = " ".join(str(x) for x in value)
        if isinstance(value, str) and value.strip():
            out[key] = " ".join(value.split())[:MAX_FIELD]
    return out


def parse(raw: str) -> dict[str, str]:
    """The card from the model's reply (its JSON object). Empty when the reply has none."""
    m = re.search(r"\{.*\}", str(raw or ""), re.DOTALL)
    if not m:
        return {}
    try:
        return clean_facts(json.loads(m.group(0)))
    except ValueError:
        return {}


def source_text(text: str) -> str:
    """What of a long article the model reads: the start, and the end where the results are."""
    text = text or ""
    if len(text) <= HEAD_CHARS + TAIL_CHARS:
        return text
    return text[:HEAD_CHARS] + "\n\n[...the middle of the article is not shown...]\n\n" + text[-TAIL_CHARS:]


def get(paper_id: str) -> dict[str, Any] | None:
    db = _db()
    try:
        r = db.execute("SELECT * FROM paper_cards WHERE paper_id = ?", (paper_id,)).fetchone()
    finally:
        db.close()
    if r is None:
        return None
    try:
        facts = json.loads(r["facts"] or "{}")
    except ValueError:
        facts = {}
    return {"paper_id": paper_id, "facts": clean_facts(facts), "source": r["source"], "made_by": r["made_by"], "updated": r["updated"]}


def save(paper_id: str, facts: dict[str, str], source: str, made_by: str) -> dict[str, Any]:
    clean = clean_facts(facts)
    db = _db()
    try:
        db.execute(
            "INSERT INTO paper_cards (paper_id, facts, source, made_by, updated) VALUES (?,?,?,?,?) "
            "ON CONFLICT(paper_id) DO UPDATE SET facts = excluded.facts, source = excluded.source, made_by = excluded.made_by, updated = excluded.updated",
            (paper_id, json.dumps(clean, ensure_ascii=False), source, made_by, time.time()),
        )
        db.commit()
    finally:
        db.close()
    return get(paper_id) or {}


def edit(paper_id: str, changes: dict[str, Any]) -> dict[str, Any] | None:
    """The user's changes to a card: the fields given are replaced, an empty field is cleared. The card is marked as edited."""
    current = get(paper_id)
    if current is None:
        return None
    facts = dict(current["facts"])
    for key in FIELDS:
        if key in changes:
            value = " ".join(str(changes[key] or "").split())[:MAX_FIELD]
            if value:
                facts[key] = value
            else:
                facts.pop(key, None)
    return save(paper_id, facts, "edited", "you")


def delete(paper_id: str) -> bool:
    db = _db()
    try:
        n = db.execute("DELETE FROM paper_cards WHERE paper_id = ?", (paper_id,)).rowcount
        db.commit()
    finally:
        db.close()
    return bool(n)


def card_text(paper_id: str) -> str:
    """The card as plain text for the agent and the search index. Empty when the paper has no card."""
    card = get(paper_id)
    if not card or not card["facts"]:
        return ""
    head = ("Key facts (a saved card: written by the assistant from the full text, unless edited by the user; check it against the paper):")
    lines = [f"- {LABELS[k]}: {card['facts'][k]}" for k in FIELDS if k in card["facts"]]
    return "\n".join([head] + lines)


def make(paper_id: str, llm: Any) -> dict[str, Any]:
    """Write the card from the paper's full text with the model, and save it. Raises ValueError with the reason when it cannot."""
    from biomni_ui.agent import assist
    from biomni_ui.store import kb
    from biomni_ui.papers import papers

    row = papers.get(paper_id)
    if row is None:
        raise ValueError("No such paper.")
    text = kb._paper_text(paper_id)
    if not text.strip():
        raise ValueError("No full text is saved for this paper. Get its PDF or article text first (Find full text), then make the card.")
    who = papers.authors_of(row.get("authors") or "")
    user = (f"Title: {row.get('title', '')}\nAuthors: {', '.join(who[:6])}\nJournal: {row.get('journal', '')} {row.get('year', '')}\n\n"
            f"Full text:\n{source_text(text)}")
    facts = parse(assist._ask(llm, SYSTEM, user))
    if not facts:
        raise ValueError("The model's reply could not be read as a card. Try again.")
    card = save(paper_id, facts, "fulltext", "assistant")
    papers._index(paper_id)  # the search index takes the card too
    return card
