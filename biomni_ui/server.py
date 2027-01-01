"""FastAPI backend for the Micro-Planet Bioscience web UI.

    .venv\\Scripts\\python.exe -m biomni_ui.server        # http://127.0.0.1:8765
"""

from __future__ import annotations

import sys as _sys

# `python -m biomni_ui.server` runs this file as __main__. Routes, agent, and workers import it by biomni_ui.server;
# aliasing sys.modules prevents loading a second copy with a separate Manager instance.
if __name__ == "__main__":
    _sys.modules.setdefault("biomni_ui.server", _sys.modules[__name__])

import importlib
import logging
import os
import shutil
import subprocess
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

# Preserve HTTP_PROXY / HTTPS_PROXY auto-detection in httpx for langchain-openai clients.
os.environ.setdefault("LANGCHAIN_OPENAI_TCP_KEEPALIVE", "0")

_SERVER_IMPORT_T0 = time.perf_counter()


class _LazyModule:
    """Defer module import until first attribute access."""

    def __init__(self, name: str, on_load: Any = None) -> None:
        self._name = name
        self._on_load = on_load
        self._mod: Any = None

    def _load(self) -> Any:
        if self._mod is None:
            mod = importlib.import_module(self._name)
            self._mod = mod
            if self._on_load is not None:
                self._on_load(mod)
        return self._mod

    def __getattr__(self, attr: str) -> Any:
        return getattr(self._load(), attr)


class _LazyAttrProxy:
    """Defer heavy object construction until first use while delegating setattr/delattr to the materialized target."""

    def __init__(self, factory: Any) -> None:
        object.__setattr__(self, "_factory", factory)
        object.__setattr__(self, "_target", None)

    def _materialize(self) -> Any:
        target = object.__getattribute__(self, "_target")
        if target is None:
            target = object.__getattribute__(self, "_factory")()
            object.__setattr__(self, "_target", target)
        return target

    def __getattribute__(self, name: str) -> Any:
        if name in ("_factory", "_target", "_materialize", "__class__", "__repr__"):
            return object.__getattribute__(self, name)
        return getattr(object.__getattribute__(self, "_materialize")(), name)

    def __setattr__(self, name: str, value: Any) -> None:
        setattr(object.__getattribute__(self, "_materialize")(), name, value)

    def __delattr__(self, name: str) -> None:
        delattr(object.__getattribute__(self, "_materialize")(), name)


from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env", override=True)
os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")
os.environ.setdefault("MPLBACKEND", "Agg")

from fastapi import FastAPI, Request  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402

from biomni_ui.agent import effort as effort_levels, llm_guard, mentions  # noqa: E402
from biomni_ui.agent.runner import Busy, Manager, live_window  # noqa: E402
from biomni_ui.automation import schedules  # noqa: E402
from biomni_ui.core import metrics as ui_metrics, prefs as ui_prefs, remote, settings as ui_settings  # noqa: E402
from biomni_ui.models import catalog as ui_catalog, provider_profiles, providers as ui_providers  # noqa: E402
from biomni_ui.models.models import DEFAULT_EFFORT, EFFORTS, ModelStore  # noqa: E402
from biomni_ui.store import db_migrations as _db_migrations, files, inventory, versioning as _versioning, workdir  # noqa: E402

# Lazy proxies for modules that pull in heavy transitive deps on cold boot.
assist: Any = _LazyModule("biomni_ui.agent.assist")
chatgpt_api: Any = _LazyModule("biomni_ui.models.chatgpt_api")
_codex_llm_mod: Any = _LazyModule("biomni_ui.models.codex_llm")
fast_tools: Any = _LazyModule("biomni_ui.agent.fast_tools")
research: Any = _LazyModule("biomni_ui.agent.research")
environment: Any = _LazyModule("biomni_ui.core.environment")
retention: Any = _LazyModule("biomni_ui.core.retention")
skill_import: Any = _LazyModule("biomni_ui.skills.skill_import")
tool_health: Any = _LazyModule("biomni_ui.tools.tool_health")


def ChatCodex(*args: Any, **kwargs: Any) -> Any:
    return _codex_llm_mod.ChatCodex(*args, **kwargs)


def resolve_effort(*args: Any, **kwargs: Any) -> Any:
    return _codex_llm_mod.resolve_effort(*args, **kwargs)


