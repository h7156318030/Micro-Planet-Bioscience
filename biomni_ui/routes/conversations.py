"""Modular conversation, task execution, film/replay, file versions, annotations, and workspace file routes."""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, Header, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

router = APIRouter(tags=["conversations"])


def _srv() -> Any:
    import biomni_ui.server as srv

    return srv

def _agent_tools(agent) -> list[dict]:
    reg = getattr(agent, "tool_registry", None)
    tools = list(getattr(reg, "tools", []) or [])
    if tools:
        return tools
    try:
        from biomni_ui.tools import biomni_tools

        return [{"name": t["name"], "description": t.get("description") or "", "module": t.get("import") or ""} for t in biomni_tools.catalog()]
    except Exception:
        return []


def _upload_dir(scope: str | None = None) -> Path:
    srv = _srv()
    d = Path(srv._config().path) / "uploads"
    if scope is not None:
        try:
            d = d / srv.files.safe_scope(scope)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
    d.mkdir(parents=True, exist_ok=True)
    return d


def _allowed_roots(srv) -> list[Path]:
    """Roots allowed when serving, opening, or citing user files: workspace roots, uploads dir, and conversation results dir."""
    out: list[Path] = []
    seen: set[Path] = set()
    for r in [*srv.manager.roots, srv._upload_dir(), srv.workdir.results_base()]:
        try:
            rp = Path(r).resolve()
        except OSError:
            rp = Path(r)
        if rp not in seen:
            seen.add(rp)
            out.append(Path(r))
    return out


def _upload_rows(folder: Path, scope: str) -> list[dict]:
    srv = _srv()
    rows = []
    for p in folder.iterdir():
        if p.is_file() and p.suffix.lower() in srv.files.ALLOWED_EXT:
            row = srv.files.describe(p.resolve())
            row["scope"] = scope
            row["rel"] = p.name if scope == "" else f"{scope}/{p.name}"
            rows.append(row)
    return rows


def _earlier_turns(conversation_id: str | None) -> list[tuple[str, str]]:
    srv = _srv()
    conv = srv.store.get_conversation(conversation_id) if conversation_id else None
    out = []
    for t in (conv or {}).get("tasks", []):
        answer = next((e["text"] for e in t["events"] if e["type"] == "answer"), "")
        if answer:
            out.append((t["prompt"], answer[:800]))
    return out[-3:]


def _finished_task(task_id: str) -> tuple[dict, list[dict], list[tuple[str, str]]]:
    srv = _srv()
    conv_task = srv.store.get_task(task_id)
    if conv_task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if conv_task["status"] == "running":
        raise HTTPException(status_code=409, detail="The task is still running")
    conv = srv.store.get_conversation(conv_task["conversation_id"])
    events, earlier = [], []
    for t in conv["tasks"]:
        if t["id"] == task_id:
            events = t["events"]
            break
        answer = next((e["text"] for e in t["events"] if e["type"] == "answer"), "")
        if answer:
            earlier.append((t["prompt"], answer[:800]))
    return conv_task, events, earlier


def _draft_skill_later(task_id: str, prompt: str, events: list[dict], project_id: str | None = None) -> None:
    from biomni_ui.agent import learning

    srv = _srv()
    try:
        if not srv.manager.agent_ready:
            return
        sid = learning.draft_skill_for_task(srv.store, srv.skills, srv.manager.agent().llm, task_id, prompt, events, srv.assist.draft_skill, project_id)
        if sid:
            print(f"candidate skill {sid} drafted from task {task_id}")
    except Exception as e:
        print(f"skill draft skipped for {task_id}: {type(e).__name__}: {e}")


EDITABLE = (".md", ".txt")


def _in_session(folder: Path, path: str) -> str:
    p = Path(path)
    if not p.is_absolute():
        return p.as_posix()
    try:
        return p.resolve().relative_to(folder.resolve()).as_posix()
    except ValueError as e:
        raise HTTPException(status_code=400, detail="That file is not part of this session") from e


def _film_infer(system: str, user: str) -> str:
    srv = _srv()
    return srv.assist._ask(srv._llm(), system, user)


def receipts_mod_read(folder: Path) -> list[dict]:
    from biomni_ui.store import receipts

    return receipts.read_all(folder)


def _producing_code(cid: str, path: str) -> list[dict[str, str]]:
    from biomni_ui.store import versions

    srv = _srv()
    folder = srv._session_folder(cid)
    rel = _in_session(folder, path)
    rows = versions.versions_of(folder, rel)
    if not rows:
        return []
    latest = rows[0]
    conv = srv.store.get_conversation(cid) or {}
    task = next((t for t in conv.get("tasks", []) if t["id"] == latest.get("task_id")), None)
    if task is None:
        return []
    try:
        prov = versions.provenance(folder, rel, latest["version"], task, task.get("events", []) or [], [])
    except LookupError:
        return []
    return [{"title": c.get("title", ""), "language": c.get("language", ""), "code": c.get("code", "")} for c in prov["code"] if c.get("produced")]


def _reviewable(p: str) -> Path:
    srv = _srv()
    real = srv.files.resolve(p, _allowed_roots(srv))
    if real is None:
        raise HTTPException(status_code=404, detail="File not found or access is not allowed")
    return real


def _reviewer() -> str:
    srv = _srv()
    profile = (srv.prefs_store.load() or {}).get("profile") or {}
    last, first = str(profile.get("last_name") or "").strip(), str(profile.get("first_name") or "").strip()
    chinese = any("一" <= ch <= "鿿" for ch in last + first)
    return (last + first if chinese else " ".join(x for x in (first, last) if x)) or "审阅者"


def _pdf_to_review(p: str, paper: str) -> tuple[Path, Path]:
    srv = _srv()
    if paper:
        from biomni_ui.papers import papers as ui_papers

        path = ui_papers.pdf_file(paper)
        if path is None:
            raise HTTPException(status_code=404, detail="No PDF saved for this paper")
        return path, srv.ROOT / "ui_data" / "papers_pdf_originals" / path.name
    real = _reviewable(p)
    from biomni_ui.results import docx_review

    original = real if real.stem.endswith(docx_review.BACKUP_MARK) else docx_review.backup_path(real)
    return real, original


class NewTask(BaseModel):
    prompt: str = Field(min_length=1, max_length=20000)
    conversation_id: str | None = None
    approval: Approval | None = None  # plan and clarification answers the user approved
    mentions: list[dict[str, str]] = Field(default_factory=list, max_length=10)
    project_id: str | None = Field(default=None, max_length=40)  # where a brand-new conversation belongs
    mode: str = Field(default="plan", pattern="^(plan|ask|auto)$")  # plan: approve the plan, then run without questions; auto: no approval, no questions. ask is the old middle mode, read as plan
    subagents: str = Field(default="auto", pattern="^(off|auto|fast)$")  # off: none; auto: only pieces over five minutes; fast: only when the split is three times faster
    subagent_count: int | None = Field(default=None, ge=1, le=6)  # how many run at once (auto: the most); none: the Settings value
    draft_scope: str | None = Field(default=None, max_length=80)  # uploads made in a chat that had no conversation yet; they move into the new conversation


class PlanRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=20000)
    conversation_id: str | None = None
    mode: str | None = Field(default=None, max_length=10)  # "auto": fully automatic (see assist.looks_simple)


class Approval(BaseModel):
    plan: list[str] = Field(default_factory=list, max_length=12)
    answers: list[tuple[str, str]] = Field(default_factory=list, max_length=3)


class ConversationPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=80)
    project_id: str | None = Field(default=None, max_length=40)
    archived: bool | None = None
    pinned: bool | None = None
    unread: bool | None = None  # G7: false when the user opens the conversation


class ZipIn(BaseModel):
    paths: list[str] = Field(max_length=100)


class PromptIn(BaseModel):
    text: str = Field(min_length=1, max_length=20000)


class FilmStart(BaseModel):
    variant: str = "adapted"  # "adapted" (this app's window and name, English or Chinese) or "standard" (the research-film package unchanged, English)
    language: str = "en"  # the language of the film: "en" (the default) or "zh" (Chinese)
    kind: str = "explain"  # "explain" (a screenplay) or "replay" (the real records of the session)
    voice: str = "auto"  # the Chinese voice: auto | edge | doubao | windows (English is always the film maker's own voice)


class VoiceSample(BaseModel):
    engine: str = "auto"
    language: str = "zh"


class RestoreVersionIn(BaseModel):
    path: str = Field(min_length=1, max_length=500)
    version: int = Field(ge=1)


class AnnotationIn(BaseModel):
    path: str = Field(min_length=1, max_length=500)
    text: str = Field(min_length=1, max_length=1000)
    quote: str = Field(default="", max_length=500)


class NotesIn(BaseModel):
    text: str = Field(max_length=20000)


class SteerIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class PermissionAnswerIn(BaseModel):
    id: str = Field(min_length=4, max_length=40)
    choice: str = Field(pattern="^(once|conversation|project|global|deny)$")


class RunStyleIn(BaseModel):
    conversation_id: str = Field(min_length=1, max_length=64)
    kind: str = Field(pattern="^(goal|loop)$")
    text: str = Field(min_length=1, max_length=20000)
    max_rounds: int = Field(default=5, ge=1, le=12)  # goal: follow-up rounds at most
    minutes: int = Field(default=60, ge=1, le=7 * 24 * 60)  # loop: every N minutes
    max_runs: int = Field(default=10, ge=1, le=200)  # loop: runs at most, the first one included


class WordChangeIn(BaseModel):
    p: str = Field(min_length=1, max_length=1000)
    op: str = Field(pattern="^(comment|replace|accept|reject|accept_all|reject_all|delete_comment)$")
    version: str = Field(default="", max_length=40)
    para: int = -1
    start: int = Field(default=0, ge=0)
    quote: str = Field(default="", max_length=20000)
    text: str = Field(default="", max_length=20000)
    id: str = Field(default="", max_length=40)


class PdfChangeIn(BaseModel):
    p: str = Field(default="", max_length=1000)
    paper: str = Field(default="", max_length=64)
    op: str = Field(pattern="^(add|delete)$")
    version: str = Field(default="", max_length=40)
    page: int = Field(ge=0)
    first: int = -1
    last: int = -1
    kind: str = Field(default="highlight", pattern="^(highlight|underline|strikeout|note)$")
    text: str = Field(default="", max_length=20000)
    point: list[float] | None = Field(default=None, max_length=2)
    xref: int = 0


class FileTextIn(BaseModel):
    path: str = Field(min_length=1, max_length=500)
    text: str = Field(max_length=2_000_000)


class OpenIn(BaseModel):
    path: str
    action: str = "open"  # "open": the program this machine uses for that file type; "folder": show it in the file manager


class Feedback(BaseModel):
    vote: str | None = Field(default=None, pattern="^(up|down)$")


class Rating(BaseModel):
    score: int | None = Field(default=None, ge=1, le=5)  # 1 poor .. 5 excellent; null clears the score
    comment: str = Field(default="", max_length=1000)


@router.get("/api/conversations")
def list_conversations():
    srv = _srv()
    return srv.store.list_conversations()


@router.post("/api/prompt/optimize")
def optimize_prompt_endpoint(body: PromptIn):
    """提示词优化: the question rewritten by the prompt-optimisation model (Settings → Models). Nothing is sent to the agent."""
    srv = _srv()
    from biomni_ui.agent import assist

    try:
        return {"text": assist.optimize_prompt(srv._prompt_llm(), body.text)}
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"The prompt model did not answer: {type(e).__name__}: {str(e)[:160]}")


@router.post("/api/conversations/{conv_id}/details")
def session_details_endpoint(conv_id: str):
    """会话详情: a summary of the session, written by the session-details model from its questions and answers."""
    srv = _srv()
    from biomni_ui.agent import assist

    conv = srv.store.get_conversation(conv_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    parts = []
    for task in conv.get("tasks", []):
        answer = "".join(e.get("text", "") for e in task.get("events", []) if e.get("type") == "answer")
        parts.append(f"Question: {task.get('prompt', '')}\nAnswer: {answer[:4000]}")
    if not parts:
        return {"text": ""}
    try:
        return {"text": assist.session_details(srv._details_llm(), "\n\n".join(parts)[-30000:])}
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"The session-details model did not answer: {type(e).__name__}: {str(e)[:160]}")


@router.get("/api/conversations/{conv_id}")
def get_conversation(conv_id: str):
    srv = _srv()
    conv = srv.store.get_conversation(conv_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conv


@router.get("/api/conversations/{conv_id}/audit")
def export_conversation_audit(conv_id: str):
    """The whole conversation as one zip for audit and repeat (store/audit_export.py). Refused while a task is still running."""
    srv = _srv()
    import re
    from urllib.parse import quote

    from biomni_ui.store import audit_export

    conv = srv.store.get_conversation(conv_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if any(t.get("status") == "running" for t in conv.get("tasks") or []):
        raise HTTPException(status_code=409, detail="A task is still running. Export when it has finished.")
    data = audit_export.build(conv, srv.manager.roots)
    title = re.sub(r"[\\/:*?\"<>|\s]+", "_", str(conv.get("title") or "conversation"))[:60] or "conversation"
    name = f"{title}-audit-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    return Response(content=data, media_type="application/zip", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


@router.patch("/api/conversations/{conv_id}")
def update_conversation(conv_id: str, body: ConversationPatch):
    """Rename it, move it to another project (the page calls this "Transfer"), or archive / restore it (nothing is deleted)."""
    srv = _srv()
    if body.title is not None and not srv.store.rename(conv_id, body.title):
        raise HTTPException(status_code=404, detail="Conversation not found")
    if body.project_id is not None and not srv.store.set_project(conv_id, body.project_id):
        raise HTTPException(status_code=404, detail="Conversation or project not found")
    if body.archived is not None and not srv.store.set_archived(conv_id, body.archived):
        raise HTTPException(status_code=404, detail="Conversation not found")
    if body.pinned is not None and not srv.store.set_pinned(conv_id, body.pinned):
        raise HTTPException(status_code=404, detail="Conversation not found")
    if body.unread is not None and not srv.store.set_unread(conv_id, body.unread):
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"ok": True}


@router.get("/api/search")
def search_sessions(q: str = "", project: str | None = None):
    srv = _srv()
    return {"results": srv.store.search(q, project)}


@router.get("/api/conversations/{cid}/files")
def versioned_files(cid: str):
    srv = _srv()
    from biomni_ui.store import versions

    return {"files": list(versions.all_files(srv._session_folder(cid)).values())}


@router.post("/api/conversations/{cid}/film")
def film_start(cid: str, body: FilmStart):
    srv = _srv()
    from biomni_ui.film import aipoch as film_aipoch
    from biomni_ui.film import jobs as film_jobs
    from biomni_ui.film import speech

    conv = srv.store.get_conversation(cid)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    srv._llm()  # fail now (503) rather than inside the job when the model is not loaded
    try:
        return film_jobs.start(conv, body.kind, _film_infer, body.variant, body.language, body.voice if body.voice in speech.ENGINES else "auto")
    except film_aipoch.NotInstalled as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=409 if "already" in str(e) else 400, detail=str(e)) from e


