"""Modular project, plan, world-model, memory-notes, work-log, published, and schedule routes."""

from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from biomni_ui.core import prefs as ui_prefs

router = APIRouter(tags=["projects"])


def _srv() -> Any:
    import biomni_ui.server as srv

    return srv


PUBLISHED_CSP = "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data: https:"


def _plan_project(project_id: str) -> None:
    srv = _srv()
    if project_id != "quick" and not any(p["id"] == project_id for p in srv.store.list_projects()):
        raise HTTPException(status_code=404, detail="Project not found")


def _plan_answer(project_id: str, change):
    """Runs one change to a project's plan and answers with the whole plan; a refused change is a 400, a missing item a 404."""
    from biomni_ui.store import plans

    try:
        change(plans)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e.args[0]) if e.args else "Not found") from e
    return plans.plan(project_id)


def _schedule_spec(body: ScheduleIn) -> dict:
    srv = _srv()
    try:
        return srv.schedules.validate(body.kind, body.minutes, body.time, weekdays=body.weekdays, day=body.day, date=body.date, until=body.until)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


def _check_capacity(enabled: bool, job_id: str | None = None) -> None:
    srv = _srv()
    if enabled and srv.schedule_store.active_count(exclude=job_id) >= srv.schedules.MAX_ACTIVE:
        raise HTTPException(status_code=400, detail=f"At most {srv.schedules.MAX_ACTIVE} scheduled jobs can be on at once. Turn one off first.")


def _schedule_row(job: dict, names: dict[str, str]) -> dict:
    srv = _srv()
    mode = srv.schedules.project_mode(job)
    project_id = "scheduled" if mode == "shared" else job.get("own_project") if mode == "own" else job.get("project_id")
    return {**job, "project_mode": mode, "project_name": names.get(project_id or "", "")}


def _schedule_mode(body: ScheduleIn) -> str:
    srv = _srv()
    chosen = body.project_mode or ("existing" if body.project_id not in (None, "", "quick", "scheduled") else "own")
    if chosen == "existing" and not srv._project_exists(body.project_id):
        raise HTTPException(status_code=400, detail="Choose a project for this schedule, or give it a project of its own.")
    return chosen


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)


class ProjectPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=40)
    archived: bool | None = None


class PlanDatesIn(BaseModel):
    start_date: str = Field(default="", max_length=10)
    end_date: str = Field(default="", max_length=10)


class PlanItemIn(BaseModel):
    kind: str = Field(min_length=1, max_length=12)
    title: str = Field(min_length=1, max_length=200)
    parent_id: str = Field(default="", max_length=32)
    detail: str = Field(default="", max_length=2000)
    start: str = Field(default="", max_length=10)
    due: str = Field(default="", max_length=10)
    status: str = Field(default="todo", max_length=12)
    progress: int = Field(default=0, ge=0, le=100)
    after_id: str = Field(default="", max_length=32)


class PlanItemPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    detail: str | None = Field(default=None, max_length=2000)
    start: str | None = Field(default=None, max_length=10)
    due: str | None = Field(default=None, max_length=10)
    status: str | None = Field(default=None, max_length=12)
    progress: int | None = Field(default=None, ge=0, le=100)
    parent_id: str | None = Field(default=None, max_length=32)
    after_id: str | None = Field(default=None, max_length=32)


class PlanAcceptIn(BaseModel):
    note: str = Field(default="", max_length=1000)


class PlanRetroIn(BaseModel):
    kind: str = Field(min_length=1, max_length=12)
    text: str = Field(min_length=1, max_length=1000)


class WorldModelIn(BaseModel):
    objective: str = ""
    hypotheses: list[dict[str, Any]] = Field(default_factory=list)
    findings: list[dict[str, Any]] = Field(default_factory=list)
    assets: list[dict[str, Any]] = Field(default_factory=list)
    open_questions: list[dict[str, Any]] = Field(default_factory=list)
    note: str = "manual_update"


class WorldModelExtractIn(BaseModel):
    conversation_id: str | None = None
    task_id: str | None = None
    text: str = ""
    question: str = ""
    files: list[str] = Field(default_factory=list)


class WorldModelRollbackIn(BaseModel):
    version: int | None = None


