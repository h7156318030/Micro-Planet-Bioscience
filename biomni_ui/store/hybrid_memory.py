"""Hybrid FTS5 + local TF-IDF cosine retrieval & bi-temporal fact resolution (M4).

Bridges `kb.search()` (SQLite FTS5) and `notes.list_items()` (user/agent memory notes)
with zero heavyweight external embedding dependencies.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

_TOKEN_RE = re.compile(r"[a-z0-9_+-]{2,}|[\u4e00-\u9fff]{1,2}", re.I)


def tokenize(text: str) -> list[str]:
    return [m.group(0).lower() for m in _TOKEN_RE.finditer(text or "")]


def _tfidf_vectors(docs: list[str]) -> list[dict[str, float]]:
    n = max(1, len(docs))
    tok_lists = [tokenize(d) for d in docs]
    df: Counter[str] = Counter()
    for toks in tok_lists:
        for t in set(toks):
            df[t] += 1
    vecs: list[dict[str, float]] = []
    for toks in tok_lists:
        if not toks:
            vecs.append({})
            continue
        tf = Counter(toks)
        total = float(len(toks))
        v = {t: (c / total) * (math.log((n + 1.0) / (df[t] + 1.0)) + 1.0) for t, c in tf.items()}
        vecs.append(v)
    return vecs


def cosine_sim(a: dict[str, float], b: dict[str, float]) -> float:
    if not a or not b:
        return 0.0
    common = set(a) & set(b)
    if not common:
        return 0.0
    dot = sum(a[k] * b[k] for k in common)
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def resolve_bitemporal_notes(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Annotate memory notes with bi-temporal `is_active` and `superseded_by` links.

    If two approved notes share the same category & high lexical overlap (>= 0.65),
    the newer note supersedes the older one without deleting history.
    """
    ordered = sorted(
        [dict(it) for it in items],
        key=lambda x: str(x.get("updated_at") or x.get("created_at") or ""),
        reverse=True,
    )
    texts = [str(it.get("text") or "") for it in ordered]
    vecs = _tfidf_vectors(texts)
    superseded_by: dict[int, str] = {}
    for i in range(len(ordered)):
        if i in superseded_by:
            continue
        cat_i = str(ordered[i].get("category") or "")
        id_i = str(ordered[i].get("id") or f"idx:{i}")
        for j in range(i + 1, len(ordered)):
            if j in superseded_by:
                continue
            if str(ordered[j].get("category") or "") != cat_i:
                continue
            if str(ordered[j].get("status") or "approved") != str(ordered[i].get("status") or "approved"):
                continue
            sim = cosine_sim(vecs[i], vecs[j])
            if sim >= 0.65:
                superseded_by[j] = id_i
    out: list[dict[str, Any]] = []
    for idx, it in enumerate(ordered):
        sup = superseded_by.get(idx)
        it["valid_from"] = it.get("created_at") or it.get("updated_at") or ""
        it["superseded_by"] = sup
        it["is_active"] = sup is None and str(it.get("status") or "approved") != "archived"
        out.append(it)
    return out


def hybrid_search(
    query: str,
    *,
    kb_results: list[dict[str, Any]] | None = None,
    note_items: list[dict[str, Any]] | None = None,
    include_superseded: bool = False,
    limit: int = 12,
) -> list[dict[str, Any]]:
    """Fuse KB FTS5 hits & memory notes with TF-IDF cosine reranking + bi-temporal filtering."""
    q = (query or "").strip()
    if not q:
        return []
    if kb_results is None:
        try:
            from biomni_ui.store import kb

            kb_results = kb.search(q, limit=max(limit, 10))
        except Exception:
            kb_results = []
    if note_items is None:
        try:
            from biomni_ui.store import notes

            note_items = notes.list_items()
        except Exception:
            note_items = []

    resolved_notes = resolve_bitemporal_notes(note_items)
    candidates: list[dict[str, Any]] = []
    for r in kb_results:
        candidates.append({
            "source": "kb",
            "id": str(r.get("id") or r.get("item_id") or ""),
            "title": str(r.get("title") or ""),
            "text": f"{r.get('title', '')} {r.get('subtitle', '')} {r.get('snippet', '')}",
            "kind": str(r.get("kind") or "document"),
            "is_active": True,
            "superseded_by": None,
            "raw": r,
        })
    for n in resolved_notes:
        if not include_superseded and not n["is_active"]:
            continue
        candidates.append({
            "source": "memory",
            "id": str(n.get("id") or ""),
            "title": str(n.get("category") or "note"),
            "text": str(n.get("text") or ""),
            "kind": "note",
            "is_active": n["is_active"],
            "superseded_by": n["superseded_by"],
            "raw": n,
        })

    if not candidates:
        return []

    vecs = _tfidf_vectors([q] + [c["text"] for c in candidates])
    qvec = vecs[0]
    scored: list[dict[str, Any]] = []
    for idx, c in enumerate(candidates):
        vec_score = cosine_sim(qvec, vecs[idx + 1])
        fts_bonus = 0.25 if c["source"] == "kb" else 0.0
        recency_bonus = 0.12 if c["is_active"] else -0.15
        score = round(vec_score + fts_bonus + recency_bonus, 4)
        if vec_score > 0.02 or c["source"] == "kb":
            scored.append({**c, "score": score, "cosine": round(vec_score, 4)})
    scored.sort(key=lambda x: (-x["score"], x["source"]))
    return scored[:limit]