@router.get("/api/film-component")
def film_component_status():
    """The film component (its libraries and the narration voice, which are downloaded on request): what is installed, how big it is, and the download in progress."""
    from biomni_ui.film import component

    return component.status()


@router.post("/api/film-component/install")
def film_component_install():
    """Starts downloading the film component in the background (it can be cancelled, and a later try goes on from what is already there)."""
    from biomni_ui.film import component

    try:
        return component.start_install()
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e


@router.delete("/api/film-component/install")
def film_component_cancel():
    from biomni_ui.film import component

    return {"cancelled": component.cancel_install()}


@router.delete("/api/film-component")
def film_component_remove():
    """Removes the downloaded film component (the film maker's libraries and the narration voice); the films already made stay."""
    from biomni_ui.film import component

    if not component.uninstall():
        raise HTTPException(status_code=409, detail="The film component is being installed; cancel that first.")
    return component.status()


@router.get("/api/conversations/{cid}/replay-file")
def replay_file(cid: str, lang: str = "", download: bool = False):
    """The step-by-step replay of the session as one HTML file that plays by itself (steps, a small player, the pictures; no film component, no model, no network). `lang` is en or zh;
    empty picks the language the session is written in."""
    srv = _srv()
    from biomni_ui.film import replay_file as film_replay_file

    conv = srv.store.get_conversation(cid)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if not any(t.get("events") for t in conv.get("tasks") or []):
        raise HTTPException(status_code=409, detail="This session has nothing to replay yet.")
    page = film_replay_file.build(conv, lang or None)
    safe = "".join(c for c in (conv.get("title") or "replay") if c not in '\\/:*?"<>|')[:60].strip() or "replay"
    headers = {"Content-Disposition": f"attachment; filename*=UTF-8''{__import__('urllib.parse').parse.quote(safe + ' (replay).html')}"} if download else {}
    return Response(content=page, media_type="text/html; charset=utf-8", headers=headers)


@router.get("/api/conversations/{cid}/films")
def film_list(cid: str):
    from biomni_ui.film import jobs as film_jobs

    return {"films": film_jobs.list_for(cid)}


@router.get("/api/films/voices")
def film_voices():
    from biomni_ui.film import speech

    return {"voices": speech.available()}  # the Chinese voices; English films are spoken by the film maker's own voice


@router.post("/api/films/voice-sample")
def film_voice_sample(body: VoiceSample):
    """A few seconds of a voice, to choose by ear. Returns the WAV; the voice that really spoke is in the X-Voice header."""
    srv = _srv()
    from biomni_ui.film import speech

    if body.engine not in speech.ENGINES:
        raise HTTPException(status_code=400, detail="Unknown voice")
    out = srv.ROOT / "ui_data" / "films" / "_samples" / f"{body.engine}-{body.language}.wav"
    try:
        info = speech.sample(body.engine, "zh", out)
    except Exception as e:  # noqa: BLE001 - the reason is shown next to the voice
        raise HTTPException(status_code=502, detail=str(e)[:200]) from e
    return FileResponse(out, media_type="audio/wav", headers={"X-Voice": info["engine"], "Cache-Control": "no-store"})


@router.get("/api/films/{job_id}")
def film_get(job_id: str):
    from biomni_ui.film import jobs as film_jobs

    job = film_jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Film not found")
    return job


@router.delete("/api/films/{job_id}")
def film_delete(job_id: str):
    """Stops a film that is being made, or deletes a finished one."""
    from biomni_ui.film import jobs as film_jobs

    job = film_jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Film not found")
    if job["state"] == "running":
        film_jobs.cancel(job_id)
        return {"ok": True, "state": "cancelling"}
    film_jobs.delete(job_id)
    return {"ok": True, "state": "deleted"}


@router.get("/api/films/{job_id}/{what}")
def film_file(job_id: str, what: str, download: bool = False):
    """what: player (player.html: the film, one file that plays by itself) or sources (sources.zip)."""
    from biomni_ui.film import jobs as film_jobs

    names = {"player": ("player.html", "text/html"), "sources": ("sources.zip", "application/zip")}
    job = film_jobs.get(job_id)
    if what not in names or not job:
        raise HTTPException(status_code=404, detail="Not found")
    name, mime = names[what]
    path = film_jobs.ROOT / job_id / name
    if not path.exists():
        raise HTTPException(status_code=404, detail="Not made yet")
    safe = "".join(c for c in (job.get("title") or "film") if c not in '\\/:*?"<>|')[:60].strip() or "film"
    headers = {"Content-Security-Policy": "sandbox allow-scripts"} if what == "player" else {}  # the player runs its own script, in a page of its own (no access to this app)
    return FileResponse(path, media_type=mime, headers=headers, filename=f"{safe}{path.suffix}" if download else None)


@router.get("/api/conversations/{cid}/versions")
def file_versions(cid: str, path: str):
    srv = _srv()
    from biomni_ui.store import versions

    folder = srv._session_folder(cid)
    return {"versions": versions.versions_of(folder, _in_session(folder, path))}


@router.get("/api/conversations/{cid}/kernel-variables")
def kernel_variables(cid: str):
    """What the conversation's Python and R sessions hold now: {"python": [{name, type, size}], "r": [...], "r_available", "running"}. A session that is
    not running (never started, retired after 30 idle minutes, or restarted after a timeout) lists nothing; asking never starts one."""
    srv = _srv()
    from biomni_ui.tools import pykernel

    srv._session_folder(cid)  # 404 for a conversation that does not exist
    out: dict[str, Any] = {"r_available": pykernel.r_available(), "running": {}}
    for lang in pykernel.LANGUAGES:
        out["running"][lang] = pykernel.POOL.peek(cid, lang) is not None
        out[lang] = pykernel.variables(cid, lang)
    return out


