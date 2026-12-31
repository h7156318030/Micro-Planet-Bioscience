"""Modular settings, system diagnostics, remote access, usage/metrics, voice, messaging, account, and update routes."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, File, HTTPException, Query, Request, Response, UploadFile, WebSocket
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

router = APIRouter(tags=["settings_routes"])


def _srv() -> Any:
    import biomni_ui.server as srv

    return srv

def _r_available() -> bool:
    try:
        from biomni_ui.tools import pykernel

        return pykernel.r_available()
    except Exception:
        return False


def _settings_view() -> dict:
    srv = _srv()
    cfg = srv._config()
    return {
        "values": {
            "source": cfg.source,
            "model": cfg.llm,
            "use_tool_retriever": cfg.use_tool_retriever,
            "commercial_mode": cfg.commercial_mode,
            "reasoning_effort": srv._effort(),
        },
        "sources": srv.ui_settings.SOURCES,
        "custom_ready": srv._custom_ready(),
    }


def _classification_view() -> dict:
    from biomni_ui.core import classification
    from biomni_ui.models import jev

    return {**classification.public_state(), "stats": jev.stats(), "recent": jev.recent(30)}


def _propose_from_cv(text: str) -> dict:
    """Extract profile fields from CV/page text via LLM, falling back cleanly to local heuristic parsing when no model is ready or fails."""
    from biomni_ui.core import profile

    srv = _srv()
    llm = None
    try:
        llm = srv._helper_llm()
    except Exception:
        llm = None
    if llm is not None:
        try:
            return profile.resume_proposal(text, llm, timeout=profile.CV_MODEL_SECONDS)
        except (profile.CvModelTimeout, ValueError):
            pass
        except Exception:
            pass
    try:
        return profile.heuristic_proposal(text)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


def _merge_and_save_profile(proposal: dict) -> dict:
    """Merge extracted proposal fields into the persisted user profile without wiping existing non-empty fields."""
    from biomni_ui.core import profile

    cur = profile.load()
    patch: dict = {}
    for k in ("first_name", "last_name", "position", "institution", "languages", "scholar", "orcid", "website"):
        v = str(proposal.get(k) or "").strip()
        if v:
            patch[k] = v
    for lk in ("interests", "projects", "skills", "background", "publications"):
        incoming = [str(x).strip() for x in (proposal.get(lk) or []) if str(x).strip()]
        if incoming:
            existing = list(cur.get(lk) or [])
            seen = {x.lower() for x in existing}
            for it in incoming:
                if it.lower() not in seen:
                    existing.append(it)
                    seen.add(it.lower())
            limit, _ = profile._limits(lk)
            patch[lk] = existing[:limit]
    if patch:
        return profile.save(patch)
    return cur


def _sync_local_profile_from_account(res: dict) -> None:
    srv = _srv()
    try:
        user = res.get("user") if isinstance(res, dict) else None
        if not isinstance(user, dict):
            return
        cur_p = srv.prefs_store.load()
        prof = cur_p.get("profile") or {}
        updates = {}
        if not prof.get("first_name") and str(user.get("name") or "").strip():
            updates["first_name"] = str(user["name"]).strip()[:40]
        if not prof.get("institution") and str(user.get("institution") or "").strip():
            updates["institution"] = str(user["institution"]).strip()[:120]
        if updates:
            srv.prefs_store.save({"profile": updates, "prefs": {}})
    except Exception:
        pass


_WECHAT_QR_PAGE = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>微信扫码绑定</title>
<style>
body { font-family: system-ui, sans-serif; margin: 24px; color: #111; background: #fff; }
#qr svg { width: 260px; height: 260px; }
#msg { margin: 12px 0; font-size: 15px; }
a { word-break: break-all; font-size: 13px; }
</style></head>
<body>
<h2>微信扫码绑定</h2>
<p>用手机微信扫描下方二维码，确认后这个微信会绑定到本应用。</p>
<div id="qr"></div>
<p id="link"></p>
<p id="msg">正在获取二维码…</p>
<script>
var labels = {wait: "等待扫码", scaned: "已扫码，请在手机上确认", expired: "二维码已过期，请刷新页面重新获取",
  confirmed: "绑定成功", binded_redirect: "这个微信已绑定到另一个实例", verify_code_blocked: "输入错误次数过多，请稍后再试", none: "请刷新页面"};
function show(d) {
  if (d.svg) { document.getElementById("qr").innerHTML = d.svg; }
  if (d.url) { document.getElementById("link").innerHTML = '如果无法扫码，可以打开：<a href="' + d.url.replace(/"/g, "") + '">' + d.url.replace(/</g, "") + "</a>"; }
}
function say(status, message) { document.getElementById("msg").textContent = message || labels[status] || status; }
function poll() {
  fetch("/api/messaging/wechat/login").then(function (r) { return r.json(); }).then(function (d) {
    say(d.status, d.message);
    if (d.status === "confirmed" || d.status === "expired" || d.status === "binded_redirect" || d.status === "verify_code_blocked" || d.status === "none") return;
    setTimeout(poll, 1500);
  }).catch(function () { say("wait", "连接中断，正在重试…"); setTimeout(poll, 3000); });
}
fetch("/api/messaging/wechat/login", {method: "POST"}).then(function (r) {
  if (!r.ok) return r.json().then(function (e) { throw new Error(e.detail || "failed"); });
  return r.json();
}).then(function (d) { show(d); say("wait"); poll(); }).catch(function (e) { say("none", "获取二维码失败：" + e.message); });
</script>
</body></html>
"""



class SettingsIn(BaseModel):
    source: str | None = None
    model: str | None = None
    use_tool_retriever: bool | None = None
    commercial_mode: bool | None = None


class FrameworkChoice(BaseModel):
    id: str = Field(min_length=1, max_length=20)


class PrefsIn(BaseModel):
    profile: dict = Field(default_factory=dict)
    prefs: dict = Field(default_factory=dict)


class BallVoiceIn(BaseModel):
    on: bool


class BallIn(BaseModel):
    mode: str = Field(pattern="^(desktop|page|off)$")


class OrbImageIn(BaseModel):
    png: str = Field(max_length=600_000)


class ClearIn(BaseModel):
    confirm: str


class LiteratureAccessIn(BaseModel):
    contact_email: str | None = Field(default=None, max_length=200)
    ncbi_api_key: str | None = Field(default=None, max_length=200)


class ClassificationIn(BaseModel):
    enabled: bool | None = None
    provider: str | None = Field(default=None, max_length=20)
    base_url: str | None = Field(default=None, max_length=200)
    model: str | None = Field(default=None, max_length=60)
    route_tasks: bool | None = None
    select_capabilities: bool | None = None
    api_key: str | None = Field(default=None, max_length=300)


class PackagesIn(BaseModel):
    packages: list[str] = Field(min_length=1, max_length=40)


class NotebookPythonIn(BaseModel):
    path: str | None = Field(default=None, max_length=500)


class UpdateApplyIn(BaseModel):
    confirm: bool = False
    accept_unverified: bool = False  # a release without a checksum manifest is applied only when you accept that it cannot be verified


class UpdatePrefsIn(BaseModel):
    auto_check: bool | None = None
    auto_download: bool | None = None