def resolve_model(*args: Any, **kwargs: Any) -> Any:
    return _codex_llm_mod.resolve_model(*args, **kwargs)


def _chatgpt_logged_in_fast() -> bool:
    sec_bin = ROOT / "ui_data" / "secrets" / "chatgpt_auth.bin"
    sec_json = ROOT / "ui_data" / "secrets" / "chatgpt_auth.json"
    leg_json = ROOT / "ui_data" / "chatgpt_auth.json"
    if not (sec_bin.is_file() or sec_json.is_file() or leg_json.is_file()):
        return False
    return bool(chatgpt_api.is_logged_in())


HOST = os.getenv("BIOMNI_API_HOST") or remote.bind_host(remote.load_state()["enabled"])
PORT = int(os.getenv("BIOMNI_API_PORT", "8765"))
WEB_ORIGIN_REGEX = r"^(http://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?|https?://tauri\.localhost(:\d+)?|tauri://localhost)$"
if HOST == "0.0.0.0":
    WEB_ORIGIN_REGEX = r"^https?://[^/]+$"

SETTINGS_FILE = ROOT / "ui_data" / "settings.json"
METRICS_DB = ROOT / "ui_data" / "biomni_ui.db"
PUBLISHED_DIR = ROOT / "ui_data" / "published"
BOOT_ID = str(int(time.time()))
TOGGLEABLE_TOOLS = ("web_search", "delegate_task", "propose_memory", "ask_user")
PLACEHOLDER_MARKERS = ("your_", "your-", "<", "xxx", "_here")
SESSION_CONTEXT_CHARS = 4000
SESSION_DIGEST_CHARS = SESSION_CONTEXT_CHARS
STOPS = ["</execute>", "</solution>"]
_provider_models: dict[str, tuple[float, list[str]]] = {}


def _make_store():
    from biomni_ui.store.store import Store

    _upgrade = _versioning.migrate(ROOT / "ui_data")
    if _upgrade["ran"]:
        print(f"data upgraded from schema {_upgrade['from']} to {_upgrade['to']} (backup: {_upgrade['backup']})", flush=True)
    return Store(ROOT / "ui_data" / "biomni_ui.db", mark_interrupted=(__name__ == "__main__"))


def _make_skills():
    from biomni_ui.skills.skills import SkillStore

    return SkillStore(ROOT / "skills", ROOT / "ui_data" / "skills_state.json")


def _make_schedule_store():
    return schedules.ScheduleStore(ROOT / "ui_data" / "schedules.json")


def _make_resolver():
    from biomni_ui.agent.refs import RefResolver

    return RefResolver(ROOT / "ui_data" / "refs_cache.json")


store: Any = _LazyAttrProxy(_make_store)
skills: Any = _LazyAttrProxy(_make_skills)
schedule_store: Any = _LazyAttrProxy(_make_schedule_store)
resolver: Any = _LazyAttrProxy(_make_resolver)

schedule_stop = threading.Event()
retention_stop = threading.Event()


def _start_background_services() -> None:
    """Start background loops & warm pool inside lifespan so importing server.py stays fast and side-effect-free."""
    if os.environ.get("BIOMNI_UI_WORKER") or os.environ.get("BIOMNI_UI_NO_BACKGROUND"):
        return
    from biomni_ui.agent import dream as _dream
    from biomni_ui.tools import pykernel as _pykernel

    _dream.start_schedule(skills, lambda: manager.agent().llm if manager.agent_ready else None)
    _pykernel.start_warm_pool()
    from biomni_ui.automation import proactive as _proactive

    _proactive.start_loop(schedule_store)
    from biomni_ui.agent import idle as _idle

    _idle.set_file_source(lambda pid: _project_file_source(pid))
    _idle.start_loop(lambda: _proactive_llm())
    from biomni_ui.agent import assistant as _assistant_summary

    _assistant_summary.SUMMARIZER = lambda title, answer, state: assist.report(_proactive_llm(), title, answer, state)
    _channels.start(threading.Event())
    _channels.start_feishu_connection()
    _channels.start_wechat_loop()


