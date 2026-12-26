"""Unified Full-Ecosystem Tool-Result SQLite WAL TTL Cache Gateway.

Extends the high-speed SQLite TTL cache beyond the 38 declarative HTTP connectors to cover:
- Biomni 200+ specialist Python tools (`biomni_ui/tools/biomni_tools.py`)
- ToolUniverse 2,700+ scientific tools (`biomni_ui/tools/tooluniverse_gateway.py`)
- External MCP servers (`biomni_ui/tools/mcp_client.py`) — STRICTLY read-only tools (`readOnlyHint=True`)

Strict safety boundaries:
1. Write, send, create, delete, upload, save, shell, and unannotated MCP tools ALWAYS bypass cache.
2. Error/timeout responses are never cached.
3. All hits/misses/bytes saved feed into `perf_stats` for live dashboard telemetry.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_TOOL_CACHE_DB = ROOT / "ui_data" / "tool_cache.db"

_LOCK = threading.Lock()
_CONNS: dict[str, sqlite3.Connection] = {}

DEFAULT_TTL_BY_SOURCE: dict[str, int] = {
    "biomni": 6 * 3600,       # 6 hours for Biomni DB/literature lookups
    "tooluniverse": 6 * 3600, # 6 hours for ToolUniverse queries
    "mcp": 900,               # 15 minutes for external read-only MCP calls
}

_MUTATING_RE = re.compile(
    r"(?:^|_)(write|create|delete|remove|drop|send|post|update|put|patch|upload|save|exec|shell|bash|run_code|install|download|plot|draw|render|export|edit|modify|set|add|insert|append|draft|propose|kill|launch|open|click|type)(?:_|$)",
    re.I,
)
_READONLY_RE = re.compile(
    r"(?:^|_)(query|get|search|fetch|find|list|lookup|retrieve|describe|info|check|verify|resolve|annotate|predict|map|parse|read|count|stats|summary|literature|pubmed|uniprot|ensembl|clinvar|gnomad|chembl|pubchem|pdb|kegg|reactome|string|opentargets|clinicaltrials|fda|gwas|hgnc|geo|ols|blast|alphafold|biorxiv|arxiv|crossref|openalex)(?:_|$)",
    re.I,
)
_ERROR_PREFIXES = (
    "Tool ",
    "ToolUniverse failed",
    "ToolUniverse tool ",
    "MCP call failed",
    "MCP server ",
    "Could not load tool",
    "The tool reported an error:",
    "No tool named ",
    "Error:",
)


def _db_path(db_path: Path | None = None) -> Path:
    if db_path is not None:
        return db_path
    env = os.environ.get("MPB_TOOL_CACHE_DB", "").strip()
    return Path(env) if env else DEFAULT_TOOL_CACHE_DB


def _conn(db_path: Path | None = None) -> sqlite3.Connection:
    p = _db_path(db_path)
    key = str(p.resolve())
    with _LOCK:
        c = _CONNS.get(key)
        if c is not None:
            return c
        p.parent.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(str(p), check_same_thread=False, timeout=10.0)
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA synchronous=NORMAL")
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS tool_cache (
                cache_key TEXT PRIMARY KEY,
                source TEXT NOT NULL,
                tool_name TEXT NOT NULL,
                result_text TEXT NOT NULL,
                result_bytes INTEGER NOT NULL,
                created_at REAL NOT NULL,
                expires_at REAL NOT NULL
            )
            """
        )
        c.execute("CREATE INDEX IF NOT EXISTS idx_tool_cache_exp ON tool_cache(expires_at)")
        c.commit()
        _CONNS[key] = c
        return c


def close_tool_cache(db_path: Path | None = None) -> None:
    """Close SQLite connection(s) cleanly (used on shutdown and Windows temp cleanup)."""
    with _LOCK:
        if db_path is not None:
            key = str(db_path.resolve())
            c = _CONNS.pop(key, None)
            if c is not None:
                c.close()
        else:
            for c in list(_CONNS.values()):
                try:
                    c.close()
                except Exception:
                    pass
            _CONNS.clear()


def is_cacheable_tool(source: str, tool_name: str, *, read_only_hint: bool | None = None) -> bool:
    """Determine if a tool invocation is strictly read-only and safe for TTL caching."""
    src = (source or "").strip().lower()
    name = (tool_name or "").strip()
    if not name:
        return False
    if src == "mcp":
        # External MCP tools are ONLY cached when explicitly annotated readOnlyHint=True
        return read_only_hint is True and not _MUTATING_RE.search(name)
    if read_only_hint is False:
        return False
    if _MUTATING_RE.search(name):
        return False
    if read_only_hint is True:
        return True
    return bool(_READONLY_RE.search(name))