class NetworkPolicyIn(BaseModel):
    mode: str
    hosts: list[str] = Field(default_factory=list, max_length=200)


class IdleIn(BaseModel):
    enabled: bool | None = None
    daily_budget: int | None = Field(None, ge=0, le=500)


class IdleWatchIn(BaseModel):
    project_id: str = Field(..., max_length=80)
    query: str = Field("", max_length=200)


class FeedbackIn(BaseModel):
    verdict: str


class ResumeIn(BaseModel):
    text: str = Field(default="", max_length=60000)


class OrcidIn(BaseModel):
    orcid: str = Field(max_length=200)


class WebAddressIn(BaseModel):
    url: str = Field(max_length=500)


class NameSearchIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    institution: str = Field(default="", max_length=200)


class ProactiveJobIn(BaseModel):
    on: bool | None = None
    cap: int | None = Field(default=None, ge=0, le=100)


class VoiceSpeakIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    role: str | None = Field(default=None, max_length=32)


class ComponentExportIn(BaseModel):
    folder: str = Field(min_length=3, max_length=500)


class ComponentImportIn(BaseModel):
    path: str = Field(min_length=3, max_length=500)


class LiveTestIn(BaseModel):
    provider: str | None = Field(default=None, max_length=40)  # the service to test; the chosen one when none is named


class MessagingIn(BaseModel):
    enabled: bool | None = None
    token: str | None = Field(default=None, max_length=200)
    webhook: str | None = Field(default=None, max_length=300)
    verify_token: str | None = Field(default=None, max_length=100)
    secret: str | None = Field(default=None, max_length=100)
    app_id: str | None = Field(default=None, max_length=64)
    app_secret: str | None = Field(default=None, max_length=200)
    clear: bool = False


class MessagingOptionsIn(BaseModel):
    push: bool


class OsOperatorIn(BaseModel):
    enabled: bool | None = None
    paused: bool | None = None


class AccountSignupIn(BaseModel):
    email: str = Field(..., min_length=3, max_length=160)
    password: str = Field(..., min_length=6, max_length=128)
    name: str = Field(..., min_length=1, max_length=80)
    role: str = Field(default="other", max_length=32)
    institution: str = Field(default="", max_length=120)
    research_field: str = Field(default="", max_length=120)
    consent_privacy: bool = False
    redirect_to: str = Field(default="", max_length=300)


class AccountSigninIn(BaseModel):
    email: str = Field(..., min_length=3, max_length=160)
    password: str = Field(..., min_length=1, max_length=128)


class AccountResendIn(BaseModel):
    email: str = Field(..., min_length=3, max_length=160)
    redirect_to: str = Field(default="", max_length=300)


class AccountCallbackIn(BaseModel):
    access_token: str = Field(..., min_length=10, max_length=4096)
    refresh_token: str = Field(default="", max_length=4096)
    expires_in: int = Field(default=3600)


class AccountVerifyOtpIn(BaseModel):
    email: str = Field(..., min_length=3, max_length=160)
    token: str = Field(..., min_length=6, max_length=16)


@router.get("/api/doctor")
def doctor_report():
    """What stops Biomni from working, with a fix for each problem (see core/doctor.py). Cheap: no model call, no R run."""
    srv = _srv()
    from biomni_ui.core import doctor, secrets_store

    return doctor.run(
        setup_problem=srv.setup_problem(),
        agent_error=srv.manager.agent_error,
        agent_ready=srv.manager.agent_ready,
        data_dir=srv.ROOT / "ui_data",
        dpapi_ok=secrets_store._dpapi_available(),
        python_probe=srv.environment.probe_python,
        r_probe=srv.environment.cached_r,
        literature_probe=doctor.probe_literature,
    )


@router.get("/api/remote")
def remote_status():
    """Remote access: the switch, whether a restart is pending, the masked token and this computer's network addresses."""
    srv = _srv()
    return srv.remote.public_view(srv._REMOTE["state"], listening_on=srv.HOST)


@router.post("/api/remote")
def remote_set(request: Request, body: dict = Body(...)):
    """Turn remote access on or off. Only this computer may change it. Turning it on creates the token (shown once, here)."""
    srv = _srv()
    client = request.client.host if request.client else None
    if not srv.remote.is_local(client):
        raise HTTPException(status_code=403, detail="Only this computer can change remote access.")
    st = dict(srv._REMOTE["state"])
    st["enabled"] = bool(body.get("enabled"))
    created = None
    if st["enabled"] and not st["token"]:
        created = st["token"] = srv.remote.new_token()
    srv.remote.save_state(st)
    srv._REMOTE["state"] = st
    view = srv.remote.public_view(st, listening_on=srv.HOST)
    return {**view, "token": created}


@router.post("/api/remote/token")
def remote_rotate(request: Request):
    """A new access token. The old one stops working at once. Shown once, here."""
    srv = _srv()
    client = request.client.host if request.client else None
    if not srv.remote.is_local(client):
        raise HTTPException(status_code=403, detail="Only this computer can change the access token.")
    st = dict(srv._REMOTE["state"])
    st["token"] = srv.remote.new_token()
    srv.remote.save_state(st)
    srv._REMOTE["state"] = st
    return {**srv.remote.public_view(st, listening_on=srv.HOST), "token": st["token"]}


@router.get("/api/network")
def network_settings():
    """The proxy settings this process sees, with credentials hidden (core/network.py). Read-only."""
    import os

    from biomni_ui.core import network

    return network.proxy_report(os.environ)


@router.get("/api/storage")
def storage_usage():
    """How much disk the data folder uses, by group (core/storage.py). Measures only; nothing is deleted here."""
    srv = _srv()
    from biomni_ui.core import storage
    from biomni_ui.store import libraries as _libs

    out = storage.usage(srv.ROOT / "ui_data")
    try:  # where files go: shown so a path is never a guess
        paths = [{"key": "workspace", "label": "Workspace", "path": str(srv.workdir.results_base().parent)},
                 {"key": "results", "label": "Task results (one folder per session)", "path": str(srv.workdir.results_base())},
                 {"key": "data", "label": "App data (database and settings)", "path": str(srv.ROOT / "ui_data")}]
        for c in _libs.categories():
            target = _libs.import_target(c["id"], create=False)
            paths.append({"key": f"library:{c['id']}", "label": c["name"], "path": str(target["path"]) if target else str(_libs.default_import_path(c["id"]))})
        out["paths"] = paths
    except Exception:  # noqa: BLE001 - the paths are an extra
        out["paths"] = []
    return out


@router.get("/api/logs")
def log_files():
    """The server's log files in the data folder, newest first (core/logs.py)."""
    srv = _srv()
    from biomni_ui.core import logs

    return {"logs": logs.list_logs(srv.ROOT / "ui_data")}


@router.get("/api/logs/{name}")
def log_tail(name: str, lines: int = 200):
    srv = _srv()
    from biomni_ui.core import logs

    try:
        return logs.tail(srv.ROOT / "ui_data", name, lines)
    except logs.UnknownLog:
        raise HTTPException(status_code=404, detail="No such log file.")