class AgentShell:
    """Lightweight native-agent host replacing legacy biomni.agent.A1 (zero LangGraph/KnowHowLoader overhead)."""

    def __init__(self, *, llm: Any = None, path: str = "") -> None:
        self.llm = llm
        self.path = path or str(ROOT / "data")
        self.tool_registry = None
        self.know_how_loader = None
        self.critic_count = 0
        self.user_task = ""
        try:
            from biomni.env_desc import data_lake_dict, library_content_dict

            self.data_lake_dict: dict[str, str] = dict(data_lake_dict or {})
            self.library_content_dict: dict[str, str] = dict(library_content_dict or {})
        except Exception:
            self.data_lake_dict = {}
            self.library_content_dict = {}


def _make_agent():
    from biomni_ui.core.compat import patch_httpx

    patch_httpx()
    cfg = _config()
    try:
        llm = _build_llm(search=True)
    except (RuntimeError, AssertionError):
        llm = None
    agent = AgentShell(llm=llm, path=str(getattr(cfg, "path", "") or (ROOT / "data")))
    research.bind(_build_llm, lambda: _build_llm(effort="medium") if (_active_entry() or {}).get("source") == "Codex" else _build_llm())
    fast_tools.route_tool_llm(lambda: _build_llm(effort="medium") if (_active_entry() or {}).get("source") == "Codex" else _build_llm())
    return agent


manager = Manager(_make_agent, store)
manager.skill_store = skills


def _role_entry(key: str) -> dict | None:
    rid = ui_settings.load(SETTINGS_FILE).get(key)
    return models.get(rid) if rid else None


def _checker_llm():
    s = ui_settings.load(SETTINGS_FILE)
    entry = _role_entry("checker_model_id")
    eff = s.get("checker_effort")
    if entry or eff:
        return _build_llm(entry=entry, effort=eff, search=False)
    return _llm()


def _details_llm():
    s = ui_settings.load(SETTINGS_FILE)
    entry = _role_entry("details_model_id")
    return _build_llm(entry=entry, effort=s.get("details_effort") or "low", search=False)


def _prompt_llm():
    s = ui_settings.load(SETTINGS_FILE)
    entry = _role_entry("prompt_model_id")
    return _build_llm(entry=entry, effort=s.get("prompt_effort") or "low", search=False)


def _reviewer_llm():
    s = ui_settings.load(SETTINGS_FILE)
    entry = _role_entry("reviewer_model_id")
    eff = s.get("reviewer_effort")
    if entry or eff:
        return _build_llm(entry=entry, effort=eff, search=False)
    return _llm()


def _project_file_source(project_id: str) -> dict:
    return {
        "generated": store.generated_files(project_id),
        "uploads": list_uploads(),
        "used": store.get_project_settings(project_id)["files"],
    }


def _proactive_llm():
    s = ui_settings.load(SETTINGS_FILE)
    entry = _role_entry("proactive_model_id")
    eff = s.get("proactive_effort")
    if entry is None and not eff:
        return _helper_llm()
    return _build_llm(entry=entry, effort=eff or "low", search=False)


def _subagent_llm():
    eff = ui_settings.load(SETTINGS_FILE).get("subagent_effort") or "medium"
    return _build_llm(entry=_role_entry("subagent_model_id"), effort=eff, search=True)


def _step_llm():
    entry = _role_entry("step_model_id")
    return _build_llm(entry=entry, effort=ui_settings.load(SETTINGS_FILE).get("step_effort") or "medium", search=False) if entry else None


def _planner_llm():
    eff = ui_settings.load(SETTINGS_FILE).get("planner_effort")
    entry = _role_entry("planner_model_id")
    if entry is None and not eff:
        return _llm()
    return _build_llm(entry=entry, effort=eff, search=False)


def _image_target():
    entry = _role_entry("image_model_id")
    if not entry or entry.get("source") == "Codex":
        return None
    creds = providers.credentials(entry["provider"])
    if creds is None:
        return None
    return creds[0], creds[1], entry["model"]


def _role_settings() -> dict:
    s = ui_settings.load(SETTINGS_FILE)
    out = {"subagent_effort": s.get("subagent_effort") or None, "step_effort": s.get("step_effort") or None}
    out.update({k: s.get(k, v) for k, v in ui_settings.DEFAULTS.items()})
    return out


