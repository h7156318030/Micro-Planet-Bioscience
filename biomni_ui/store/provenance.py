"""Artifact Provenance DAG Store (inspired by Open-Science `src/main/artifacts/artifact-provenance-graph.ts`).

Records reproducible lineage for every generated chart, table, dataset, or report:
  input_files (with hashes) + exact code snippet + tool_calls -> output artifact (path + SHA-256)
Enables one-click provenance lookup and reproducible code reconstruction per artifact.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_DB = ROOT / "ui_data" / "provenance.db"
_LOCK = threading.Lock()


def _db_path() -> Path:
    env = os.environ.get("MPB_PROVENANCE_DB", "").strip()
    return Path(env) if env else DEFAULT_DB


def _conn(db_path: Path | None = None) -> sqlite3.Connection:
    p = db_path or _db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(p), check_same_thread=False, timeout=10.0)
    c.execute("PRAGMA journal_mode=WAL")
    c.execute(
        """
        CREATE TABLE IF NOT EXISTS artifact_provenance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id TEXT NOT NULL,
            task_id TEXT NOT NULL,
            artifact_path TEXT NOT NULL,
            artifact_name TEXT NOT NULL,
            artifact_sha256 TEXT NOT NULL,
            artifact_bytes INTEGER NOT NULL,
            input_files_json TEXT NOT NULL,
            tool_calls_json TEXT NOT NULL,
            code_snippet TEXT NOT NULL,
            model TEXT NOT NULL,
            created_at REAL NOT NULL
        )
        """
    )
    c.execute("CREATE INDEX IF NOT EXISTS idx_prov_conv ON artifact_provenance(conversation_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_prov_path ON artifact_provenance(artifact_path)")
    c.commit()
    return c


def _sha256_file(path: Path) -> tuple[str, int]:
    if not path.is_file():
        return "", 0
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(131072)
            if not chunk:
                break
            size += len(chunk)
            h.update(chunk)
    return h.hexdigest(), size


def record_artifact(
    *,
    conversation_id: str,
    task_id: str,
    artifact_path: str | Path,
    input_files: list[str] | None = None,
    tool_calls: list[str] | None = None,
    code_snippet: str = "",
    model: str = "",
    db_path: Path | None = None,
) -> dict[str, Any]:
    p = Path(artifact_path)
    sha, size = _sha256_file(p)
    now = time.time()
    inp = [{"path": str(x), "sha256": _sha256_file(Path(x))[0][:16]} for x in (input_files or [])[:20]]
    tools = [str(t) for t in (tool_calls or [])[:30]]
    c = _conn(db_path)
    try:
        with _LOCK:
            cur = c.execute(
                """
                INSERT INTO artifact_provenance
                (conversation_id, task_id, artifact_path, artifact_name, artifact_sha256, artifact_bytes,
                 input_files_json, tool_calls_json, code_snippet, model, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    conversation_id,
                    task_id,
                    str(p),
                    p.name,
                    sha,
                    size,
                    json.dumps(inp, ensure_ascii=False),
                    json.dumps(tools, ensure_ascii=False),
                    (code_snippet or "")[:16_000],
                    model or "",
                    now,
                ),
            )
            c.commit()
            rid = int(cur.lastrowid or 0)
    finally:
        c.close()
    return {
        "id": rid,
        "conversation_id": conversation_id,
        "task_id": task_id,
        "artifact_path": str(p),
        "artifact_name": p.name,
        "artifact_sha256": sha,
        "artifact_bytes": size,
        "input_files": inp,
        "tool_calls": tools,
        "model": model,
        "created_at": now,
    }


def _row_to_dict(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "id": row[0],
        "conversation_id": row[1],
        "task_id": row[2],
        "artifact_path": row[3],
        "artifact_name": row[4],
        "artifact_sha256": row[5],
        "artifact_bytes": row[6],
        "input_files": json.loads(row[7] or "[]"),
        "tool_calls": json.loads(row[8] or "[]"),
        "code_snippet": row[9],
        "model": row[10],
        "created_at": row[11],
    }


def get_by_path(artifact_path: str, *, db_path: Path | None = None) -> list[dict[str, Any]]:
    c = _conn(db_path)
    try:
        rows = c.execute(
            """
            SELECT id, conversation_id, task_id, artifact_path, artifact_name, artifact_sha256,
                   artifact_bytes, input_files_json, tool_calls_json, code_snippet, model, created_at
            FROM artifact_provenance WHERE artifact_path = ? ORDER BY created_at DESC LIMIT 20
            """,
            (str(artifact_path),),
        ).fetchall()
        return [_row_to_dict(r) for r in rows]
    finally:
        c.close()


def list_for_conversation(conversation_id: str, *, db_path: Path | None = None) -> list[dict[str, Any]]:
    c = _conn(db_path)
    try:
        rows = c.execute(
            """
            SELECT id, conversation_id, task_id, artifact_path, artifact_name, artifact_sha256,
                   artifact_bytes, input_files_json, tool_calls_json, code_snippet, model, created_at
            FROM artifact_provenance WHERE conversation_id = ? ORDER BY created_at DESC LIMIT 100
            """,
            (conversation_id,),
        ).fetchall()
        return [_row_to_dict(r) for r in rows]
    finally:
        c.close()
