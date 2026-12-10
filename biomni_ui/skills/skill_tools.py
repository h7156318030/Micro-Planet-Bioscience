"""find_skills and use_skill as plain functions of a skill store: what the built-in agent's two skill tools do, shared with the MCP bridge for external frameworks."""

from __future__ import annotations

from typing import Any


def find(store: Any, query: str) -> str:
    """The enabled skills that best match a keyword query (id and title), so a prompt carries no catalog."""
    if store is None:
        return "No skill library."
    from biomni_ui.core import usage
    from biomni_ui.skills import skill_find

    if not skill_find.terms(query):
        return "Please give keywords."
    scored = []
    from biomni_ui.store import mounts

    on_demand: list[tuple[float, Any]] = []
    everything = [i for i in store.list() if i.get("enabled", True)]
    for score, item in skill_find.scored(query, everything):  # whole words, Chinese and English terms both ways, specific words weigh more
        bonus = usage.store().bonus("skill", str(item.get("id") or ""))  # a skill used before ranks a little higher (and one that works, higher still)
        if mounts.active_on("skill", str(item.get("id") or "")):
            scored.append((score + bonus, item))
        elif mounts.auto_enabled():  # not mounted on this project: listed after the mounted ones, and mounted for the task when loaded
            on_demand.append((score + bonus, item))
    if not scored and not on_demand:
        return f"No skill in the library relates to \"{query}\". You can use Biomni functions or web search directly."
    scored.sort(key=lambda x: -x[0])
    lines = [f"- {i['id']}: {' '.join(str(i.get('title') or i['id']).split())[:40]}" for _, i in scored[:8]]
    out = "Most relevant skills (load the full text with use_skill by id):" + chr(10) + chr(10).join(lines) if lines else ""
    if on_demand:  # at most three, and only the ones that match well: loading one mounts it for this task
        on_demand.sort(key=lambda x: -x[0])
        extra = [f"- {i['id']}: {' '.join(str(i.get('title') or i['id']).split())[:40]}" for _, i in on_demand[: max(1, 4 - min(len(lines), 3))]]
        out += (chr(10) if out else "") + "Not mounted on this project (use_skill mounts one for this task):" + chr(10) + chr(10).join(extra)
    return out


def load(store: Any, skill_id: str, limit: int = 7000) -> str:
    """The full manual of an enabled skill, as the agent reads it; "" when there is no such skill or it is switched off."""
    if store is None:
        return ""
    from biomni_ui.store import mounts

    full = store.get(skill_id)
    if not full or not full.get("enabled", True) or not mounts.allow("skill", skill_id):  # an unmounted skill is mounted for the task when the agent asks for it by name
        return ""
    from biomni_ui.skills.skills import render_for_agent

    meta = {k: full.get(k, "") for k in ("title", "description", "when_to_use", "avoid", "uses")}
    return render_for_agent(meta, full["body"])[:limit]