manager.subagent_llm = _subagent_llm
manager.step_llm = _step_llm
inventory.skills_source = lambda: skills.list()
manager.image_target = _image_target
manager.role_settings = _role_settings
manager.write_llm_factory = lambda: _build_llm(effort="medium" if _effort() in ("high", "xhigh") else _effort()) if (_active_entry() or {}).get("source") == "Codex" else None
manager.fast_llm_factory = lambda: _build_llm(effort="medium") if (_active_entry() or {}).get("source") == "Codex" else None
manager.result_llm_factory = _checker_llm


def _fallback_models(model_id: str) -> list[str]:
    from biomni_ui.models.models import same_tier

    return same_tier(models.list(), model_id)


manager.failover_candidates = _fallback_models
providers = ui_providers.ProviderStore(
    ROOT / "ui_data" / "providers.json",
    env_base_url=lambda: _config().base_url,
    env_api_key=lambda: _config().api_key,
)
models = ModelStore(ROOT / "ui_data" / "models.json", local_providers=providers.local_ids, keyless_providers=providers.keyless_ids)
prefs_store = ui_prefs.PrefsStore(ROOT / "ui_data" / "prefs.json")
catalog = ui_catalog.Catalog()


def _effort() -> str:
    return ui_settings.load(SETTINGS_FILE).get("reasoning_effort", DEFAULT_EFFORT)


def _active_entry() -> dict | None:
    cfg = _config()
    mid = ui_settings.load(SETTINGS_FILE).get("model_id")
    entry = models.get(mid) if mid else None
    return entry or models.find(cfg.source, cfg.llm)


def _is_openrouter(entry: dict | None) -> bool:
    p = providers.get(entry["provider"]) if entry and entry.get("source") == "Custom" else None
    return bool(p and "openrouter.ai" in p["base_url"])


def _profile_of(entry: dict | None) -> dict | None:
    p = providers.get(entry["provider"]) if entry and entry.get("source") == "Custom" else None
    return provider_profiles.for_base_url(p["base_url"]) if p else None


def _model_effort(entry: dict | None, info: dict | None = None) -> tuple[list[str], str | None]:
    if entry is None:
        return [], None
    if entry["source"] == "Codex":
        return effort_levels.offered(list(EFFORTS)), effort_levels.floor(_effort())
    if not _is_openrouter(entry):
        prof = _profile_of(entry)
        if not prof:
            return [], None
        chosen = models.efforts().get(entry["id"])
        cur = chosen if chosen in prof["efforts"] else prof["default"]
        return effort_levels.offered(list(prof["efforts"])), effort_levels.floor(cur)
    info = info or catalog.peek(entry["model"])
    options = effort_levels.offered(list((info or {}).get("efforts") or []))
    if not options:
        return [], None
    chosen = models.efforts().get(entry["id"])
    picked = effort_levels.floor(chosen if chosen in options else (info or {}).get("default_effort") or options[0])
    return options, (picked if picked in options else options[0])


def _build_llm(source: str | None = None, model: str | None = None, effort: str | None = None, entry: dict | None = None, search: bool = False):
    cfg = _config()
    if entry is None:
        entry = models.find(source, model) if (source or model) else _active_entry()
    source = entry["source"] if entry else (source or cfg.source)
    model = entry["model"] if entry else (model or cfg.llm)
    if source == "Codex":
        eff = resolve_effort(effort or _effort())
        llm = ChatCodex(model=resolve_model(model), stop_sequences=STOPS, reasoning_effort=eff)
        return llm_guard.StopGuardLLM(llm, model=resolve_model(model), effort=eff)
    from biomni.llm import get_llm

    creds = providers.credentials(entry["provider"]) if entry else None
    if entry is not None and creds is None:
        p = providers.get(entry["provider"])
        raise RuntimeError(f"The provider “{p['name'] if p else entry['provider']}” has no usable API key yet. Add one under Settings → Models.")
    base_url, api_key = creds if creds else (cfg.base_url, cfg.api_key)
    llm = get_llm(model, stop_sequences=STOPS, source="Custom", base_url=base_url, api_key=api_key, config=cfg)
    eff = None
    info = catalog.get(model) if _is_openrouter(entry) else None
    options, current = _model_effort(entry, info)
    if options:
        eff = effort if effort in options else current
        if _is_openrouter(entry):
            llm.extra_body = {"reasoning": {"effort": eff}}
        else:
            llm.extra_body = provider_profiles.request_body(base_url, eff)
    return llm_guard.StopGuardLLM(llm, model=model, effort=eff)


