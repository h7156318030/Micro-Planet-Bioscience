"""The inbox and the memory passes (PLAN.md P6-1): what the agent noticed between sessions, and the saved memory versions with their
runs. They were moved out of server.py unchanged."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

router = APIRouter()


@router.get("/api/inbox")
def get_inbox(limit: int = Query(default=50, ge=1, le=200), unseen: bool = Query(default=False)):
    """What the agent noticed between sessions: changed watches, memory passes, failed tasks, the weekly self-review. Newest first."""
    from biomni_ui.automation import proactive

    return {"items": proactive.items(limit, unseen)}


@router.post("/api/inbox/{item_id}/seen")
def mark_inbox_item(item_id: str):
    from biomni_ui.automation import proactive

    proactive.mark_seen(item_id)
    return {"items": proactive.items(50)}


@router.post("/api/inbox/seen")
def mark_all_inbox():
    from biomni_ui.automation import proactive

    proactive.mark_seen(None)
    return {"items": proactive.items(50)}


@router.get("/api/dream/versions")
def get_dream_versions(limit: int = Query(default=30, ge=1, le=100)):
    """The saved memory versions (one before each pass, and one before each restore), newest first."""
    from biomni_ui.agent import dream

    return {"versions": dream.versions(limit), "trigger": {"min_hours": dream.MIN_HOURS, "min_tasks": dream.MIN_TASKS,
                                                          "last_pass": dream.last_pass_time(), "due": dream.due()}}


@router.post("/api/dream/versions/{version_id}/restore")
def restore_dream_version(version_id: str):
    """Bring the app's memory back to a saved version. The user's own notes are not changed; the state being replaced is kept as a version."""
    from biomni_ui.agent import dream

    try:
        return dream.restore_version(version_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.get("/api/dream/runs")
def get_dream_runs(limit: int = Query(default=20, ge=1, le=100)):
    from biomni_ui.agent import dream

    return {"runs": dream.runs(limit)}


