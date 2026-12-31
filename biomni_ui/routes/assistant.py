"""The proactive agent's routes (PLAN.md P6-1): its chat, its settings, its activity and its answer style. They were moved out of server.py
unchanged. The model for the chat and the picture target are still chosen in server.py (the tests patch them there)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field

router = APIRouter()
ROOT = Path(__file__).resolve().parent.parent.parent


def _proactive_llm():
    from biomni_ui import server  # the model is chosen in Settings and read by server.py

    return server._proactive_llm()


def _image_target():
    from biomni_ui import server

    return server._image_target()


TEXT_SUFFIXES = {".txt", ".md", ".csv", ".tsv", ".json", ".py", ".r", ".log", ".xml", ".yaml", ".yml"}
PICTURE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
DOC_KINDS = {".pdf": "pdf", ".docx": "docx", ".html": "html", ".htm": "html"}
ATTACH_CHARS = 6000  # the most of each attached file's text the chat is given; the file itself stays in the uploads folder


def _with_attachments(text: str, rels: list[str]) -> str:
    """The message with the files attached to it: each file's name and where it is kept, and the start of its text when it has any. The chat
    model reads the text here; a task can open the file itself by its path."""
    if not rels:
        return text
    from biomni_ui import server
    from biomni_ui.store import libraries

    root = server._upload_dir().resolve()
    blocks = []
    for rel in rels[:5]:
        p = (root / str(rel)).resolve()
        if not str(rel).strip() or not p.is_relative_to(root) or not p.is_file():
            raise HTTPException(status_code=422, detail="An attached file is no longer in the uploads folder.")
        ext = p.suffix.lower()
        if ext in PICTURE_SUFFIXES:
            body = _picture_words(p, text)
            head = f"[Attached picture: {p.name}, kept at {p}]"
        else:
            kind = DOC_KINDS.get(ext) or ("text" if ext in TEXT_SUFFIXES else "")
            body = libraries._text_of(p, kind)[:ATTACH_CHARS] if kind else ""
            head = f"[Attached file: {p.name}, kept at {p}]"
        blocks.append(f"{head}\n{body}" if body else f"{head} (its text could not be read here)")
    words = (text or "").strip()
    return "\n\n".join(([words] if words else []) + blocks)


def _picture_words(path: Path, question: str) -> str:
    """What the picture model (or the logged-in ChatGPT model) says about a picture; empty when none can read it."""
    from biomni_ui.agent import senses

    try:
        return (senses.describe_image(path, (question or "").strip()) or "")[:ATTACH_CHARS]
    except Exception:
        return ""


def _attachments_of(rels: list[str]) -> list[dict[str, str]]:
    """The attached files as the chat shows them: the name, whether it is a picture or a file, and the place it is kept (a picture is drawn,
    a file is a link). Raises HTTPException for a file that is not in the uploads folder."""
    from biomni_ui import server

    root = server._upload_dir().resolve()
    out: list[dict[str, str]] = []
    for rel in rels[:5]:
        p = (root / str(rel)).resolve()
        if not str(rel).strip() or not p.is_relative_to(root) or not p.is_file():
            raise HTTPException(status_code=422, detail="An attached file is no longer in the uploads folder.")
        out.append({"name": p.name, "path": str(p), "kind": "picture" if p.suffix.lower() in PICTURE_SUFFIXES else "file"})
    return out


class AssistantIn(BaseModel):

    project_id: str = Field(default="quick", max_length=80)

    text: str = Field(default="", max_length=4000)

    thread_id: str | None = Field(default=None, max_length=40)

    focus: str | None = Field(default=None, max_length=80)  # the project the researcher is working in (the thread itself is project_id's)
    files: list[str] = Field(default_factory=list, max_length=5)  # files attached to the message: their places in the uploads folder (scope/name)





@router.get("/api/assistant")

def get_assistant(project_id: str = Query(default="quick", max_length=80)):

    """The floating assistant of a project: its newest thread with the messages, and the list of its threads."""

    from biomni_ui.agent import assistant



    try:

        return assistant.view(project_id)

    except ValueError as e:

        raise HTTPException(status_code=404, detail=str(e)) from e





class AgentSettingsIn(BaseModel):

    permissions: dict[str, str] | None = None  # the action name -> auto, ask or off; only the names sent change

    scope: Any = None  # "all", or the list of project ids the agent may act in

    stuck: str | None = Field(default=None, max_length=10)  # how a stuck task is handled: off, remind, ask or auto





@router.post("/api/assistant/events/run")

def run_assistant_events():

    """P2-1/P2-2: look for new events in the app and propose each as a card in its project's chat. Returns the proposed keys."""

    from biomni_ui.agent import assistant



    return {"proposed": assistant.run_events()}