@router.get("/api/health")
def health():
    srv = _srv()
    from biomni.config import default_config

    return {
        "ok": True,
        "boot": srv.BOOT_ID,
        "version": srv._versioning.app_version(),
        "api": srv._versioning.API,
        # S5-2: "schema" is the database migration number (the one place that defines it: db_migrations.LATEST);
        # "data_schema" is the shape of the files in ui_data (versioning.SCHEMA). They were one number before and disagreed.
        "schema": srv._db_migrations.LATEST,
        "data_schema": srv._versioning.SCHEMA,
        "setup": srv.setup_problem(),
        "agent_ready": srv.manager.agent_ready,
        "agent_error": srv.manager.agent_error,
        "busy": srv.manager.busy,
        "source": default_config.source,
        "model": default_config.llm,
        "tool_retriever": default_config.use_tool_retriever,
        "commercial_mode": default_config.commercial_mode,
        "r_available": _r_available(),  # whether the `r` tool can run (Rscript found), for the Runtime page
    }


@router.get("/api/settings")
def get_settings():
    srv = _srv()
    return _settings_view()


@router.put("/api/settings")
def put_settings(body: SettingsIn):
    """Retriever / commercial-mode changes rebuild the agent; model changes use /api/active (instant)."""
    srv = _srv()
    if srv.manager.busy:
        raise HTTPException(status_code=409, detail="A task is already running. Wait for it to finish or stop it.")
    cfg = srv._config()
    changes = {k: v for k, v in body.model_dump(exclude_none=True).items() if k in ("use_tool_retriever", "commercial_mode")}
    try:
        clean = srv.ui_settings.validate(changes, custom_ready=srv._custom_ready())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    rebuild = any(getattr(cfg, k) != v for k, v in clean.items())
    srv.ui_settings.save(srv.SETTINGS_FILE, srv.ui_settings.load(srv.SETTINGS_FILE), clean)
    srv.ui_settings.apply(cfg, clean)
    if rebuild:
        srv.manager.reset_agent()  # these two are read when the agent is built
        threading.Thread(target=srv._warm, daemon=True, name="warm-up").start()
    return _settings_view()


@router.get("/api/usage")
def usage():
    srv = _srv()
    return srv.store.usage()


@router.get("/api/usage/tokens")
def usage_tokens(days: int = Query(30, ge=1, le=3650)):
    """Input, output and cached tokens of the model calls in the last `days` days, from the recorded task history (read-only)."""
    srv = _srv()
    return srv.ui_metrics.token_totals_db(srv.METRICS_DB, time.time() - days * 86400)


@router.get("/api/agent-frameworks")
def agent_frameworks(refresh: bool = False):
    """The engines that can run a task: the built-in Self-Bioscience Agent and the external frameworks, with whether each is installed here. `refresh` looks again."""
    from biomni_ui.agent import external_agents as ext

    from biomni_ui.store import capabilities

    stats = {r["name"]: {"runs": r["calls"], "failed": r["failed"], "avg_seconds": r["avg_seconds"], "rated_avg": r["rated_avg"], "rated_n": r["rated_n"], "last_used": r["last_used"]}
             for r in capabilities.rows(365) if r["kind"] == "framework"}
    return {"frameworks": [{**f, "stats": stats.get(f["id"])} for f in ext.detect(refresh=refresh)], "tier": ext.tier()}


@router.put("/api/agent-frameworks/selected")
def choose_agent_framework(body: FrameworkChoice):
    """Choose the engine for new tasks. An external framework must be installed; the choice is saved with the other preferences."""
    srv = _srv()
    from biomni_ui.agent import external_agents as ext

    if body.id not in ext.BY_ID:
        raise HTTPException(status_code=400, detail="Unknown agent framework")
    row = next((r for r in ext.detect() if r["id"] == body.id), None)
    if row is None or not row["installed"]:
        raise HTTPException(status_code=400, detail=f"{ext.BY_ID[body.id]['name']} is not installed on this computer")
    srv.prefs_store.save({"profile": {}, "prefs": {"agent_framework": body.id}})
    return {"selected": body.id, "frameworks": ext.detect()}


@router.get("/api/usage/files")
def file_usage_stats():
    """How much each paper, library file and Notion page has been used: read by the agent in a task, opened by the user. {item id: {agent, user, tasks, last_used, level 0-5}}.
    The id is the knowledge base's: paper:<id>, file:<library>:<path>, page:<id>."""
    from biomni_ui.store import capabilities

    return {"files": capabilities.file_usage(), "levels": list(capabilities.FILE_LEVELS)}


@router.get("/api/capabilities")
def capability_stats(days: int = Query(90, ge=1, le=3650), kind: str = Query("", max_length=20)):
    """The track record of the tools, skills, functions, connectors and apps the agent used in the last `days` days: calls, how often they worked, how fast, how the tasks that
    used them were rated and ended, and a 0 to 100 score. Best first. Read-only. Definitions: biomni_ui/store/capabilities.py."""
    from biomni_ui.store import capabilities

    rows = capabilities.rows(days)
    if kind:
        rows = [r for r in rows if r["kind"] == kind]
    kinds = sorted({r["kind"] for r in capabilities.rows(days)})
    return {"days": days, "kinds": kinds, "rows": rows, "min_calls": capabilities.MIN_CALLS, "advice": capabilities.advice()}


@router.get("/api/metrics")
def metrics_summary(days: int = Query(30, ge=1, le=3650)):
    """Speed, size and failure figures for the last `days` days, from the task history (read-only). Definitions: biomni_ui/metrics.py."""
    srv = _srv()
    return srv.ui_metrics.summarize_db(srv.METRICS_DB, time.time() - days * 86400)


@router.get("/api/prefs")
def get_prefs():
    srv = _srv()
    return {**srv.prefs_store.load(), "areas": srv.ui_prefs.AREAS}


@router.put("/api/prefs")
def put_prefs(body: PrefsIn):
    srv = _srv()
    return {**srv.prefs_store.save(body.model_dump()), "areas": srv.ui_prefs.AREAS}


@router.get("/api/companion")
def get_companion():
    """Whether the floating ball is on the desktop; the page then leaves its own ball out (one ball, not two)."""
    from biomni_ui import companion

    from biomni_ui.core import profile as ui_profile

    return {"running": companion.is_running(), "mode": ui_profile.ball_mode(), "voice": companion.voice_on(), "hide_seq": companion.hide_seq()}


@router.put("/api/companion/voice")
def put_companion_voice(body: BallVoiceIn):
    """The chat window says that a voice conversation is on (or over). It says so again every few seconds while it lasts. See companion.py."""
    from biomni_ui import companion

    companion.set_voice(body.on)
    return {"voice": companion.voice_on()}


@router.post("/api/companion/hide")
def post_companion_hide():
    """The chat window's button 'keep talking in the background': the desktop ball puts the window away without closing it."""
    from biomni_ui import companion

    return {"hide_seq": companion.request_hide()}


@router.put("/api/ball")
def put_ball(body: BallIn):
    """Where the floating ball shows. One choice: the whole desktop, only this page, or off (off also stops the background jobs, as the old switch did)."""
    srv = _srv()
    from biomni_ui import companion
    from biomni_ui.core import profile as ui_profile

    srv.prefs_store.save({"profile": {}, "prefs": {"proactive": body.mode != "off", "ball_mode": body.mode}})
    if body.mode == "desktop":
        companion.ensure_running()
    return {"mode": ui_profile.ball_mode(), "running": companion.is_running()}


