"""Hybrid FTS5 + persistent SQLite TF-IDF/char-ngram retrieval & bi-temporal fact resolution (M4).

Bridges `kb.search()` (SQLite FTS5) and `notes.list_items()` (user/agent memory notes)
with zero heavyweight external embedding dependencies (using a persistent SQLite `kb_vectors`
index and opportunistic `sqlite_vec` support when installed).
"""

from __future__ import annotations

import json
import math
import re
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from typing import Any

_TOKEN_RE = re.compile(r"[a-z0-9_+-]{2,}|[\u4e00-\u9fff]{1,2}", re.I)
_WORD_ALNUM_RE = re.compile(r"[a-z0-9]+", re.I)
_NUM_RE = re.compile(r"\d+(?:\.\d+)?")

try:
    import sqlite_vec as _sqlite_vec  # type: ignore[import-not-found]
except Exception:  # noqa: BLE001
    _sqlite_vec = None

# Lightweight offline biomedical / data-analysis synonym normalization groups
_SYNONYM_GROUPS: tuple[tuple[str, ...], ...] = (
    ("plot", "plots", "plotting", "chart", "charts", "figure", "figures", "graph", "visualization", "volcano"),
    ("rna-seq", "rnaseq", "transcriptome", "transcriptomics", "expression", "deseq2", "pydeseq2", "differential"),
    ("scrna", "single-cell", "singlecell", "scanpy", "anndata", "seurat"),
    ("variant", "variants", "mutation", "mutations", "mutated", "snp", "snv", "clinvar", "vep"),
    ("protein", "proteins", "polypeptide", "uniprot", "pdb", "alphafold", "structure", "structural"),
    ("pathway", "pathways", "enrichment", "reactome", "kegg", "gsea", "gseapy", "go"),
    ("drug", "drugs", "compound", "compounds", "molecule", "molecules", "chembl", "pubchem", "ligand"),
    ("toxicity", "toxic", "hepatotoxicity", "hepatotoxic", "adverse", "safety", "dili"),
    ("trial", "trials", "clinical", "clinicaltrials", "nct", "efficacy", "phase"),
    ("cancer", "tumor", "tumour", "oncology", "carcinoma", "nsclc", "tcga"),
    ("protocol", "protocols", "sop", "procedure", "buffer", "assay", "method", "workflow"),
    ("guideline", "guidelines", "regulation", "regulations", "fda", "ema", "ich", "compliance"),
)
_SYNONYM_MAP: dict[str, str] = {}
for _grp in _SYNONYM_GROUPS:
    _canon = f"syn:{_grp[0]}"
    for _term in _grp:
        _SYNONYM_MAP[_term] = _canon


def tokenize(text: str) -> list[str]:
    return [m.group(0).lower() for m in _TOKEN_RE.finditer(text or "")]


def _semantic_features(text: str) -> dict[str, float]:
    """Build weighted sparse term + char-ngram + synonym features for fast offline matching."""
    feats: Counter[str] = Counter()
    toks = tokenize(text)
    for t in toks:
        feats[f"w:{t}"] += 2.0
        canon = _SYNONYM_MAP.get(t)
        if canon:
            feats[canon] += 1.4
    for w in _WORD_ALNUM_RE.findall((text or "").lower()):
        if len(w) >= 2:
            feats[f"w:{w}"] += 1.0
            canon = _SYNONYM_MAP.get(w)
            if canon:
                feats[canon] += 1.0
        if len(w) >= 4:
            for n in (3, 4):
                if len(w) >= n:
                    for i in range(len(w) - n + 1):
                        feats[f"g{n}:{w[i:i + n]}"] += 0.45
    norm = math.sqrt(sum(v * v for v in feats.values()))
    if norm <= 0.0:
        return {}
    return {k: round(v / norm, 6) for k, v in feats.items()}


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
    if len(a) > len(b):
        a, b = b, a
    dot = 0.0
    for k, va in a.items():
        vb = b.get(k)
        if vb is not None:
            dot += va * vb
    if dot == 0.0:
        return 0.0
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _dot_unit(a: dict[str, float], b: dict[str, float]) -> float:
    """Fast cosine for already L2-normalized sparse vectors."""
    if not a or not b:
        return 0.0
    if len(a) > len(b):
        a, b = b, a
    dot = 0.0
    for k, va in a.items():
        vb = b.get(k)
        if vb is not None:
            dot += va * vb
    return dot