class AnswerStyleIn(BaseModel):

    style: str = Field(max_length=12)  # concise, standard or detailed





@router.get("/api/assistant/answer-style")

def get_answer_style_route():

    from biomni_ui.agent import assistant



    return {"style": assistant.get_answer_style(), "styles": list(assistant.ANSWER_STYLES)}





@router.put("/api/assistant/answer-style")

def put_answer_style_route(body: AnswerStyleIn):

    from biomni_ui.agent import assistant



    try:

        return {"style": assistant.set_answer_style(body.style)}

    except ValueError as e:

        raise HTTPException(status_code=422, detail=str(e)) from e





@router.get("/api/agent/settings")

def get_agent_settings():

    """What the proactive agent may do (each action auto, ask or off) and where (its scope: all projects, or some)."""

    from biomni_ui.agent import assistant



    return assistant.get_settings()





@router.put("/api/agent/settings")

def put_agent_settings(body: AgentSettingsIn):

    from biomni_ui.agent import assistant



    try:

        return assistant.save_settings(body.permissions, body.scope, body.stuck)

    except ValueError as e:

        raise HTTPException(status_code=422, detail=str(e)) from e





class RestoreDefaultsIn(BaseModel):
    overwrite: bool = False  # false: fill in only what is missing and keep every choice made; true: every action back to its default


@router.post("/api/agent/settings/restore")
def restore_agent_settings(body: RestoreDefaultsIn):
    """Restore the default permissions. By default only the missing ones are added; the answer lists what was added and what was kept."""
    from biomni_ui.agent import assistant

    return assistant.restore_defaults(body.overwrite)


@router.get("/api/agent/activity")

def get_agent_activity(project_id: str = Query(default="quick", max_length=80), limit: int = Query(default=30, ge=1, le=100)):

    """The work around a project: its tasks (running first) and the agent's background runs for it."""

    from biomni_ui.agent import assistant



    try:

        return assistant.activity(project_id, limit)

    except ValueError as e:

        raise HTTPException(status_code=404, detail=str(e)) from e





@router.get("/api/agent/activity/{kind}/{item_id}")

def get_agent_activity_item(kind: str, item_id: str, project_id: str = Query(default="quick", max_length=80)):

    """One item of the activity list in detail: a task's steps and answer, or what a background run found."""

    from biomni_ui.agent import assistant



    try:

        return assistant.activity_detail(project_id, kind, item_id)

    except ValueError as e:

        raise HTTPException(status_code=404, detail=str(e)) from e





@router.get("/api/assistant/thread")

def get_assistant_thread(project_id: str = Query(default="quick", max_length=80), thread_id: str = Query(min_length=1, max_length=40)):

    """An earlier thread of the project, opened again: its messages and the project's list of threads."""

    from biomni_ui.agent import assistant



    try:

        return assistant.thread_view(project_id, thread_id)

    except ValueError as e:

        raise HTTPException(status_code=404, detail=str(e)) from e





@router.post("/api/assistant/messages")

def send_assistant_message(body: AssistantIn):

    """One message to the proactive assistant; the reply is one call to the 主动模型 (see assistant.py)."""

    from biomni_ui.agent import assistant



    try:

        return assistant.chat(_proactive_llm(), body.project_id, _with_attachments(body.text, body.files), body.thread_id, focus=body.focus,
                              shown=body.text, attachments=_attachments_of(body.files) if body.files else None)

    except ValueError as e:

        raise HTTPException(status_code=422, detail=str(e)) from e

    except RuntimeError as e:

        raise HTTPException(status_code=503, detail=str(e)) from e





class AssistantImageIn(BaseModel):

    project_id: str = Field(default="quick", max_length=64)

    thread_id: str | None = Field(default=None, max_length=64)

    focus: str | None = Field(default=None, max_length=80)

    text: str = Field(default="", max_length=2000)

    image: str = Field(min_length=20, max_length=9_000_000)
    files: list[str] = Field(default_factory=list, max_length=5)





@router.post("/api/assistant/images")

def send_assistant_image(body: AssistantImageIn):

    """A picture in the proactive agent's chat: the picture model reads it (Settings → Models), and the chat model answers the researcher's

    words with that description (agent/chat_images.py)."""

    from biomni_ui.agent import assistant, chat_images

    from biomni_ui.agent import senses



    try:

        path = chat_images.save(body.image, ROOT / "ui_data" / "assistant_images")

        description = senses.describe_image(path, body.text)  # Settings' picture model, else the logged-in ChatGPT model

    except ValueError as e:

        raise HTTPException(status_code=422, detail=str(e)) from e

    except RuntimeError as e:  # no picture model is chosen

        raise HTTPException(status_code=503, detail=str(e)) from e

    except Exception as e:  # the picture model failed on this picture: say so rather than invent a description

        raise HTTPException(status_code=502, detail="The picture model could not read the picture.") from e

    try:

        return assistant.chat(_proactive_llm(), body.project_id, chat_images.compose(_with_attachments(body.text, body.files), description), body.thread_id, focus=body.focus)

    except ValueError as e:

        raise HTTPException(status_code=422, detail=str(e)) from e

    except RuntimeError as e:

        raise HTTPException(status_code=503, detail=str(e)) from e