@router.put("/api/orb-image")
def put_orb_image(body: OrbImageIn):
    """The picture of the floating ball as the page draws it. The ball on the desktop (companion.py) is a window of its own and shows this picture."""
    from biomni_ui import companion

    try:
        companion.save_orb_image(body.png)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True}


@router.get("/api/data/info")
def data_info():
    srv = _srv()
    def folder_size(p: Path) -> int:
        return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0

    db = srv.ROOT / "ui_data" / "biomni_ui.db"
    return {
        **srv.store.data_info(),
        "db_bytes": db.stat().st_size if db.exists() else 0,
        "uploads_bytes": folder_size(Path(srv._config().path) / "uploads"),
        "published_bytes": folder_size(srv.PUBLISHED_DIR),
    }


@router.get("/api/data/export")
def data_export():
    srv = _srv()
    from fastapi.responses import Response

    body = json.dumps(srv.store.export_all(), ensure_ascii=False)
    return Response(body, media_type="application/json", headers={"Content-Disposition": 'attachment; filename="biomni-lite-export.json"'})


@router.post("/api/data/clear")
def data_clear(body: ClearIn):
    """Delete every conversation. Needs the exact confirmation word ("clear"; the old Chinese word is still accepted), and refuses while a task runs."""
    srv = _srv()
    if body.confirm not in ("clear", "清空"):
        raise HTTPException(status_code=400, detail='Type "clear" to confirm')
    if srv.manager.busy:
        raise HTTPException(status_code=409, detail="A task is running; stop it first")
    return {"deleted": srv.store.delete_all_conversations()}


@router.get("/api/runtime")
def runtime_info():
    """What the agent's code runs on, for the compute panel."""
    srv = _srv()
    import platform
    import sys

    cfg = srv._config()
    return {
        "python": platform.python_version(),
        "platform": f"{platform.system()} {platform.release()}",
        "executable": sys.executable,
        "workdir": str(Path.cwd()),
        "data_path": str(cfg.path),
        "timeout_seconds": getattr(cfg, "timeout_seconds", None),
        "model": (srv._active_entry() or {}).get("model", cfg.llm),
        "source": cfg.source,
    }


@router.get("/api/literature-access")
def literature_access_get():
    """The contact email and whether the NCBI key is saved. The key itself is never returned."""
    from biomni_ui.core import literature_access

    return literature_access.public_state()


@router.put("/api/literature-access")
def literature_access_put(body: LiteratureAccessIn):
    from biomni_ui.core import literature_access

    return literature_access.update(body.contact_email, body.ncbi_api_key)


@router.get("/api/classification")
def classification_get():
    """The classification service (Jev): its settings, whether a key is saved (never the key), its counters, and the latest decisions (numbers only, never the text)."""
    srv = _srv()
    return _classification_view()


@router.put("/api/classification")
def classification_put(body: ClassificationIn):
    srv = _srv()
    from biomni_ui.core import classification
    from biomni_ui.models import jev

    try:
        classification.update(body.model_dump(exclude_unset=True))
    except ValueError as e:
        raise HTTPException(422, str(e))
    jev.reset()  # a new key or address starts with a closed breaker
    return _classification_view()


@router.post("/api/classification/test")
def classification_test():
    """One real classification of a fixed sentence, to show that the key and the address work and how long the service takes."""
    from biomni_ui.agent import jev_use
    from biomni_ui.core import classification
    from biomni_ui.models import jev

    if not classification.api_key():
        raise HTTPException(400, "No key is saved. Add the TypeSafe key first.")
    started = time.time()
    try:
        answers = jev.classify("Explain what a p-value is in one sentence.", jev_use.route_questions(), purpose="test")
    except jev.JevError as e:
        return {"ok": False, "ms": int((time.time() - started) * 1000), "error": str(e)}
    lane, source = jev_use.decide("standard", answers, False)
    return {"ok": True, "ms": int((time.time() - started) * 1000), "lane": lane, "source": source, "expected": "direct"}


@router.post("/api/packages/install")
def packages_install(body: PackagesIn):
    """Installs the named packages into the Biomni environment, in the background. Only names the diagnostics report may be installed."""
    from biomni_ui.core import doctor, installer

    try:
        return installer.start(body.packages, doctor.installable_names())
    except (ValueError, RuntimeError) as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/api/packages/install")
def packages_install_status():
    from biomni_ui.core import installer

    return installer.status()


@router.post("/api/runtime/r/install")
def runtime_r_install():
    """Installs R (Rscript) in the background via winget/brew on explicit user request."""
    from biomni_ui.core import r_installer

    try:
        return r_installer.start()
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e))


@router.get("/api/runtime/r/install")
def runtime_r_install_status():
    from biomni_ui.core import r_installer

    return r_installer.status()


@router.get("/api/runtime/interpreters")
def runtime_interpreters():
    """The Python programs found on this computer, with their versions; the one the notebook runs on is marked."""
    from biomni_ui.core import interpreters

    return {"items": interpreters.list_interpreters()}


@router.put("/api/runtime/interpreter")
def runtime_interpreter_put(body: NotebookPythonIn):
    """Chooses the Python the notebook's Python steps run on (one of the programs found here); no path goes back to the default."""
    from biomni_ui.core import interpreters

    try:
        interpreters.choose(body.path)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"items": interpreters.list_interpreters()}


@router.get("/api/update/status")
def update_status():
    from biomni_ui.core import updater

    return updater.status()


@router.post("/api/update/check")
def update_check():
    """Ask the update source for the newest release on the channel. Downloads and applies nothing."""
    srv = _srv()
    import httpx

    from biomni_ui.core import updater

    try:
        return updater.check()
    except (ValueError, httpx.HTTPError) as e:
        src = updater.load_source()
        current = srv._versioning.app_version()
        is_404 = "answered 404" in str(e)
        return {
            "channel": src["channel"],
            "repo": src["repo"],
            "current": current,
            "latest": current,
            "tag": "",
            "available": False,
            "no_release": is_404,
            "offline": not is_404,
            "error": "" if is_404 else f"Could not check for updates: {str(e)[:200] or type(e).__name__}",
            "name": "",
            "published_at": None,
            "notes": "",
            "page": f"https://github.com/{src['repo']}",
            "zip_url": "",
            "manifest_url": "",
            "checked_at": time.time(),
        }


@router.post("/api/update/download")
def update_download():
    """Download the release found by the last check, verify it, and unpack it (not applied yet)."""
    import httpx

    from biomni_ui.core import updater

    info = updater.status()["last_check"]
    if not info or not info.get("available"):
        raise HTTPException(status_code=409, detail="No newer release has been found. Check for updates first.")
    try:
        got = updater.download(info)
        staged = updater.stage(Path(got["path"]), info["latest"])
    except (ValueError, httpx.HTTPError) as e:
        raise HTTPException(status_code=502, detail=str(e)[:300] or type(e).__name__) from e
    return {"downloaded": got, "staged": str(staged), "version": info["latest"]}