def make_cache_key(source: str, tool_name: str, arguments: dict[str, Any] | None = None) -> str:
    payload = {
        "s": (source or "").strip().lower(),
        "t": (tool_name or "").strip(),
        "a": arguments or {},
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _looks_like_error(text: str) -> bool:
    s = (text or "").strip()
    if not s or s == "(the tool gave no output)":
        return True
    if any(s.startswith(p) for p in _ERROR_PREFIXES):
        return True
    if s.startswith("No ontology term found for:"):
        return True
    if s.startswith("{") and '"status": "error"' in s[:300]:
        return True
    return False


def _record_metric(source: str, *, hit: bool, saved_bytes: int = 0) -> None:
    try:
        from biomni_ui.core import perf_stats

        perf_stats.record_tool_cache(source=source, hit=hit, saved_bytes=saved_bytes)
    except Exception:
        pass


def get_or_run(
    source: str,
    tool_name: str,
    arguments: dict[str, Any] | None,
    runner: Callable[[], str],
    *,
    read_only_hint: bool | None = None,
    ttl_seconds: int | None = None,
    db_path: Path | None = None,
) -> str:
    """Return cached result for read-only tools or invoke `runner()` and persist valid output."""
    if os.environ.get("MPB_DISABLE_TOOL_CACHE", "").strip() in ("1", "true", "yes"):
        return runner()
    if not is_cacheable_tool(source, tool_name, read_only_hint=read_only_hint):
        return runner()

    key = make_cache_key(source, tool_name, arguments)
    now = time.time()
    try:
        c = _conn(db_path)
        with _LOCK:
            row = c.execute(
                "SELECT result_text, result_bytes, expires_at FROM tool_cache WHERE cache_key = ?",
                (key,),
            ).fetchone()
            if row:
                text, nbytes, exp = row
                if float(exp) >= now:
                    _record_metric(source, hit=True, saved_bytes=int(nbytes or len(str(text).encode("utf-8"))))
                    return str(text)
                c.execute("DELETE FROM tool_cache WHERE cache_key = ?", (key,))
                c.commit()
    except Exception:
        pass

    _record_metric(source, hit=False, saved_bytes=0)
    result = runner()
    if isinstance(result, str) and not _looks_like_error(result):
        ttl = int(ttl_seconds or DEFAULT_TTL_BY_SOURCE.get(source, 3600))
        encoded_len = len(result.encode("utf-8", errors="ignore"))
        if ttl > 0 and encoded_len <= 512_000:
            try:
                c = _conn(db_path)
                with _LOCK:
                    c.execute(
                        """
                        INSERT OR REPLACE INTO tool_cache
                        (cache_key, source, tool_name, result_text, result_bytes, created_at, expires_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (key, source, tool_name, result, encoded_len, now, now + ttl),
                    )
                    c.commit()
            except Exception:
                pass
    return result


def cache_stats(*, db_path: Path | None = None) -> dict[str, Any]:
    p = _db_path(db_path)
    if not p.is_file():
        return {"entries": 0, "bytes": 0, "by_source": {}, "db_path": str(p)}
    try:
        c = _conn(db_path)
        now = time.time()
        with _LOCK:
            row = c.execute(
                "SELECT COUNT(*), COALESCE(SUM(result_bytes), 0) FROM tool_cache WHERE expires_at >= ?",
                (now,),
            ).fetchone()
            by_src = {
                str(r[0]): int(r[1])
                for r in c.execute(
                    "SELECT source, COUNT(*) FROM tool_cache WHERE expires_at >= ? GROUP BY source",
                    (now,),
                ).fetchall()
            }
        return {
            "entries": int(row[0] or 0),
            "bytes": int(row[1] or 0),
            "by_source": by_src,
            "db_path": str(p),
        }
    except Exception:
        return {"entries": 0, "bytes": 0, "by_source": {}, "db_path": str(p)}


def prune_expired(*, db_path: Path | None = None) -> int:
    try:
        c = _conn(db_path)
        with _LOCK:
            cur = c.execute("DELETE FROM tool_cache WHERE expires_at < ?", (time.time(),))
            c.commit()
            return int(cur.rowcount or 0)
    except Exception:
        return 0
