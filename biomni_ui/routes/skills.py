"""Modular skills, skill-hub, skill-updates, GitHub credentials, and scientific recipes routes."""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

router = APIRouter(tags=["skills"])


def _srv() -> Any:
    import biomni_ui.server as srv

    return srv


_GITHUB_INFO: dict[str, Any] = {"at": 0.0, "repo": "", "data": None}


def _save_skill(skill_id: str, body: SkillIn):
    from biomni_ui.skills.skills import FIELDS

    srv = _srv()
    try:
        s = srv.skills.save(skill_id, {k: getattr(body, k, "") for k in FIELDS}, body.body)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    srv._resync_skills()
    return s


class SkillIn(BaseModel):
    id: str | None = None
    title: str = ""
    description: str = ""
    category: str = ""
    when_to_use: str = ""
    avoid: str = ""
    uses: str = ""
    chain: str = ""
    status: str = ""
    source_task: str = ""
    body: str = ""


class Toggle(BaseModel):
    enabled: bool


class SkillImportIn(BaseModel):
    url: str = Field(min_length=8, max_length=2000)


class GitHubTokenIn(BaseModel):
    token: str | None = Field(default=None, max_length=300)


class SkillUpdateIn(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=50)


class SkillUploadIn(BaseModel):
    filename: str = Field(default="SKILL.md", max_length=200)
    text: str = Field(min_length=10, max_length=200_000)


class HubRatingIn(BaseModel):
    url: str = Field(min_length=10, max_length=400)
    score: int | None = Field(None, ge=1, le=5)
    note: str = Field("", max_length=300)


class HubUrlIn(BaseModel):
    url: str = Field(min_length=10, max_length=400)
    force: bool = False


class RecipePrepareIn(BaseModel):
    params: dict[str, Any] = Field(default_factory=dict)


@router.get("/api/skills")
def list_skills():
    srv = _srv()
    return srv.skills.list()


@router.get("/api/skills/{skill_id}")
def get_skill(skill_id: str):
    srv = _srv()
    s = srv.skills.get(skill_id)
    if s is None:
        raise HTTPException(status_code=404, detail="Skill not found")
    return s


@router.post("/api/skills")
def create_skill(body: SkillIn):
    srv = _srv()
    if not body.id:
        raise HTTPException(status_code=400, detail="A skill ID is required")
    if srv.skills.get(body.id):
        raise HTTPException(status_code=409, detail="This ID already exists")
    return _save_skill(body.id, body)