@router.post("/api/update/apply")
def update_apply(body: UpdateApplyIn):
    """Replace the code with the downloaded release, keeping the old code for rollback. Your data is not touched. Restart Biomni-Desk to run it."""
    from biomni_ui.core import updater

    if not body.confirm:
        raise HTTPException(status_code=400, detail="Applying an update needs your confirmation (confirm: true).")
    info = updater.status()["last_check"] or {}
    staged = updater.ROOT / "ui_updates" / "staging" / str(info.get("latest", ""))
    if not staged.is_dir():
        raise HTTPException(status_code=409, detail="Download the release first.")
    if not info.get("manifest_url") and not body.accept_unverified:
        raise HTTPException(status_code=409, detail="This release has no checksum manifest, so it cannot be verified. Accept that to apply it.")
    try:
        pending = updater.apply(staged, confirm=True)
    except (ValueError, PermissionError) as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    import threading

    # dependencies and the web build, if the release changed them, run in the background; their results are kept in pending.json
    threading.Thread(target=updater.finish_steps, name="update-finish", daemon=True).start()
    return {"pending": pending, "restart": True, "finishing": bool(pending.get("deps_changed") or pending.get("web_changed"))}


@router.post("/api/update/rollback")
def update_rollback(body: UpdateApplyIn):
    from biomni_ui.core import updater

    try:
        return updater.rollback(confirm=body.confirm)
    except PermissionError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.get("/api/update/auto")
def update_auto_state():
    from biomni_ui.core import updater

    return updater.get_auto_state()


@router.put("/api/update/prefs")
def update_auto_prefs(body: UpdatePrefsIn):
    from biomni_ui.core import updater

    patch = {k: v for k, v in body.model_dump().items() if v is not None}
    return {"ok": True, "prefs": updater.save_auto_prefs(patch), "auto": updater.get_auto_state()}


@router.post("/api/update/backup")
def update_backup_now():
    from biomni_ui.core import updater

    return {"ok": True, "backup": updater.create_pre_upgrade_backup()}


@router.post("/api/update/download-installer")
def update_download_installer(force: bool = False):
    from biomni_ui.core import updater

    info = updater.status().get("last_check")
    if force or not info or not info.get("installer_url"):
        try:
            info = updater.check()
        except Exception as e:
            raise HTTPException(status_code=502, detail=str(e)[:200]) from e
    if not info.get("available") and not force:
        return {"started": False, "auto": updater.get_auto_state()}
    if not info.get("installer_url"):
        raise HTTPException(status_code=404, detail="No OS installer asset found on this release.")
    return updater.start_installer_download_async(info)


@router.post("/api/update/pause-download")
def update_pause_download():
    from biomni_ui.core import updater

    return {"ok": True, "auto": updater.pause_installer_download()}


@router.post("/api/update/resume-download")
def update_resume_download():
    from biomni_ui.core import updater

    info = updater.status().get("last_check")
    if not info or not info.get("installer_url"):
        try:
            info = updater.check()
        except Exception as e:
            raise HTTPException(status_code=502, detail=str(e)[:200]) from e
    if not info.get("installer_url"):
        raise HTTPException(status_code=404, detail="No OS installer asset found on this release.")
    return updater.start_installer_download_async(info)


@router.post("/api/update/cancel-download")
def update_cancel_download():
    from biomni_ui.core import updater

    return {"ok": True, "auto": updater.cancel_installer_download()}


@router.post("/api/update/install-and-restart")
def update_install_and_restart(body: UpdateApplyIn):
    from biomni_ui.core import updater

    try:
        return updater.install_and_restart(confirm=body.confirm)
    except PermissionError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except FileNotFoundError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/api/app/restart")
def app_restart_now():
    """Flush SQLite WAL and restart the desktop application cleanly."""
    from biomni_ui.core import updater

    return updater.restart_app()


@router.get("/api/grants")
def list_grants():
    from biomni_ui.core import permissions

    return {"grants": permissions.listing(), "revision": permissions.revision()}


@router.get("/api/network-policy")
def get_network_policy():
    """P1-4: the Python session's network allowlist: the saved mode and hosts, the built-in list, and the hosts refused lately."""
    from biomni_ui.core import network_policy

    return {**network_policy.load(), "modes": list(network_policy.MODES), "builtin": list(network_policy.BUILTIN),
            "models": network_policy.provider_hosts(), "blocked": network_policy.recent_blocks()}


@router.put("/api/network-policy")
def put_network_policy(body: NetworkPolicyIn):
    from biomni_ui.core import network_policy

    try:
        return network_policy.save(body.mode, body.hosts)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.delete("/api/grants")
def revoke_grant(scope: str, tool: str, key: str = "", revision: str = ""):
    """Revoke one standing permission. With `revision` (what the list showed), a list that has changed since is a conflict (409) that
    carries the current list, and nothing is revoked."""
    from biomni_ui.core import permissions

    try:
        removed = permissions.remove(scope, tool, key or None, revision or None)
    except permissions.Conflict as e:
        raise HTTPException(status_code=409, detail={"conflict": True, "message": str(e), "grants": permissions.listing(), "revision": permissions.revision()})
    if not removed:
        raise HTTPException(status_code=404, detail="No such standing permission")
    return {"grants": permissions.listing(), "revision": permissions.revision()}


@router.get("/api/idle")
def get_idle():
    from biomni_ui.agent import idle

    return idle.settings()


@router.put("/api/idle")
def put_idle(body: IdleIn):
    from biomni_ui.agent import idle

    return idle.save_settings(body.enabled, body.daily_budget)


@router.put("/api/idle/watch")
def put_idle_watch(body: IdleWatchIn):
    from biomni_ui.agent import idle

    try:
        idle.set_watch(body.project_id, body.query)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return idle.settings()


@router.delete("/api/idle/watch/{project_id}")
def delete_idle_watch(project_id: str):
    from biomni_ui.agent import idle

    if not idle.unwatch(project_id):
        raise HTTPException(status_code=404, detail="That project is not watched")
    return idle.settings()


@router.post("/api/idle/run")
def run_idle_now():
    """Run the idle work now (the digests that are due, and the reviews the budget allows) instead of waiting for the next check."""
    srv = _srv()
    from biomni_ui.agent import idle

    return idle.run_due(lambda: srv._helper_llm(), now=None)


@router.post("/api/dream/run")
def run_dream():
    """Run one consolidation pass now (see dream.py): merges copies, applies the suggestion rules, judges the user's skills."""
    srv = _srv()
    from biomni_ui.agent import dream

    return dream.run_once(srv.skills, "manual", srv.manager.agent().llm if srv.manager.agent_ready else None)


@router.get("/api/profile")
def get_profile():
    from biomni_ui.core import profile

    return profile.load()


@router.put("/api/profile")
def put_profile(body: dict = Body(...)):
    """Save the fields of the profile form. Only the fields the form has are accepted (see profile.save)."""
    from biomni_ui.core import profile

    try:
        return profile.save(body)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/api/profile/resume")