def _warm() -> None:
    if setup_problem() is not None:
        return
    try:
        manager.agent()
    except Exception:
        pass


def _config():
    from biomni.config import default_config

    return default_config


ui_settings.apply(_config(), ui_settings.load(SETTINGS_FILE))


def _count_history() -> None:
    try:
        from biomni_ui.store import capabilities

        capabilities.backfill()
    except Exception as e:
        print(f"capability history skipped: {type(e).__name__}: {e}")


@asynccontextmanager
async def lifespan(_app):
    from biomni_ui.core.compat import patch_httpx

    patch_httpx()
    _start_background_services()
    catalog.warm()
    if not os.environ.get("BIOMNI_UI_WORKER"):
        manager.share_memory(ROOT / "ui_data" / "conversation_memory")
    from biomni_ui.papers import papers as _papers_boot

    _papers_boot.AUTO_DISABLED = False
    environment.start()
    threading.Thread(target=_warm, daemon=True, name="warm-up").start()
    threading.Thread(target=_count_history, daemon=True, name="capability-history").start()
    workers = int(os.getenv("BIOMNI_UI_WORKERS", "0") or 0)
    if workers > 0 and not os.environ.get("BIOMNI_UI_WORKER"):
        manager.start_workers(workers, ROOT)
    elif not os.environ.get("BIOMNI_UI_WORKER"):
        conc = int(os.getenv("BIOMNI_UI_CONCURRENCY", "4") or 4)
        manager.start_local_pool(conc)  # lightweight in-process thread pool: 4 concurrent conversations with 0 MB extra idle RAM
    threading.Thread(target=schedules.loop, args=(schedule_store, _start_scheduled, lambda: manager.agent_ready, schedule_stop), daemon=True, name="scheduler").start()
    threading.Thread(target=retention.loop, args=(store, lambda: prefs_store.load()["prefs"].get("history_keep", "forever"), retention_stop), daemon=True, name="retention").start()
    if not os.environ.get("BIOMNI_UI_WORKER"):
        try:
            from biomni_ui.store import optional_packages as _opt_boot

            _opt_boot.activate_runtime_paths()
            if not os.environ.get("BIOMNI_UI_NO_BACKGROUND"):
                _opt_boot.start_background_pack_bootstrap()
        except Exception:
            pass
        try:
            from biomni_ui.core import updater as _updater_boot

            if not os.environ.get("BIOMNI_UI_NO_BACKGROUND"):
                _updater_boot.start_background_auto_updater()
        except Exception:
            pass
        _run_styles.start(schedule_stop)
        _jobs_mod.START, _jobs_mod.RUNNING = _start_in_conversation, lambda conversation_id: manager.running_in(conversation_id)
        _jobs_mod.start_clock(schedule_stop)
        if not os.environ.get("BIOMNI_UI_NO_BACKGROUND"):
            _follow.resume_interrupted(_follow.recently_interrupted())
    yield
    schedule_stop.set()
    retention_stop.set()
    manager.stop_workers()


app = FastAPI(title="Micro-Planet Bioscience API", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origin_regex=WEB_ORIGIN_REGEX, allow_methods=["*"], allow_headers=["*"])

_REMOTE = {"state": remote.load_state()}
logging.getLogger("uvicorn.access").addFilter(remote.RedactTokenFilter())


@app.middleware("http")
async def remote_access_gate(request: Request, call_next):
    if request.method == "OPTIONS":
        return await call_next(request)
    st = _REMOTE["state"]
    client = request.client.host if request.client else None
    if not remote.authorized(client, request.headers, request.query_params, st["enabled"], st["token"]):
        origin = request.headers.get("origin")
        cors = {"Access-Control-Allow-Origin": origin} if origin else {}
        return JSONResponse({"detail": "Remote access needs the access token."}, status_code=401, headers=cors)
    return await call_next(request)


# ---- Shared helpers & compatibility exports -----------------------------------------------------------------

def _resync_skills() -> None:
    if manager.agent_ready:
        skills.sync_agent(manager.agent())
    for slot in manager._procs:
        slot.command("sync_skills")


def _custom_ready() -> bool:
    return providers.any_ready()


def _real_key(value: str | None) -> bool:
    v = (value or "").strip()
    return bool(v) and not any(m in v.lower() for m in PLACEHOLDER_MARKERS)


