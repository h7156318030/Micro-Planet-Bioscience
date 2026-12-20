"""Lightweight KB Folder Watcher (M5): detects newly added scientific files.

Pure-stdlib snapshot diffing (zero native C watchers) so it runs reliably on
Windows & macOS without extra dependencies or file-handle leaks.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path
from typing import Any

from biomni_ui.store.kb_autodiscover import SCIENTIFIC_EXTS

SNAPSHOT_FILE = Path(__file__).resolve().parents[2] / "ui_data" / "watcher_snapshots.json"
_LOCK = threading.Lock()


def _snapshot_path(snapshot_file: str | Path | None = None) -> Path:
    return Path(snapshot_file) if snapshot_file is not None else SNAPSHOT_FILE


def load_snapshots(snapshot_file: str | Path | None = None) -> dict[str, Any]:
    """Load persisted folder snapshots and seen alert fingerprints."""
    path = _snapshot_path(snapshot_file)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            folders = raw.get("folders") if isinstance(raw.get("folders"), dict) else {}
            seen = raw.get("seen_alerts") if isinstance(raw.get("seen_alerts"), dict) else {}
            return {"folders": folders, "seen_alerts": seen}
    except (OSError, ValueError):
        pass
    return {"folders": {}, "seen_alerts": {}}


def save_snapshots(state: dict[str, Any], snapshot_file: str | Path | None = None) -> None:
    """Persist folder snapshots atomically to disk."""
    path = _snapshot_path(snapshot_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Keep seen_alerts bounded so state never grows without limit
    seen = dict(state.get("seen_alerts") or {})
    if len(seen) > 500:
        newest = sorted(seen.items(), key=lambda kv: float(kv[1] or 0), reverse=True)[:400]
        seen = dict(newest)
    payload = {"folders": state.get("folders") or {}, "seen_alerts": seen, "updated_at": round(time.time(), 2)}
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _alert_fingerprint(folder_path: str, cur_snapshot: dict[str, float], new_files: list[str]) -> str:
    parts = [folder_path] + [f"{rel}:{cur_snapshot.get(rel, 0)}" for rel in sorted(new_files)]
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:16]


def snapshot_folder(folder: str | Path, *, max_files: int = 500) -> dict[str, float]:
    """Return {relative_path: mtime} for scientific files in folder (non-destructive)."""
    root = Path(folder)
    if not root.is_dir():
        return {}
    snap: dict[str, float] = {}
    count = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d.lower() not in {"node_modules", "__pycache__", ".git"}]
        for fn in filenames:
            if count >= max_files:
                return snap
            ext = Path(fn).suffix.lower()
            if ext not in SCIENTIFIC_EXTS:
                continue
            fp = Path(dirpath) / fn
            try:
                rel = str(fp.relative_to(root))
                snap[rel] = round(fp.stat().st_mtime, 2)
                count += 1
            except OSError:
                continue
    return snap


def detect_new_files(previous: dict[str, float], current: dict[str, float]) -> list[str]:
    """Return newly added or newly updated relative file paths."""
    changed: list[str] = []
    for rel, mtime in current.items():
        if rel not in previous or mtime > previous[rel] + 0.5:
            changed.append(rel)
    changed.sort()
    return changed


def build_suggestion_cards(folder_name: str, new_files: list[str]) -> list[dict[str, Any]]:
    """Turn newly detected research files into proactive inbox suggestion cards."""
    if not new_files:
        return []
    now = round(time.time(), 2)
    sample = ", ".join(new_files[:4])
    more = f" (+{len(new_files) - 4} more)" if len(new_files) > 4 else ""
    return [{
        "kind": "kb_watcher_update",
        "title": f"{len(new_files)} new research file(s) in {folder_name}",
        "summary": f"Detected: {sample}{more}. Index & summarize key findings?",
        "files": new_files[:20],
        "action": "index_and_summarize",
        "requires_approval": True,
        "created_at": now,
    }]


def scan_folders(
    folders: list[dict[str, Any]] | None = None,
    *,
    snapshot_file: str | Path | None = None,
    persist: bool = True,
    baseline_on_first: bool = True,
) -> dict[str, Any]:
    """Scan watched library folders against persisted snapshots and emit deduplicated cards."""
    if folders is None:
        try:
            from biomni_ui.store import libraries

            folders = list(libraries.libraries())
        except Exception:
            folders = []

    cards: list[dict[str, Any]] = []
    with _LOCK:
        state = load_snapshots(snapshot_file)
        folder_snaps: dict[str, dict[str, float]] = state["folders"]
        seen_alerts: dict[str, float] = state["seen_alerts"]
        now = round(time.time(), 2)

        for lib in folders:
            p = str(lib.get("path") or "").strip()
            if not p:
                continue
            cur = snapshot_folder(p)
            prev = folder_snaps.get(p)
            folder_snaps[p] = cur
            if prev is None:
                if baseline_on_first or not cur:
                    continue
                prev = {}
            new_files = detect_new_files(prev, cur)
            if not new_files:
                continue
            fp = _alert_fingerprint(p, cur, new_files)
            if fp in seen_alerts:
                continue
            seen_alerts[fp] = now
            name = str(lib.get("name") or Path(p).name or p)
            for card in build_suggestion_cards(name, new_files):
                card["folder_path"] = p
                card["folder_name"] = name
                card["fingerprint"] = fp
                if lib.get("id"):
                    card["library_id"] = str(lib["id"])
                cards.append(card)

        if persist:
            save_snapshots({"folders": folder_snaps, "seen_alerts": seen_alerts}, snapshot_file)

    return {"watched_folders": len(folders), "suggestions": cards, "count": len(cards)}