def read_resume(body: ResumeIn, auto_save: bool = Query(False)):
    """Propose profile fields from a pasted CV (LLM with local heuristic fallback). Optionally merges & saves directly."""
    proposal = _propose_from_cv(body.text)
    if auto_save:
        saved_profile = _merge_and_save_profile(proposal)
        return {**proposal, "auto_saved": True, "profile": saved_profile}
    return proposal


@router.post("/api/profile/resume/kept")
def read_resume_kept():
    """Propose the profile fields again from the CV kept for the agent. After a page reload the form is empty but the kept CV is not."""
    srv = _srv()
    from biomni_ui.core import profile

    text = profile.kept_text()
    if not text:
        raise HTTPException(status_code=404, detail="No CV is kept.")
    return _propose_from_cv(text)


@router.get("/api/profile/cv")
def get_cv():
    """The CV the user chose to keep: name, size and date. None when none is kept."""
    from biomni_ui.core import profile

    return {"cv": profile.cv_info()}


@router.get("/api/profile/cv/file")
def get_cv_file():
    from biomni_ui.core import profile

    path = profile.cv_file()
    if path is None:
        raise HTTPException(status_code=404, detail="No CV is kept.")
    return FileResponse(path, filename=path.name)


@router.delete("/api/profile/cv")
def delete_cv():
    from biomni_ui.core import profile

    profile.remove_cv()
    return {"ok": True}


@router.post("/api/profile/resume/file")
def read_resume_file(file: UploadFile = File(...), keep: bool = Query(False), auto_save: bool = Query(False)):
    """Read an uploaded CV (PDF, Word, PowerPoint or text) and propose profile fields (LLM with local heuristic fallback)."""
    from biomni_ui.core import profile

    name = file.filename or "cv.txt"
    try:
        data = file.file.read(profile.CV_MAX_BYTES + 1)
        text = profile.read_cv_file(name, data)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    proposal = _propose_from_cv(text)
    saved = profile.keep_cv(name, data, text) if keep else None  # kept only when the user asks: the file and its text
    out = {**proposal, "text": text, "file": name, "chars": len(text), "saved": saved}
    if auto_save:
        out["auto_saved"] = True
        out["profile"] = _merge_and_save_profile(proposal)
    return out


@router.post("/api/profile/import/orcid")
def import_orcid(body: OrcidIn, auto_save: bool = Query(False)):
    """The public ORCID record of an iD: name, current job, web address and publications."""
    import httpx

    from biomni_ui.core import profile_sources

    try:
        proposal = profile_sources.fetch_orcid(profile_sources.clean_orcid(body.orcid))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"ORCID could not be reached ({type(e).__name__}). Check the connection, then try again.")
    if auto_save:
        return {**proposal, "auto_saved": True, "profile": _merge_and_save_profile(proposal)}
    return proposal


@router.post("/api/profile/import/website")
def import_website(body: WebAddressIn, auto_save: bool = Query(False)):
    """The fields a personal or lab web page gives, read with the model (or local heuristic fallback)."""
    from biomni_ui import web
    from biomni_ui.core import profile_sources

    try:
        url = profile_sources.clean_url(body.url)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    text = web.read_webpage(url, max_chars=20000)
    if text.startswith("Could not"):
        raise HTTPException(status_code=400, detail=text[:300])
    proposal = _propose_from_cv(text)
    proposal["website"] = url
    proposal["source"] = "website"
    if auto_save:
        return {**proposal, "auto_saved": True, "profile": _merge_and_save_profile(proposal)}
    return proposal


@router.post("/api/profile/import/search")
def import_search(body: NameSearchIn, auto_save: bool = Query(False)):
    """Smart multi-source academic search (OpenAlex + ORCID + PubMed + Exa web search). Works with or without an LLM."""
    from biomni_ui import web
    from biomni_ui.core import profile_sources

    name = body.name.strip()
    inst = body.institution.strip()
    proposal = profile_sources.smart_search_person(name, inst)
    try:
        query = " ".join(x for x in (name, inst) if x)
        rows, _used, _errors = web.search_rows(query, 6)
        if rows:
            web_prop = _propose_from_cv(profile_sources.search_text(name, inst, rows))
            for k in ("position", "institution", "scholar", "orcid", "website"):
                if not proposal.get(k) and web_prop.get(k):
                    proposal[k] = web_prop[k]
            for lk in ("interests", "projects", "skills", "background", "publications"):
                seen = {x.lower() for x in (proposal.get(lk) or [])}
                for it in web_prop.get(lk) or []:
                    if it and it.lower() not in seen:
                        proposal.setdefault(lk, []).append(it)
                        seen.add(it.lower())
            if "exa" not in proposal["sources_used"]:
                proposal["sources_used"].append("exa")
    except Exception:
        pass
    if not proposal.get("sources_used") and not proposal.get("publications") and not proposal.get("orcid"):
        raise HTTPException(status_code=400, detail="No public profile found for this name yet. Try adding the institution, ORCID, or uploading a CV.")
    proposal["source"] = "search"
    if auto_save:
        return {**proposal, "auto_saved": True, "profile": _merge_and_save_profile(proposal)}
    return proposal


@router.post("/api/profile/learn")
def learn_now():
    """Read your questions, library titles and watches again now (on this computer only) and return the topics found."""
    from biomni_ui.automation import brief

    return {"topics": brief.learn(), "focus": brief.focus_topics()}


@router.delete("/api/profile/learned/{topic}")
def forget_learned(topic: str):
    from biomni_ui.core import profile

    try:
        return profile.forget_topic(topic)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/api/profile/commitments/scan")
def scan_dates_now():
    """Read your unread messages from the last thirty days now (the model you chose as helper), and suggest the dates found."""
    srv = _srv()
    from biomni_ui.agent import commitments

    try:
        return commitments.scan(srv._helper_llm())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/api/profile/proposals/{proposal_id}/accept")
