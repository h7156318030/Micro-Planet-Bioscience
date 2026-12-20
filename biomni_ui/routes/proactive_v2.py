"""Modular Proactive Agent v2 routes (M5): live session bridge & folder watchers."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException

from biomni_ui.agent import assistant, session_bridge
from biomni_ui.automation import watchers

router = APIRouter(tags=["proactive_v2"])


@router.get("/api/assistant/session-bridge")
def api_session_bridge(project_id: str | None = None) -> dict[str, Any]:
    snap = session_bridge.build_bridge_snapshot(project_id=project_id)
    return {
        "snapshot": snap,
        "prompt_block": session_bridge.render_bridge_prompt(snap),
    }


@router.post("/api/assistant/handoff")
def api_assistant_handoff(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    target = str(body.get("target") or "workspace")
    requires_approval = bool(body.get("requires_approval", False)) or ("handoff" in assistant.ALWAYS_ASK and not bool(body.get("confirmed", False)))
    try:
        payload = session_bridge.build_handoff_payload(
            prompt=str(body.get("prompt") or ""),
            target=target,
            project_id=body.get("project_id"),
            requires_approval=requires_approval,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    out: dict[str, Any] = {"ok": True, "handoff": payload}
    if bool(body.get("confirmed")) and payload["target"] == "draft_propose":
        try:
            pid = str(payload.get("project_id") or "quick")
            out["draft"] = assistant._save_draft({"title": str(body.get("title") or "Workspace Handoff"), "body": payload["prompt"]}, pid)
        except Exception as e:
            out["draft_error"] = str(e)
    return out


@router.post("/api/assistant/watchers/scan")
def api_watchers_scan(body: dict[str, Any] | None = Body(default=None)) -> dict[str, Any]:
    folders = body.get("folders") if isinstance(body, dict) and isinstance(body.get("folders"), list) else None
    baseline_on_first = bool(body.get("baseline_on_first", True)) if isinstance(body, dict) else True
    return watchers.scan_folders(folders, persist=True, baseline_on_first=baseline_on_first)
