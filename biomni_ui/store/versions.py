"""Versions of the result files a conversation produces, and the provenance of each version (Claude Science's artifact versions).

Each time a step leaves a result file in its conversation folder with new content, the new content is kept as a version:
- the bytes are stored once per content hash, in execution_trace/blobs/ (so a file saved twice with the same content is one blob);
- the version list for each file is in execution_trace/versions.json, with the task that wrote it and the time;
- restoring an older version copies it back as a new version, so history is never rewritten.

Provenance for a version comes from what already exists: the task's question and answer, its code steps, its tool receipts
(execution log), the model and effort it used, and its review, if any. Nothing here calls a model.
"""

from __future__ import annotations

import hashlib
import json
import platform
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Any

MAX_VERSIONED_BYTES = 50_000_000  # larger files are listed but their versions are not kept
_lock = threading.Lock()


def _trace(conv_dir: Path) -> Path:
    d = Path(conv_dir) / "execution_trace"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _index_path(conv_dir: Path) -> Path:
    return _trace(conv_dir) / "versions.json"


def _read_index(conv_dir: Path) -> dict[str, Any]:
    try:
        return json.loads(_index_path(conv_dir).read_text(encoding="utf-8")).get("files", {})
    except (OSError, ValueError, AttributeError):
        return {}