class PublishIn(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    html: str = Field(min_length=1, max_length=2_000_000)
    task_id: str = ""


class MemoryNotePatch(BaseModel):
    text: str | None = Field(default=None, max_length=300)
    category: str | None = Field(default=None, max_length=40)
    project_id: str | None = Field(default=None, max_length=40)  # send null to make it apply to every project


class MemoryNoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=300)
    project_id: str | None = Field(default=None, max_length=40)  # None: every project
    category: str = Field(default="General", max_length=40)


class ProjectSettingsIn(BaseModel):
    context: str = Field(default="", max_length=ui_prefs.MAX_CONTEXT_CHARS)
    instructions: list[str] = Field(default_factory=list, max_length=ui_prefs.MAX_INSTRUCTIONS)
    skills: list[str] = Field(default_factory=list, max_length=20)
    files: list[str] = Field(default_factory=list, max_length=20)  # upload names
    tools_off: list[str] = Field(default_factory=list, max_length=10)  # optional tools switched off for every task in the project
    memory_on: bool = True  # off: nothing remembered is used in the project's tasks
    task_mode: str = Field(default="", pattern="^(|plan|ask|auto)$")  # the mode new tasks in the project start in; "" follows Settings
    subagent_count: int | None = Field(default=None, ge=1, le=6)  # sub-agents at once by default in the project; None follows Settings
    effort: str = Field(default="", pattern="^(|low|medium|high|xhigh|max)$")  # reasoning level for the project's tasks; "" follows the page


class ScheduleIn(BaseModel):
    name: str = Field(default="", max_length=80)
    prompt: str = Field(min_length=1, max_length=20000)
    project_id: str | None = Field(default=None, max_length=40)
    project_mode: str | None = Field(default=None, pattern="^(own|existing|shared)$")  # see schedules.PROJECT_MODES
    kind: str = Field(default="daily", pattern="^(every|daily|weekly|monthly|once)$")
    minutes: int | None = None
    time: str | None = Field(default=None, max_length=5)  # HH:MM, local time: daily, weekly, monthly, once
    weekdays: list[int] | None = Field(default=None, max_length=7)  # weekly: 0 = Monday ... 6 = Sunday
    day: int | None = None  # monthly: 1 to 28
    date: str | None = Field(default=None, max_length=10)  # once: YYYY-MM-DD
    until: str | None = Field(default=None, max_length=10)  # the last day it may run, YYYY-MM-DD
    enabled: bool = True


class PackImportIn(BaseModel):
    pack: dict[str, Any] = Field(default_factory=dict)


@router.get("/api/projects")
def list_projects():
    srv = _srv()
    return srv.store.list_projects()