@router.put("/api/skills/{skill_id}")
def update_skill(skill_id: str, body: SkillIn):
    srv = _srv()
    existing = srv.skills.get(skill_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Skill not found")
    if existing["source"] == "builtin":
        raise HTTPException(status_code=403, detail="Built-in skills cannot be edited. Copy one as your own skill, then edit the copy.")
    return _save_skill(skill_id, body)


@router.delete("/api/skills/{skill_id}")
def delete_skill(skill_id: str):
    srv = _srv()
    existing = srv.skills.get(skill_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Skill not found")
    if existing["source"] == "builtin":
        raise HTTPException(status_code=403, detail="Built-in skills cannot be deleted, only turned off.")
    srv.skills.delete(skill_id)
    from biomni_ui.skills import github_skills

    github_skills.forget(skill_id)  # a deleted skill has no source left to check for updates
    srv._resync_skills()
    return {"ok": True}


@router.patch("/api/skills/{skill_id}")
def toggle_skill(skill_id: str, body: Toggle):
    srv = _srv()
    if srv.skills.get(skill_id) is None:
        raise HTTPException(status_code=404, detail="Skill not found")
    srv.skills.set_enabled(skill_id, body.enabled)
    srv._resync_skills()
    return {"ok": True}


@router.get("/api/credentials/github")
def github_token_state():
    """Whether a GitHub token is stored. The value itself is never sent back to the page."""
    from biomni_ui.skills import github_skills

    return {"set": github_skills.get_token() is not None}


@router.put("/api/credentials/github")
def set_github_token(body: GitHubTokenIn):
    from biomni_ui.skills import github_skills

    return {"set": github_skills.set_token(body.token)}


@router.get("/api/skill-updates")  # not under /api/skills/: that prefix is taken by /api/skills/{skill_id}
def check_skill_updates():
    """Imported GitHub skills that changed upstream. Asks GitHub; changes nothing until the user applies them."""
    srv = _srv()
    import httpx

    from biomni_ui.skills import github_skills

    try:
        rows = github_skills.check_updates(srv.skills, token=github_skills.get_token())
    except (ValueError, httpx.HTTPError) as e:
        raise HTTPException(status_code=502, detail=str(e) or f"Could not reach GitHub ({type(e).__name__})") from e
    return {"updates": rows}


@router.post("/api/skill-updates/apply")
def apply_skill_updates(body: SkillUpdateIn):
    srv = _srv()
    import httpx

    from biomni_ui.skills import github_skills

    try:
        done = github_skills.apply_updates(srv.skills, body.ids, token=github_skills.get_token())
    except (ValueError, httpx.HTTPError) as e:
        raise HTTPException(status_code=502, detail=str(e) or f"Could not reach GitHub ({type(e).__name__})") from e
    srv._resync_skills()
    return {"updated": done}


@router.post("/api/skills/upload")
def upload_skill(body: SkillUploadIn):
    """A skill file (SKILL.md or any Markdown file with a front matter block) chosen on this computer, saved as one of the user's skills."""
    srv = _srv()
    try:
        _, skill = srv.skill_import.save_text(srv.skills, body.text, f"the file {body.filename}")
    except FileExistsError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    srv._resync_skills()
    return skill


@router.post("/api/skills/import")
def import_skill(body: SkillImportIn):
    srv = _srv()
    import httpx

    try:
        from biomni_ui.skills import github_skills

        skill = srv.skill_import.import_skill(srv.skills, body.url, token=github_skills.get_token())
    except FileExistsError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"Could not download the file ({type(e).__name__})") from e
    srv._resync_skills()
    return skill


@router.get("/api/hub/search")
def hub_search(q: str = Query(default="", max_length=200), kind: str = Query(default="", max_length=20), trust: str = Query(default="", max_length=20)):
    """Skills (from the index), tools, databases and software (from the curated list) matching the words. Each skill says whether it is installed."""
    from biomni_ui.skills import community, hub

    if kind and kind not in ("skills", "tools", "lists", "databases", "software"):
        raise HTTPException(status_code=400, detail="kind must be skills, tools, lists, databases or software")
    idx = hub.index()
    have = hub.installed_urls()
    items = hub.search(q, kind or None, trust or None)
    mine = hub.ratings()
    for it in items:
        if it.get("kind") == "skills":
            it["installed"] = it.get("url") in have
            it["rating"] = mine.get(it.get("url") or "", {"score": None, "note": ""})
            it["warnings"] = hub.warnings_of(it)
    return {"items": items, "count": len(items), "built_on": idx.get("built_on", ""), "indexed": idx.get("count", 0), "skipped": idx.get("skipped", 0),
            "checked_on": community.catalog().get("checked_on", "")}


@router.post("/api/hub/refresh")
def hub_refresh():
    """Rebuild the skills index from GitHub in the background. The page follows the progress with /api/hub/status."""
    from biomni_ui.skills import hub

    return {"started": hub.start_refresh(), "status": hub.status()}


@router.get("/api/hub/status")
def hub_status():
    from biomni_ui.skills import hub

    return hub.status()


@router.put("/api/hub/rating")
def put_hub_rating(body: HubRatingIn):
    """The user's own score and note for a skill. Stored on this computer only."""
    from biomni_ui.skills import hub

    try:
        return {"url": body.url, **hub.set_rating(body.url, body.score, body.note)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/api/hub/inspect")
def hub_inspect(body: HubUrlIn):
    """Download a skill and scan it, to read the findings before deciding. Nothing is installed."""
    import httpx

    from biomni_ui.skills import hub

    try:
        res = hub.inspect(body.url.strip())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"Could not download the skill ({type(e).__name__})") from e
    return res


@router.post("/api/hub/install")
def hub_install(body: HubUrlIn):
    """Scan the skill and add it to the library when the install policy allows it. A caution verdict needs force (you confirm the findings);
    a dangerous verdict is refused whatever you send. Every attempt is written to the audit log."""
    srv = _srv()
    import httpx

    from biomni_ui.skills import hub

    try:
        result = hub.install(body.url.strip(), force=body.force, store=srv.skills, fetch_text=None)
    except PermissionError as e:
        import json as _json

        raise HTTPException(status_code=409, detail=_json.loads(str(e))) from e
    except FileExistsError as e:
        raise HTTPException(status_code=409, detail={"reason": str(e)}) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"Could not download the skill ({type(e).__name__})") from e
    srv._resync_skills()
    return result


@router.get("/api/github")
def github_info():
    """The project's public GitHub repository (the one updates come from): its address and its stars, read at most once an hour. The stars are None when GitHub cannot be reached;
    the address is always there, so the link works either way."""
    srv = _srv()
    from biomni_ui.core import updater

    repo = updater.load_source()["repo"]
    now = time.time()
    if _GITHUB_INFO["repo"] == repo and _GITHUB_INFO["data"] is not None and now - _GITHUB_INFO["at"] < 3600:
        return _GITHUB_INFO["data"]
    data: dict[str, Any] = {"repo": repo, "url": f"https://github.com/{repo}", "stars": None}
    try:
        got = updater._get_json(f"https://api.github.com/repos/{repo}")
        data["stars"] = int(got.get("stargazers_count", 0))
        data["url"] = str(got.get("html_url") or data["url"])
    except Exception:  # noqa: BLE001 - offline, rate limited or renamed: the link still works
        pass
    _GITHUB_INFO.update(at=now, repo=repo, data=data)
    return data


@router.get("/api/scientific-recipes")
def list_scientific_recipes_api():
    from biomni_ui.agent import recipes

    return {"recipes": recipes.list_recipes()}


@router.post("/api/scientific-recipes/{recipe_id}/prepare")
def prepare_scientific_recipe_api(recipe_id: str, body: RecipePrepareIn):
    from biomni_ui.agent import recipes

    try:
        return recipes.prepare_recipe(recipe_id, body.params)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
