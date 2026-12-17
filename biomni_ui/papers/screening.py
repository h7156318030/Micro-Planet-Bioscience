"""4-Way Concurrent Literature Screening Engine with System-1 (`Jev`) Classifier & SQLite Checkpoint Resume.

Inspired by Open-Science's `@aipoch/literature-screening` + `packages/providers/dist/providers/classification.js`:
- Supports ultra-fast System-1 classification endpoints (`Jev` via Typesafe / OpenRouter / OpenCode Zen
  `jev-1.13`, `jev-1.14`, `jev-1.13-free`, `jev-latest`) with automatic fallback to fast heuristic/LLM scoring.
- Screens paper lists concurrently (4 workers) into calibrated verdicts (`match` | `no-match` | `uncertain`)
  with confidence probabilities.
- Persists SHA-256 checkpoints in SQLite (`ui_data/screening_checkpoints.db`) so re-runs skip already-screened papers.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Callable

import httpx

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_DB = ROOT / "ui_data" / "screening_checkpoints.db"
_LOCK = threading.Lock()

# System-1 fast classification providers (matching Open-Science classification.js)
JEV_PROVIDERS: dict[str, dict[str, Any]] = {
    "typesafe": {
        "endpoint": "https://api.typesafe.ai/v1/systemone",
        "models": ["jev-latest", "jev-preview"],
        "env_key": "TYPESAFE_API_KEY",
    },
    "openrouter": {
        "endpoint": "https://openrouter.ai/api/alpha/decisions",
        "models": ["typesafe/jev-1.13", "typesafe/jev-1.14"],
        "env_key": "OPENROUTER_API_KEY",
    },
    "opencode": {
        "endpoint": "https://opencode.ai/zen/v1/systemone",
        "models": ["jev-1.13", "jev-1.13-free"],
        "env_key": "OPENCODE_API_KEY",
    },
}

VERDICTS = ("match", "no-match", "uncertain")


def detect_jev_provider() -> dict[str, Any] | None:
    """Return active System-1 Jev provider config if an API key is configured in the environment."""
    for pid, cfg in JEV_PROVIDERS.items():
        key = os.environ.get(cfg["env_key"], "").strip()
        if key:
            return {"provider": pid, "endpoint": cfg["endpoint"], "model": cfg["models"][0], "api_key": key}
    return None


def _classify_via_jev(item: dict[str, Any], criterion: str, cfg: dict[str, Any]) -> dict[str, Any]:
    prompt = (
        f"Inclusion criterion: {criterion}\n\n"
        f"Title: {item.get('title', '')}\n"
        f"Abstract: {str(item.get('abstract', ''))[:1500]}"
    )
    payload = {
        "model": cfg["model"],
        "input": prompt,
        "choices": list(VERDICTS),
    }
    headers = {
        "Authorization": f"Bearer {cfg['api_key']}",
        "Content-Type": "application/json",
    }
    with httpx.Client(timeout=12.0) as client:
        r = client.post(cfg["endpoint"], headers=headers, json=payload)
        r.raise_for_status()
        data = r.json()
    verdict = str(data.get("choice") or data.get("verdict") or "uncertain").strip().lower()
    if verdict not in VERDICTS:
        verdict = "uncertain"
    probs = data.get("probabilities") if isinstance(data.get("probabilities"), dict) else {verdict: 0.85}
    return {"verdict": verdict, "probabilities": probs, "model": cfg["model"], "engine": f"jev:{cfg['provider']}"}


def _classify_heuristic(item: dict[str, Any], criterion: str) -> dict[str, Any]:
    """Deterministic fast lexical scorer when no System-1 Jev key or custom classifier is provided."""
    crit_tokens = {w.lower() for w in re.findall(r"[a-z0-9_+-]{3,}|[\u4e00-\u9fff]{2,}", criterion or "", re.I)}
    stop = {"and", "the", "for", "with", "from", "that", "this", "into", "using", "study", "studies", "papers", "paper"}
    crit_tokens -= stop
    hay = f"{item.get('title', '')} {item.get('abstract', '')} {item.get('journal', '')}".lower()
    if not crit_tokens:
        return {"verdict": "uncertain", "probabilities": {"match": 0.34, "no-match": 0.33, "uncertain": 0.33}, "model": "lexical-fast", "engine": "heuristic"}
    hits = sum(1 for tok in crit_tokens if tok in hay)
    ratio = hits / max(1, len(crit_tokens))
    if ratio >= 0.55:
        p_match = round(min(0.95, 0.55 + ratio * 0.4), 3)
        return {"verdict": "match", "probabilities": {"match": p_match, "no-match": round((1 - p_match) * 0.3, 3), "uncertain": round((1 - p_match) * 0.7, 3)}, "model": "lexical-fast", "engine": "heuristic"}
    if ratio <= 0.15:
        p_no = round(min(0.92, 0.75 + (0.15 - ratio)), 3)
        return {"verdict": "no-match", "probabilities": {"match": round((1 - p_no) * 0.25, 3), "no-match": p_no, "uncertain": round((1 - p_no) * 0.75, 3)}, "model": "lexical-fast", "engine": "heuristic"}
    return {"verdict": "uncertain", "probabilities": {"match": round(ratio, 3), "no-match": round(1 - ratio - 0.15, 3), "uncertain": 0.35}, "model": "lexical-fast", "engine": "heuristic"}


def _digest(item: dict[str, Any], criterion: str) -> str:
    body = json.dumps(
        {"c": criterion.strip().lower(), "id": item.get("pmid") or item.get("doi") or item.get("title", ""), "t": item.get("title", "")},
        sort_keys=True,
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(body).hexdigest()


def _db(db_path: Path = DEFAULT_DB) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(db_path), check_same_thread=False, timeout=10.0)
    c.execute("PRAGMA journal_mode=WAL")
    c.execute(
        """
        CREATE TABLE IF NOT EXISTS screening_results (
            digest TEXT PRIMARY KEY,
            item_id TEXT NOT NULL,
            verdict TEXT NOT NULL,
            probabilities TEXT NOT NULL,
            model TEXT NOT NULL,
            engine TEXT NOT NULL,
            updated_at REAL NOT NULL
        )
        """
    )
    c.commit()
    return c


def screen_papers(
    papers: list[dict[str, Any]],
    criterion: str,
    *,
    max_workers: int = 4,
    classifier_fn: Callable[[dict[str, Any], str], dict[str, Any]] | None = None,
    db_path: Path = DEFAULT_DB,
) -> dict[str, Any]:
    """Screen a batch of papers with 4-way concurrency + SQLite SHA-256 checkpoint resume."""
    t0 = time.perf_counter()
    jev_cfg = detect_jev_provider() if classifier_fn is None else None
    conn = _db(db_path)
    try:
        results: list[dict[str, Any]] = [{}] * len(papers)
        pending: list[tuple[int, str, dict[str, Any]]] = []
        cached_hits = 0

        for idx, item in enumerate(papers):
            dg = _digest(item, criterion)
            with _LOCK:
                row = conn.execute(
                    "SELECT verdict, probabilities, model, engine FROM screening_results WHERE digest = ?",
                    (dg,),
                ).fetchone()
            if row:
                cached_hits += 1
                results[idx] = {
                    **item,
                    "screening": {
                        "verdict": row[0],
                        "probabilities": json.loads(row[1]),
                        "model": row[2],
                        "engine": row[3],
                        "cached": True,
                    },
                }
            else:
                pending.append((idx, dg, item))

        def _score_one(job: tuple[int, str, dict[str, Any]]) -> tuple[int, str, dict[str, Any], dict[str, Any]]:
            idx, dg, item = job
            if classifier_fn is not None:
                sc = classifier_fn(item, criterion)
            elif jev_cfg is not None:
                try:
                    sc = _classify_via_jev(item, criterion, jev_cfg)
                except Exception:
                    sc = _classify_heuristic(item, criterion)
            else:
                sc = _classify_heuristic(item, criterion)
            return idx, dg, item, sc

        if pending:
            with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, min(max_workers, 4))) as pool:
                for idx, dg, item, sc in pool.map(_score_one, pending):
                    with _LOCK:
                        conn.execute(
                            """
                            INSERT OR REPLACE INTO screening_results
                            (digest, item_id, verdict, probabilities, model, engine, updated_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                dg,
                                str(item.get("pmid") or item.get("doi") or item.get("title") or idx)[:120],
                                sc["verdict"],
                                json.dumps(sc.get("probabilities") or {}),
                                str(sc.get("model") or ""),
                                str(sc.get("engine") or ""),
                                time.time(),
                            ),
                        )
                        conn.commit()
                    results[idx] = {**item, "screening": {**sc, "cached": False}}

        counts = {v: sum(1 for r in results if (r.get("screening") or {}).get("verdict") == v) for v in VERDICTS}
        return {
            "criterion": criterion,
            "total": len(results),
            "cached_hits": cached_hits,
            "newly_screened": len(pending),
            "counts": counts,
            "jev_configured": jev_cfg is not None,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
            "items": results,
        }
    finally:
        conn.close()