@router.post("/api/projects")
def create_project(body: ProjectIn):
    srv = _srv()
    try:
        return srv.store.create_project(body.name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.patch("/api/projects/{project_id}")
def rename_project(project_id: str, body: ProjectPatch):
    """Rename a project, or archive / restore it (nothing is deleted)."""
    srv = _srv()
    if body.name is None and body.archived is None:
        raise HTTPException(status_code=400, detail="Nothing to change")
    if body.name is not None:
        wanted = " ".join(body.name.split())[:40]
        if any(p["name"] == wanted and p["id"] != project_id for p in srv.store.list_projects()):
            raise HTTPException(status_code=400, detail="A project with this name already exists")
        if not srv.store.rename_project(project_id, body.name):
            raise HTTPException(status_code=404, detail="Project not found, or it is the default project (it cannot be renamed)")
    if body.archived is not None and not srv.store.set_project_archived(project_id, body.archived):
        raise HTTPException(status_code=404, detail="Project not found, or it is the default project (it cannot be archived)")
    return srv.store.list_projects()


@router.get("/api/projects/{project_id}/export")
def export_project(project_id: str):
    """One zip of everything the project holds: its settings, memory notes and plan, every session (as in the session's audit export) and the files uploaded for it."""
    srv = _srv()
    from starlette.background import BackgroundTask

    from biomni_ui.store import notes, plans, project_export

    project = next((p for p in srv.store.list_projects() if p["id"] == project_id), None)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    settings = srv.store.get_project_settings(project_id)
    uploads = [srv._upload_dir() / f for f in settings.get("files", [])]
    root = srv._upload_dir().resolve()
    path = project_export.write(
        project=project, settings=settings, notes=[n for n in notes.list_items() if n.get("project_id") == project_id], plan=plans.plan(project_id),
        conversation_ids=[c["id"] for c in srv.store.list_conversations() if (c.get("project_id") or "quick") == project_id], load=srv.store.get_conversation,
        roots=[*srv.manager.roots, srv._upload_dir(), srv.workdir.results_base()], uploads=[u for u in uploads if u.is_file() and u.resolve().is_relative_to(root)])
    name = f"{project_export.safe_name(project['name'])}-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    return FileResponse(path, media_type="application/zip", filename=name, background=BackgroundTask(project_export.remove, path))


@router.get("/api/projects/{project_id}/summary")
def project_summary(project_id: str):
    """What the project holds, for the project page and the delete confirmation."""
    srv = _srv()
    from biomni_ui.store import notes

    if project_id != "quick" and not any(p["id"] == project_id for p in srv.store.list_projects()):
        raise HTTPException(status_code=404, detail="Project not found")
    settings = srv.store.get_project_settings(project_id)
    counts = srv.store.project_summary(project_id)
    return {
        **counts,
        "notes": notes.count_for_project(project_id),
        "files": len(settings.get("files", [])),
        "skills": settings.get("skills", []),
        "tools_off": settings.get("tools_off", []),
        "memory_on": settings.get("memory_on", True),
    }


@router.get("/api/projects/{project_id}/plan")
def get_project_plan(project_id: str):
    """The project's period, goals, milestones, tasks, progress, acceptance and retrospective (store/plans.py)."""
    srv = _srv()
    from biomni_ui.store import plans

    _plan_project(project_id)
    return plans.plan(project_id)


@router.put("/api/projects/{project_id}/plan")
def put_project_plan(project_id: str, body: PlanDatesIn):
    srv = _srv()
    _plan_project(project_id)
    return _plan_answer(project_id, lambda plans: plans.set_dates(project_id, body.start_date, body.end_date))


@router.post("/api/projects/{project_id}/plan/items")
def add_project_plan_item(project_id: str, body: PlanItemIn):
    srv = _srv()
    _plan_project(project_id)
    return _plan_answer(
        project_id,
        lambda plans: plans.add_item(project_id, body.kind, body.title, body.parent_id, body.detail, body.due, body.status, body.progress,
                                     body.start, body.after_id),
    )


@router.patch("/api/projects/{project_id}/plan/items/{item_id}")
def update_project_plan_item(project_id: str, item_id: str, body: PlanItemPatch):
    srv = _srv()
    _plan_project(project_id)
    changes = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    return _plan_answer(project_id, lambda plans: plans.update_item(project_id, item_id, **changes))


@router.delete("/api/projects/{project_id}/plan/items/{item_id}")
def delete_project_plan_item(project_id: str, item_id: str):
    srv = _srv()
    _plan_project(project_id)
    return _plan_answer(project_id, lambda plans: plans.delete_item(project_id, item_id))


@router.post("/api/projects/{project_id}/plan/accept")
def accept_project_plan(project_id: str, body: PlanAcceptIn):
    srv = _srv()
    _plan_project(project_id)
    return _plan_answer(project_id, lambda plans: plans.accept(project_id, body.note))


@router.post("/api/projects/{project_id}/plan/reopen")
def reopen_project_plan(project_id: str):
    srv = _srv()
    _plan_project(project_id)
    return _plan_answer(project_id, lambda plans: plans.reopen(project_id))


@router.post("/api/projects/{project_id}/plan/retros")
def add_project_retro(project_id: str, body: PlanRetroIn):
    srv = _srv()
    _plan_project(project_id)
    return _plan_answer(project_id, lambda plans: plans.add_retro(project_id, body.kind, body.text))


@router.delete("/api/projects/{project_id}/plan/retros/{retro_id}")
def delete_project_retro(project_id: str, retro_id: str):
    srv = _srv()
    _plan_project(project_id)
    return _plan_answer(project_id, lambda plans: plans.delete_retro(project_id, retro_id))


@router.get("/api/projects/{project_id}/world-model")
def get_project_world_model(project_id: str):
    from biomni_ui.store import world_model as wm

    return wm.load(project_id)


@router.put("/api/projects/{project_id}/world-model")
def put_project_world_model(project_id: str, body: WorldModelIn):
    from biomni_ui.store import world_model as wm

    data = body.model_dump()
    note = data.pop("note", "manual_update")
    return wm.save(project_id, data, note=note)


@router.post("/api/projects/{project_id}/world-model/apply")
def post_project_world_model_apply(project_id: str, body: WorldModelIn):
    from biomni_ui.store import world_model as wm

    data = body.model_dump()
    note = data.pop("note", "apply_delta")
    return wm.apply_delta(project_id, data, note=note)


@router.post("/api/projects/{project_id}/world-model/extract")
def post_project_world_model_extract(project_id: str, body: WorldModelExtractIn):
    srv = _srv()
    from biomni_ui.store import world_model as wm

    text = body.text or ""
    question = body.question or ""
    files = list(body.files or [])
    task_id = body.task_id or ""

    if not text and body.conversation_id:
        conv = srv.store.get_conversation(body.conversation_id)
        if conv:
            for turn in reversed(conv.get("tasks") or []):
                if turn.get("answer"):
                    text = str(turn.get("answer") or "")
                    question = question or str(turn.get("prompt") or "")
                    task_id = task_id or str(turn.get("id") or "")
                    break
    if not text:
        # Fallback to latest answered task in this project
        for conv in [c for c in srv.store.list_conversations() if (c.get("project_id") or "quick") == project_id][:10]:
            full = srv.store.get_conversation(conv["id"])
            if not full:
                continue
            for turn in reversed(full.get("tasks") or []):
                if turn.get("answer"):
                    text = str(turn.get("answer") or "")
                    question = question or str(turn.get("prompt") or "")
                    task_id = task_id or str(turn.get("id") or "")
                    break
            if text:
                break

    return wm.extract_proposal_from_text(text, task_id=task_id, files=files, question=question)


@router.post("/api/projects/{project_id}/world-model/rollback")
def post_project_world_model_rollback(project_id: str, body: WorldModelRollbackIn):
    from biomni_ui.store import world_model as wm

    try:
        return wm.rollback(project_id, target_version=body.version)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.delete("/api/projects/{project_id}")
def delete_project(project_id: str, mode: str = "keep"):
    """mode "keep" (the default) moves the project's sessions to the quick-task area; mode "cascade" deletes the sessions, their
    tasks, published records, the project's notes and its working folders as well."""
    srv = _srv()
    import re as _re
    from biomni_ui.store import notes

    if mode not in ("keep", "cascade"):
        raise HTTPException(status_code=400, detail="mode must be keep or cascade")
    if mode == "keep":
        from biomni_ui.store import plans

        if not srv.store.delete_project(project_id):
            raise HTTPException(status_code=404, detail="Project not found, or it is the default project (it cannot be deleted)")
        plans.delete_project(project_id)
        from biomni_ui.store import project_links

        project_links.forget_project(project_id)
        return srv.store.list_projects()
    if project_id == "quick" or not any(p["id"] == project_id for p in srv.store.list_projects()):
        raise HTTPException(status_code=404, detail="Project not found, or it is the default project (it cannot be deleted)")
    conv_ids = srv.store.delete_project_cascade(project_id)
    notes.delete_project(project_id)
    from biomni_ui.store import plans

    plans.delete_project(project_id)
    from biomni_ui.store import project_links

    project_links.forget_project(project_id)
    base = srv.workdir.results_base()
    for cid in conv_ids:
        folder = base / _re.sub(r"[^A-Za-z0-9_-]", "_", cid or "")
        if cid and folder.is_dir() and folder.parent == base:
            shutil.rmtree(folder, ignore_errors=True)
    return srv.store.list_projects()


@router.get("/api/published")
def list_published():
    srv = _srv()
    return srv.store.list_published()


@router.post("/api/published")
def publish(body: PublishIn):
    srv = _srv()
    import uuid

    pub_id = uuid.uuid4().hex[:12]
    srv.PUBLISHED_DIR.mkdir(parents=True, exist_ok=True)
    (srv.PUBLISHED_DIR / f"{pub_id}.html").write_text(body.html, encoding="utf-8")
    srv.store.add_published(pub_id, body.title, body.task_id)
    return {"id": pub_id, "title": body.title}


@router.get("/api/published/{pub_id}/html")
def published_html(pub_id: str):
    srv = _srv()
    if not pub_id.isalnum() or not (srv.PUBLISHED_DIR / f"{pub_id}.html").exists():
        raise HTTPException(status_code=404, detail="This published result does not exist")
    return FileResponse(srv.PUBLISHED_DIR / f"{pub_id}.html", media_type="text/html", headers={"Content-Security-Policy": PUBLISHED_CSP})


@router.delete("/api/published/{pub_id}")
def delete_published(pub_id: str):
    srv = _srv()
    if not pub_id.isalnum() or not srv.store.delete_published(pub_id):
        raise HTTPException(status_code=404, detail="This published result does not exist")
    try:
        (srv.PUBLISHED_DIR / f"{pub_id}.html").unlink()
    except OSError:
        pass
    return {"ok": True}


@router.get("/api/memory-notes")
def get_memory_notes(q: str = Query(default="", max_length=200), status: str = Query(default="", max_length=20)):
    """All notes, newest first; with q or status, only the matching ones."""
    from biomni_ui.store import notes

    if status and status not in notes.STATUSES:
        raise HTTPException(status_code=400, detail="status must be approved, proposed or archived")
    return {"items": notes.search(q, status or None)}


@router.patch("/api/memory-notes/{item_id}")
def edit_memory_note(item_id: str, body: MemoryNotePatch):
    srv = _srv()
    from biomni_ui.store import notes

    project_id = notes._UNSET
    if "project_id" in body.model_fields_set:
        project_id = body.project_id or None
        if project_id == "quick":
            project_id = None
        if project_id is not None and not any(p["id"] == project_id for p in srv.store.list_projects()):
            raise HTTPException(status_code=400, detail="No such project")
    try:
        item = notes.update(item_id, text=body.text, category=body.category, project_id=project_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if item is None:
        raise HTTPException(status_code=404, detail="No such remembered item")
    return {"item": item, "items": notes.list_items()}


@router.delete("/api/memory-notes/{item_id}")
def delete_memory_note(item_id: str):
    from biomni_ui.store import notes

    if not notes.delete(item_id):
        raise HTTPException(status_code=404, detail="No such remembered item")
    return {"items": notes.list_items()}


@router.post("/api/memory-notes")
def add_memory_note(body: MemoryNoteIn):
    srv = _srv()
    from biomni_ui.store import notes

    project_id = body.project_id or None
    if project_id == "quick":  # the quick-task area is not a project: its notes apply to every project
        project_id = None
    if project_id is not None and not any(p["id"] == project_id for p in srv.store.list_projects()):
        raise HTTPException(status_code=400, detail="No such project")
    notes.add(body.text.strip(), project_id, category=body.category)
    return {"items": notes.list_items()}


@router.delete("/api/projects/{project_id}/memory")
def clear_project_memory(project_id: str):
    """Forget everything remembered for one project (notes for all projects are kept)."""
    from biomni_ui.store import notes

    return {"removed": notes.delete_project(project_id), "items": notes.list_items()}


@router.get("/api/projects/{project_id}/generated")
def project_generated_files(project_id: str):
    srv = _srv()
    if project_id != "quick" and not any(p["id"] == project_id for p in srv.store.list_projects()):
        raise HTTPException(status_code=404, detail="Project not found")
    return {"files": srv.store.generated_files(project_id)}


@router.get("/api/projects/{project_id}/session-uploads")
def project_session_uploads(project_id: str):
    """The files and pictures uploaded in the sessions of a project (what each session's chat box received), each with its session: the project's files page lists them beside the
    files its tasks made."""
    srv = _srv()
    if project_id != "quick" and not any(p["id"] == project_id for p in srv.store.list_projects()):
        raise HTTPException(status_code=404, detail="Project not found")
    base = Path(srv._config().path) / "uploads"
    rows: list[dict] = []
    for c in srv.store.list_conversations():
        pid = c.get("project_id") or "quick"
        if pid != project_id:
            continue
        try:
            folder = base / srv.files.safe_scope(c["id"])
        except ValueError:
            continue
        if not folder.is_dir():
            continue
        for row in srv._upload_rows(folder, folder.name):
            rows.append({**row, "session_id": c["id"], "session_title": c.get("title") or ""})
    return {"files": sorted(rows, key=lambda x: -x.get("mtime", 0))}


@router.post("/api/memory-notes/{item_id}/approve")
def approve_memory_note(item_id: str):
    from biomni_ui.store import notes

    if not notes.approve(item_id):
        raise HTTPException(status_code=404, detail="No such remembered item")
    return {"items": notes.list_items()}


@router.get("/api/work-log")
def get_work_log(project_id: str = Query(default="", max_length=40), limit: int = Query(default=50, ge=1, le=200)):
    """What the tasks of a project (or of all projects) did, newest first: the project's own record of its work."""
    from biomni_ui.store import worklog

    return {"items": worklog.list_items(project_id or None, limit)}


@router.delete("/api/work-log")
def clear_work_log(project_id: str = Query(default="", max_length=40)):
    """Forget the work log of one project, or of all projects when no project is given."""
    from biomni_ui.store import worklog

    return {"removed": worklog.delete(project_id or None)}


@router.get("/api/projects/{project_id}/settings")
def get_project_settings(project_id: str):
    srv = _srv()
    if project_id != "quick" and not any(p["id"] == project_id for p in srv.store.list_projects()):
        raise HTTPException(status_code=404, detail="Project not found")
    return srv.store.get_project_settings(project_id)


@router.put("/api/projects/{project_id}/settings")
def put_project_settings(project_id: str, body: ProjectSettingsIn):
    srv = _srv()
    value = srv.ui_prefs.clean_project_settings(body.model_dump())
    known = {s["id"] for s in srv.skills.list()}
    value["skills"] = [x for x in value["skills"] if x in known]
    uploaded = {row["rel"] for row in srv.list_uploads()}  # the project's files are upload paths relative to the uploads folder
    value["files"] = [x for x in value["files"] if x in uploaded]  # only files that are really uploaded
    if not srv.store.set_project_settings(project_id, value):
        raise HTTPException(status_code=404, detail="Project not found")
    return value


@router.get("/api/schedules")
def list_schedules():
    srv = _srv()
    names = {p["id"]: p["name"] for p in srv.store.list_projects() if not p["default"]}
    return [_schedule_row(j, names) for j in srv.schedule_store.list()]


@router.get("/api/schedules/status")
def schedule_status():
    """Whether the scheduler is looking, when it last did, and which jobs are overdue (shown at the top of the Schedules page)."""
    srv = _srv()
    return srv.schedules.status(srv.schedule_store)


@router.get("/api/schedules/upcoming")
def upcoming_schedule_runs(days: int = Query(default=14, ge=1, le=60)):
    """When the switched-on schedules will run in the next days (soonest first), for the agenda on the Schedules page."""
    srv = _srv()
    return {"runs": srv.schedules.upcoming(srv.schedule_store.list(), time.time(), days)}


@router.post("/api/schedules")
def create_schedule(body: ScheduleIn):
    srv = _srv()
    spec = _schedule_spec(body)
    _check_capacity(body.enabled)
    mode = _schedule_mode(body)
    job = srv.schedule_store.create(body.name, body.prompt, body.project_id if mode == "existing" else None, spec, body.enabled, project_mode=mode)
    if mode == "own":
        srv._own_project(job)  # made now, so the user sees it and can give it its own background before the first run
    return job


@router.put("/api/schedules/{job_id}")
def update_schedule(job_id: str, body: ScheduleIn):
    srv = _srv()
    spec = _schedule_spec(body)
    _check_capacity(body.enabled, job_id)
    before = srv.schedule_store.get(job_id)
    if before is None:
        raise HTTPException(status_code=404, detail="Schedule not found")
    if body.project_mode is None and body.project_id in (None, before.get("project_id")):
        mode = srv.schedules.project_mode(before)  # a change that says nothing about the project (switching on or off) leaves it
        body.project_id = before.get("project_id")
    else:
        mode = _schedule_mode(body)
    job = srv.schedule_store.update(job_id, body.name, body.prompt, body.project_id if mode == "existing" else before.get("own_project") if mode == "own" else None,
                                spec, body.enabled, project_mode=mode)
    if job is None:
        raise HTTPException(status_code=404, detail="Schedule not found")
    if mode == "own" and job["name"] != before.get("name") and srv._project_exists(job.get("own_project")):
        names = {p["id"]: p["name"] for p in srv.store.list_projects()}
        if names.get(job["own_project"]) == str(before.get("name"))[:40] and job["name"][:40] not in names.values():
            srv.store.rename_project(job["own_project"], job["name"])  # the project keeps the job's name, unless the user gave it one of their own
    if mode == "own":
        srv._own_project(job)
    return job


@router.post("/api/schedules/{job_id}/own-project")
def move_schedule_to_own_project(job_id: str):
    """Give a job a project of its own and move its earlier runs there: those still in the shared Scheduled project or the quick-task area. Sessions the user
    moved elsewhere stay where they are; nothing is deleted."""
    srv = _srv()
    job = srv.schedule_store.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Schedule not found")
    project_id = srv._own_project(job)
    srv.schedule_store.mark(job_id, project_mode="own", project_id=project_id)
    ran = {str(r.get("conversation_id")) for r in job.get("history", []) if r.get("conversation_id")}
    ran |= {str(job["last_conversation_id"])} if job.get("last_conversation_id") else set()
    ran |= set(srv.store.conversations_asking("scheduled", job["prompt"]))  # runs older than the job's history
    moved = sum(1 for cid in sorted(ran) if srv.store.conversation_project(cid) in ("quick", "scheduled") and srv.store.set_project(cid, project_id))  # set_project refuses a session that is gone
    return {"project_id": project_id, "moved": moved}


@router.delete("/api/schedules/{job_id}")
def delete_schedule(job_id: str):
    srv = _srv()
    if not srv.schedule_store.delete(job_id):
        raise HTTPException(status_code=404, detail="Schedule not found")
    return {"ok": True}


@router.post("/api/schedules/{job_id}/run")
def run_schedule_now(job_id: str):
    """A test run (试运行): the job runs now, for real, and the schedule itself is not moved. The history marks it as a test."""
    srv = _srv()
    job = srv.schedule_store.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Schedule not found")
    try:
        task = srv._start_scheduled(job)
    except srv.schedules.SkipRun as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    now = time.time()
    srv.schedule_store.mark(job_id, last_status="test run started", last_run=now, last_task_id=task.id, last_conversation_id=task.conversation_id)
    srv.schedule_store.add_history(job_id, {"time": now, "status": "test", "task_id": task.id, "conversation_id": task.conversation_id})
    return {"id": task.id, "conversation_id": task.conversation_id}


@router.get("/api/projects/{project_id}/reproducibility-bundle")
def download_reproducibility_bundle(project_id: str):
    srv = _srv()
    from biomni_ui.store import repro_bundle

    proj = next((p for p in srv.store.list_projects() if p["id"] == project_id), None)
    proj_name = proj["name"] if proj else project_id
    convs = []
    for summary in [c for c in srv.store.list_conversations() if (c.get("project_id") or "quick") == project_id][:50]:
        full = srv.store.get_conversation(summary["id"])
        if full:
            convs.append(full)
    blob = repro_bundle.build_reproducibility_bundle(
        project_id,
        project_name=proj_name,
        app_version=srv._versioning.app_version(),
        sessions=convs,
    )
    import re as _re

    safe_name = _re.sub(r"[^A-Za-z0-9._-]+", "_", project_id) or "project"
    return Response(
        content=blob,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}_reproducibility_bundle.zip"'},
    )


@router.get("/api/projects/{project_id}/pack")
def export_project_pack_api(project_id: str):
    srv = _srv()
    from biomni_ui.store import repro_bundle

    proj = next((p for p in srv.store.list_projects() if p["id"] == project_id), None)
    proj_name = proj["name"] if proj else project_id
    pack = repro_bundle.export_project_pack(
        project_id,
        name=proj_name,
        skills=srv.skills.list(),
    )
    return pack


@router.post("/api/projects/{project_id}/pack/import")
def import_project_pack_api(project_id: str, body: PackImportIn):
    srv = _srv()
    from biomni_ui.store import repro_bundle

    try:
        res = repro_bundle.import_project_pack(project_id, body.pack, skill_store=srv.skills)
        if res.get("imported_skills"):
            srv._resync_skills()
        return res
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