@router.get("/api/tasks/{task_id}/recipe")
def task_recipe(task_id: str):
    """P0-3: the settings and environment a task ran under, as they were when it started (never changed afterwards), the facts known at its
    end, and what differs from the settings in force now."""
    srv = _srv()
    from biomni_ui.store import recipes

    row = srv.store.get_task(task_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Task not found")
    kept = recipes.read(srv.workdir.conversation_dir(row["conversation_id"]), task_id)
    if kept is None:
        raise HTTPException(status_code=404, detail="This task has no recipe (it ran before recipes were kept).")
    from biomni_ui.agent import action_rules
    from biomni_ui.core import network_policy

    now = {"model": {}, "permissions": {"action_tier": action_rules.current_tier(), "network": {"mode": network_policy.load()["mode"]}}, "environment": recipes.environment()}
    return {**kept, "differs_now": recipes.differences(kept["recipe"], now)}


@router.get("/api/conversations/{cid}/recipes")
def conversation_recipes(cid: str):
    srv = _srv()
    from biomni_ui.store import recipes

    return {"recipes": recipes.listing(srv._session_folder(cid))}


@router.get("/api/conversations/{cid}/versions/verify")
def verify_versions(cid: str, fix: bool = False):
    """P0-2: each versioned file against the disk and its stored copy. With `fix=true`, a file that changed outside the app is kept as a new
    version first, so the history shows it."""
    srv = _srv()
    from biomni_ui.store import versions

    folder = srv._session_folder(cid)
    synced = versions.sync(folder) if fix else []
    return {"files": versions.verify(folder), "synced": synced}


@router.post("/api/conversations/{cid}/versions/adopt")
def adopt_versions(cid: str):
    """Bring the result files of this conversation that have no history into the version list (nothing is moved or changed)."""
    srv = _srv()
    from biomni_ui.store import versions

    return {"adopted": versions.adopt(srv._session_folder(cid))}


@router.post("/api/versions/adopt-all")
def adopt_all_versions():
    """The same for every conversation: how older conversations get a version history. Safe to run again."""
    from biomni_ui.store import versions, workdir as _workdir

    base = _workdir.results_base()
    folders = [d for d in base.iterdir() if d.is_dir()] if base.exists() else []
    result = versions.migrate_all(folders)
    return {"folders": len(folders), "adopted": result, "files": sum(len(v) for v in result.values() if not (v and str(v[0]).startswith("error:")))}


@router.get("/api/conversations/{cid}/version-file")
def version_file(cid: str, sha: str, name: str = "file", download: bool = False):
    srv = _srv()
    from biomni_ui.store import versions

    blob = versions.blob_path(srv._session_folder(cid), sha)
    if blob is None:
        raise HTTPException(status_code=404, detail="No such version")
    return FileResponse(blob, filename=name if download else None)


@router.post("/api/conversations/{cid}/versions/restore")
def restore_version(cid: str, body: RestoreVersionIn):
    srv = _srv()
    from biomni_ui.store import versions

    folder = srv._session_folder(cid)
    rel = _in_session(folder, body.path)
    try:
        version = versions.restore(folder, rel, body.version)
    except LookupError as e:
        raise HTTPException(status_code=404, detail="No such version") from e
    return {"version": version, "versions": versions.versions_of(folder, rel)}


@router.get("/api/conversations/{cid}/provenance")
def file_provenance(cid: str, path: str, version: int):
    """How one version was made: the question and answer, code steps, tool-call log, environment and review of the task that wrote it."""
    srv = _srv()
    from biomni_ui.store import versions

    folder = srv._session_folder(cid)
    path = _in_session(folder, path)
    rows = versions.versions_of(folder, path)
    found = next((v for v in rows if v["version"] == version), None)
    if found is None:
        raise HTTPException(status_code=404, detail="No such version")
    conv = srv.store.get_conversation(cid) or {}
    task = next((t for t in conv.get("tasks", []) if t["id"] == found.get("task_id")), None)
    events = (task or {}).get("events", []) or []
    stamps = [float(e.get("ts") or 0) for e in events if e.get("ts")]
    receipts_all: list[dict] = []
    if stamps:
        lo, hi = min(stamps) - 2, max(stamps) + 2
        for r in receipts_mod_read(folder):
            try:
                at = time.mktime(time.strptime(str(r.get("time")), "%Y-%m-%d %H:%M:%S"))
            except (ValueError, TypeError):
                continue
            if lo <= at <= hi:
                receipts_all.append(r)
    from biomni_ui.store import task_inputs

    inputs = task_inputs.read(folder, str(found.get("task_id") or ""))
    try:
        result = versions.provenance(folder, path, version, task, events, receipts_all, inputs=inputs)
        from biomni_ui.store import recipes  # P0-3: the settings and environment of the task that wrote this version

        result["recipe"] = recipes.read(folder, str(found.get("task_id") or ""))
        return result
    except LookupError as e:
        raise HTTPException(status_code=404, detail="No such version") from e


@router.get("/api/conversations/{cid}/annotations")
def list_annotations(cid: str):
    srv = _srv()
    from biomni_ui.store import annotations

    return {"items": annotations.list_items(srv._session_folder(cid))}


@router.post("/api/conversations/{cid}/annotations")
def add_annotation(cid: str, body: AnnotationIn):
    srv = _srv()
    from biomni_ui.store import annotations

    folder = srv._session_folder(cid)
    try:
        annotations.add(folder, body.path, body.text, body.quote, code=_producing_code(cid, body.path))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"items": annotations.list_items(folder)}


@router.delete("/api/conversations/{cid}/annotations/{item_id}")
def delete_annotation(cid: str, item_id: str):
    srv = _srv()
    from biomni_ui.store import annotations

    if not annotations.delete(srv._session_folder(cid), item_id):
        raise HTTPException(status_code=404, detail="No such comment")
    return {"items": annotations.list_items(srv._session_folder(cid))}


@router.get("/api/conversations/{conv_id}/notes")
def get_notes(conv_id: str):
    srv = _srv()
    text = srv.store.get_notes(conv_id)
    if text is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"text": text}


@router.put("/api/conversations/{conv_id}/notes")
def put_notes(conv_id: str, body: NotesIn):
    srv = _srv()
    if not srv.store.set_notes(conv_id, body.text):
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"ok": True}


