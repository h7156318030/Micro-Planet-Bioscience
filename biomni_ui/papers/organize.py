"""Library organisation (PLAN.md P8): the papers that are in no collection yet (待整理), a suggested collection for them, and the filing once the
researcher says yes. Nothing is moved here by itself: the agent proposes a card in the chat, and `file_papers` runs only after a yes.

A paper that is in no collection is "unfiled". The suggestion is read from the words of its tags and title: the collection whose name shares
the most of those words, or, when none does, a new collection named after the most common word. No model is called.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any

from biomni_ui.papers import collections

WORD = re.compile(r"[A-Za-z][A-Za-z\-]{2,}|[一-鿿]{2,}")
MIN_BATCH = 3  # a proposal is made for at least this many unfiled papers
MAX_FILED = 500  # papers filed in one confirmed step


def _connect():
    from biomni_ui.store import notes

    return notes._connect()


def unfiled(limit: int = 200) -> list[dict[str, Any]]:
    """Papers that are not trashed and belong to no collection, newest first."""
    placed = {pid for c in collections.list_collections() for pid in c["paper_ids"]}
    db = _connect()
    try:
        rows = db.execute("SELECT id, title, tags, journal, year, added FROM papers WHERE trashed = 0 ORDER BY added DESC LIMIT ?",
                          (int(limit),)).fetchall()
    finally:
        db.close()
    return [{"id": r["id"], "title": r["title"] or "", "tags": r["tags"] or "", "journal": r["journal"] or "", "year": r["year"] or ""}
            for r in rows if r["id"] not in placed]


def _words(text: str) -> set[str]:
    return {w.lower() for w in WORD.findall(text or "")}


def suggest(papers: list[dict[str, Any]], cols: list[dict[str, Any]]) -> dict[str, Any]:
    """The collection the papers most likely belong to: {collection_id, name}. collection_id is None when a new collection is suggested."""
    words: Counter = Counter()
    for p in papers:
        words.update(_words(f"{p.get('tags', '')} {p.get('title', '')}"))
    best: tuple[int, dict[str, Any]] | None = None
    for c in cols:
        score = sum(words[w] for w in _words(c.get("name", "")))
        if score and (best is None or score > best[0]):
            best = (score, c)
    if best is not None:
        return {"collection_id": best[1]["id"], "name": best[1]["name"]}
    common = [w for w, _ in words.most_common(1)]
    return {"collection_id": None, "name": common[0].capitalize() if common else "待整理"}


def file_papers(collection_id: str, name: str, paper_ids: Any) -> dict[str, Any]:
    """Puts the papers into the collection, keeping the ones it already has. A new collection is made when no id is given. Returns the
    collection and how many papers were added."""
    ids = paper_ids if isinstance(paper_ids, list) else json.loads(str(paper_ids or "[]"))
    ids = [str(x) for x in ids if str(x)][:MAX_FILED]
    if not ids:
        raise ValueError("No papers to file.")
    if collection_id:
        current = next((c for c in collections.list_collections() if c["id"] == collection_id), None)
        if current is None:
            raise ValueError("No such collection.")
    else:
        current = collections.create(name or "待整理")
    merged = list(dict.fromkeys(list(current["paper_ids"]) + ids))
    updated = collections.update(current["id"], paper_ids=merged)
    return {"collection": updated, "added": len(merged) - len(current["paper_ids"])}
