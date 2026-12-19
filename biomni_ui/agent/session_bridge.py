"""Live Session Bridge fusing the Proactive Agent with the active workspace (M5).

Gives the proactive assistant real, up-to-date awareness of the active project,
recent conversations, latest generated artifacts, and recent errors — while
enforcing `draft_propose` approval for any outbound action.
"""

from __future__ import annotations

import time
from typing import Any


def build_bridge_snapshot(
    *,
    conversations: list[dict[str, Any]] | None = None,
    active_notes: list[dict[str, Any]] | None = None,
    recent_files: list[str] | None = None,
    project_id: str | None = None,
) -> dict[str, Any]:
    """Build a compact structured context snapshot for the proactive agent."""
    if conversations is None:
        conversations = []
        try:
            from biomni_ui import server as _srv

            conversations = list(_srv.store.list_conversations()[:5])
        except Exception:
            pass
    if active_notes is None:
        active_notes = []
        try:
            from biomni_ui.store import hybrid_memory, notes

            active_notes = [n for n in hybrid_memory.resolve_bitemporal_notes(notes.list_items()) if n["is_active"]][:8]
        except Exception:
            pass

    recent_convs = [
        {
            "id": str(c.get("id") or ""),
            "title": str(c.get("title") or "Untitled"),
            "project_id": c.get("project_id"),
            "updated_at": c.get("updated_at"),
        }
        for c in conversations[:5]
    ]
    note_summaries = [
        {"id": str(n.get("id") or ""), "category": str(n.get("category") or "note"), "text": str(n.get("text") or "")[:180]}
        for n in active_notes[:6]
    ]
    return {
        "ts": round(time.time(), 2),
        "project_id": project_id or (recent_convs[0].get("project_id") if recent_convs else None),
        "recent_conversations": recent_convs,
        "active_memory_notes": note_summaries,
        "recent_artifacts": list(recent_files or [])[:10],
        "outbound_policy": "draft_propose",
    }


def render_bridge_prompt(snapshot: dict[str, Any]) -> str:
    """Render a compact Markdown context block injected into the proactive assistant."""
    lines = ["## Live Workspace Context (Session Bridge)"]
    if snapshot.get("project_id"):
        lines.append(f"- Active project: `{snapshot['project_id']}`")
    convs = snapshot.get("recent_conversations") or []
    if convs:
        lines.append("- Recent tasks:")
        for c in convs[:3]:
            lines.append(f"  - [{c['id'][:8]}] {c['title']}")
    artifacts = snapshot.get("recent_artifacts") or []
    if artifacts:
        lines.append(f"- Latest artifacts: {', '.join(artifacts[:5])}")
    notes = snapshot.get("active_memory_notes") or []
    if notes:
        lines.append("- Active research preferences/facts:")
        for n in notes[:4]:
            lines.append(f"  - ({n['category']}) {n['text']}")
    lines.append("- Safety policy: any outbound action (email, publish, upload, external write) MUST use draft/confirm first.")
    return "\n".join(lines)


def build_handoff_payload(
    *,
    prompt: str,
    target: str = "workspace",
    project_id: str | None = None,
    requires_approval: bool = False,
) -> dict[str, Any]:
    """Create a validated handoff payload between Proactive Agent and Workspace."""
    p = (prompt or "").strip()
    if not p:
        raise ValueError("Handoff prompt cannot be empty")
    return {
        "target": target if target in {"workspace", "assistant", "draft_propose"} else "workspace",
        "prompt": p,
        "project_id": project_id,
        "requires_approval": bool(requires_approval or target == "draft_propose"),
        "created_at": round(time.time(), 2),
    }