def _write_index(conv_dir: Path, files: dict[str, Any]) -> None:
    tmp = _index_path(conv_dir).with_suffix(".tmp")
    tmp.write_text(json.dumps({"files": files}, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(_index_path(conv_dir))


def _relative(conv_dir: Path, file_path: Path) -> str | None:
    try:
        return Path(file_path).resolve().relative_to(Path(conv_dir).resolve()).as_posix()
    except ValueError:
        return None  # not inside this conversation's folder: not versioned here


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def record(conv_dir: Path, file_path: Path, task_id: str | None, reason: str = "", *, at: float | None = None, receipt_id: str = "") -> dict[str, Any] | None:
    """Keep the file's current content as a version when it differs from the latest one. Returns the version, or None if nothing changed.
    `receipt_id` names the tool call that wrote it (receipts.py), so the version can be traced to the exact step; `at` sets the time
    (a file found in the folder is dated by its own modification time)."""
    conv_dir = Path(conv_dir)
    rel = _relative(conv_dir, file_path)
    if rel is None or not Path(file_path).is_file():
        return None
    if Path(file_path).stat().st_size > MAX_VERSIONED_BYTES:
        return None
    # Copy first, then hash the copy: a file that is still being written (a log, a video being encoded) cannot end up stored under the hash
    # of an earlier moment. The version records the hash of exactly what was kept.
    blobs = _trace(conv_dir) / "blobs"
    blobs.mkdir(parents=True, exist_ok=True)
    staged = blobs / f".incoming-{threading.get_ident()}-{time.time_ns()}"
    try:
        shutil.copyfile(file_path, staged)
        size = staged.stat().st_size
        digest = _sha256(staged)
        with _lock:
            files = _read_index(conv_dir)
            history = files.setdefault(rel, [])
            if history and history[-1]["sha256"] == digest:
                return None
            blob = blobs / digest
            if not blob.exists():
                staged.replace(blob)
            version = _append_version(conv_dir, files, history, digest, size, task_id, reason, at, receipt_id)
    finally:
        if staged.exists():
            staged.unlink()
    return version


def _append_version(conv_dir: Path, files: dict[str, Any], history: list[dict[str, Any]], digest: str, size: int, task_id: str | None, reason: str,
                    at: float | None, receipt_id: str) -> dict[str, Any]:
    version = {
        "version": len(history) + 1,
        "sha256": digest,
        "size": size,
        "task_id": task_id or "",
        "time": at if at is not None else time.time(),
        "reason": reason,
    }
    if receipt_id:
        version["receipt_id"] = receipt_id
    history.append(version)
    _write_index(conv_dir, files)
    return version


def verify(conv_dir: Path) -> list[dict[str, Any]]:
    """Compare every versioned file with what is on disk and with its stored copy (P0-2). One row per file:
    same          the file is the latest version, and the stored copy is intact;
    changed       the file on disk differs from the latest version (edited outside the app, or by a step that did not report it);
    missing       the file is gone from the folder (its versions are still kept);
    blob_missing  the latest version has no stored copy (a file over the size limit, or the copy was deleted);
    blob_corrupt  the stored copy no longer matches its hash.
    Nothing is changed by this call."""
    conv_dir = Path(conv_dir)
    rows = []
    for rel, history in sorted(_read_index(conv_dir).items()):
        if not history or rel.startswith("execution_trace/"):  # the app's own run record (the trace notebook, this index) changes at every step: not a result
            continue
        latest = history[-1]
        row = {"path": rel, "version": latest["version"], "recorded_sha256": latest["sha256"], "disk_sha256": "", "status": "same", "note": ""}
        target = conv_dir / rel
        blob = blob_path(conv_dir, latest["sha256"])
        if blob is None:
            row["status"], row["note"] = "blob_missing", "The latest version has no stored copy."
        elif _sha256(blob) != latest["sha256"]:
            row["status"], row["note"] = "blob_corrupt", "The stored copy no longer matches its hash."
        if not target.is_file():
            if row["status"] == "same":
                row["status"], row["note"] = "missing", "The file is not in the folder any more; its versions are kept."
        else:
            row["disk_sha256"] = _sha256(target)
            if row["status"] == "same" and row["disk_sha256"] != latest["sha256"]:
                row["status"], row["note"] = "changed", "The file on disk differs from its latest version."
        rows.append(row)
    return rows


def sync(conv_dir: Path) -> list[dict[str, Any]]:
    """Keep files that changed outside the app as new versions ("changed outside the app"), so the history shows them. Returns the versions made."""
    made = []
    for row in verify(conv_dir):
        if row["status"] == "changed":
            version = record(conv_dir, Path(conv_dir) / row["path"], None, reason="changed outside the app")
            if version:
                made.append({"path": row["path"], **version})
    return made


def adopt(conv_dir: Path) -> list[str]:
    """Bring the result files of a folder that have no version history into it, as version 1 dated by the file's own modification time
    (older conversations, files from before versions were kept). Nothing is moved, rewritten or deleted: the folder is only read, and
    the new copies go to execution_trace/blobs. Safe to run again: a file that has a history is left alone. Returns the paths adopted."""
    from biomni_ui.agent import native_agent

    conv_dir = Path(conv_dir)
    known = set(_read_index(conv_dir))
    adopted = []
    for path, (mtime_ns, _size) in sorted(native_agent.snapshot(conv_dir).items()):
        rel = _relative(conv_dir, Path(path))
        if rel is None or rel.startswith("execution_trace/") or rel in known:
            continue
        if record(conv_dir, Path(path), None, reason="found in the folder (before versions were kept)", at=mtime_ns / 1e9):
            adopted.append(rel)
    return adopted


def migrate_all(conv_dirs: Any) -> dict[str, list[str]]:
    """`adopt` for every conversation folder given. A folder that fails is reported and the rest go on. Returns {folder name: paths adopted}."""
    out: dict[str, list[str]] = {}
    for d in conv_dirs:
        try:
            got = adopt(Path(d))
        except Exception as e:  # one damaged folder must not stop the others
            out[Path(d).name] = [f"error: {type(e).__name__}"]
            continue
        if got:
            out[Path(d).name] = got
    return out


def versions_of(conv_dir: Path, rel: str) -> list[dict[str, Any]]:
    return list(reversed(_read_index(conv_dir).get(rel, [])))  # newest first


def all_files(conv_dir: Path) -> dict[str, dict[str, Any]]:
    """Each versioned file with its latest version and how many versions it has."""
    out = {}
    for rel, history in _read_index(conv_dir).items():
        if history:
            out[rel] = {"path": rel, "latest": history[-1], "count": len(history)}
    return out


def blob_path(conv_dir: Path, sha256: str) -> Path | None:
    if not sha256 or not all(c in "0123456789abcdef" for c in sha256) or len(sha256) != 64:
        return None
    p = _trace(conv_dir) / "blobs" / sha256
    return p if p.is_file() else None


def restore(conv_dir: Path, rel: str, version_no: int) -> dict[str, Any]:
    """Copy an older version back over the file, recorded as a new version. Raises LookupError if there is no such version."""
    conv_dir = Path(conv_dir)
    history = _read_index(conv_dir).get(rel, [])
    match = next((v for v in history if v["version"] == version_no), None)
    blob = blob_path(conv_dir, match["sha256"]) if match else None
    if match is None or blob is None:
        raise LookupError("No such version")
    target = conv_dir / rel
    shutil.copyfile(blob, target)
    return record(conv_dir, target, None, reason=f"restored from version {version_no}") or {}


def provenance(conv_dir: Path, rel: str, version_no: int, task: dict[str, Any] | None, task_events: list[dict[str, Any]],
               receipts: list[dict[str, Any]], inputs: list[dict[str, str]] | None = None) -> dict[str, Any]:
    """The record of how a version was made. `task` is the task that wrote it (with its prompt), `task_events` its events,
    `receipts` the tool-call receipts made during it, `inputs` what the task was given (task_inputs.py). Missing pieces are
    empty, never invented."""
    history = _read_index(conv_dir).get(rel, [])
    version = next((v for v in history if v["version"] == version_no), None)
    if version is None:
        raise LookupError("No such version")
    produced_by = next((r for r in receipts if version.get("receipt_id") and r.get("id") == version["receipt_id"]), None)  # the exact step, when it was recorded
    model = next((e for e in task_events if e.get("type") == "llm"), {})
    answer = next((e.get("text", "") for e in task_events if e.get("type") == "answer"), "")
    review = next((e.get("text", "") for e in task_events if e.get("type") == "review"), None)
    # The code steps of the task, and which of them produced this file: a step is the one whose observation lists the file.
    code: list[dict[str, Any]] = []
    last = None
    name = rel.rsplit("/", 1)[-1]
    for e in task_events:
        if e.get("type") == "code":
            code.append({"title": e.get("code", "").splitlines()[0][:120] if e.get("code") else "", "language": e.get("language", ""),
                         "code": e.get("code", ""), "produced": False})
            last = len(code) - 1
        elif e.get("type") == "observation" and last is not None:
            if any(a.get("path") == rel or a.get("name") == name for a in (e.get("artifacts") or [])):
                code[last]["produced"] = True
    return {
        "path": rel,
        "version": version,
        "produced_by": ({"tool": produced_by.get("tool"), "time": produced_by.get("time"), "arguments": produced_by.get("arguments"),
                         "result_sha256": produced_by.get("result_sha256")} if produced_by else None),
        "task": {"id": (task or {}).get("id", version.get("task_id", "")), "prompt": (task or {}).get("prompt", ""), "created": (task or {}).get("created")},
        "messages": {"question": (task or {}).get("prompt", ""), "answer": answer},
        "inputs": list(inputs or []),
        "code": code,
        "execution_log": [{"tool": r.get("tool"), "time": r.get("time"), "summary": r.get("summary", ""), "result_sha256": r.get("result_sha256"),
                           "failed": r.get("failed", False)} for r in receipts],
        "environment": {"python": sys.version.split()[0], "platform": platform.platform(), "model": model.get("model"), "effort": model.get("effort")},
        "review": review,
    }