@router.post("/api/files/zip")
def zip_files(body: ZipIn):
    """Several result files as one download (only files the workspace rules allow)."""
    srv = _srv()
    import io as _io
    import zipfile

    buf = _io.BytesIO()
    names: set[str] = set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for path in body.paths[:100]:
            real = srv.files.resolve(path, _allowed_roots(srv))
            if real is None:
                continue
            name, i = real.name, 1
            while name in names:
                i += 1
                name = f"{real.stem}-{i}{real.suffix}"
            names.add(name)
            z.write(real, name)
    if not names:
        raise HTTPException(status_code=404, detail="No file is available to download")
    from fastapi.responses import Response

    return Response(buf.getvalue(), media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="results.zip"'})


@router.delete("/api/conversations/{conv_id}")
def delete_conversation(conv_id: str):
    srv = _srv()
    if srv.manager.running_in(conv_id):
        raise HTTPException(status_code=409, detail="A task is running in this conversation. Stop it first.")
    srv.store.delete_conversation(conv_id)
    srv.manager.forget_history(conv_id)  # its saved memory and unfinished work go with it
    return {"ok": True}


@router.get("/api/mentions")
def search_mentions(q: str = Query("", max_length=80)):
    srv = _srv()
    if not srv.manager.agent_ready:
        return []
    agent = srv.manager.agent()
    return srv.mentions.search(
        q,
        skills=srv.skills,
        tools=_agent_tools(agent),
        data_lake=dict(getattr(agent, "data_lake_dict", {}) or {}),
        roots=_allowed_roots(srv),
    )


@router.get("/api/conversations/{cid}/notebook")
def session_notebook(cid: str):
    """The session as cells (questions, code steps with output, tool calls, answers), in order. Built from stored events only."""
    srv = _srv()
    from biomni_ui.results import notebook

    conv = srv.store.get_conversation(cid)
    if conv is None:
        raise HTTPException(status_code=404, detail="No such session")
    return {"title": conv.get("title", ""), "environment": notebook.environment(), "cells": notebook.build(conv)}


@router.post("/api/tasks")
def create_task(body: NewTask):
    srv = _srv()
    project_id = srv.store.conversation_project(body.conversation_id) if body.conversation_id else (body.project_id or "quick")
    new_cid = body.conversation_id
    mentions_in = [dict(m) for m in body.mentions]
    if not new_cid and body.draft_scope:
        new_cid = uuid.uuid4().hex[:12]
        moved = srv._adopt_draft(srv.files.safe_scope(body.draft_scope), new_cid)
        if moved:  # picked files point at the new folder now (handles case-insensitive Windows paths & rename-on-collision)
            if isinstance(moved, dict):
                lower_map = {str(k).replace("\\", "/").lower(): str(v) for k, v in moved.items()}
                mentions_in = [{**m, "id": lower_map.get(str(m.get("id", "")).replace("\\", "/").lower(), str(m.get("id", "")))} for m in mentions_in]
            else:
                old_dir, new_dir = moved
                mentions_in = [{**m, "id": str(m.get("id", "")).replace(old_dir, new_dir)} for m in mentions_in]
    if project_id != "quick" and not any(p["id"] == project_id for p in srv.store.list_projects()):
        project_id = "quick"
    project = srv.store.get_project_settings(project_id)
    mode = body.mode
    tools_off = {t for t in (project.get("tools_off") or []) if t in srv.TOGGLEABLE_TOOLS}  # tools the project has switched off

    extra = ""
    if body.approval:
        extra = srv.assist.approved_prompt(body.prompt, body.approval.plan, body.approval.answers)
    # skills the project attaches to every new task are mentioned like skills the user picked with "@"
    wanted = list(mentions_in)
    have = {(m.get("kind"), m.get("id")) for m in wanted}
    attached = list(project["skills"])
    wanted += [{"kind": "skill", "id": sid} for sid in dict.fromkeys(attached) if ("skill", sid) not in have]
    for m in wanted:  # a past session picked with "#": its recent exchanges go in as context
        if m.get("kind") == "session":
            digest = srv._session_digest(str(m.get("id") or ""))
            if digest:
                extra = "\n\n".join(x for x in (extra, digest) if x)
    if wanted:
        tool_names: set[str] = set()
        data_names: set[str] = set()
        if srv.manager.agent_ready:
            agent = srv.manager.agent()
            tool_names = {t.get("name", "") for t in _agent_tools(agent)}
            data_names = set(getattr(agent, "data_lake_dict", {}) or {})
        picked = srv.mentions.to_prompt(
            wanted,
            skills=srv.skills,
            tool_names=tool_names,
            data_names=data_names,
            roots=_allowed_roots(srv),
        )
        extra = "\n\n".join(x for x in (extra, picked) if x)
    prefs = srv.prefs_store.load()
    recent = srv.store.recent_files(project_id, body.conversation_id) if prefs["prefs"]["use_last_results"] else []
    brief = srv.ui_prefs.briefing(prefs, project, recent, question=body.prompt)
    extra = "\n\n".join(x for x in (extra, brief) if x)
    project_files = [str(srv._upload_dir() / f) for f in project.get("files", []) if (srv._upload_dir() / f).is_file()]  # rel paths: "scope/name" or a plain name
    if project_files:  # the project's own files: the agent opens them with python or bash when they are relevant
        extra = "\n\n".join(x for x in (extra, "Files this project has (uploaded for it; open them when relevant):\n" + "\n".join(f"- {p}" for p in project_files)) if x)
    pending, folder = [], None
    if body.conversation_id:  # comments left on result files since the last message go with this one
        from biomni_ui.store import annotations

        folder = srv.workdir.conversation_dir(body.conversation_id)
        pending = annotations.take_pending(folder)
        extra = "\n\n".join(x for x in (extra, annotations.as_prompt_text(pending)) if x)
    made = None
    if not body.conversation_id and project_id != "quick":  # filed before it starts: the run reads its project's memory and settings at once
        made = new_cid = new_cid or uuid.uuid4().hex[:12]
        srv.store.create_conversation(made, project_id, body.prompt)
    try:
        task = srv.manager.start(body.prompt.strip(), new_cid, extra, mode=mode, tools_off=tools_off,
                             delegation=body.subagents, delegate_count=body.subagent_count if body.subagent_count is not None else project.get("subagent_count"),
                             effort_override=project.get("effort") or None)
    except srv.Busy as e:
        if made:
            srv.store.discard_empty_conversation(made)
        raise HTTPException(status_code=409, detail=str(e)) from e
    # Persist attached file metadata on the task so sent user bubbles display clickable file cards.
    attached_files = []
    for m in mentions_in:
        if m.get("kind") == "file" and m.get("id"):
            real = srv.files.resolve(str(m["id"]), _allowed_roots(srv))
            if real:
                attached_files.append(srv.files.describe(real))
    if attached_files:
        task.emit({"type": "attachments", "files": attached_files})
    # What the task was given, for its Provenance (task_inputs.py): the picked files, data and sessions, and the project's files.
    from biomni_ui.store import task_inputs

    task_inputs.record(srv.workdir.conversation_dir(task.conversation_id), task.id,
                       [*mentions_in, *({"kind": "project_file", "id": str(f)} for f in project.get("files", []))])
    if pending and folder is not None:
        from biomni_ui.store import annotations

        annotations.mark_sent(folder, [a["id"] for a in pending], task.id)
    if not body.conversation_id and project_id != "quick":
        srv.store.set_project(task.conversation_id, project_id)
    return {"id": task.id, "conversation_id": task.conversation_id}


@router.post("/api/plan")
def draft_plan(body: PlanRequest):
    """Draft a plan (and clarifying questions) for the user to edit and approve before anything runs."""
    srv = _srv()
    if srv.assist.is_continue(body.prompt):
        # "continue" carries on with the unfinished task itself (its work is in the resume journal). No plan is drafted from older
        # answers in the conversation, which is how a stale task could be picked up instead.
        conv = srv.store.get_conversation(body.conversation_id) if body.conversation_id else None
        target = srv.assist.continue_target((conv or {}).get("tasks", []))
        if target is not None:
            return {"simple": True, "questions": [], "plan": [], "continues": target["id"]}
    if body.mode == "auto" and srv.assist.looks_simple(body.prompt):
        return {"simple": True, "questions": [], "plan": []}  # a plain question: no planner call, no plan
    from biomni_ui.agent import lane as _lanes

    if _lanes.enabled() and _lanes.simple_tier(body.prompt):
        return {"simple": True, "questions": [], "plan": []}  # a simple task (one thing to find or explain) is not planned, whichever mode: only medium and complex tasks have plans
    srv._llm()  # the agent must be ready; the plan itself is drafted by the planner model chosen in Settings (or the main model)
    llm = srv._planner_llm()
    try:
        return srv.assist.draft_plan(llm, body.prompt.strip(), _earlier_turns(body.conversation_id))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Plan drafting failed: {type(e).__name__}: {e}") from e


@router.post("/api/tasks/{task_id}/cancel")
def cancel_task(task_id: str):
    srv = _srv()
    if not srv.manager.cancel(task_id):
        raise HTTPException(status_code=404, detail="Task not found or already finished")
    return {"ok": True}


@router.post("/api/tasks/{task_id}/truncate")
def truncate_task(task_id: str):
    """Removes this task and every task after it in its conversation, so its question can be sent again, edited. 404 when the task is
    unknown; 409 while it or a task after it is still running."""
    srv = _srv()
    task = srv.store.get_task(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="No such task.")
    if srv.manager.running_in(task["conversation_id"]):
        raise HTTPException(status_code=409, detail="A task in this conversation is running. Stop it first, then edit the question.")
    removed = srv.store.truncate_from(task_id)
    srv.manager.forget_history(task["conversation_id"])  # the agent's own memory of the conversation follows the stored one
    return {"ok": True, "removed": removed}


@router.post("/api/tasks/{task_id}/steer")
def steer_task(task_id: str, body: SteerIn):
    """A message to a task that is running now: the agent takes it in at its next round. 409 when the task is not running yet or has finished."""
    srv = _srv()
    if not srv.manager.steer(task_id, body.text):
        raise HTTPException(status_code=409, detail="The task is not running now; send the message after it finishes")
    return {"ok": True}


@router.post("/api/tasks/{task_id}/permission")
def answer_permission(task_id: str, body: PermissionAnswerIn):
    """The user's answer to a database-permission request raised by a task (see permissions.py)."""
    from biomni_ui.core import permissions

    if not permissions.answer(body.id, body.choice):
        raise HTTPException(status_code=400, detail="Could not record the answer")
    return {"ok": True}


@router.post("/api/tasks/{task_id}/review")
def review_task(task_id: str):
    srv = _srv()
    task, events, earlier = _finished_task(task_id)
    s = srv.ui_settings.load(srv.SETTINGS_FILE)  # the reviewer model and level chosen in Settings (None: the main model)
    reviewer = srv._role_entry("reviewer_model_id")
    eff = s.get("reviewer_effort")
    llm = srv._build_llm(entry=reviewer, effort=eff, search=False) if (reviewer or eff) else srv._llm()
    try:
        text = srv.assist.review(llm, task["prompt"], events, earlier)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Review call failed: {type(e).__name__}: {e}") from e
    return srv.manager.add_event(task_id, {"type": "review", "text": text})


@router.post("/api/tasks/{task_id}/skill-draft")
def skill_draft(task_id: str):
    """A reusable skill drafted from this finished task: its method, generalised. Nothing is saved until the user reviews it."""
    srv = _srv()
    task, events, earlier = _finished_task(task_id)
    code = [e.get("code", "") for e in events if e.get("type") == "code" and e.get("code")]
    answer = next((e.get("text", "") for e in events if e.get("type") == "answer"), "")
    llm = srv._llm()
    try:
        return srv.assist.draft_skill(llm, task["prompt"], code, answer)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Drafting the skill failed: {type(e).__name__}: {e}") from e


@router.get("/api/tasks/{task_id}/skill-suggestion")
def get_task_skill_suggestion(task_id: str):
    """Zero-token rule check for whether a finished task contains reusable lessons worth saving as a skill."""
    srv = _srv()
    from biomni_ui.skills import evolution

    task, events, _ = _finished_task(task_id)
    return evolution.analyze_task_for_skill(task["prompt"], events, srv.skills.list())


@router.post("/api/tasks/{task_id}/skill-suggestion/draft")
def post_task_skill_evolution_draft(task_id: str):
    """Draft a new skill or diffed revision to an existing user skill. Never writes to disk until user confirms."""
    srv = _srv()
    from biomni_ui.skills import evolution

    task, events, _ = _finished_task(task_id)
    all_skills = srv.skills.list()
    analysis = evolution.analyze_task_for_skill(task["prompt"], events, all_skills)
    existing = srv.skills.get(analysis["target_skill_id"]) if analysis.get("target_skill_id") else None
    llm = None
    try:
        llm = srv._llm()
    except Exception:
        llm = None
    return evolution.build_skill_evolution_draft(
        task["prompt"],
        events,
        existing_skill=existing,
        llm=llm,
        analysis=analysis,
    )


@router.post("/api/tasks/{task_id}/suggest")
def suggest_task(task_id: str):
    srv = _srv()
    task, events, earlier = _finished_task(task_id)
    llm = srv._llm()
    try:
        items = srv.assist.suggest(llm, task["prompt"], events, earlier)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Generating follow-up questions failed: {type(e).__name__}: {e}") from e
    return srv.manager.add_event(task_id, {"type": "suggestions", "items": items})


@router.post("/api/run-style")
def set_run_style(body: RunStyleIn):
    """Goal mode or loop mode for a conversation (see automation/run_styles.py): the first task has just been started in it by the page."""
    srv = _srv()
    try:
        if body.kind == "goal":
            srv._run_styles.set_goal(body.conversation_id, body.text, body.max_rounds)
        else:
            srv._run_styles.set_loop(body.conversation_id, body.text, body.minutes, body.max_runs, first_ran=True)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return srv._run_styles.state(body.conversation_id)


@router.get("/api/run-style")
def get_run_style(conversation_id: str):
    srv = _srv()
    return srv._run_styles.state(conversation_id)


@router.delete("/api/run-style")
def stop_run_style(conversation_id: str, kind: str):
    srv = _srv()
    try:
        srv._run_styles.stop(conversation_id, kind)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return srv._run_styles.state(conversation_id)


@router.get("/api/conversations/{conversation_id}/library")
def conversation_library(conversation_id: str, project_id: str = ""):
    """What the library holds for one session, in the order the side panel shows it: the items the agent read in this session's tasks, the items linked to the session, and the items
    linked to its project. The rest of the library is searched from the same panel."""
    from biomni_ui.store import kb, notes

    used: list[str] = []
    db = notes._connect()
    try:
        for r in db.execute(
            "SELECT u.name AS name, SUM(u.calls) AS n, MAX(u.created) AS last FROM capability_use u JOIN tasks t ON t.id = u.task_id "
            "WHERE t.conversation_id = ? AND u.kind = 'file' AND u.technique = 'agent' GROUP BY u.name ORDER BY last DESC",
            (conversation_id,),
        ).fetchall():
            used.append(r["name"])
    finally:
        db.close()

    def rows(ids: list[str]) -> list[dict]:
        out = []
        for i in ids:
            try:
                item = kb.get(i)
            except ValueError:
                item = None
            if item:
                out.append(item)
        return out

    linked_c = [r["id"] for r in kb.items(level="conversation", ref_id=conversation_id, limit=100)["items"]]
    linked_p = [r["id"] for r in kb.items(level="project", ref_id=project_id, limit=100)["items"]] if project_id and project_id != "quick" else []
    seen: set[str] = set()

    def fresh(ids: list[str]) -> list[str]:
        out = [i for i in ids if i not in seen]
        seen.update(out)
        return out

    return {"used": rows(fresh(used)), "conversation": rows(fresh(linked_c)), "project": rows(fresh(linked_p))}


@router.get("/api/office-text")
def get_office_text(p: str = Query(...), start: int = Query(0, ge=0), max_chars: int = Query(60000, ge=1000, le=200000)):
    """The text of a .docx, .pptx, .xlsx, .pdf, .csv or .txt result, for the preview (U10). The same reader the agent uses, with the same guard."""
    srv = _srv()
    real = srv.files.resolve(p, _allowed_roots(srv))
    if real is None:
        raise HTTPException(status_code=404, detail="File not found or access is not allowed")
    from biomni_ui import office as office_tools  # imported here: the preview is the only page that needs it
    return {"name": real.name, "text": office_tools.read_office(str(real), start, max_chars)}


@router.get("/api/files/sheet")
def get_file_as_sheet(p: str = Query(...), sheet: str = Query("", max_length=120), start: int = Query(0, ge=0), q: str = Query("", max_length=200)):
    """A spreadsheet (.xlsx, .xlsm, .xls, .csv, .tsv) as rows of cells with their look, a page at a time, with a search over the whole sheet (sheet_view.py)."""
    srv = _srv()
    from biomni_ui.results import sheet_view

    real = srv.files.resolve(p, _allowed_roots(srv))
    if real is None:
        raise HTTPException(status_code=404, detail="File not found or access is not allowed")
    try:
        return sheet_view.view(real, sheet, start, query=q)
    except RuntimeError as e:
        raise HTTPException(status_code=501, detail=str(e)) from e
    except Exception as e:  # a damaged or locked file: said, not a crash
        raise HTTPException(status_code=400, detail=f"The spreadsheet could not be read: {type(e).__name__}: {str(e)[:200]}") from e


@router.get("/api/files/docx")
def get_word_review(p: str = Query(...)):
    """A Word file as the page reviews it: text, comments and tracked changes (docx_review.py)."""
    srv = _srv()
    from biomni_ui.results import docx_review

    try:
        return docx_review.read(_reviewable(p))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/api/files/docx")
def change_word_file(body: WordChangeIn):
    """Add a comment or a tracked change to a Word file, or accept / reject changes. The file as it was is kept beside it before the first change."""
    srv = _srv()
    from biomni_ui.results import docx_review

    try:
        return docx_review.change(_reviewable(body.p), body.op, version=body.version, para=body.para, start=body.start, quote=body.quote, text=body.text, ident=body.id,
                                  author=_reviewer())
    except docx_review.Changed as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/api/pdf-review")
def get_pdf_review(p: str = Query("", max_length=1000), paper: str = Query("", max_length=64)):
    """A PDF as the page annotates it: page sizes and annotations (pdf_review.py)."""
    srv = _srv()
    from biomni_ui.results import pdf_review

    try:
        return pdf_review.read(_pdf_to_review(p, paper)[0])
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/api/pdf-review/page")
def get_pdf_page(n: int = Query(..., ge=0), zoom: float = Query(1.5, ge=0.3, le=5), p: str = Query("", max_length=1000), paper: str = Query("", max_length=64)):
    srv = _srv()
    from biomni_ui.results import pdf_review

    try:
        data = pdf_review.picture(_pdf_to_review(p, paper)[0], n, zoom)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return Response(content=data, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})  # the address carries the file's version