def accept_date(proposal_id: str):
    from biomni_ui.agent import commitments

    try:
        return commitments.accept(proposal_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such suggestion.")


@router.post("/api/profile/proposals/{proposal_id}/reject")
def reject_date(proposal_id: str):
    from biomni_ui.agent import commitments

    try:
        return commitments.reject(proposal_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such suggestion.")


@router.get("/api/brief")
def brief_status():
    """How the brief is being adjusted from your feedback, and the topics the app is preparing for."""
    from biomni_ui.automation import brief

    return {"tuning": brief.tuning(), "focus": brief.focus_topics()}


@router.get("/api/proactive")
def proactive_status():
    """The background jobs of the proactive agent: what each reads, whether it reaches outside services, its switch and daily cap,
    and the activity log of the runs that found or wrote something."""
    from biomni_ui.automation import proactive_jobs

    return proactive_jobs.status()


@router.put("/api/proactive/jobs/{job_id}")
def put_proactive_job(job_id: str, body: ProactiveJobIn):
    from biomni_ui.automation import proactive_jobs

    try:
        proactive_jobs.set_config(job_id, body.on, body.cap)
    except KeyError:
        raise HTTPException(status_code=404, detail="Unknown task.")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return proactive_jobs.status()


@router.get("/api/voice")
def get_voice():
    """The speech settings: where replies are spoken and speech is heard, the roles, and the voices and models to choose from. The key is masked."""
    from biomni_ui.core import voice_settings

    return voice_settings.public()


@router.put("/api/voice")
async def put_voice(request: Request):
    from biomni_ui.core import voice_settings

    try:
        body = await request.json()
    except ValueError as e:
        raise HTTPException(status_code=400, detail="The body is not JSON") from e
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="The body must be an object")
    try:
        return voice_settings.save(body)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/api/voice/speak")
def speak_voice(body: VoiceSpeakIn):
    """A reply read aloud in the voice the settings choose: the system voice (WAV) or the audio API (MP3). The browser speaks when it is chosen."""
    from biomni_ui.core import voice_settings
    from biomni_ui.voice import service

    try:
        audio, media_type = service.speak(voice_settings.load(), body.text, body.role)
    except service.Unavailable as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    return Response(content=audio, media_type=media_type)


@router.post("/api/voice/transcribe")
async def transcribe_voice(file: UploadFile = File(...), language: str = Query("")):
    """One recording turned into text with the input the settings choose: the offline pack on this computer, or the audio API."""
    from starlette.concurrency import run_in_threadpool

    from biomni_ui.core import voice_settings
    from biomni_ui.voice import service

    data = await file.read(25 * 1024 * 1024 + 1)
    if len(data) > 25 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="The recording is larger than 25 MB.")
    try:
        text = await run_in_threadpool(service.hear, voice_settings.load(), data, file.filename or "speech.webm", language)
    except service.Unavailable as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    return {"text": text}


@router.get("/api/voice/engines")
def voice_engines():
    """What speech can be used on this computer now: the offline recognition pack (installed or not, and how an install has got), the audio
    converter, and the voices Windows has."""
    from biomni_ui.voice import engines

    return engines.engines()


@router.get("/api/components")
def list_components():
    """Every component the app downloads or deploys on request: what it is for, where it is, how big, whether it is installed, and what can be done with it."""
    from biomni_ui.store import components

    return {"components": components.listing()}


@router.post("/api/components/{cid}/export")
def export_component(cid: str, body: ComponentExportIn):
    """Write one component as a zip in a folder, to carry it to another computer."""
    from biomni_ui.store import components

    try:
        out = components.export_component(cid, body.folder)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such component") from None
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"path": str(out), "size_bytes": out.stat().st_size}


@router.post("/api/components/{cid}/import")
def import_component(cid: str, body: ComponentImportIn):
    """Put a component zip exported on another computer in place."""
    from biomni_ui.store import components

    try:
        return components.import_component(cid, body.path)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such component") from None
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


class DataLakeDirIn(BaseModel):
    dir: str = ""


class DataLakeDownloadIn(BaseModel):
    pack: str = "core"
    force: bool = False
    dir: str = ""


@router.get("/api/data-lake/status")
def data_lake_status():
    """Status of the optional Biomni Data Lake directory, stratified packs, and active download job."""
    from biomni_ui.store import data_lake

    return data_lake.status()


@router.post("/api/data-lake/dir")
def data_lake_set_dir(body: DataLakeDirIn):
    """Mount a local Biomni data_lake directory (or clear override when empty)."""
    from biomni_ui.store import data_lake

    try:
        data_lake.set_dir(body.dir)
        return data_lake.status()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/api/data-lake/download")
def data_lake_download(body: DataLakeDownloadIn):
    """Download or incrementally update a stratified optional Biomni Data Lake pack from the official S3 bucket."""
    from biomni_ui.store import data_lake

    try:
        return data_lake.start_download(body.pack, force=body.force, target_dir=body.dir)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e


@router.post("/api/voice/packs/install")
def voice_pack_install():
    """Starts installing the offline speech recognition pack (a small library and a model of about 230 MB). Only the researcher's click calls it."""
    from biomni_ui.voice import engines

    return engines.start_install()


@router.post("/api/voice/packs/cancel")
def voice_pack_cancel():
    from biomni_ui.voice import engines

    return engines.cancel_install()


@router.post("/api/voice/packs/remove")
def voice_pack_remove():
    """Deletes the downloaded model; the pack can be installed again later."""
    from biomni_ui.voice import engines

    return engines.remove_pack()


@router.post("/api/voice/live/test")
async def voice_live_test(body: LiveTestIn):
    """Tries the live voice service with the saved key and address: does it accept the session? Nothing is spoken or recorded."""
    from starlette.concurrency import run_in_threadpool

    from biomni_ui.core import voice_settings
    from biomni_ui.voice import live as _live

    return await run_in_threadpool(_live.test_connection, voice_settings.load(), body.provider)


@router.websocket("/api/voice/live")
async def voice_live_socket(ws: WebSocket, project_id: str = Query("quick"), thread_id: str = Query("")):
    """The live voice conversation (ChatGPT or Grok voice style): the browser's microphone goes to the provider and its speech comes back
    through this socket. The key stays here; the relay is in biomni_ui/voice/live.py."""
    import asyncio as _asyncio

    from biomni_ui.voice import live as _live

    await ws.accept()
    try:
        cfg = _live.prepare(project_id, thread_id)
    except (_live.LiveError, ValueError) as e:
        await ws.send_text(json.dumps({"type": "biomni.error", "message": str(e)}, ensure_ascii=False))
        await ws.close()
        return
    inq: _asyncio.Queue = _asyncio.Queue()
    outq: _asyncio.Queue = _asyncio.Queue()

    async def reader() -> None:
        try:
            while True:
                inq.put_nowait(await ws.receive_text())
        except Exception:  # the browser went away
            inq.put_nowait(None)

    async def writer() -> None:
        while True:
            msg = await outq.get()
            if msg is None:
                return
            await ws.send_text(json.dumps(msg, ensure_ascii=False))

    relay = _live.LiveRelay(url=cfg["url"], headers=cfg["headers"], session=cfg["session"], project_id=project_id,
                            thread_id=cfg["thread_id"], persist=_live.persist_to(cfg["thread_id"]))
    tasks = [_asyncio.create_task(reader()), _asyncio.create_task(writer())]
    try:
        await relay.run(inq, outq)
    except Exception as e:  # the provider refused or dropped the session: say so; the reason is not sent, it may hold details of the key
        try:
            await ws.send_text(json.dumps({"type": "biomni.error", "message": f"The live voice stopped ({type(e).__name__})."}, ensure_ascii=False))
        except Exception:
            pass
    finally:
        outq.put_nowait(None)
        for t in tasks:
            t.cancel()
        try:
            await ws.close()
        except Exception:
            pass


@router.get("/api/messaging")
def get_messaging():
    """The messaging apps: which are on, what is saved (masked), the pairing code while it is good, and the paired chats."""
    srv = _srv()
    return srv._channels.state()


@router.put("/api/messaging/options")
def put_messaging_options(body: MessagingOptionsIn):
    srv = _srv()
    return srv._channels.set_push(body.push)  # declared before the {provider} route, so "options" is not read as an app