def setup_problem() -> str | None:
    entry = _active_entry()
    if entry is not None:
        if entry.get("source") == "Codex":
            if _chatgpt_logged_in_fast() or shutil.which("codex"):
                return None
            return "ChatGPT is not logged in. Open Settings and choose Log in to ChatGPT."
        if providers.ready(entry["provider"]):
            return None
        return "The selected model's provider has no API key yet. Open Settings, then Models, to add one."
    cfg = _config()
    llm_name = str(cfg.llm or "")
    source = cfg.source or ("Anthropic" if llm_name.startswith("claude-") else "OpenAI" if llm_name.startswith("gpt-") else None)
    env_name = {"Anthropic": "ANTHROPIC_API_KEY", "OpenAI": "OPENAI_API_KEY"}.get(source or "")
    if env_name and _real_key(os.getenv(env_name)):
        return None
    return "No model is set up yet. Open Settings, then Models, to log in to ChatGPT or add an API key (for example OpenRouter)."


def _validated_effort(entry: dict, wanted: str, changes: dict | None = None) -> str:
    from fastapi import HTTPException

    if entry["source"] == "Codex":
        try:
            effort = resolve_effort(wanted)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        if changes is not None:
            changes["reasoning_effort"] = effort
        else:
            ui_settings.save(SETTINGS_FILE, ui_settings.load(SETTINGS_FILE), {"reasoning_effort": effort})
        return effort
    if _is_openrouter(entry):
        options = effort_levels.offered((catalog.get(entry["model"]) or {}).get("efforts") or [])
    else:
        options = effort_levels.offered(list((_profile_of(entry) or {}).get("efforts") or []))
    if wanted not in options:
        raise HTTPException(status_code=400, detail=f"This model does not support “{wanted}”. It supports: {', '.join(options) or '(reasoning effort cannot be adjusted)'}")
    models.set_effort(entry["id"], wanted)
    return wanted


def _session_folder(cid: str) -> Path:
    from fastapi import HTTPException

    if not cid or store.get_conversation(cid) is None:
        raise HTTPException(status_code=404, detail="No such session")
    return workdir.conversation_dir(cid)


def _project_exists(project_id: str | None) -> bool:
    return bool(project_id) and project_id != "quick" and any(p["id"] == project_id for p in store.list_projects())


def _own_project(job: dict) -> str:
    project_id = job.get("own_project")
    if not _project_exists(project_id):
        project_id = store.new_project_named(job.get("name") or job.get("prompt") or "")
        if job.get("id"):
            schedule_store.mark(job["id"], own_project=project_id, project_id=project_id, project_mode="own")
        job.update(own_project=project_id, project_id=project_id, project_mode="own")
    return project_id


def _schedule_project(job: dict) -> str:
    mode = schedules.project_mode(job)
    if mode == "shared":
        return store.ensure_scheduled_project()
    if mode == "existing" and _project_exists(job.get("project_id")):
        return job["project_id"]
    return _own_project(job)


def _start_scheduled(job: dict):
    project_id = _schedule_project(job)
    conversation_id = uuid.uuid4().hex[:12]
    store.create_conversation(conversation_id, project_id, job["prompt"])
    settings = store.get_project_settings(project_id)
    try:
        task = manager.start(
            job["prompt"],
            conversation_id,
            "",
            mode="auto",
            tools_off={t for t in settings.get("tools_off") or [] if t in TOGGLEABLE_TOOLS},
            effort_override=settings.get("effort") or None,
        )
    except Busy as e:
        store.discard_empty_conversation(conversation_id)
        raise schedules.SkipRun(str(e)) from e
    except Exception:
        store.discard_empty_conversation(conversation_id)
        raise
    store.set_project(task.conversation_id, project_id)
    return task


def _session_digest(conversation_id: str) -> str:
    conv = store.get_conversation(conversation_id) if conversation_id else None
    if not conv:
        return ""
    lines: list[str] = []
    for t in (conv.get("tasks") or [])[-4:]:
        answer = next((e.get("text", "") for e in t.get("events", []) if e.get("type") == "answer"), "")
        lines.append(f"Q: {str(t.get('prompt') or '')[:400]}")
        if answer:
            lines.append(f"A: {str(answer)[:900]}")
    if not lines:
        return ""
    body = "\n".join(lines)[:SESSION_CONTEXT_CHARS]
    return (
        f"The user referred to an earlier session “{conv.get('title', '')}”. Its recent exchanges follow, as context for this request "
        f"(do not repeat them unless asked):\n{body}"
    )