@router.get("/api/pdf-review/words")
def get_pdf_words(n: int = Query(..., ge=0), p: str = Query("", max_length=1000), paper: str = Query("", max_length=64)):
    srv = _srv()
    from biomni_ui.results import pdf_review

    try:
        return {"words": pdf_review.words(_pdf_to_review(p, paper)[0], n)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/api/pdf-review")
def change_pdf(body: PdfChangeIn):
    """Add or delete an annotation in a PDF. The file as it was is kept before the first change."""
    srv = _srv()
    from biomni_ui.results import pdf_review

    path, original = _pdf_to_review(body.p, body.paper)
    try:
        return pdf_review.change(path, body.op, original=original, version=body.version, page=body.page, first=body.first, last=body.last, kind=body.kind, text=body.text,
                                 point=body.point, xref=body.xref, author=_reviewer())
    except pdf_review.Changed as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/api/files/pdf")
def get_file_as_pdf(p: str = Query(...)):
    """A Word, PowerPoint or Excel file drawn as pages (a PDF made with LibreOffice and kept in a cache). Returns JSON {available: false} where LibreOffice is not installed so the UI gracefully renders structured preview without HTTP 5xx errors."""
    srv = _srv()
    from fastapi.responses import JSONResponse
    from biomni_ui.results import office_pdf

    real = srv.files.resolve(p, _allowed_roots(srv))
    if real is None:
        raise HTTPException(status_code=404, detail="File not found or access is not allowed")
    try:
        pdf = office_pdf.to_pdf(real)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except RuntimeError as e:
        return JSONResponse({"available": False, "detail": str(e)}, status_code=200)
    return FileResponse(pdf, media_type="application/pdf")


@router.get("/api/files")
def get_file(p: str = Query(...), download: bool = False):
    srv = _srv()
    real = srv.files.resolve(p, _allowed_roots(srv))
    if real is None:
        raise HTTPException(status_code=404, detail="File not found or access is not allowed")
    from urllib.parse import quote

    headers = {"Content-Security-Policy": "sandbox"} if real.suffix.lower() in (".html", ".htm") else {}
    if not download:
        headers["Content-Disposition"] = f"inline; filename*=UTF-8''{quote(real.name)}"
    return FileResponse(real, headers=headers, filename=real.name if download else None)


@router.get("/api/files/chem")
def chem_page(p: str = Query(...), offset: int = Query(0, ge=0), limit: int = Query(24, ge=1, le=60)):
    """The 2D drawings of one block of molecules in a .smi/.smiles result (see chem_view.py)."""
    srv = _srv()
    from biomni_ui.results import chem_view

    real = srv.files.resolve(p, _allowed_roots(srv))
    if real is None or real.suffix.lower() not in chem_view.SUFFIXES:
        raise HTTPException(status_code=404, detail="File not found or access is not allowed")
    try:
        return chem_view.page(real, offset, limit)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.put("/api/conversations/{cid}/file-text")
def save_file_text(cid: str, body: FileTextIn):
    """Save an edited result (.md or .txt) of this session. What the file held is kept as a version first, so an edit can be undone
    from 'Details and versions'. A file outside the session folder, or of another type, is not written."""
    srv = _srv()
    from biomni_ui.store import versions

    folder = srv._session_folder(cid)
    real = (folder / _in_session(folder, body.path)).resolve()
    if real.suffix.lower() not in EDITABLE or not real.is_file() or not real.is_relative_to(folder.resolve()):
        raise HTTPException(status_code=404, detail="No such file to edit")
    versions.record(folder, real, None, "before an edit in the app")
    tmp = real.with_name(real.name + ".tmp")
    tmp.write_text(body.text, encoding="utf-8")
    tmp.replace(real)
    version = versions.record(folder, real, None, "edited in the app")
    return {"ok": True, "version": version}


@router.post("/api/open")
def open_on_this_machine(body: OpenIn, request: Request):
    """Open a result file with the default program, or show it in its folder. The app runs on the user's own computer; only requests from it are served."""
    srv = _srv()
    if not request.client or request.client.host not in ("127.0.0.1", "::1", "localhost"):
        raise HTTPException(status_code=403, detail="Files can only be opened on the computer running this app")
    real = srv.files.resolve(body.path, _allowed_roots(srv))
    if real is None:
        raise HTTPException(status_code=404, detail="File not found or access is not allowed")
    try:
        if body.action == "folder":
            srv.subprocess.Popen(["explorer", f"/select,{real}"])
        else:
            os.startfile(str(real))  # type: ignore[attr-defined]  # Windows: the associated program
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Could not open: {type(e).__name__}: {e}") from e
    return {"ok": True, "path": str(real)}


@router.get("/api/uploads")
def list_uploads(scope: str | None = None):
    """With a scope: that conversation's (or draft's) files only, which is what its drive shows. Without one: every upload, for the Settings lists."""
    srv = _srv()
    if scope is not None:
        return sorted(srv._upload_rows(srv._upload_dir(scope), srv.files.safe_scope(scope)), key=lambda x: -x["mtime"])
    base = srv._upload_dir()
    rows = srv._upload_rows(base, "")
    for sub in base.iterdir():
        if sub.is_dir():
            rows += srv._upload_rows(sub, sub.name)
    return sorted(rows, key=lambda x: -x["mtime"])


@router.post("/api/uploads")
async def upload_file(file: UploadFile = File(...), scope: str | None = None):
    srv = _srv()
    try:
        name = srv.files.safe_upload_name(file.filename or "")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    dest = srv._upload_dir(scope or srv.files.UNFILED) / name
    size = 0
    try:
        with dest.open("wb") as f:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > srv.files.MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="File is larger than 100 MB")
                f.write(chunk)
    except HTTPException:
        dest.unlink(missing_ok=True)
        raise
    row = srv.files.describe(dest.resolve())
    row["scope"] = dest.parent.name
    row["rel"] = f"{dest.parent.name}/{dest.name}"
    return row