@router.post("/api/assistant/threads")

def start_assistant_thread(body: AssistantIn):

    """Starts a new empty thread for the project; the earlier threads are kept in its list."""

    from biomni_ui.agent import assistant



    try:

        assistant.new_thread(body.project_id)

        return assistant.view(body.project_id)

    except ValueError as e:

        raise HTTPException(status_code=404, detail=str(e)) from e





class AssistantCommandIn(BaseModel):

    project_id: str = Field(default="quick", max_length=80)

    name: str = Field(min_length=1, max_length=40)

    args: dict[str, str] = Field(default_factory=dict)

    thread_id: str | None = Field(default=None, max_length=40)

    focus: str | None = Field(default=None, max_length=80)  # the project the command acts on (the thread is project_id's)





@router.post("/api/assistant/command")

def assistant_command(body: AssistantCommandIn):

    """A command the researcher gives the agent (a button, or an action named in a sentence). It runs at once, except an action that sends

    words outside this computer, which waits for a click (see assistant.py)."""

    from biomni_ui.agent import assistant



    try:

        return assistant.command(_proactive_llm(), body.project_id, body.name, body.args, body.thread_id, focus=body.focus)

    except ValueError as e:

        raise HTTPException(status_code=422, detail=str(e)) from e





@router.post("/api/assistant/actions/{message_id}/confirm")

def confirm_assistant_action(message_id: str):

    """The researcher confirms an action the agent suggested (or an outward search): it runs now."""

    from biomni_ui.agent import assistant



    try:

        return assistant.confirm(message_id, _proactive_llm())

    except ValueError as e:

        raise HTTPException(status_code=409, detail=str(e)) from e





@router.post("/api/assistant/actions/{message_id}/cancel")

def cancel_assistant_action(message_id: str):

    from biomni_ui.agent import assistant



    try:

        return assistant.cancel(message_id)

    except ValueError as e:

        raise HTTPException(status_code=409, detail=str(e)) from e


@router.get("/api/assistant/thread/{thread_id}/audit")
def export_thread_audit(thread_id: str, project_id: str = Query(default="quick", max_length=80)):
    """The proactive chat as one zip for audit: the messages, every step in order, a transcript, a replay page, and the audit zip of each
    task the chat started (a task still running is not included yet). See agent/thread_audit.py."""
    import time
    from urllib.parse import quote

    from biomni_ui import server
    from biomni_ui.agent import assistant, thread_audit
    from biomni_ui.store import audit_export

    thread, msgs, log = _thread_parts(project_id, thread_id)
    task_zips: dict[str, bytes] = {}
    for conv_id in thread_audit.task_conversations(log, thread.get("conversation_id", "")):
        conv = server.store.get_conversation(conv_id)
        if conv is None or any(t.get("status") == "running" for t in conv.get("tasks") or []):
            continue
        task_zips[conv_id] = audit_export.build(conv, [*server.manager.roots, server._upload_dir(), server.workdir.results_base()])
    data = thread_audit.build_zip(thread, msgs, log, task_zips)
    name = f"proactive-chat-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    return Response(content=data, media_type="application/zip", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


@router.get("/api/assistant/thread/{thread_id}/replay")
def replay_thread(thread_id: str, project_id: str = Query(default="quick", max_length=80)):
    """The proactive chat as a timeline page, every step in order (opens in any browser)."""
    import time

    from fastapi.responses import HTMLResponse

    from biomni_ui.agent import thread_audit

    thread, msgs, log = _thread_parts(project_id, thread_id)
    page = thread_audit.replay_page(thread, thread_audit.timeline(msgs, log), time.time())
    return HTMLResponse(page)


def _thread_parts(project_id: str, thread_id: str) -> tuple[dict, list, list]:
    """The thread, all its messages and its logged steps; 404 when the thread is not in this project."""
    from biomni_ui.agent import assistant

    try:
        thread = assistant._thread_for(project_id, thread_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    if thread is None:
        raise HTTPException(status_code=404, detail="No such thread in this project.")
    return thread, assistant.messages(thread_id, limit=100000), assistant.thread_log(thread_id)