def _parse_ts(val: Any) -> float:
    if val is None or val == "":
        return 0.0
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    if not s:
        return 0.0
    try:
        return float(s)
    except ValueError:
        pass
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        pass
    try:
        dt = datetime.strptime(s[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return 0.0


def _format_valid_from(it: dict[str, Any]) -> str:
    for key in ("created_at", "updated_at"):
        v = it.get(key)
        if isinstance(v, str) and v.strip():
            return v.strip()
    for key in ("created", "updated"):
        v = it.get(key)
        if isinstance(v, str) and v.strip():
            return v.strip()
        ts = _parse_ts(v)
        if ts > 0.0:
            return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return ""


def _norm_project(val: Any) -> str:
    if val in (None, "", "quick"):
        return ""
    return str(val).strip()


def resolve_bitemporal_notes(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Annotate memory notes with bi-temporal `is_active` and `superseded_by` links.

    Supports both (`updated`/`created`) numeric timestamps from `notes.py` and
    (`updated_at`/`created_at`) ISO strings, isolates comparisons by
    `(project_id, category, status)`, and protects user-authored (`source == "you"`)
    notes unless near-identical (`cosine >= 0.90`).
    """
    indexed = [(idx, dict(it)) for idx, it in enumerate(items)]
    indexed.sort(
        key=lambda pair: (
            _parse_ts(
                pair[1].get("updated")
                or pair[1].get("updated_at")
                or pair[1].get("created")
                or pair[1].get("created_at")
            ),
            _parse_ts(pair[1].get("created") or pair[1].get("created_at")),
            pair[0],
        ),
        reverse=True,
    )
    ordered = [pair[1] for pair in indexed]
    texts = [str(it.get("text") or "") for it in ordered]
    vecs = _tfidf_vectors(texts)
    superseded_by: dict[int, str] = {}
    for i in range(len(ordered)):
        if i in superseded_by:
            continue
        proj_i = _norm_project(ordered[i].get("project_id"))
        cat_i = str(ordered[i].get("category") or "General").strip().lower()
        status_i = str(ordered[i].get("status") or "approved")
        id_i = str(ordered[i].get("id") or f"idx:{i}")
        for j in range(i + 1, len(ordered)):
            if j in superseded_by:
                continue
            if _norm_project(ordered[j].get("project_id")) != proj_i:
                continue
            if str(ordered[j].get("category") or "General").strip().lower() != cat_i:
                continue
            if str(ordered[j].get("status") or "approved") != status_i:
                continue
            sim = cosine_sim(vecs[i], vecs[j])
            src_j = str(ordered[j].get("source") or "").strip().lower()
            if src_j == "you":
                if _NUM_RE.findall(texts[i]) != _NUM_RE.findall(texts[j]):
                    continue
                threshold = 0.90
            else:
                threshold = 0.65
            if sim >= threshold:
                superseded_by[j] = id_i
    out: list[dict[str, Any]] = []
    for idx, it in enumerate(ordered):
        sup = superseded_by.get(idx)
        it["valid_from"] = _format_valid_from(it)
        it["superseded_by"] = sup
        it["is_active"] = sup is None and str(it.get("status") or "approved") != "archived"
        out.append(it)
    return out


def _ensure_vector_table(db: sqlite3.Connection) -> None:
    db.execute(
        "CREATE TABLE IF NOT EXISTS kb_vectors ("
        "item_id TEXT PRIMARY KEY, "
        "updated REAL NOT NULL, "
        "vec_json TEXT NOT NULL)"
    )
    if _sqlite_vec is not None:
        try:
            db.enable_load_extension(True)
            _sqlite_vec.load(db)
            db.enable_load_extension(False)
            db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS kb_vec0 USING vec0(embedding float[64])")
        except Exception:
            pass


def sync_kb_vectors(db: sqlite3.Connection | None = None) -> dict[str, dict[str, float]]:
    """Persist and return sparse semantic/TF-IDF/char-ngram vectors for all `kb_items`."""
    from biomni_ui.store import notes

    own = db is None
    conn = notes._connect() if db is None else db
    try:
        _ensure_vector_table(conn)
        rows = conn.execute(
            "SELECT k.id, k.title, k.subtitle, k.body, k.updated, v.updated AS vec_updated, v.vec_json "
            "FROM kb_items k LEFT JOIN kb_vectors v ON v.item_id = k.id"
        ).fetchall()
        vectors: dict[str, dict[str, float]] = {}
        dirty = False
        active_ids: set[str] = set()
        for r in rows:
            iid = str(r["id"])
            active_ids.add(iid)
            k_upd = float(r["updated"] or 0.0)
            v_upd = float(r["vec_updated"] or -1.0)
            vec_raw = r["vec_json"]
            if vec_raw and v_upd >= k_upd:
                try:
                    vec = json.loads(vec_raw)
                    if isinstance(vec, dict):
                        vectors[iid] = {str(k): float(v) for k, v in vec.items()}
                        continue
                except (ValueError, TypeError):
                    pass
            doc_text = f"{r['title'] or ''} {r['subtitle'] or ''} {(r['body'] or '')[:4000]}"
            vec = _semantic_features(doc_text)
            vectors[iid] = vec
            conn.execute(
                "INSERT OR REPLACE INTO kb_vectors (item_id, updated, vec_json) VALUES (?,?,?)",
                (iid, k_upd, json.dumps(vec, separators=(",", ":"), ensure_ascii=False)),
            )
            dirty = True
        stale = [
            row["item_id"]
            for row in conn.execute("SELECT item_id FROM kb_vectors").fetchall()
            if row["item_id"] not in active_ids
        ]
        if stale:
            conn.executemany("DELETE FROM kb_vectors WHERE item_id = ?", [(sid,) for sid in stale])
            dirty = True
        if dirty:
            conn.commit()
        return vectors
    finally:
        if own:
            conn.close()


def _broad_kb_candidates(query: str, *, limit: int = 12) -> list[dict[str, Any]]:
    """Retrieve KB candidates via OR-token FTS5 + persistent SQLite `kb_vectors` cosine fallback."""
    from biomni_ui.store import kb

    kb._ensure()
    words = kb._words(query)
    qvec = _semantic_features(query)
    db = kb._db()
    try:
        clause, cargs = kb._on_clause("")
        where_sql = " WHERE " + " AND ".join(clause) if clause else ""
        fts_hits: set[str] = set()
        fts_words = [w for w in words if len(w) >= 3]
        if fts_words:
            match_expr = " OR ".join(kb._quote(w) for w in fts_words)
            try:
                fts_hits = {
                    r[0]
                    for r in db.execute("SELECT item_id FROM kb_fts WHERE kb_fts MATCH ?", (match_expr,)).fetchall()
                }
            except sqlite3.OperationalError:
                fts_hits = set()
        vectors = sync_kb_vectors(db)
        rows = db.execute(f"SELECT id, kind, title, subtitle, body FROM kb_items{where_sql}", cargs).fetchall()
    finally:
        db.close()

    scored_rows: list[tuple[float, dict[str, Any]]] = []
    for r in rows:
        iid = str(r["id"])
        title = str(r["title"] or "")
        subtitle = str(r["subtitle"] or "")
        body = str(r["body"] or "")
        vec = vectors.get(iid) or {}
        sim = _dot_unit(qvec, vec)
        in_fts = iid in fts_hits
        whole = f"{title}\n{subtitle}\n{body}".lower()
        word_hits = sum(1 for w in words if w in whole)
        if not in_fts and word_hits == 0 and sim < 0.06:
            continue
        snippet = kb._snippet(body, words) or kb._snippet(f"{title} {subtitle}", words)
        if not snippet:
            snippet = " ".join((body or subtitle or title)[:160].split())
        combined = sim + (0.15 if in_fts else 0.0) + (0.05 * word_hits)
        scored_rows.append((
            combined,
            {
                "id": iid,
                "kind": str(r["kind"] or "document"),
                "title": title,
                "subtitle": subtitle,
                "snippet": snippet,
                "score": round(combined, 4),
                "_vec_sim": round(sim, 4),
                "_in_fts": in_fts,
            },
        ))
    scored_rows.sort(key=lambda pair: -pair[0])
    return [row for _, row in scored_rows[: max(limit, 12)]]


def hybrid_search(
    query: str,
    *,
    kb_results: list[dict[str, Any]] | None = None,
    note_items: list[dict[str, Any]] | None = None,
    include_superseded: bool = False,
    limit: int = 12,
) -> list[dict[str, Any]]:
    """Fuse KB FTS5 + persistent vector hits & memory notes with TF-IDF cosine reranking + bi-temporal filtering."""
    q = (query or "").strip()
    if not q:
        return []
    if kb_results is None:
        try:
            from biomni_ui.store import kb

            exact = kb.search(q, limit=max(limit, 10))
            kb_results = [{**r, "_exact_fts": True} for r in exact]
            if len(kb_results) < limit:
                seen_ids = {str(r.get("id") or r.get("item_id") or "") for r in kb_results}
                for cand in _broad_kb_candidates(q, limit=max(limit * 2, 16)):
                    cid = str(cand.get("id") or "")
                    if cid and cid not in seen_ids:
                        kb_results.append(cand)
                        seen_ids.add(cid)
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
        snippet = str(r.get("snippet") or r.get("subtitle") or "")
        candidates.append({
            "source": "kb",
            "id": str(r.get("id") or r.get("item_id") or ""),
            "title": str(r.get("title") or ""),
            "snippet": snippet,
            "text": f"{r.get('title', '')} {r.get('subtitle', '')} {r.get('snippet', '')}",
            "kind": str(r.get("kind") or "document"),
            "is_active": True,
            "superseded_by": None,
            "_vec_sim": float(r.get("_vec_sim") or 0.0),
            "_exact_fts": bool(r.get("_exact_fts") or r.get("_in_fts")),
            "raw": r,
        })
    for n in resolved_notes:
        if not include_superseded and not n["is_active"]:
            continue
        ntext = str(n.get("text") or "")
        candidates.append({
            "source": "memory",
            "id": str(n.get("id") or ""),
            "title": str(n.get("category") or "note"),
            "snippet": ntext,
            "text": ntext,
            "kind": "note",
            "is_active": n["is_active"],
            "superseded_by": n["superseded_by"],
            "_vec_sim": 0.0,
            "_exact_fts": False,
            "raw": n,
        })

    if not candidates:
        return []

    vecs = _tfidf_vectors([q] + [c["text"] for c in candidates])
    qvec = vecs[0]
    qsem = _semantic_features(q)
    scored: list[dict[str, Any]] = []
    for idx, c in enumerate(candidates):
        tfidf_score = cosine_sim(qvec, vecs[idx + 1])
        sem_score = c["_vec_sim"] if c["_vec_sim"] > 0.0 else _dot_unit(qsem, _semantic_features(c["text"]))
        vec_score = max(tfidf_score, sem_score)
        fts_bonus = 0.25 if c["source"] == "kb" and c["_exact_fts"] else (0.12 if c["source"] == "kb" else 0.0)
        recency_bonus = 0.12 if c["is_active"] else -0.15
        score = round(vec_score + fts_bonus + recency_bonus, 4)
        if vec_score > 0.02 or (c["source"] == "kb" and c["_exact_fts"]):
            item = {k: v for k, v in c.items() if not k.startswith("_")}
            scored.append({**item, "score": score, "cosine": round(vec_score, 4)})
    scored.sort(key=lambda x: (-x["score"], x["source"]))
    return scored[:limit]


def project_kb_hits(query: str, project_id: str | None, *, limit: int = 3, min_cosine: float = 0.30) -> list[dict[str, Any]]:
    """Knowledge-base items a task may be shown: ONLY items the user linked to this project, and only when they really match the question.

    The whole library is never injected into a task (that mixed other projects' papers and files into unrelated work); the agent reaches the rest
    on purpose with its library tools. No project (a quick task) means no injection."""
    if not project_id or project_id == "quick" or not (query or "").strip():
        return []
    from biomni_ui.store import kb

    out: list[dict[str, Any]] = []
    for h in hybrid_search(query, note_items=[], include_superseded=False, limit=max(limit * 6, 18)):
        if h.get("source") != "kb" or float(h.get("cosine") or 0.0) < min_cosine:
            continue
        try:
            linked = any(l.get("level") == "project" and l.get("ref_id") == project_id for l in kb.links_of(str(h.get("id") or "")))
        except Exception:
            linked = False
        if linked:
            out.append(h)
            if len(out) >= limit:
                break
    return out