@router.delete("/api/uploads/{name}")
def delete_upload(name: str, scope: str | None = None):
    srv = _srv()
    try:
        safe = srv.files.safe_upload_name(name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    target = srv._upload_dir(scope or srv.files.UNFILED) / safe
    if not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    target.unlink()
    return {"ok": True}


@router.post("/api/tasks/{task_id}/feedback")
def task_feedback(task_id: str, body: Feedback):
    """Record a thumbs up / down (or clear it with null); the latest feedback event of a task wins."""
    srv = _srv()
    if srv.store.get_task(task_id) is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return srv.manager.add_event(task_id, {"type": "feedback", "vote": body.vote})


@router.get("/api/tasks/{task_id}/rating")
def get_task_rating(task_id: str):
    from biomni_ui.agent import learning

    return {"rating": learning.rating_of(task_id)}


@router.post("/api/tasks/{task_id}/rating")
def rate_task(task_id: str, body: Rating):
    """The user's score and comment for a finished task. The score teaches the app (see learning.py): the notes this task was given are
    kept or retired, the comment becomes a note for the project, the skills it used are judged, and a well-rated task gets a candidate
    skill drafted in the background."""
    srv = _srv()
    from biomni_ui.agent import learning

    task, events, _earlier = _finished_task(task_id)
    project_id = srv.store.conversation_project(task["conversation_id"])
    if project_id == "quick":  # the quick project is "all projects" for notes, as in the runner
        project_id = None
    rating = learning.set_rating(task_id, body.score, body.comment)
    srv.manager.add_event(task_id, {"type": "rating", "score": rating["score"], "comment": rating["comment"]})  # the page shows it after a reload
    learned = learning.apply_rating(task_id, body.score, body.comment, project_id, srv.skills, learning.skills_used(events), prompt=task["prompt"] or "")
    if body.score is not None and body.score >= learning.HIGH:
        threading.Thread(target=srv._draft_skill_later, args=(task_id, task["prompt"], events, project_id), name="skill-draft", daemon=True).start()
    return {"rating": rating, "learned": learned}


@router.get("/api/tasks/{task_id}/events")
async def task_events(request: Request, task_id: str, start: int = Query(0, alias="from"), last_event_id: str | None = Header(None)):
    """Live events of a task as server-sent events. It is an async generator that checks the task a few times a second and holds no
    worker thread while it waits, so many open streams cannot stall the other requests (they used to, one thread per stream)."""
    srv = _srv()
    import asyncio

    task = srv.manager.get(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if last_event_id and last_event_id.isdigit():
        start = int(last_event_id) + 1

    async def gen():
        i = start
        seen_draft = -1
        quiet = 0.0
        while True:
            if await request.is_disconnected():
                return
            batch, finished, draft, ver = task.snapshot_from(i)
            if batch:
                for ev in batch:
                    yield f"id: {ev['seq']}\ndata: {json.dumps(ev, ensure_ascii=False)}\n\n"
                i += len(batch)
                quiet = 0.0
            elif finished:
                return
            elif ver != seen_draft:
                seen_draft = ver  # live text of the call in progress: no id, not part of the stored log
                yield f"data: {json.dumps({'type': 'draft', 'text': srv.live_window(draft)}, ensure_ascii=False)}\n\n"
                quiet = 0.0
            else:
                quiet += 0.1
                if quiet >= 15:  # a comment line keeps the connection open through proxies and idle timers
                    quiet = 0.0
                    yield ": ping\n\n"
            await asyncio.sleep(0.1)

    headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    return StreamingResponse(gen(), media_type="text/event-stream", headers=headers)
