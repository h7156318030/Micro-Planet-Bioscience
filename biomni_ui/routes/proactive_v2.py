"""Modular Proactive Agent v2 routes (M5): live session bridge & folder watchers."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException

from biomni_ui.agent import session_bridge
from biomni_ui.automation import watchers

router = APIRouter(tags=["proactive_v2"])

_WATCH_SNAPSHOTS: dict[str, dict[str, float]] = {}


@router.get("/api/assistant/session-bridge")
def api_session_bridge(project_id: str | None = None) -> dict[str, Any]:
    snap = session_bridge.build_bridge_snapshot(project_id=project_id)
    return {
        "snapshot": snap,
        "prompt_block": session_bridge.render_bridge_prompt(snap),
    }


@router.post("/api/assistant/handoff")
def api_assistant_handoff(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    try:
        payload = session_bridge.build_handoff_payload(
            prompt=str(body.get("prompt") or ""),
            target=str(body.get("target") or "workspace"),
            project_id=body.get("project_id"),
            requires_approval=bool(body.get("requires_approval", False)),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True, "handoff": payload}


@router.post("/api/assistant/watchers/scan")
def api_watchers_scan() -> dict[str, Any]:
    libs: list[dict[str, Any]] = []
    try:
        from biomni_ui.store import libraries

        libs = list(libraries.libraries())
    except Exception:
        pass
    cards: list[dict[str, Any]] = []
    for lib in libs:
        p = str(lib.get("path") or "")
        if not p:
            continue
        cur = watchers.snapshot_folder(p)
        prev = _WATCH_SNAPSHOTS.get(p)
        _WATCH_SNAPSHOTS[p] = cur
        if prev is not None:
            new_files = watchers.detect_new_files(prev, cur)
            cards.extend(watchers.build_suggestion_cards(str(lib.get("name") or p), new_files))
    return {"watched_folders": len(libs), "suggestions": cards, "count": len(cards)}