@router.put("/api/messaging/{provider}")
def put_messaging(provider: str, body: MessagingIn):
    srv = _srv()
    try:
        out = srv._channels.save_provider(
            provider,
            enabled=body.enabled,
            token=body.token,
            webhook=body.webhook,
            verify_token=body.verify_token,
            secret=body.secret,
            app_id=body.app_id,
            app_secret=body.app_secret,
            clear=body.clear,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if body.enabled:  # switching on starts the app's loop now (a switched-off app's loop has already ended)
        srv._channels.start_wechat_loop()
        srv._channels.start_feishu_connection()
    return out


@router.post("/api/messaging/test")
def test_messaging():
    srv = _srv()
    return srv._channels.send_test()


@router.post("/api/messaging/pairing")
def new_messaging_pairing():
    srv = _srv()
    return srv._channels.new_pair_code()


@router.delete("/api/messaging/chats/{provider}/{chat_id}")
def remove_messaging_chat(provider: str, chat_id: str):
    srv = _srv()
    return srv._channels.unpair(provider, chat_id)


@router.post("/api/messaging/wechat/login")
def start_wechat_login():
    """Starts scan-to-bind for personal WeChat: returns the QR (SVG when available) and the link it encodes."""
    srv = _srv()
    from biomni_ui.connect import wechat_ilink

    try:
        return srv._channels.wechat_login_start()
    except wechat_ilink.WeChatError as e:
        raise HTTPException(status_code=502, detail=str(e) or "Could not start WeChat login") from e


@router.get("/api/messaging/wechat/login")
def poll_wechat_login():
    """One status check of the scan-to-bind login in progress. Once confirmed, the account is bound and its messages are answered."""
    srv = _srv()
    from biomni_ui.connect import wechat_ilink

    try:
        return srv._channels.wechat_login_poll()
    except wechat_ilink.WeChatError as e:
        raise HTTPException(status_code=502, detail=str(e) or "Could not check the WeChat login") from e


@router.get("/api/messaging/wechat/qr-page")
def wechat_qr_page():
    """A page that shows the WeChat scan-to-bind QR and follows the login until it is confirmed."""
    srv = _srv()
    from fastapi.responses import HTMLResponse

    return HTMLResponse(_WECHAT_QR_PAGE)


@router.post("/api/messaging/feishu/event")
async def feishu_event(request: Request):
    """Feishu's event callback. It is reachable only where the researcher exposes this address; the verify token must match."""
    srv = _srv()
    try:
        body = await request.json()
    except ValueError as e:
        raise HTTPException(status_code=400, detail="The body is not JSON") from e
    try:
        return srv._channels.feishu_event(body)
    except PermissionError as e:
        raise HTTPException(status_code=403, detail="The verify token does not match") from e


@router.post("/api/brief/compose")
def compose_brief_now():
    """Write today's brief now, if there is anything to put in it (normally it is written at the time set in your profile)."""
    from biomni_ui.automation import brief

    item = brief.compose()
    return {"item": item}


@router.post("/api/inbox/{item_id}/feedback")
def inbox_feedback(item_id: str, body: FeedbackIn):
    """Say whether an item (or the brief) was useful, not useful, or too many. The next briefs change accordingly."""
    from biomni_ui.automation import brief

    try:
        return brief.feedback(item_id, body.verdict)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such item.")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/api/perf")
def get_perf_stats():
    """Live harness performance, prompt-cache hit rate, warm kernel pool, and Rust accelerator status."""
    from biomni_ui.core import perf_stats

    return perf_stats.snapshot()


@router.get("/api/os-operator")
def get_os_operator():
    """Status of the OS-Level Proactive System Operator (highest-privilege mode, emergency pause, recent audit log)."""
    from biomni_ui.tools import os_operator

    return os_operator.status()


@router.get("/api/account")
def get_account_status():
    """Current verified Supabase user profile, authoritative tier entitlements & offline grace status."""
    from biomni_ui.core import account

    return account.status()


@router.post("/api/account/signup")
def post_account_signup(body: AccountSignupIn):
    """Register a new researcher account via Supabase Auth and send a real email verification link."""
    srv = _srv()
    from biomni_ui.core import account

    try:
        res = account.signup(
            email=body.email,
            password=body.password,
            name=body.name,
            role=body.role,
            institution=body.institution,
            research_field=body.research_field,
            consent_privacy=body.consent_privacy,
            redirect_to=body.redirect_to,
        )
        _sync_local_profile_from_account(res)
        return res
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/api/account/signin")
def post_account_signin(body: AccountSigninIn):
    """Sign in with a verified Supabase email & password, syncing researcher_profiles and plan tier."""
    srv = _srv()
    from biomni_ui.core import account

    try:
        res = account.signin(email=body.email, password=body.password)
        _sync_local_profile_from_account(res)
        return res
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/api/account/resend")
def post_account_resend(body: AccountResendIn):
    """Resend the Supabase email verification link."""
    from biomni_ui.core import account

    try:
        return account.resend_verification(email=body.email, redirect_to=body.redirect_to)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/api/account/callback")
def post_account_callback(body: AccountCallbackIn):
    """Complete email verification from the browser callback URL by verifying the JWT with Supabase."""
    srv = _srv()
    from biomni_ui.core import account

    try:
        res = account.complete_callback(
            access_token=body.access_token,
            refresh_token=body.refresh_token,
            expires_in=body.expires_in,
        )
        _sync_local_profile_from_account(res)
        return res
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/api/account/verify-otp")
def post_account_verify_otp(body: AccountVerifyOtpIn):
    """Verify a 6/8-digit email OTP code via Supabase Auth."""
    srv = _srv()
    from biomni_ui.core import account

    try:
        res = account.verify_otp(email=body.email, token=body.token)
        _sync_local_profile_from_account(res)
        return res
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/api/account/refresh")
def post_account_refresh():
    """Refresh Supabase JWT and sync authoritative plan tier from Postgres."""
    from biomni_ui.core import account

    try:
        return account.refresh_session()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/api/account/signout")
def post_account_signout():
    from biomni_ui.core import account

    return account.sign_out()


@router.get("/api/account/registry.csv")
def get_account_registry_csv():
    from fastapi.responses import PlainTextResponse
    from biomni_ui.core import account

    return PlainTextResponse(account.export_registry_csv(), media_type="text/csv")


@router.put("/api/os-operator")
def put_os_operator(body: OsOperatorIn):
    """Toggle OS-Level System Operator highest-privilege mode or instant emergency pause."""
    srv = _srv()
    from biomni_ui.tools import os_operator

    if body.paused is not None:
        os_operator.set_paused(bool(body.paused))
    if body.enabled is not None:
        new_tier = "system" if body.enabled else "auto"
        srv.prefs_store.save({"profile": {}, "prefs": {"action_tier": new_tier}})
        if body.enabled:
            cur = srv.ui_settings.load(srv.SETTINGS_FILE)
            srv.ui_settings.save(srv.SETTINGS_FILE, cur, {"computer_control": True, "browser_control": True})
            os_operator.set_paused(False)
    return os_operator.status()


@router.post("/api/perf/cache/prune")
def prune_http_cache_api():
    from biomni_ui.core import http_cache, tool_cache

    removed_http = http_cache.prune_expired()
    removed_tool = tool_cache.prune_expired()
    return {
        "ok": True,
        "removed": removed_http + removed_tool,
        "cache": http_cache.cache_stats(),
        "tool_cache": tool_cache.cache_stats(),
    }
