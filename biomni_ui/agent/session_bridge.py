"""Live Session Bridge fusing the Proactive Agent with the active workspace (M5).

Gives the proactive assistant real, up-to-date awareness of the active project,
recent conversations, latest generated artifacts, and recent errors — while
enforcing `draft_propose` approval for any outbound action.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any


def scope_notes(items: list[dict[str, Any]], project_id: str | None) -> list[dict[str, Any]]:
    """Notes this scope may see: the user's global notes (no project) and the notes of this project, never another project's."""
    pid = None if project_id in (None, "", "quick") else project_id
    return [n for n in items if n.get("project_id") in (None, "") or (pid is not None and n.get("project_id") == pid)]


_QUICK = "(c.project_id IS NULL OR c.project_id = '' OR c.project_id = 'quick')"  # the conversations that belong to no project


def _load_recent_conversations(project_id: str | None = None, limit: int = 5) -> list[dict[str, Any]]:
    try:
        from biomni_ui.store import notes

        db = notes._connect()
        try:
            if project_id and project_id != "quick":
                rows = db.execute(
                    "SELECT id, title, project_id, updated FROM conversations "
                    "WHERE (origin = '' OR EXISTS (SELECT 1 FROM tasks x WHERE x.conversation_id = conversations.id)) "
                    "AND project_id = ? ORDER BY updated DESC LIMIT ?",
                    (project_id, limit),
                ).fetchall()  # a project with no conversation yet has none: it never borrows another project's
            else:
                rows = db.execute(
                    "SELECT c.id, c.title, c.project_id, c.updated FROM conversations c "
                    f"WHERE {_QUICK} AND (c.origin = '' OR EXISTS (SELECT 1 FROM tasks x WHERE x.conversation_id = c.id)) "
                    "ORDER BY c.updated DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [
                {
                    "id": r["id"],
                    "title": r["title"],
                    "project_id": r["project_id"],
                    "updated_at": r["updated"],
                }
                for r in rows
            ]
        finally:
            db.close()
    except Exception:
        return []


def _load_recent_artifacts(project_id: str | None = None, limit: int = 8) -> list[str]:
    try:
        from biomni_ui.store import notes

        db = notes._connect()
        try:
            if project_id and project_id != "quick":
                rows = db.execute(
                    "SELECT e.body FROM events e JOIN tasks t ON t.id = e.task_id JOIN conversations c ON c.id = t.conversation_id "
                    "WHERE c.project_id = ? AND (e.body LIKE '%\"artifacts\"%' OR e.body LIKE '%\"files\"%') "
                    "ORDER BY e.rowid DESC LIMIT 20",
                    (project_id,),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT e.body FROM events e JOIN tasks t ON t.id = e.task_id JOIN conversations c ON c.id = t.conversation_id "
                    f"WHERE {_QUICK} AND (e.body LIKE '%\"artifacts\"%' OR e.body LIKE '%\"files\"%') "
                    "ORDER BY e.rowid DESC LIMIT 20"
                ).fetchall()
        finally:
            db.close()
        out: list[str] = []
        for r in rows:
            try:
                body = json.loads(r["body"] or "{}")
            except ValueError:
                continue
            for art in body.get("artifacts") or []:
                name = str(art.get("name") or Path(str(art.get("path") or "")).name) if isinstance(art, dict) else ""
                if name and name not in out:
                    out.append(name)
            for f in body.get("files") or []:
                name = Path(str(f)).name if f else ""
                if name and name not in out:
                    out.append(name)
            if len(out) >= limit:
                break
        return out[:limit]
    except Exception:
        return []


def build_bridge_snapshot(
    *,
    conversations: list[dict[str, Any]] | None = None,
    active_notes: list[dict[str, Any]] | None = None,
    recent_files: list[str] | None = None,
    project_id: str | None = None,
) -> dict[str, Any]:
    """Build a compact structured context snapshot for the proactive agent."""
    norm_pid = None if project_id in (None, "", "quick") else project_id
    if conversations is None:
        conversations = _load_recent_conversations(norm_pid, limit=5)
    if active_notes is None:
        active_notes = []
        try:
            from biomni_ui.store import hybrid_memory, notes

            active_notes = [
                n for n in hybrid_memory.resolve_bitemporal_notes(scope_notes(notes.list_items(), norm_pid)) if n["is_active"]
            ][:8]
        except Exception:
            pass
    if recent_files is None:
        recent_files = _load_recent_artifacts(norm_pid, limit=8)

    recent_convs = [
        {
            "id": str(c.get("id") or ""),
            "title": str(c.get("title") or "Untitled"),
            "project_id": c.get("project_id"),
            "updated_at": c.get("updated_at") if c.get("updated_at") is not None else c.get("updated"),
        }
        for c in conversations[:5]
    ]
    note_summaries = [
        {"id": str(n.get("id") or ""), "category": str(n.get("category") or "note"), "text": str(n.get("text") or "")[:180]}
        for n in active_notes[:6]
    ]
    return {
        "ts": round(time.time(), 2),
        "project_id": norm_pid or (recent_convs[0].get("project_id") if recent_convs else None),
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