def _adopt_draft(draft: str, conversation_id: str) -> dict[str, str] | None:
    src, dst = _upload_dir(draft), _upload_dir(conversation_id)
    mapping: dict[str, str] = {}
    for f in list(src.iterdir()):
        if f.is_file():
            old_path = str(f.resolve())
            raw_path = str(f)
            target = dst / f.name
            if target.exists():
                target = dst / f"{f.stem}-{uuid.uuid4().hex[:6]}{f.suffix}"
            f.replace(target)
            new_path = str(target.resolve())
            mapping[old_path] = new_path
            mapping[raw_path] = new_path
    try:
        src.rmdir()
    except OSError:
        pass
    return mapping or None


def _llm():
    from fastapi import HTTPException

    if not manager.agent_ready:
        raise HTTPException(status_code=503, detail="The agent has not finished loading")
    return manager.agent().llm


def _helper_llm():
    fast = getattr(manager, "fast_llm_factory", None)
    llm = fast() if fast else None
    if llm is None and manager.agent_ready:
        llm = manager.agent().llm
    return llm


# ---- Automation, Proactive & Channel Hooks ------------------------------------------------------------------
from biomni_ui.agent import assistant as _assistant_mod  # noqa: E402
from biomni_ui.agent import follow_through as _follow  # noqa: E402
from biomni_ui.agent import jobs as _jobs_mod  # noqa: E402
from biomni_ui.automation import run_styles as _run_styles  # noqa: E402
from biomni_ui.store import store as _store_module  # noqa: E402


def _start_in_conversation(prompt: str, conversation_id: str):
    return manager.start(prompt, conversation_id, "", mode="auto")


def _judge_goal(goal: str, answer: str) -> dict:
    llm = _helper_llm()
    return assist.judge_goal(llm, goal, answer) if llm is not None else {}


_run_styles.START = _start_in_conversation
_run_styles.JUDGE = _judge_goal
_run_styles.RUNNING = lambda conversation_id: manager.running_in(conversation_id)


def _start_task_for_agent(prompt: str, project_id: str, conversation_id: str | None = None) -> dict:
    from fastapi import HTTPException

    try:
        return create_task(NewTask(prompt=prompt, project_id=project_id, mode="auto", conversation_id=conversation_id or None))
    except HTTPException as e:
        raise RuntimeError(f"The task was not started: {e.detail}") from e


def _start_agent_task(prompt: str, project_id: str, conversation_id: str | None, origin: str, extra: str) -> dict:
    if project_id != "quick" and not any(p["id"] == project_id for p in store.list_projects()):
        project_id = "quick"
    project = store.get_project_settings(project_id)
    tools_off = {t for t in (project.get("tools_off") or []) if t in TOGGLEABLE_TOOLS}
    try:
        task = manager.start(
            prompt.strip(),
            conversation_id,
            extra,
            mode="auto",
            tools_off=tools_off,
            origin=origin,
            effort_override=project.get("effort") or None,
        )
    except Busy as e:
        raise RuntimeError(str(e)) from e
    if origin:
        store.mark_origin(task.conversation_id, origin)
    if not conversation_id and project_id != "quick":
        store.set_project(task.conversation_id, project_id)
    return {"id": task.id, "conversation_id": task.conversation_id}


_assistant_mod.set_task_starter(_start_task_for_agent)
_assistant_mod.set_agent_starter(_start_agent_task)
_assistant_mod.set_task_hooks(
    steer=lambda task_id, text: manager.steer(task_id, text),
    cancel=lambda task_id: manager.cancel(task_id),
    draft=lambda task_id: (manager.get(task_id).draft if manager.get(task_id) else ""),
)
_assistant_mod.set_llm_factory(lambda: _proactive_llm())


def _wake_main_agent(thread_id: str, note: str) -> None:
    from biomni_ui.agent import orchestrator

    llm = _proactive_llm()
    aim = orchestrator.target(llm) if llm is not None else None
    if aim is not None:
        orchestrator.wake(llm, aim, thread_id, note)


