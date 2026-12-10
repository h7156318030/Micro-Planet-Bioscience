"""Collections: named groups of papers in the library (合集). A paper can be in several collections; removing a collection never removes
a paper from the library. Stored in ui_data/collections.json (plain JSON: no keys or secrets in it).

A collection is either one the user fills by hand, or a smart one: it keeps a rule (tags, status, years, journal, words, type, rating, PDF)
and holds whatever papers match it now, so a paper added tomorrow joins it by itself. The papers of a smart collection are not stored."""

from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path
from typing import Any

FILE = Path(__file__).resolve().parent.parent.parent / "ui_data" / "collections.json"
MAX_NAME = 80
MAX_PAPERS = 2000
_lock = threading.Lock()


def _read(path: Path) -> list[dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [c for c in data if isinstance(c, dict) and c.get("id")] if isinstance(data, list) else []


def _write(path: Path, items: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def _clean_name(name: str) -> str:
    out = " ".join(str(name or "").split())[:MAX_NAME]
    if not out:
        raise ValueError("A collection needs a name.")
    return out


def _clean_ids(ids: Any) -> list[str]:
    if not isinstance(ids, list):
        raise ValueError("The papers must be a list.")
    out = list(dict.fromkeys(str(x) for x in ids if str(x)))
    if len(out) > MAX_PAPERS:
        raise ValueError("Too many papers in one collection.")
    return out


RULE_KEYS = ("tags", "status", "year_from", "year_to", "journal", "words", "doc_type", "min_rating", "has_pdf")


def clean_rule(rule: Any) -> dict[str, Any]:
    """A smart collection's rule as stored: known keys only, trimmed. Raises ValueError when it asks for nothing (it would match every paper)."""
    if not isinstance(rule, dict):
        raise ValueError("The rule must be an object.")
    out: dict[str, Any] = {}
    tags = rule.get("tags")
    if isinstance(tags, str):
        tags = [t for t in tags.split(",")]
    tags = [" ".join(str(t).split())[:40] for t in (tags or []) if str(t).strip()]
    if tags:
        out["tags"] = list(dict.fromkeys(tags))[:20]
    for key in ("status", "journal", "words", "doc_type"):
        v = " ".join(str(rule.get(key) or "").split())[:200]
        if v:
            out[key] = v
    for key in ("year_from", "year_to"):
        v = str(rule.get(key) or "").strip()
        if v:
            if not (v.isdigit() and len(v) == 4):
                raise ValueError("A year must be four digits.")
            out[key] = v
    try:
        stars = int(rule.get("min_rating") or 0)
    except (TypeError, ValueError) as e:
        raise ValueError("The rating must be a number from 1 to 5.") from e
    if stars:
        if not 1 <= stars <= 5:
            raise ValueError("The rating must be a number from 1 to 5.")
        out["min_rating"] = stars
    if rule.get("has_pdf"):
        out["has_pdf"] = True
    if not out:
        raise ValueError("Give at least one condition for a smart collection.")
    return out


def _default_match(rule: dict[str, Any]) -> list[str]:
    from biomni_ui.papers import papers

    return papers.match_rule(rule)


def _view(c: dict[str, Any], match: Any) -> dict[str, Any]:
    rule = c.get("rule") if isinstance(c.get("rule"), dict) and c.get("rule") else None
    ids = list(match(rule)) if rule else list(c.get("paper_ids", []))
    return {"id": c["id"], "name": c.get("name", ""), "paper_ids": ids, "count": len(ids), "created": c.get("created", 0), "rule": rule, "smart": bool(rule)}


def list_collections(path: Path = FILE, match: Any = None) -> list[dict[str, Any]]:
    """Every collection with its paper count, oldest first. A smart collection's papers are the ones its rule matches now."""
    with _lock:
        items = _read(path)
    return [_view(c, match or _default_match) for c in items]


def create(name: str, path: Path = FILE, rule: Any = None, match: Any = None) -> dict[str, Any]:
    with _lock:
        items = _read(path)
        item: dict[str, Any] = {"id": uuid.uuid4().hex[:12], "name": _clean_name(name), "paper_ids": [], "created": time.time()}
        if rule:
            item["rule"] = clean_rule(rule)
        items.append(item)
        _write(path, items)
    return _view(item, match or _default_match)


def update(collection_id: str, name: str | None = None, paper_ids: Any = None, path: Path = FILE, rule: Any = None, match: Any = None) -> dict[str, Any] | None:
    """Rename a collection, set its papers and/or change a smart collection's rule. None when the collection does not exist."""
    with _lock:
        items = _read(path)
        for c in items:
            if c["id"] == collection_id:
                if name is not None:
                    c["name"] = _clean_name(name)
                if paper_ids is not None:
                    if c.get("rule"):
                        raise ValueError("The papers of a smart collection come from its rule; change the rule instead.")
                    c["paper_ids"] = _clean_ids(paper_ids)
                if rule is not None:
                    if not c.get("rule"):
                        raise ValueError("Only a smart collection has a rule.")
                    c["rule"] = clean_rule(rule)
                _write(path, items)
                return _view(c, match or _default_match)
    return None


def delete(collection_id: str, path: Path = FILE) -> bool:
    with _lock:
        items = _read(path)
        kept = [c for c in items if c["id"] != collection_id]
        if len(kept) == len(items):
            return False
        _write(path, kept)
    return True
