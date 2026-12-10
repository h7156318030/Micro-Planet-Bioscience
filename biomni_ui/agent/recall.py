"""Ranking for what the agent is given: SQLite's own full-text engine (FTS5, BM25 scoring) over the texts of notes and earlier tasks.

Terms are the ones notes.py already makes (Latin words and numbers, and two-character pieces of Chinese). FTS5's unicode61 tokenizer keeps a
run of Chinese characters as one token, so each term is written out as its own token and matched with OR. The index is built in memory for
each ranking: a few hundred short texts take a few milliseconds, so nothing is stored or migrated.

Why not the trigram tokenizer: it needs at least three characters in a query, and most Chinese words have two.
"""

from __future__ import annotations

import sqlite3
from typing import Iterable


def terms(text: str) -> set[str]:
    from biomni_ui.store import notes

    return notes._terms(text)


def rank(query: str, docs: Iterable[tuple[str, str]], limit: int | None = None) -> list[tuple[float, str]]:
    """(score, key) for each document that shares a term with the query, best first. Scores are positive; higher is better.
    `docs` are (key, text) pairs. A query with no usable term, or no documents, ranks nothing."""
    qt = terms(query)
    rows_in = [(str(k), " ".join(sorted(terms(t)))) for k, t in docs]
    if not qt or not rows_in:
        return []
    db = sqlite3.connect(":memory:")
    try:
        db.execute("CREATE VIRTUAL TABLE docs USING fts5(key UNINDEXED, body)")
        db.executemany("INSERT INTO docs (key, body) VALUES (?, ?)", rows_in)
        match = " OR ".join('"' + t.replace('"', '""') + '"' for t in sorted(qt))
        rows = db.execute("SELECT key, bm25(docs) FROM docs WHERE docs MATCH ? ORDER BY bm25(docs)", (match,)).fetchall()
    finally:
        db.close()
    ranked = [(-float(score), str(key)) for key, score in rows]
    return ranked[:limit] if limit else ranked


def shared(query: str, text: str) -> int:
    """How many terms the query and the text have in common."""
    return len(terms(query) & terms(text))