_follow.START = lambda prompt, project_id, conversation_id: _start_agent_task(
    prompt, project_id, conversation_id or None, _assistant_mod.DISPATCHED, _assistant_mod.DISPATCH_NOTE
)
_follow.JUDGE = lambda goal, answer: _judge_goal(goal, answer)
_follow.WAKE = _wake_main_agent


def _phone_answer(project_id: str, text: str, on_done, on_files=None, files=()) -> str:
    from biomni_ui.agent import assistant

    shown = attached = None
    if files:
        from biomni_ui.routes.assistant import _attachments_of, _with_attachments

        shown, attached = text, _attachments_of(list(files))
        text = _with_attachments(text, list(files))
    view = assistant.chat(_proactive_llm(), project_id, text, None, wait=True, shown=shown, attachments=attached)
    messages = view.get("messages", [])
    working = [m for m in messages if (m.get("meta") or {}).get("task", {}).get("state") in assistant.RUNNING_TASK]
    for m in working:
        title = (m["meta"].get("title") or "").strip()
        assistant.watch_task(
            m["meta"]["task"]["id"],
            on_files=on_files,
            concise=True,
            title=title,
            on_done=(lambda answer, _t=title: on_done(f"【{_t}】\n{answer}" if _t and len(working) > 1 else answer)),
        )
    replies = [m["text"] for m in messages if m.get("role") == "assistant" and m.get("text") and not (m.get("meta") or {}).get("task")]
    if replies:
        return replies[-1]
    return "正在处理。结果好了会发到这里。" if working else ""


def _init_channels(mod: Any) -> None:
    mod.set_hooks(_phone_answer, lambda: [{"id": p["id"], "name": p["name"]} for p in store.list_projects()])


_channels: Any = _LazyModule("biomni_ui.connect.channels", on_load=_init_channels)


def _task_ended(task_id: str, status: str) -> None:
    for fn in (_channels.task_finished, _run_styles.task_finished, _follow.task_finished):
        if fn is not _channels.task_finished and (os.environ.get("BIOMNI_UI_WORKER") or (fn is _follow.task_finished and os.environ.get("BIOMNI_UI_NO_BACKGROUND"))):
            continue
        try:
            fn(task_id, status)
        except Exception:
            continue


_store_module.STATUS_HOOK = _task_ended


# ---- Modular Router Registration & Compatibility Re-Exports --------------------------------------------------
from biomni_ui.routes import (  # noqa: E402
    assistant as assistant_routes,
    conversations as conversations_routes,
    export_v2 as export_v2_routes,
    inbox as inbox_routes,
    knowledge_v2 as knowledge_v2_routes,
    library as library_routes,
    mcp_store as mcp_store_routes,
    models as models_routes,
    papers as papers_routes,
    proactive_v2 as proactive_v2_routes,
    projects as projects_routes,
    science_v2 as science_v2_routes,
    settings_routes,
    skills as skills_routes,
    system_v2 as system_v2_routes,
    tools_routes,
)
from biomni_ui.routes.conversations import NewTask, _agent_tools, _upload_dir, _upload_rows, create_task, list_uploads  # noqa: E402
from biomni_ui.routes.models import ActiveIn, EffortIn, _model_roles, _models_view, set_active, set_model_effort  # noqa: E402
from biomni_ui.routes.settings_routes import _r_available, _settings_view, health  # noqa: E402
from biomni_ui.routes.tools_routes import OrganiseIn, get_mounts, mount_detail, organise_mounts  # noqa: E402

for _router_mod in (
    mcp_store_routes, assistant_routes, inbox_routes, system_v2_routes,
    knowledge_v2_routes, proactive_v2_routes, science_v2_routes, export_v2_routes,
    papers_routes, projects_routes, conversations_routes, library_routes,
    skills_routes, models_routes, settings_routes, tools_routes,
):
    app.include_router(_router_mod.router)

try:
    from biomni_ui.core import perf_stats as _perf_stats

    _perf_stats.set_startup_ms((time.perf_counter() - _SERVER_IMPORT_T0) * 1000.0)
except Exception:
    pass


if __name__ == "__main__":
    import uvicorn
    from biomni_ui import companion as _ball
    from biomni_ui.core import profile as _profile

    if _profile.ball_mode() == "desktop":
        _ball.ensure_running()
    uvicorn.run(app, host=HOST, port=PORT, log_level="info")
