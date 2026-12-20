"""Modular Knowledge Base v2 routes (M4): autodiscover & hybrid bi-temporal memory."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Query

from biomni_ui.store import hybrid_memory, kb_autodiscover

router = APIRouter(tags=["knowledge_v2"])


@router.get("/api/kb/autodiscover")
def api_kb_autodiscover(max_results: int = Query(15, ge=1, le=40)) -> dict[str, Any]:
    existing: set[str] = set()
    try:
        from biomni_ui.store import libraries

        existing = {str(lib.get("path") or "") for lib in libraries.libraries()}
    except Exception:
        pass
    folders = kb_autodiscover.discover_folders(existing_paths=existing, max_results=max_results)
    return {"folders": folders, "count": len(folders)}


@router.post("/api/kb/hybrid-search")
def api_kb_hybrid_search(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    q = str(body.get("query") or body.get("q") or "").strip()
    include_superseded = bool(body.get("include_superseded", False))
    limit = int(body.get("limit") or 12)
    hits = hybrid_memory.hybrid_search(q, include_superseded=include_superseded, limit=max(1, min(limit, 50)))
    return {"query": q, "results": hits, "count": len(hits)}


@router.get("/api/kb/memory-timeline")
def api_kb_memory_timeline(project_id: str | None = Query(default=None)) -> dict[str, Any]:
    try:
        from biomni_ui.store import notes

        items = notes.list_items()
        if project_id not in (None, "", "all"):
            norm_pid = None if project_id == "quick" else project_id
            items = [i for i in items if i.get("project_id") is None or i.get("project_id") == norm_pid]
    except Exception:
        items = []
    resolved = hybrid_memory.resolve_bitemporal_notes(items)
    active = sum(1 for r in resolved if r["is_active"])
    superseded = sum(1 for r in resolved if r["superseded_by"] is not None)
    return {"items": resolved, "active": active, "superseded": superseded}
