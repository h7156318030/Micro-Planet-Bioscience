"""FastAPI backend for the new web UI.

    .venv\\Scripts\\python.exe -m biomni_ui.server        # http://127.0.0.1:8765

Endpoints
    GET    /api/health
    GET    /api/conversations                 list, newest first
    GET    /api/conversations/{id}            full history with every event
    PATCH  /api/conversations/{id}            {"title": "..."}
    DELETE /api/conversations/{id}
    POST   /api/tasks                         {"prompt": "...", "conversation_id": optional} -> ids
    GET    /api/tasks/{id}/events             text/event-stream, resumable with ?from=<seq> or Last-Event-ID
    POST   /api/tasks/{id}/cancel
    POST   /api/tasks/{id}/review             independent second-opinion review (stored as an event)
    POST   /api/tasks/{id}/suggest            follow-up question suggestions (stored as an event)
    GET    /api/files?p=<absolute path>       a file the agent produced (restricted to the workspace)
"""

from __future__ import annotations

import sys as _sys

# `python -m biomni_ui.server` runs this file as __main__. The routes, the agent and the workers import it by its own name, biomni_ui.server;
# without this line that import runs the whole module a second time, and the second copy has a manager and a task starter of its own: the
# agent's tasks then ran in a manager that has no worker processes (one at a time), and the page's event stream and cancel (served by this
# copy) could not find them (a task that was running showed as a lost connection). One module, one manager.
if __name__ == "__main__":
    _sys.modules.setdefault("biomni_ui.server", _sys.modules[__name__])

import importlib
import json
import logging
import os
import shutil
import subprocess
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

_SERVER_IMPORT_T0 = time.perf_counter()


class _LazyModule:
    """Pi-style lazy module proxy: defers heavy langchain_core / langsmith imports until first actual call."""

    def __init__(self, name: str) -> None:
        self._name = name
        self._mod: Any = None

    def _load(self) -> Any:
        if self._mod is None:
            self._mod = importlib.import_module(self._name)
        return self._mod

    def __getattr__(self, attr: str) -> Any:
        return getattr(self._load(), attr)

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
# Must run before `biomni` is imported: BiomniConfig reads the environment at import time.
load_dotenv(ROOT / ".env", override=True)
os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")
# Agent code runs in worker threads; a GUI matplotlib backend (Tk) crashes the whole process there.
os.environ.setdefault("MPLBACKEND", "Agg")

from biomni_ui.core.compat import patch_httpx  # noqa: E402

patch_httpx()  # libraries that still pass httpx `proxies=` (e.g. scholarly) must not crash the tools

import uvicorn  # noqa: E402
from fastapi import Body, FastAPI, File, Header, HTTPException, Query, Request, UploadFile, WebSocket  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402
from typing import Any  # noqa: E402

from biomni_ui.tools import agent_catalog, agent_retrieval  # noqa: E402
from biomni_ui.agent import llm_guard, mentions  # noqa: E402
from biomni_ui.models import provider_profiles, providers as ui_providers, catalog as ui_catalog
from biomni_ui.tools import tool_health
from biomni_ui.store import files, inventory
from biomni_ui.core import prefs as ui_prefs
from biomni_ui.models.models import DEFAULT_EFFORT, EFFORTS, ModelStore  # noqa: E402
from biomni_ui.agent import effort as effort_levels  # noqa: E402

# Lazy proxies for modules that pull in heavy transitive deps (~1-2.3s on cold boot).
assist: Any = _LazyModule("biomni_ui.agent.assist")
chatgpt_api: Any = _LazyModule("biomni_ui.models.chatgpt_api")
_codex_llm_mod: Any = _LazyModule("biomni_ui.models.codex_llm")
fast_tools: Any = _LazyModule("biomni_ui.agent.fast_tools")
research: Any = _LazyModule("biomni_ui.agent.research")


def ChatCodex(*args: Any, **kwargs: Any) -> Any:
    return _codex_llm_mod.ChatCodex(*args, **kwargs)


def resolve_effort(*args: Any, **kwargs: Any) -> Any:
    return _codex_llm_mod.resolve_effort(*args, **kwargs)


def resolve_model(*args: Any, **kwargs: Any) -> Any:
    return _codex_llm_mod.resolve_model(*args, **kwargs)


def _chatgpt_logged_in_fast() -> bool:
    """Check whether ChatGPT OAuth token file exists without importing langchain_core."""
    sec_bin = ROOT / "ui_data" / "secrets" / "chatgpt_auth.bin"
    sec_json = ROOT / "ui_data" / "secrets" / "chatgpt_auth.json"
    leg_json = ROOT / "ui_data" / "chatgpt_auth.json"
    if not (sec_bin.is_file() or sec_json.is_file() or leg_json.is_file()):
        return False
    return bool(chatgpt_api.is_logged_in())
from biomni_ui.core import environment  # noqa: E402
from biomni_ui.agent.refs import RefResolver  # noqa: E402
from biomni_ui.core import settings as ui_settings  # noqa: E402
from biomni_ui.agent.runner import Busy, Manager, live_window  # noqa: E402
from biomni_ui.skills.skills import FIELDS, SkillStore  # noqa: E402
from biomni_ui.core import retention  # noqa: E402
from biomni_ui.automation import schedules
from biomni_ui.skills import skill_import
from biomni_ui.store import workdir
from biomni_ui.store.store import Store  # noqa: E402
from biomni_ui.core import metrics as ui_metrics  # noqa: E402

from biomni_ui.core import remote  # noqa: E402  (remote access: the listening address and the token check)

# Remote access (core/remote.py): off by default, so the backend listens on this computer only. Turning it on in Settings
# takes effect at the next start.
HOST = os.getenv("BIOMNI_API_HOST") or remote.bind_host(remote.load_state()["enabled"])
PORT = int(os.getenv("BIOMNI_API_PORT", "8765"))
# Any port on this machine's own loopback names may call the API (the web page is served from 3001 by default).
WEB_ORIGIN_REGEX = r"^http://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$"
if HOST == "0.0.0.0":  # remote access is on: a browser on another device calls the API from its own address; the token guards it
    WEB_ORIGIN_REGEX = r"^https?://[^/]+$"


SETTINGS_FILE = ROOT / "ui_data" / "settings.json"
# The user's data is brought up to this version's format before anything reads it (docs/UPDATES.md section 3).
# A failed step restores the backup and stops the start-up here, with the reason in the log.
from biomni_ui.store import versioning as _versioning  # noqa: E402
from biomni_ui.store import db_migrations as _db_migrations  # noqa: E402

_upgrade = _versioning.migrate(ROOT / "ui_data")
if _upgrade["ran"]:
    print(f"data upgraded from schema {_upgrade['from']} to {_upgrade['to']} (backup: {_upgrade['backup']})", flush=True)
store = Store(ROOT / "ui_data" / "biomni_ui.db", mark_interrupted=(__name__ == "__main__"))  # only the running server marks interrupted tasks (see store.py)
skills = SkillStore(ROOT / "skills", ROOT / "ui_data" / "skills_state.json")
schedule_store = schedules.ScheduleStore(ROOT / "ui_data" / "schedules.json")
schedule_stop = threading.Event()
retention_stop = threading.Event()  # S6-3: archives conversations older than the setting in Settings → Personalisation


def _start_background_services() -> None:
    """Start background loops & warm pool inside lifespan so importing server.py stays fast and side-effect-free."""
    if os.environ.get("BIOMNI_UI_WORKER") or os.environ.get("BIOMNI_UI_NO_BACKGROUND"):
        return
    from biomni_ui.agent import dream as _dream
    from biomni_ui.tools import pykernel as _pykernel

    _dream.start_schedule(skills, lambda: manager.agent().llm if manager.agent_ready else None)
    _pykernel.start_warm_pool()  # pre-warm one standby Python kernel in the background for < 20ms first-step startup
    from biomni_ui.automation import proactive as _proactive

    _proactive.start_loop(schedule_store)
    from biomni_ui.agent import idle as _idle

    _idle.set_file_source(lambda pid: _project_file_source(pid))
    _idle.start_loop(lambda: _proactive_llm())
    from biomni_ui.agent import assistant as _assistant_summary

    _assistant_summary.SUMMARIZER = lambda title, answer, state: assist.report(_proactive_llm(), title, answer, state)


def _make_agent():
    from biomni.agent import A1

    # The official A1 downloads the whole data lake from S3 at start-up unless it is told not to: we fetch each dataset
    # from Zenodo when the agent asks for it, so start-up passes an empty list.
    cfg = _config()
    had_url = cfg.base_url
    if not had_url:
        cfg.base_url = "http://127.0.0.1:9/v1"  # placeholder so A1 init succeeds before a provider is set up
    try:
        agent = A1(expected_data_lake_files=[])
    finally:
        cfg.base_url = had_url
    agent_catalog.attach(agent)  # the full dataset catalogue joins the official prompt (the agent class itself is unchanged)
    agent_retrieval.attach(agent)  # the tool-selection step sees the best matches, not the whole registry
    try:
        agent.llm = _build_llm(search=True)  # our own model object: reasoning effort + client-side stop guard, upstream untouched
    except (RuntimeError, AssertionError):
        agent.llm = None  # no ready model yet (e.g. Kilo consent pending): app starts and warms up once one is configured
    research.bind(_build_llm, lambda: _build_llm(effort="medium") if (_active_entry() or {}).get("source") == "Codex" else _build_llm())
    fast_tools.route_tool_llm(lambda: _build_llm(effort="medium") if (_active_entry() or {}).get("source") == "Codex" else _build_llm())
    skills.sync_agent(agent)
    if getattr(agent, "tool_registry", None) is not None:  # the old engine's registry exists only with its tool retriever; the built-in agent has its own tools and does not need it
        try:
            fast_tools.register(agent)
        except Exception as e:  # the stock tools still work; say so instead of failing to start
            print(f"fast literature tools not registered: {type(e).__name__}: {e}")
    return agent


manager = Manager(_make_agent, store)
manager.skill_store = skills
def _role_entry(key: str) -> dict | None:
    """The saved model chosen for one role in Settings (None: the main model)."""
    rid = ui_settings.load(SETTINGS_FILE).get(key)
    return models.get(rid) if rid else None


def _checker_llm():
    """The model that checks each finished answer when the result check is on: the result-check model chosen in Settings, at its own level;
    the main model when none is chosen. Separate from the reviewer (the Review button)."""
    s = ui_settings.load(SETTINGS_FILE)
    entry = _role_entry("checker_model_id")
    eff = s.get("checker_effort")
    if entry or eff:
        return _build_llm(entry=entry, effort=eff, search=False)
    return _llm()


def _details_llm():
    """会话详情: the model that writes a session summary; the main model when Settings chooses none."""
    s = ui_settings.load(SETTINGS_FILE)
    entry = _role_entry("details_model_id")
    eff = s.get("details_effort") or "low"
    return _build_llm(entry=entry, effort=eff, search=False)


def _prompt_llm():
    """提示词优化: the model that rewrites a question; the main model when Settings chooses none."""
    s = ui_settings.load(SETTINGS_FILE)
    entry = _role_entry("prompt_model_id")
    eff = s.get("prompt_effort") or "low"
    return _build_llm(entry=entry, effort=eff, search=False)


def _reviewer_llm():
    """The model that checks a finished answer when the user presses Review under it: the reviewer model chosen in Settings, at the
    reviewer's level; the main model when none is chosen."""
    s = ui_settings.load(SETTINGS_FILE)
    entry = _role_entry("reviewer_model_id")
    eff = s.get("reviewer_effort")
    if entry or eff:
        return _build_llm(entry=entry, effort=eff, search=False)
    return _llm()


def _project_file_source(project_id: str) -> dict:
    """What the project file index reads: the project's result files, every upload, and the upload names its settings use."""
    return {
        "generated": store.generated_files(project_id),
        "uploads": list_uploads(),
        "used": store.get_project_settings(project_id)["files"],
    }


def _proactive_llm():
    """主动模型: the model the proactive agent's background work runs on (idle time, between sessions). The model chosen for this role
    in Settings, at its own level (low unless Settings sets another); when none is chosen, the fast helper or the main model."""
    s = ui_settings.load(SETTINGS_FILE)
    entry = _role_entry("proactive_model_id")
    eff = s.get("proactive_effort")
    if entry is None and not eff:
        return _helper_llm()
    return _build_llm(entry=entry, effort=eff or "low", search=False)


def _subagent_llm():
    """The model and reasoning level the sub-agents run on: the model Settings chooses (or the main model), at the sub-agent level
    (medium unless Settings sets another; sub-tasks are shorter, so a lower level keeps them quick)."""
    eff = ui_settings.load(SETTINGS_FILE).get("subagent_effort") or "medium"
    entry = _role_entry("subagent_model_id")
    return _build_llm(entry=entry, effort=eff, search=True)


def _step_llm():
    """The model for the turn that follows a round of mechanical steps (Settings → step model). None when no model is chosen: the main
    model takes every turn."""
    entry = _role_entry("step_model_id")
    return _build_llm(entry=entry, effort=ui_settings.load(SETTINGS_FILE).get("step_effort") or "medium", search=False) if entry else None


def _planner_llm():
    """The model that drafts plans, when Settings chooses one (or a level for it); otherwise the main model."""
    eff = ui_settings.load(SETTINGS_FILE).get("planner_effort")
    entry = _role_entry("planner_model_id")
    if entry is None and not eff:
        return _llm()
    return _build_llm(entry=entry, effort=eff, search=False)


def _image_target():
    """(base URL, key, model) of the image model when Settings sets one. ChatGPT models are not used for pictures here."""
    entry = _role_entry("image_model_id")
    if not entry or entry.get("source") == "Codex":
        return None
    creds = providers.credentials(entry["provider"])
    if creds is None:
        return None
    base, key = creds
    return base, key, entry["model"]


def _role_settings() -> dict:
    """Settings the agent loop reads on each task: the sub-agent level, how many sub-agents run at once, and the memory switches.
    Defaults apply when a value is unset."""
    s = ui_settings.load(SETTINGS_FILE)
    out = {"subagent_effort": s.get("subagent_effort") or None, "step_effort": s.get("step_effort") or None}
    out.update({k: s.get(k, v) for k, v in ui_settings.DEFAULTS.items()})
    return out


manager.subagent_llm = _subagent_llm
manager.step_llm = _step_llm
inventory.skills_source = lambda: skills.list()  # the inventory counts the skills the app holds
manager.image_target = _image_target
manager.role_settings = _role_settings
manager.write_llm_factory = lambda: _build_llm(effort="medium" if _effort() in ("high", "xhigh") else _effort()) if (_active_entry() or {}).get("source") == "Codex" else None
manager.fast_llm_factory = lambda: _build_llm(effort="medium") if (_active_entry() or {}).get("source") == "Codex" else None
manager.result_llm_factory = _checker_llm  # the result check (runner) uses its own checker model, set in Settings


def _fallback_models(model_id: str) -> list[str]:
    """T20: the models a task may fall back to when this one is unavailable: same provider, same cost tier (see models.same_tier)."""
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
resolver = RefResolver(ROOT / "ui_data" / "refs_cache.json")
STOPS = ["</execute>", "</solution>"]


def _effort() -> str:
    return ui_settings.load(SETTINGS_FILE).get("reasoning_effort", DEFAULT_EFFORT)


def _active_entry() -> dict | None:
    """The model in use: the entry the settings point at (two providers can offer the same model name)."""
    cfg = _config()
    mid = ui_settings.load(SETTINGS_FILE).get("model_id")
    entry = models.get(mid) if mid else None
    return entry or models.find(cfg.source, cfg.llm)


def _is_openrouter(entry: dict | None) -> bool:
    p = providers.get(entry["provider"]) if entry and entry.get("source") == "Custom" else None
    return bool(p and "openrouter.ai" in p["base_url"])


def _profile_of(entry: dict | None) -> dict | None:
    """The documented thinking-level controls of this model's provider (None when it publishes none we know of)."""
    p = providers.get(entry["provider"]) if entry and entry.get("source") == "Custom" else None
    return provider_profiles.for_base_url(p["base_url"]) if p else None


def _model_effort(entry: dict | None, info: dict | None = None) -> tuple[list[str], str | None]:
    """(efforts this model accepts, the one in use). ChatGPT: the global setting. OpenRouter models: what OpenRouter
    says they support. Other providers publish no such list, so there is nothing we could honestly offer."""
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
    """The chat model for a model entry (default: the one in use), talking to that entry's own provider."""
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
            llm.extra_body = {"reasoning": {"effort": eff}}  # OpenRouter's unified reasoning control
        else:
            llm.extra_body = provider_profiles.request_body(base_url, eff)  # the provider's own documented parameters
    return llm_guard.StopGuardLLM(llm, model=model, effort=eff)


def _warm() -> None:
    if setup_problem() is not None:
        return  # no usable model yet: do not try to build one; the page shows the setup message
    try:
        manager.agent()
    except Exception:
        pass  # the error is kept in manager.agent_error and shown by /api/health


def _config():
    from biomni.config import default_config

    return default_config


ui_settings.apply(_config(), ui_settings.load(SETTINGS_FILE))


def _count_history() -> None:
    try:
        from biomni_ui.store import capabilities

        capabilities.backfill()
    except Exception as e:  # noqa: BLE001 - the record is an aid
        print(f"capability history skipped: {type(e).__name__}: {e}")


@asynccontextmanager
async def lifespan(_app):
    # Start background loops & warm pool now (deferred from import time for fast cold boot & clean tests).
    _start_background_services()
    # Build the agent in the background so the first task does not pay the start-up cost.
    catalog.warm()
    if not os.environ.get("BIOMNI_UI_WORKER"):
        manager.share_memory(ROOT / "ui_data" / "conversation_memory")  # any free worker can carry a conversation on
    from biomni_ui.papers import papers as _papers_boot

    _papers_boot.AUTO_DISABLED = False  # a paper saved now gets its full text looked for in the background (the switch in the paper settings decides)
    environment.start()  # what this machine can run, measured in the background
    threading.Thread(target=_warm, daemon=True, name="warm-up").start()
    threading.Thread(target=_count_history, daemon=True, name="capability-history").start()  # once: the track record of what the agent used before it was kept
    workers = int(os.getenv("BIOMNI_UI_WORKERS", "0") or 0)  # M1: elastic on-demand default (0 pre-spawned; saves up to ~5 GB idle RAM)
    if workers > 0 and not os.environ.get("BIOMNI_UI_WORKER"):
        manager.start_workers(workers, ROOT)
    threading.Thread(target=schedules.loop, args=(schedule_store, _start_scheduled, lambda: manager.agent_ready, schedule_stop), daemon=True, name="scheduler").start()
    threading.Thread(target=retention.loop, args=(store, lambda: prefs_store.load()["prefs"].get("history_keep", "forever"), retention_stop),
                     daemon=True, name="retention").start()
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
        _run_styles.start(schedule_stop)  # loop mode: the runs that are due, in the conversations they belong to
        _jobs_mod.START, _jobs_mod.RUNNING = _start_in_conversation, lambda conversation_id: manager.running_in(conversation_id)
        _jobs_mod.start_clock(schedule_stop)  # background jobs: one that ended with nobody reading it starts a follow-up task with its result
        if not os.environ.get("BIOMNI_UI_NO_BACKGROUND"):
            _follow.resume_interrupted(_follow.recently_interrupted())  # the proactive agent's tasks that a restart cut short are carried on
    yield
    schedule_stop.set()
    retention_stop.set()
    manager.stop_workers()


from biomni_ui.routes import mcp_store as mcp_store_routes  # noqa: E402
from biomni_ui.routes import assistant as assistant_routes  # noqa: E402
from biomni_ui.routes import inbox as inbox_routes  # noqa: E402
from biomni_ui.routes import system_v2 as system_v2_routes  # noqa: E402
from biomni_ui.routes import knowledge_v2 as knowledge_v2_routes  # noqa: E402
from biomni_ui.routes import proactive_v2 as proactive_v2_routes  # noqa: E402
from biomni_ui.routes import science_v2 as science_v2_routes  # noqa: E402
app = FastAPI(title="Micro-Planet Bioscience API", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origin_regex=WEB_ORIGIN_REGEX, allow_methods=["*"], allow_headers=["*"])

_REMOTE = {"state": remote.load_state()}  # the saved switch and token; the endpoints below keep it current
logging.getLogger("uvicorn.access").addFilter(remote.RedactTokenFilter())  # the access log never keeps a token from an address


@app.middleware("http")
async def remote_access_gate(request: Request, call_next):
    """Requests from this computer pass. Requests from another device need remote access on and the access token (core/remote.py)."""
    if request.method == "OPTIONS":
        return await call_next(request)
    st = _REMOTE["state"]
    client = request.client.host if request.client else None
    if not remote.authorized(client, request.headers, request.query_params, st["enabled"], st["token"]):
        # The refusal must carry the CORS header too, or the browser reports a network error instead of the 401 the page reacts to.
        origin = request.headers.get("origin")
        cors = {"Access-Control-Allow-Origin": origin} if origin else {}
        return JSONResponse({"detail": "Remote access needs the access token."}, status_code=401, headers=cors)
    return await call_next(request)


TOGGLEABLE_TOOLS = ("web_search", "delegate_task", "propose_memory", "ask_user")  # the tools a project can switch off for its tasks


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


class Rename(BaseModel):
    title: str = Field(min_length=1, max_length=80)


@app.get("/api/doctor")
def doctor_report():
    """What stops Biomni from working, with a fix for each problem (see core/doctor.py). Cheap: no model call, no R run."""
    from biomni_ui.core import doctor, secrets_store

    return doctor.run(
        setup_problem=setup_problem(),
        agent_error=manager.agent_error,
        agent_ready=manager.agent_ready,
        data_dir=ROOT / "ui_data",
        dpapi_ok=secrets_store._dpapi_available(),
        python_probe=environment.probe_python,
        r_probe=environment.cached_r,
        literature_probe=doctor.probe_literature,
    )


@app.get("/api/remote")
def remote_status():
    """Remote access: the switch, whether a restart is pending, the masked token and this computer's network addresses."""
    return remote.public_view(_REMOTE["state"], listening_on=HOST)


@app.post("/api/remote")
def remote_set(request: Request, body: dict = Body(...)):
    """Turn remote access on or off. Only this computer may change it. Turning it on creates the token (shown once, here)."""
    client = request.client.host if request.client else None
    if not remote.is_local(client):
        raise HTTPException(status_code=403, detail="Only this computer can change remote access.")
    st = dict(_REMOTE["state"])
    st["enabled"] = bool(body.get("enabled"))
    created = None
    if st["enabled"] and not st["token"]:
        created = st["token"] = remote.new_token()
    remote.save_state(st)
    _REMOTE["state"] = st
    view = remote.public_view(st, listening_on=HOST)
    return {**view, "token": created}


@app.post("/api/remote/token")
def remote_rotate(request: Request):
    """A new access token. The old one stops working at once. Shown once, here."""
    client = request.client.host if request.client else None
    if not remote.is_local(client):
        raise HTTPException(status_code=403, detail="Only this computer can change the access token.")
    st = dict(_REMOTE["state"])
    st["token"] = remote.new_token()
    remote.save_state(st)
    _REMOTE["state"] = st
    return {**remote.public_view(st, listening_on=HOST), "token": st["token"]}


@app.get("/api/network")
def network_settings():
    """The proxy settings this process sees, with credentials hidden (core/network.py). Read-only."""
    import os

    from biomni_ui.core import network

    return network.proxy_report(os.environ)


@app.get("/api/storage")
def storage_usage():
    """How much disk the data folder uses, by group (core/storage.py). Measures only; nothing is deleted here."""
    from biomni_ui.core import storage
    from biomni_ui.store import libraries as _libs

    out = storage.usage(ROOT / "ui_data")
    try:  # where files go: shown so a path is never a guess
        paths = [{"key": "workspace", "label": "Workspace", "path": str(workdir.results_base().parent)},
                 {"key": "results", "label": "Task results (one folder per session)", "path": str(workdir.results_base())},
                 {"key": "data", "label": "App data (database and settings)", "path": str(ROOT / "ui_data")}]
        for c in _libs.categories():
            target = _libs.import_target(c["id"], create=False)
            paths.append({"key": f"library:{c['id']}", "label": c["name"], "path": str(target["path"]) if target else str(_libs.default_import_path(c["id"]))})
        out["paths"] = paths
    except Exception:  # noqa: BLE001 - the paths are an extra
        out["paths"] = []
    return out


@app.get("/api/logs")
def log_files():
    """The server's log files in the data folder, newest first (core/logs.py)."""
    from biomni_ui.core import logs

    return {"logs": logs.list_logs(ROOT / "ui_data")}


@app.get("/api/logs/{name}")
def log_tail(name: str, lines: int = 200):
    from biomni_ui.core import logs

    try:
        return logs.tail(ROOT / "ui_data", name, lines)
    except logs.UnknownLog:
        raise HTTPException(status_code=404, detail="No such log file.")


BOOT_ID = str(int(time.time()))  # changes with every start of the backend: the page opens on its home after a start, and only restores the last view on a reload


@app.get("/api/health")
def health():
    from biomni.config import default_config

    return {
        "ok": True,
        "boot": BOOT_ID,
        "version": _versioning.app_version(),
        "api": _versioning.API,
        # S5-2: "schema" is the database migration number (the one place that defines it: db_migrations.LATEST);
        # "data_schema" is the shape of the files in ui_data (versioning.SCHEMA). They were one number before and disagreed.
        "schema": _db_migrations.LATEST,
        "data_schema": _versioning.SCHEMA,
        "setup": setup_problem(),
        "agent_ready": manager.agent_ready,
        "agent_error": manager.agent_error,
        "busy": manager.busy,
        "source": default_config.source,
        "model": default_config.llm,
        "tool_retriever": default_config.use_tool_retriever,
        "commercial_mode": default_config.commercial_mode,
        "r_available": _r_available(),  # whether the `r` tool can run (Rscript found), for the Runtime page
    }


def _r_available() -> bool:
    try:
        from biomni_ui.tools import pykernel

        return pykernel.r_available()
    except Exception:
        return False


class SkillIn(BaseModel):
    id: str | None = None
    title: str = ""
    description: str = ""
    category: str = ""
    when_to_use: str = ""
    avoid: str = ""
    uses: str = ""
    chain: str = ""
    body: str = ""


class SettingsIn(BaseModel):
    source: str | None = None
    model: str | None = None
    use_tool_retriever: bool | None = None
    commercial_mode: bool | None = None


class Toggle(BaseModel):
    enabled: bool


def _resync_skills() -> None:
    if manager.agent_ready:
        skills.sync_agent(manager.agent())
    for slot in manager._procs:
        slot.command("sync_skills")


def _custom_ready() -> bool:
    """At least one provider can be used."""
    return providers.any_ready()


PLACEHOLDER_MARKERS = ("your_", "your-", "<", "xxx", "_here")


def _real_key(value: str | None) -> bool:
    """A key counts only when it is set and is not a template placeholder such as your_anthropic_api_key_here."""
    v = (value or "").strip()
    return bool(v) and not any(m in v.lower() for m in PLACEHOLDER_MARKERS)


def setup_problem() -> str | None:
    """Why no model can answer yet, in English for the page; None when a model is ready."""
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


def _models_view() -> dict:
    cfg = _config()
    active = _active_entry()
    names = {p["id"]: p["name"] for p in providers.list()}
    rows = []
    for m in models.list():
        orouter = _is_openrouter(m)
        info = catalog.peek(m["model"]) if orouter else None
        options, current = _model_effort(m, info)
        rows.append({
            **m,
            "provider_name": names.get(m["provider"], m["provider"]) if m["source"] == "Custom" else "ChatGPT",
            "provider_ready": m["source"] == "Codex" or providers.ready(m["provider"]),
            "effort_options": options,
            "effort": current,
            # None = not checked (only OpenRouter publishes a list we can check against); False = no longer there
            "available": (None if not catalog.peek_ready() else info is not None) if orouter else None,
            "price": {"prompt": info["prompt_per_m"], "completion": info["completion_per_m"], "context": info["context"]} if info else None,
        })
    active_row = next((r for r in rows if active and r["id"] == active["id"]), None)
    return {
        "models": rows,
        "removed": len(models.removed()),
        "active": {
            "id": active["id"] if active else None,
            "source": cfg.source,
            "model": cfg.llm,
            "reasoning_effort": (active_row or {}).get("effort") or _effort(),
            "effort_options": (active_row or {}).get("effort_options", []),
        },
        "custom_ready": _custom_ready(),
        "efforts": effort_levels.offered(list(EFFORTS)),
        "providers": providers.list(),
        "roles": _model_roles(),
    }


def _model_roles() -> dict:
    """Which model does each helper role (None means the main model), the reasoning level for the planner, sub-agents and reviewer,
    how many sub-agents run at once, and the memory switches."""
    saved = ui_settings.load(SETTINGS_FILE)
    out: dict = {k: saved.get(k) or None for k in (*ui_settings.ROLE_KEYS, *ui_settings.ROLE_EFFORT_KEYS)}
    out.update({k: saved.get(k, v) for k, v in ui_settings.DEFAULTS.items()})
    return out


class RolesIn(BaseModel):
    """Only the fields sent are changed; a field sent as null clears a model or level back to the main model's."""
    planner_model_id: str | None = Field(default=None, max_length=120)
    subagent_model_id: str | None = Field(default=None, max_length=120)
    reviewer_model_id: str | None = Field(default=None, max_length=120)
    image_model_id: str | None = Field(default=None, max_length=120)
    planner_effort: str | None = Field(default=None, max_length=20)
    subagent_effort: str | None = Field(default=None, max_length=20)
    reviewer_effort: str | None = Field(default=None, max_length=20)
    checker_model_id: str | None = Field(default=None, max_length=120)
    checker_effort: str | None = Field(default=None, max_length=20)
    details_model_id: str | None = Field(default=None, max_length=120)  # 会话详情: the session summary
    prompt_model_id: str | None = Field(default=None, max_length=120)  # 提示词优化: the prompt rewrite
    details_effort: str | None = Field(default=None, max_length=20)
    prompt_effort: str | None = Field(default=None, max_length=20)
    proactive_model_id: str | None = Field(default=None, max_length=120)  # 主动模型: the background work of the proactive agent
    proactive_effort: str | None = Field(default=None, max_length=20)
    step_model_id: str | None = Field(default=None, max_length=120)  # 机械步骤模型: the turn after mechanical browser or Office steps
    step_effort: str | None = Field(default=None, max_length=20)
    subagent_max: int | None = None
    memory_recall_chars: int | None = None
    memory_auto: bool | None = None
    result_check: bool | None = None
    browser_control: bool | None = None
    computer_control: bool | None = None
    library_access: bool | None = None


@app.put("/api/model-roles")
def set_model_roles(body: RolesIn):
    try:
        changes = ui_settings.validate_roles(body.model_dump(exclude_unset=True), {m["id"] for m in models.list()}, set(effort_levels.ORDER))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    ui_settings.save(SETTINGS_FILE, ui_settings.load(SETTINGS_FILE), changes)
    return _models_view()


def _settings_view() -> dict:
    cfg = _config()
    return {
        "values": {
            "source": cfg.source,
            "model": cfg.llm,
            "use_tool_retriever": cfg.use_tool_retriever,
            "commercial_mode": cfg.commercial_mode,
            "reasoning_effort": _effort(),
        },
        "sources": ui_settings.SOURCES,
        "custom_ready": _custom_ready(),
    }


@app.get("/api/settings")
def get_settings():
    return _settings_view()


@app.put("/api/settings")
def put_settings(body: SettingsIn):
    """Retriever / commercial-mode changes rebuild the agent; model changes use /api/active (instant)."""
    if manager.busy:
        raise HTTPException(status_code=409, detail="A task is already running. Wait for it to finish or stop it.")
    cfg = _config()
    changes = {k: v for k, v in body.model_dump(exclude_none=True).items() if k in ("use_tool_retriever", "commercial_mode")}
    try:
        clean = ui_settings.validate(changes, custom_ready=_custom_ready())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    rebuild = any(getattr(cfg, k) != v for k, v in clean.items())
    ui_settings.save(SETTINGS_FILE, ui_settings.load(SETTINGS_FILE), clean)
    ui_settings.apply(cfg, clean)
    if rebuild:
        manager.reset_agent()  # these two are read when the agent is built
        threading.Thread(target=_warm, daemon=True, name="warm-up").start()
    return _settings_view()


class ActiveIn(BaseModel):
    id: str | None = None
    reasoning_effort: str | None = None
    confirm_paid: bool = False  # the user explicitly accepted that this model is billed per use


class ModelIn(BaseModel):
    model: str
    label: str = ""
    note: str = ""
    provider: str = "openrouter"


@app.get("/api/models")
def list_models():
    return _models_view()


def _provider_problem(entry: dict) -> str | None:
    """Why a model cannot be used right now (None: fine)."""
    if entry["source"] != "Custom" or providers.ready(entry["provider"]):
        return None
    p = providers.get(entry["provider"])
    return f"The provider “{p['name'] if p else entry['provider']}” has no usable API key yet. Add one under Settings → Models."


@app.put("/api/active")
def set_active(body: ActiveIn):
    """Switch the live model (and/or its reasoning effort) without rebuilding the agent. A task that is running keeps the model and effort it
    started with (it reads them once, when it starts); a task started after this uses the new choice. So this never waits for a task."""
    cfg = _config()
    target = models.get(body.id) if body.id else _active_entry()
    if body.id:
        if target is None:
            raise HTTPException(status_code=404, detail="This model does not exist")
        problem = _provider_problem(target)
        if problem:
            raise HTTPException(status_code=400, detail=problem)
        if target["cost"] == "paid" and not body.confirm_paid:
            raise HTTPException(status_code=409, detail=f"“{target['label']}” is a paid model billed per use. Confirm before you use it.")
        if _is_openrouter(target) and catalog.available() and catalog.get(target["model"]) is None:
            raise HTTPException(status_code=400, detail=f"“{target['label']}” is no longer listed on OpenRouter (it may have been retired), so it cannot be used. You can delete it.")
    changes: dict = {}
    if body.id and target:
        changes.update(source=target["source"], model=target["model"], model_id=target["id"])
    effort_for_build = None
    if body.reasoning_effort is not None:
        if target is None:
            raise HTTPException(status_code=400, detail="No model here can adjust reasoning effort")
        effort_for_build = _validated_effort(target, body.reasoning_effort, changes)
    if not changes and effort_for_build is None:
        return _models_view()
    try:
        new_llm = _build_llm(entry=target, effort=effort_for_build, search=True)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"This model cannot be used: {type(e).__name__}: {e}") from e
    if changes:
        ui_settings.save(SETTINGS_FILE, ui_settings.load(SETTINGS_FILE), changes)
        ui_settings.apply(cfg, {k: v for k, v in changes.items() if k in ("source", "model")})
    if manager.agent_ready:
        manager.agent().llm = new_llm  # the agent reads self.llm on every call
    return _models_view()


def _validated_effort(entry: dict, wanted: str, changes: dict | None = None) -> str:
    """Check `wanted` against what this model supports and remember it. For ChatGPT the global setting is changed."""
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


class EffortIn(BaseModel):
    effort: str


@app.put("/api/models/{model_id}/effort")
def set_model_effort(model_id: str, body: EffortIn):
    """Set one model's reasoning effort. It never switches the model, so it can never start a paid one by accident. A running task keeps the
    effort it started with; the next task uses this one."""
    entry = models.get(model_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="This model does not exist")
    effort = _validated_effort(entry, body.effort)
    active = _active_entry()
    if active and active["id"] == entry["id"] and manager.agent_ready:
        manager.agent().llm = _build_llm(entry=entry, effort=effort, search=True)  # the very next model call uses it
    return _models_view()


@app.get("/api/catalog")
def model_catalog(q: str = Query("", max_length=80), free: bool = False, limit: int = Query(30, ge=1, le=100)):
    """Models that really exist on OpenRouter right now (searchable), with price, context size and supported efforts."""
    rows = catalog.search(q, free_only=free, limit=limit)
    if rows is None:
        return {"available": False, "results": [], "have": []}
    return {"available": True, "results": rows, "have": [m["model"] for m in models.list()]}


# ---- providers (any OpenAI-compatible endpoint) -----------------------------------------------------------------
_provider_models: dict[str, tuple[float, list[str]]] = {}


def _ids_of(provider_id: str, refresh: bool = False) -> list[str]:
    """The model ids a provider lists, cached for five minutes. Raises RuntimeError with a readable reason."""
    import time

    hit = _provider_models.get(provider_id)
    if hit and not refresh and time.time() - hit[0] < 300:
        return hit[1]
    p = providers.get(provider_id)
    creds = providers.credentials(provider_id)
    if p is None or creds is None:
        raise RuntimeError("This provider has no usable API key yet")
    ids = [i for i in ui_providers.fetch_model_ids(creds[0], creds[1] if not p["local"] else None) if not ui_catalog.GPT_RE.search(i)]
    _provider_models[provider_id] = (time.time(), ids)
    return ids


class ProviderIn(BaseModel):
    name: str = Field(default="", max_length=40)
    base_url: str = Field(default="", max_length=300)
    api_key: str = Field(default="", max_length=500)
    preset: str | None = None


@app.get("/api/providers")
def list_providers():
    return {"providers": providers.list(), "presets": ui_providers.PRESETS}


@app.get("/api/call-counts")
def get_call_counts(kind: str = "tool", limit: int = 20):
    """How often the common ways were used: kind = tool | skill | func (counts only). (/api/usage is the model-usage page's endpoint.)"""
    from biomni_ui.core import usage

    if kind not in ("tool", "skill", "func"):
        raise HTTPException(status_code=400, detail="kind must be tool, skill or func")
    return {"kind": kind, "items": usage.store().top(kind, max(1, min(limit, 100)))}


@app.post("/api/providers")
def add_provider(body: ProviderIn):
    try:
        return providers.add(body.name, body.base_url, body.api_key, body.preset)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.patch("/api/providers/{provider_id}")
def update_provider(provider_id: str, body: ProviderIn):
    if provider_id == ui_providers.BUILTIN_ID:
        raise HTTPException(status_code=403, detail="This provider comes from .env. To change it, edit the .env file directly.")
    try:
        out = providers.update(provider_id, name=body.name or None, base_url=body.base_url or None, api_key=body.api_key)
    except KeyError:
        raise HTTPException(status_code=404, detail="This provider does not exist") from None
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    _provider_models.pop(provider_id, None)
    return out


@app.delete("/api/providers/{provider_id}")
def delete_provider(provider_id: str):
    if provider_id == ui_providers.BUILTIN_ID:
        raise HTTPException(status_code=403, detail="This provider comes from .env and cannot be deleted here.")
    active = _active_entry()
    if active and active.get("provider") == provider_id:
        raise HTTPException(status_code=409, detail="A model from this provider is in use. Switch to another model first.")
    if not providers.delete(provider_id):
        raise HTTPException(status_code=404, detail="This provider does not exist")
    removed = models.delete_provider_models(provider_id)
    _provider_models.pop(provider_id, None)
    return {"ok": True, "models_removed": removed, **_models_view()}


class ConsentIn(BaseModel):
    value: str  # "yes" or "no"


@app.post("/api/providers/{provider_id}/consent")
def set_provider_consent(provider_id: str, body: ConsentIn):
    """The answer to 'use the free models of this service?' (a keyless provider sends what is typed to a third party)."""
    if body.value not in ("yes", "no"):
        raise HTTPException(status_code=400, detail="The answer must be yes or no.")
    try:
        out = providers.set_consent(provider_id, body.value)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such provider.") from None
    manager.reset_agent()
    threading.Thread(target=_warm, daemon=True, name="warm-up").start()
    return out


@app.post("/api/providers/{provider_id}/test")
def test_provider(provider_id: str):
    """Ask the provider for its model list: proves the address is right and the key is accepted."""
    import time

    t0 = time.time()
    try:
        ids = _ids_of(provider_id, refresh=True)
        return {"ok": True, "count": len(ids), "seconds": round(time.time() - t0, 1)}
    except RuntimeError as e:
        return {"ok": False, "error": str(e), "seconds": round(time.time() - t0, 1)}


@app.get("/api/providers/{provider_id}/models")
def provider_models(provider_id: str, q: str = Query("", max_length=80), free: bool = False, limit: int = Query(40, ge=1, le=200)):
    """Models a provider really offers, to pick from when adding one. Same result shape for every provider."""
    p = providers.get(provider_id)
    if p is None:
        raise HTTPException(status_code=404, detail="This provider does not exist")
    have = [m["model"] for m in models.list() if m.get("provider") == provider_id]
    if _is_openrouter({"source": "Custom", "provider": provider_id}):
        rows = catalog.search(q, free_only=free, limit=limit)
        if rows is None:
            return {"available": False, "error": "Cannot reach OpenRouter, so the model list cannot be fetched.", "results": [], "have": have, "rich": True}
        return {"available": True, "results": rows, "have": have, "rich": True}
    try:
        ids = _ids_of(provider_id)
    except RuntimeError as e:
        return {"available": False, "error": str(e), "results": [], "have": have, "rich": False}
    words = q.lower().split()
    rows = [{"id": i, "name": i, "free": False, "prompt_per_m": None, "completion_per_m": None, "context": None, "efforts": [], "default_effort": None}
            for i in ids if all(w in i.lower() for w in words)]
    return {"available": True, "results": rows[:limit], "total": len(rows), "have": have, "rich": False}


@app.post("/api/models")
def add_model(body: ModelIn):
    name = body.model.strip()
    p = providers.get(body.provider)
    if p is None:
        raise HTTPException(status_code=404, detail="This provider does not exist")
    info = None
    if _is_openrouter({"source": "Custom", "provider": body.provider}):
        info = catalog.get(name)
        if catalog.available() and info is None:
            raise HTTPException(status_code=400, detail="This model is not on OpenRouter (the name may be wrong, or it has been retired). Search above for one that exists.")
    else:
        try:
            ids = _ids_of(body.provider)
        except RuntimeError as e:
            raise HTTPException(status_code=400, detail=f"Cannot confirm that this model exists: {e}") from e
        if name not in ids:
            raise HTTPException(status_code=400, detail=f"“{p['name']}” has no model named {name} in its list. Search for one that exists.")
    try:
        entry = models.add(name, body.label or (info or {}).get("name", ""), body.note, body.provider)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    full = models.get(entry["id"]) or entry
    return {"added": {**entry, "cost": full.get("cost", "paid")}, "verified": True, **_models_view()}


@app.delete("/api/models/{model_id}")
def delete_model(model_id: str):
    entry = models.get(model_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="This model does not exist")
    if entry["source"] == "Codex":
        raise HTTPException(status_code=403, detail="ChatGPT is the main model and cannot be deleted (if you do not want to see it, just do not use it)")
    active = _active_entry()
    if active and active["id"] == entry["id"]:
        raise HTTPException(status_code=409, detail="This model is in use. Switch to another model first.")
    models.delete(model_id)
    return _models_view()


@app.post("/api/models/restore")
def restore_models():
    """Bring back the built-in models that were deleted."""
    return {"restored": models.restore_defaults(), **_models_view()}


@app.post("/api/models/{model_id}/test")
def test_model(model_id: str, confirm_paid: bool = False):
    """One tiny call to check the model answers; does not change the live model."""
    import time

    entry = models.get(model_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="This model does not exist")
    problem = _provider_problem(entry)
    if problem:
        raise HTTPException(status_code=400, detail=problem)
    if entry["cost"] == "paid" and not confirm_paid:
        raise HTTPException(status_code=409, detail=f"“{entry['label']}” is a paid model. A test call is billed too, so confirm first.")
    t0 = time.time()
    try:
        reply = _build_llm(entry=entry).invoke([("human", "Reply with the single word: ok")])
        text = reply.content if isinstance(reply.content, str) else str(reply.content)
        return {"ok": True, "seconds": round(time.time() - t0, 1), "reply": text.strip()[:80]}
    except Exception as e:
        return {"ok": False, "seconds": round(time.time() - t0, 1), "error": f"{type(e).__name__}: {str(e)[:300]}"}


# ---- ChatGPT sign-in (device code), see chatgpt_api.py ------------------------------------------------------------
_login: dict = {"device": None, "error": None, "started": 0.0}
_login_lock = threading.Lock()


def _chatgpt_view() -> dict:
    with _login_lock:
        dev = _login["device"]
        pending = (
            {"user_code": dev["user_code"], "verification_url": dev["verification_url"]} if dev else None
        )
        return {"logged_in": _chatgpt_logged_in_fast(), "pending": pending, "error": _login["error"]}


def _login_worker(device: dict) -> None:
    try:
        chatgpt_api.poll_device_code(device)
        err = None
    except Exception as e:  # noqa: BLE001 - shown to the user as is
        err = str(e)
    with _login_lock:
        if _login["device"] is device:
            _login["device"], _login["error"] = None, err


@app.get("/api/chatgpt")
def chatgpt_status():
    return _chatgpt_view()


@app.post("/api/chatgpt/login")
def chatgpt_login():
    """Start the device-code sign-in; the user types the returned code at the returned address."""
    try:
        device = chatgpt_api.request_device_code()
    except chatgpt_api.ChatGPTAuthError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    with _login_lock:
        _login.update(device=device, error=None)
    threading.Thread(target=_login_worker, args=(device,), daemon=True, name="chatgpt-login").start()
    return _chatgpt_view()


@app.post("/api/chatgpt/logout")
def chatgpt_logout():
    chatgpt_api.logout()
    with _login_lock:
        _login.update(device=None, error=None)
    return _chatgpt_view()


@app.get("/api/skills")
def list_skills():
    return skills.list()


@app.get("/api/skills/{skill_id}")
def get_skill(skill_id: str):
    s = skills.get(skill_id)
    if s is None:
        raise HTTPException(status_code=404, detail="Skill not found")
    return s


def _save_skill(skill_id: str, body: SkillIn):
    try:
        s = skills.save(skill_id, {k: getattr(body, k) for k in FIELDS}, body.body)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    _resync_skills()
    return s


@app.post("/api/skills")
def create_skill(body: SkillIn):
    if not body.id:
        raise HTTPException(status_code=400, detail="A skill ID is required")
    if skills.get(body.id):
        raise HTTPException(status_code=409, detail="This ID already exists")
    return _save_skill(body.id, body)


@app.put("/api/skills/{skill_id}")
def update_skill(skill_id: str, body: SkillIn):
    existing = skills.get(skill_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Skill not found")
    if existing["source"] == "builtin":
        raise HTTPException(status_code=403, detail="Built-in skills cannot be edited. Copy one as your own skill, then edit the copy.")
    return _save_skill(skill_id, body)


@app.delete("/api/skills/{skill_id}")
def delete_skill(skill_id: str):
    existing = skills.get(skill_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Skill not found")
    if existing["source"] == "builtin":
        raise HTTPException(status_code=403, detail="Built-in skills cannot be deleted, only turned off.")
    skills.delete(skill_id)
    from biomni_ui.skills import github_skills

    github_skills.forget(skill_id)  # a deleted skill has no source left to check for updates
    _resync_skills()
    return {"ok": True}


@app.patch("/api/skills/{skill_id}")
def toggle_skill(skill_id: str, body: Toggle):
    if skills.get(skill_id) is None:
        raise HTTPException(status_code=404, detail="Skill not found")
    skills.set_enabled(skill_id, body.enabled)
    _resync_skills()
    return {"ok": True}


@app.get("/api/conversations")
def list_conversations():
    return store.list_conversations()


class PromptIn(BaseModel):
    text: str = Field(min_length=1, max_length=20000)


@app.post("/api/prompt/optimize")
def optimize_prompt_endpoint(body: PromptIn):
    """提示词优化: the question rewritten by the prompt-optimisation model (Settings → Models). Nothing is sent to the agent."""
    from biomni_ui.agent import assist

    try:
        return {"text": assist.optimize_prompt(_prompt_llm(), body.text)}
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"The prompt model did not answer: {type(e).__name__}: {str(e)[:160]}")


@app.post("/api/conversations/{conv_id}/details")
def session_details_endpoint(conv_id: str):
    """会话详情: a summary of the session, written by the session-details model from its questions and answers."""
    from biomni_ui.agent import assist

    conv = store.get_conversation(conv_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    parts = []
    for task in conv.get("tasks", []):
        answer = "".join(e.get("text", "") for e in task.get("events", []) if e.get("type") == "answer")
        parts.append(f"Question: {task.get('prompt', '')}\nAnswer: {answer[:4000]}")
    if not parts:
        return {"text": ""}
    try:
        return {"text": assist.session_details(_details_llm(), "\n\n".join(parts)[-30000:])}
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"The session-details model did not answer: {type(e).__name__}: {str(e)[:160]}")


@app.get("/api/conversations/{conv_id}")
def get_conversation(conv_id: str):
    conv = store.get_conversation(conv_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conv


@app.get("/api/conversations/{conv_id}/audit")
def export_conversation_audit(conv_id: str):
    """The whole conversation as one zip for audit and repeat (store/audit_export.py). Refused while a task is still running."""
    import re
    from urllib.parse import quote

    from biomni_ui.store import audit_export

    conv = store.get_conversation(conv_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if any(t.get("status") == "running" for t in conv.get("tasks") or []):
        raise HTTPException(status_code=409, detail="A task is still running. Export when it has finished.")
    data = audit_export.build(conv, manager.roots)
    title = re.sub(r"[\\/:*?\"<>|\s]+", "_", str(conv.get("title") or "conversation"))[:60] or "conversation"
    name = f"{title}-audit-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    return Response(content=data, media_type="application/zip", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


@app.patch("/api/conversations/{conv_id}")
def update_conversation(conv_id: str, body: ConversationPatch):
    """Rename it, move it to another project (the page calls this "Transfer"), or archive / restore it (nothing is deleted)."""
    if body.title is not None and not store.rename(conv_id, body.title):
        raise HTTPException(status_code=404, detail="Conversation not found")
    if body.project_id is not None and not store.set_project(conv_id, body.project_id):
        raise HTTPException(status_code=404, detail="Conversation or project not found")
    if body.archived is not None and not store.set_archived(conv_id, body.archived):
        raise HTTPException(status_code=404, detail="Conversation not found")
    if body.pinned is not None and not store.set_pinned(conv_id, body.pinned):
        raise HTTPException(status_code=404, detail="Conversation not found")
    if body.unread is not None and not store.set_unread(conv_id, body.unread):
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"ok": True}


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)


@app.get("/api/projects")
def list_projects():
    return store.list_projects()


@app.post("/api/projects")
def create_project(body: ProjectIn):
    try:
        return store.create_project(body.name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


class ProjectPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=40)
    archived: bool | None = None


@app.patch("/api/projects/{project_id}")
def rename_project(project_id: str, body: ProjectPatch):
    """Rename a project, or archive / restore it (nothing is deleted)."""
    if body.name is None and body.archived is None:
        raise HTTPException(status_code=400, detail="Nothing to change")
    if body.name is not None:
        wanted = " ".join(body.name.split())[:40]
        if any(p["name"] == wanted and p["id"] != project_id for p in store.list_projects()):
            raise HTTPException(status_code=400, detail="A project with this name already exists")
        if not store.rename_project(project_id, body.name):
            raise HTTPException(status_code=404, detail="Project not found, or it is the default project (it cannot be renamed)")
    if body.archived is not None and not store.set_project_archived(project_id, body.archived):
        raise HTTPException(status_code=404, detail="Project not found, or it is the default project (it cannot be archived)")
    return store.list_projects()


@app.get("/api/projects/{project_id}/export")
def export_project(project_id: str):
    """One zip of everything the project holds: its settings, memory notes and plan, every session (as in the session's audit export) and the files uploaded for it."""
    from starlette.background import BackgroundTask

    from biomni_ui.store import notes, plans, project_export

    project = next((p for p in store.list_projects() if p["id"] == project_id), None)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    settings = store.get_project_settings(project_id)
    uploads = [_upload_dir() / f for f in settings.get("files", [])]
    root = _upload_dir().resolve()
    path = project_export.write(
        project=project, settings=settings, notes=[n for n in notes.list_items() if n.get("project_id") == project_id], plan=plans.plan(project_id),
        conversation_ids=[c["id"] for c in store.list_conversations() if (c.get("project_id") or "quick") == project_id], load=store.get_conversation,
        roots=manager.roots, uploads=[u for u in uploads if u.is_file() and u.resolve().is_relative_to(root)])
    name = f"{project_export.safe_name(project['name'])}-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    return FileResponse(path, media_type="application/zip", filename=name, background=BackgroundTask(project_export.remove, path))


@app.get("/api/projects/{project_id}/summary")
def project_summary(project_id: str):
    """What the project holds, for the project page and the delete confirmation."""
    from biomni_ui.store import notes

    if project_id != "quick" and not any(p["id"] == project_id for p in store.list_projects()):
        raise HTTPException(status_code=404, detail="Project not found")
    settings = store.get_project_settings(project_id)
    counts = store.project_summary(project_id)
    return {
        **counts,
        "notes": notes.count_for_project(project_id),
        "files": len(settings.get("files", [])),
        "skills": settings.get("skills", []),
        "tools_off": settings.get("tools_off", []),
        "memory_on": settings.get("memory_on", True),
    }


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


def _plan_project(project_id: str) -> None:
    if project_id != "quick" and not any(p["id"] == project_id for p in store.list_projects()):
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


@app.get("/api/projects/{project_id}/plan")
def get_project_plan(project_id: str):
    """The project's period, goals, milestones, tasks, progress, acceptance and retrospective (store/plans.py)."""
    from biomni_ui.store import plans

    _plan_project(project_id)
    return plans.plan(project_id)


@app.put("/api/projects/{project_id}/plan")
def put_project_plan(project_id: str, body: PlanDatesIn):
    _plan_project(project_id)
    return _plan_answer(project_id, lambda plans: plans.set_dates(project_id, body.start_date, body.end_date))


@app.post("/api/projects/{project_id}/plan/items")
def add_project_plan_item(project_id: str, body: PlanItemIn):
    _plan_project(project_id)
    return _plan_answer(
        project_id,
        lambda plans: plans.add_item(project_id, body.kind, body.title, body.parent_id, body.detail, body.due, body.status, body.progress,
                                     body.start, body.after_id),
    )


@app.patch("/api/projects/{project_id}/plan/items/{item_id}")
def update_project_plan_item(project_id: str, item_id: str, body: PlanItemPatch):
    _plan_project(project_id)
    changes = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    return _plan_answer(project_id, lambda plans: plans.update_item(project_id, item_id, **changes))


@app.delete("/api/projects/{project_id}/plan/items/{item_id}")
def delete_project_plan_item(project_id: str, item_id: str):
    _plan_project(project_id)
    return _plan_answer(project_id, lambda plans: plans.delete_item(project_id, item_id))


@app.post("/api/projects/{project_id}/plan/accept")
def accept_project_plan(project_id: str, body: PlanAcceptIn):
    _plan_project(project_id)
    return _plan_answer(project_id, lambda plans: plans.accept(project_id, body.note))


@app.post("/api/projects/{project_id}/plan/reopen")
def reopen_project_plan(project_id: str):
    _plan_project(project_id)
    return _plan_answer(project_id, lambda plans: plans.reopen(project_id))


@app.post("/api/projects/{project_id}/plan/retros")
def add_project_retro(project_id: str, body: PlanRetroIn):
    _plan_project(project_id)
    return _plan_answer(project_id, lambda plans: plans.add_retro(project_id, body.kind, body.text))


@app.delete("/api/projects/{project_id}/plan/retros/{retro_id}")
def delete_project_retro(project_id: str, retro_id: str):
    _plan_project(project_id)
    return _plan_answer(project_id, lambda plans: plans.delete_retro(project_id, retro_id))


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


@app.get("/api/projects/{project_id}/world-model")
def get_project_world_model(project_id: str):
    from biomni_ui.store import world_model as wm

    return wm.load(project_id)


@app.put("/api/projects/{project_id}/world-model")
def put_project_world_model(project_id: str, body: WorldModelIn):
    from biomni_ui.store import world_model as wm

    data = body.model_dump()
    note = data.pop("note", "manual_update")
    return wm.save(project_id, data, note=note)


@app.post("/api/projects/{project_id}/world-model/apply")
def post_project_world_model_apply(project_id: str, body: WorldModelIn):
    from biomni_ui.store import world_model as wm

    data = body.model_dump()
    note = data.pop("note", "apply_delta")
    return wm.apply_delta(project_id, data, note=note)


@app.post("/api/projects/{project_id}/world-model/extract")
def post_project_world_model_extract(project_id: str, body: WorldModelExtractIn):
    from biomni_ui.store import world_model as wm

    text = body.text or ""
    question = body.question or ""
    files = list(body.files or [])
    task_id = body.task_id or ""

    if not text and body.conversation_id:
        conv = store.get_conversation(body.conversation_id)
        if conv:
            for turn in reversed(conv.get("tasks") or []):
                if turn.get("answer"):
                    text = str(turn.get("answer") or "")
                    question = question or str(turn.get("prompt") or "")
                    task_id = task_id or str(turn.get("id") or "")
                    break
    if not text:
        # Fallback to latest answered task in this project
        for conv in [c for c in store.list_conversations() if (c.get("project_id") or "quick") == project_id][:10]:
            full = store.get_conversation(conv["id"])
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


@app.post("/api/projects/{project_id}/world-model/rollback")
def post_project_world_model_rollback(project_id: str, body: WorldModelRollbackIn):
    from biomni_ui.store import world_model as wm

    try:
        return wm.rollback(project_id, target_version=body.version)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.delete("/api/projects/{project_id}")
def delete_project(project_id: str, mode: str = "keep"):
    """mode "keep" (the default) moves the project's sessions to the quick-task area; mode "cascade" deletes the sessions, their
    tasks, published records, the project's notes and its working folders as well."""
    import re as _re
    from biomni_ui.store import notes

    if mode not in ("keep", "cascade"):
        raise HTTPException(status_code=400, detail="mode must be keep or cascade")
    if mode == "keep":
        from biomni_ui.store import plans

        if not store.delete_project(project_id):
            raise HTTPException(status_code=404, detail="Project not found, or it is the default project (it cannot be deleted)")
        plans.delete_project(project_id)
        from biomni_ui.store import project_links

        project_links.forget_project(project_id)
        return store.list_projects()
    if project_id == "quick" or not any(p["id"] == project_id for p in store.list_projects()):
        raise HTTPException(status_code=404, detail="Project not found, or it is the default project (it cannot be deleted)")
    conv_ids = store.delete_project_cascade(project_id)
    notes.delete_project(project_id)
    from biomni_ui.store import plans

    plans.delete_project(project_id)
    from biomni_ui.store import project_links

    project_links.forget_project(project_id)
    base = workdir.results_base()
    for cid in conv_ids:
        folder = base / _re.sub(r"[^A-Za-z0-9_-]", "_", cid or "")
        if cid and folder.is_dir() and folder.parent == base:
            shutil.rmtree(folder, ignore_errors=True)
    return store.list_projects()


@app.get("/api/search")
def search_sessions(q: str = "", project: str | None = None):
    return {"results": store.search(q, project)}


# ---- versions, provenance and comments on result files ------------------------------------------

def _session_folder(cid: str) -> Path:
    if not cid or store.get_conversation(cid) is None:
        raise HTTPException(status_code=404, detail="No such session")
    return workdir.conversation_dir(cid)


def _in_session(folder: Path, path: str) -> str:
    """A result file's path as the version index keeps it: relative to the session folder (an absolute path inside it is accepted)."""
    p = Path(path)
    if not p.is_absolute():
        return p.as_posix()
    try:
        return p.resolve().relative_to(folder.resolve()).as_posix()
    except ValueError as e:
        raise HTTPException(status_code=400, detail="That file is not part of this session") from e


@app.get("/api/conversations/{cid}/files")
def versioned_files(cid: str):
    from biomni_ui.store import versions

    return {"files": list(versions.all_files(_session_folder(cid)).values())}


# ---- research films: made in the background, apart from the conversation (biomni_ui/film) ----


class FilmStart(BaseModel):
    variant: str = "adapted"  # "adapted" (this app's window and name, English or Chinese) or "standard" (the research-film package unchanged, English)
    language: str = "en"  # the language of the film: "en" (the default) or "zh" (Chinese)
    kind: str = "explain"  # "explain" (a screenplay) or "replay" (the real records of the session)
    voice: str = "auto"  # the Chinese voice: auto | edge | doubao | windows (English is always the film maker's own voice)


class VoiceSample(BaseModel):
    engine: str = "auto"
    language: str = "zh"


def _film_infer(system: str, user: str) -> str:
    return assist._ask(_llm(), system, user)


@app.post("/api/conversations/{cid}/film")
def film_start(cid: str, body: FilmStart):
    from biomni_ui.film import aipoch as film_aipoch
    from biomni_ui.film import jobs as film_jobs
    from biomni_ui.film import speech

    conv = store.get_conversation(cid)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    _llm()  # fail now (503) rather than inside the job when the model is not loaded
    try:
        return film_jobs.start(conv, body.kind, _film_infer, body.variant, body.language, body.voice if body.voice in speech.ENGINES else "auto")
    except film_aipoch.NotInstalled as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=409 if "already" in str(e) else 400, detail=str(e)) from e


@app.get("/api/film-component")
def film_component_status():
    """The film component (its libraries and the narration voice, which are downloaded on request): what is installed, how big it is, and the download in progress."""
    from biomni_ui.film import component

    return component.status()


@app.post("/api/film-component/install")
def film_component_install():
    """Starts downloading the film component in the background (it can be cancelled, and a later try goes on from what is already there)."""
    from biomni_ui.film import component

    try:
        return component.start_install()
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e


@app.delete("/api/film-component/install")
def film_component_cancel():
    from biomni_ui.film import component

    return {"cancelled": component.cancel_install()}


@app.delete("/api/film-component")
def film_component_remove():
    """Removes the downloaded film component (the film maker's libraries and the narration voice); the films already made stay."""
    from biomni_ui.film import component

    if not component.uninstall():
        raise HTTPException(status_code=409, detail="The film component is being installed; cancel that first.")
    return component.status()


@app.get("/api/conversations/{cid}/replay-file")
def replay_file(cid: str, lang: str = "", download: bool = False):
    """The step-by-step replay of the session as one HTML file that plays by itself (steps, a small player, the pictures; no film component, no model, no network). `lang` is en or zh;
    empty picks the language the session is written in."""
    from biomni_ui.film import replay_file as film_replay_file

    conv = store.get_conversation(cid)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if not any(t.get("events") for t in conv.get("tasks") or []):
        raise HTTPException(status_code=409, detail="This session has nothing to replay yet.")
    page = film_replay_file.build(conv, lang or None)
    safe = "".join(c for c in (conv.get("title") or "replay") if c not in '\\/:*?"<>|')[:60].strip() or "replay"
    headers = {"Content-Disposition": f"attachment; filename*=UTF-8''{__import__('urllib.parse').parse.quote(safe + ' (replay).html')}"} if download else {}
    return Response(content=page, media_type="text/html; charset=utf-8", headers=headers)


@app.get("/api/conversations/{cid}/films")
def film_list(cid: str):
    from biomni_ui.film import jobs as film_jobs

    return {"films": film_jobs.list_for(cid)}


@app.get("/api/films/voices")
def film_voices():
    from biomni_ui.film import speech

    return {"voices": speech.available()}  # the Chinese voices; English films are spoken by the film maker's own voice


@app.post("/api/films/voice-sample")
def film_voice_sample(body: VoiceSample):
    """A few seconds of a voice, to choose by ear. Returns the WAV; the voice that really spoke is in the X-Voice header."""
    from biomni_ui.film import speech

    if body.engine not in speech.ENGINES:
        raise HTTPException(status_code=400, detail="Unknown voice")
    out = ROOT / "ui_data" / "films" / "_samples" / f"{body.engine}-{body.language}.wav"
    try:
        info = speech.sample(body.engine, "zh", out)
    except Exception as e:  # noqa: BLE001 - the reason is shown next to the voice
        raise HTTPException(status_code=502, detail=str(e)[:200]) from e
    return FileResponse(out, media_type="audio/wav", headers={"X-Voice": info["engine"], "Cache-Control": "no-store"})


@app.get("/api/films/{job_id}")
def film_get(job_id: str):
    from biomni_ui.film import jobs as film_jobs

    job = film_jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Film not found")
    return job


@app.delete("/api/films/{job_id}")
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


@app.get("/api/films/{job_id}/{what}")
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


@app.get("/api/conversations/{cid}/versions")
def file_versions(cid: str, path: str):
    from biomni_ui.store import versions

    folder = _session_folder(cid)
    return {"versions": versions.versions_of(folder, _in_session(folder, path))}


@app.get("/api/conversations/{cid}/kernel-variables")
def kernel_variables(cid: str):
    """What the conversation's Python and R sessions hold now: {"python": [{name, type, size}], "r": [...], "r_available", "running"}. A session that is
    not running (never started, retired after 30 idle minutes, or restarted after a timeout) lists nothing; asking never starts one."""
    from biomni_ui.tools import pykernel

    _session_folder(cid)  # 404 for a conversation that does not exist
    out: dict[str, Any] = {"r_available": pykernel.r_available(), "running": {}}
    for lang in pykernel.LANGUAGES:
        out["running"][lang] = pykernel.POOL.peek(cid, lang) is not None
        out[lang] = pykernel.variables(cid, lang)
    return out


@app.get("/api/tasks/{task_id}/recipe")
def task_recipe(task_id: str):
    """P0-3: the settings and environment a task ran under, as they were when it started (never changed afterwards), the facts known at its
    end, and what differs from the settings in force now."""
    from biomni_ui.store import recipes

    row = store.get_task(task_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Task not found")
    kept = recipes.read(workdir.conversation_dir(row["conversation_id"]), task_id)
    if kept is None:
        raise HTTPException(status_code=404, detail="This task has no recipe (it ran before recipes were kept).")
    from biomni_ui.agent import action_rules
    from biomni_ui.core import network_policy

    now = {"model": {}, "permissions": {"action_tier": action_rules.current_tier(), "network": {"mode": network_policy.load()["mode"]}}, "environment": recipes.environment()}
    return {**kept, "differs_now": recipes.differences(kept["recipe"], now)}


@app.get("/api/conversations/{cid}/recipes")
def conversation_recipes(cid: str):
    from biomni_ui.store import recipes

    return {"recipes": recipes.listing(_session_folder(cid))}


@app.get("/api/conversations/{cid}/versions/verify")
def verify_versions(cid: str, fix: bool = False):
    """P0-2: each versioned file against the disk and its stored copy. With `fix=true`, a file that changed outside the app is kept as a new
    version first, so the history shows it."""
    from biomni_ui.store import versions

    folder = _session_folder(cid)
    synced = versions.sync(folder) if fix else []
    return {"files": versions.verify(folder), "synced": synced}


@app.post("/api/conversations/{cid}/versions/adopt")
def adopt_versions(cid: str):
    """Bring the result files of this conversation that have no history into the version list (nothing is moved or changed)."""
    from biomni_ui.store import versions

    return {"adopted": versions.adopt(_session_folder(cid))}


@app.post("/api/versions/adopt-all")
def adopt_all_versions():
    """The same for every conversation: how older conversations get a version history. Safe to run again."""
    from biomni_ui.store import versions, workdir as _workdir

    base = _workdir.results_base()
    folders = [d for d in base.iterdir() if d.is_dir()] if base.exists() else []
    result = versions.migrate_all(folders)
    return {"folders": len(folders), "adopted": result, "files": sum(len(v) for v in result.values() if not (v and str(v[0]).startswith("error:")))}


@app.get("/api/conversations/{cid}/version-file")
def version_file(cid: str, sha: str, name: str = "file", download: bool = False):
    from biomni_ui.store import versions

    blob = versions.blob_path(_session_folder(cid), sha)
    if blob is None:
        raise HTTPException(status_code=404, detail="No such version")
    return FileResponse(blob, filename=name if download else None)


class RestoreVersionIn(BaseModel):
    path: str = Field(min_length=1, max_length=500)
    version: int = Field(ge=1)


@app.post("/api/conversations/{cid}/versions/restore")
def restore_version(cid: str, body: RestoreVersionIn):
    from biomni_ui.store import versions

    folder = _session_folder(cid)
    rel = _in_session(folder, body.path)
    try:
        version = versions.restore(folder, rel, body.version)
    except LookupError as e:
        raise HTTPException(status_code=404, detail="No such version") from e
    return {"version": version, "versions": versions.versions_of(folder, rel)}


@app.get("/api/conversations/{cid}/provenance")
def file_provenance(cid: str, path: str, version: int):
    """How one version was made: the question and answer, code steps, tool-call log, environment and review of the task that wrote it."""
    from biomni_ui.store import versions

    folder = _session_folder(cid)
    path = _in_session(folder, path)
    rows = versions.versions_of(folder, path)
    found = next((v for v in rows if v["version"] == version), None)
    if found is None:
        raise HTTPException(status_code=404, detail="No such version")
    conv = store.get_conversation(cid) or {}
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


def receipts_mod_read(folder: Path) -> list[dict]:
    from biomni_ui.store import receipts

    return receipts.read_all(folder)


class AnnotationIn(BaseModel):
    path: str = Field(min_length=1, max_length=500)
    text: str = Field(min_length=1, max_length=1000)
    quote: str = Field(default="", max_length=500)


@app.get("/api/conversations/{cid}/annotations")
def list_annotations(cid: str):
    from biomni_ui.store import annotations

    return {"items": annotations.list_items(_session_folder(cid))}


@app.post("/api/conversations/{cid}/annotations")
def add_annotation(cid: str, body: AnnotationIn):
    from biomni_ui.store import annotations

    folder = _session_folder(cid)
    try:
        annotations.add(folder, body.path, body.text, body.quote, code=_producing_code(cid, body.path))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"items": annotations.list_items(folder)}


def _producing_code(cid: str, path: str) -> list[dict[str, str]]:
    """The code steps that wrote the latest version of a result file, from the same record the 'Details and versions' panel shows.
    Empty when the file has no version or its task is gone; a comment is then saved without code."""
    from biomni_ui.store import versions

    folder = _session_folder(cid)
    rel = _in_session(folder, path)
    rows = versions.versions_of(folder, rel)  # newest first
    if not rows:
        return []
    latest = rows[0]
    conv = store.get_conversation(cid) or {}
    task = next((t for t in conv.get("tasks", []) if t["id"] == latest.get("task_id")), None)
    if task is None:
        return []
    try:
        prov = versions.provenance(folder, rel, latest["version"], task, task.get("events", []) or [], [])
    except LookupError:
        return []
    return [{"title": c.get("title", ""), "language": c.get("language", ""), "code": c.get("code", "")} for c in prov["code"] if c.get("produced")]


@app.delete("/api/conversations/{cid}/annotations/{item_id}")
def delete_annotation(cid: str, item_id: str):
    from biomni_ui.store import annotations

    if not annotations.delete(_session_folder(cid), item_id):
        raise HTTPException(status_code=404, detail="No such comment")
    return {"items": annotations.list_items(_session_folder(cid))}


class NotesIn(BaseModel):
    text: str = Field(max_length=20000)


@app.get("/api/conversations/{conv_id}/notes")
def get_notes(conv_id: str):
    text = store.get_notes(conv_id)
    if text is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"text": text}


@app.put("/api/conversations/{conv_id}/notes")
def put_notes(conv_id: str, body: NotesIn):
    if not store.set_notes(conv_id, body.text):
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"ok": True}


# ---- published results: a self-contained HTML page of an answer, kept in ui_data/published -----------------------
PUBLISHED_DIR = ROOT / "ui_data" / "published"
# The page is the user's own saved answer; still, it is shown sandboxed with no scripts and no network requests.
PUBLISHED_CSP = "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data: https:"


class PublishIn(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    html: str = Field(min_length=1, max_length=2_000_000)
    task_id: str = ""


@app.get("/api/published")
def list_published():
    return store.list_published()


@app.post("/api/published")
def publish(body: PublishIn):
    import uuid

    pub_id = uuid.uuid4().hex[:12]
    PUBLISHED_DIR.mkdir(parents=True, exist_ok=True)
    (PUBLISHED_DIR / f"{pub_id}.html").write_text(body.html, encoding="utf-8")
    store.add_published(pub_id, body.title, body.task_id)
    return {"id": pub_id, "title": body.title}


@app.get("/api/published/{pub_id}/html")
def published_html(pub_id: str):
    if not pub_id.isalnum() or not (PUBLISHED_DIR / f"{pub_id}.html").exists():
        raise HTTPException(status_code=404, detail="This published result does not exist")
    return FileResponse(PUBLISHED_DIR / f"{pub_id}.html", media_type="text/html", headers={"Content-Security-Policy": PUBLISHED_CSP})


@app.delete("/api/published/{pub_id}")
def delete_published(pub_id: str):
    if not pub_id.isalnum() or not store.delete_published(pub_id):
        raise HTTPException(status_code=404, detail="This published result does not exist")
    try:
        (PUBLISHED_DIR / f"{pub_id}.html").unlink()
    except OSError:
        pass
    return {"ok": True}


@app.get("/api/usage")
def usage():
    return store.usage()


METRICS_DB = ROOT / "ui_data" / "biomni_ui.db"  # read-only source for /api/metrics (tests point it at a temporary database)


@app.get("/api/usage/tokens")
def usage_tokens(days: int = Query(30, ge=1, le=3650)):
    """Input, output and cached tokens of the model calls in the last `days` days, from the recorded task history (read-only)."""
    return ui_metrics.token_totals_db(METRICS_DB, time.time() - days * 86400)


class SiteIn(BaseModel):
    url: str = Field(min_length=1, max_length=600)
    title: str = Field(default="", max_length=200)
    note: str = Field(default="", max_length=1200)
    tags: str = Field(default="", max_length=200)
    kind: str = Field(default="", max_length=20)
    source_task: str = Field(default="", max_length=40)
    source_prompt: str = Field(default="", max_length=300)


class SitePatch(BaseModel):
    url: str | None = Field(default=None, max_length=600)
    title: str | None = Field(default=None, max_length=200)
    note: str | None = Field(default=None, max_length=1200)
    tags: str | None = Field(default=None, max_length=200)
    kind: str | None = Field(default=None, max_length=20)


@app.get("/api/sites")
def list_sites(q: str = "", kind: str = ""):
    """The directory of important websites with how much each is used, and the sites the agent keeps using that are not in it yet."""
    from biomni_ui.store import sites

    return {"sites": sites.listing(q, kind), "suggestions": sites.suggestions() if not q and not kind else [], "kinds": list(sites.KINDS)}


@app.post("/api/sites")
def add_site(body: SiteIn):
    from biomni_ui.store import sites

    try:
        return sites.add(body.url, body.title, body.note, body.tags, body.kind, body.source_task, body.source_prompt, added_by="user")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.put("/api/sites/{site_id}")
def update_site(site_id: str, body: SitePatch):
    from biomni_ui.store import sites

    try:
        found = sites.update(site_id, **body.model_dump())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if found is None:
        raise HTTPException(status_code=404, detail="No such site")
    return found


@app.delete("/api/sites/{site_id}")
def delete_site(site_id: str):
    from biomni_ui.store import sites, trash

    site = sites.get(site_id)
    if site is None or not sites.delete(site_id):
        raise HTTPException(status_code=404, detail="No such site")
    trash.put("site", site.get("title") or site["host"], site["url"], {k: site.get(k) for k in ("url", "title", "note", "tags", "kind", "source_task", "source_prompt", "added_by")})
    from biomni_ui.store import project_links

    project_links.forget("site", site_id)
    return {"ok": True}


@app.post("/api/sites/{site_id}/open")
def open_site(site_id: str):
    """The user opened a site from the directory: counted as a use of it."""
    from biomni_ui.store import capabilities as _use, kb as _kb, sites

    s = sites.get(site_id)
    if s is None:
        raise HTTPException(status_code=404, detail="No such site")
    _use.record_user_open(_kb.site_item(site_id))
    return {"url": s["url"]}


class LocalAppIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    path: str = Field(min_length=1, max_length=500)
    args: str = Field(default="", max_length=300)


class LocalAppMount(BaseModel):
    project_id: str = Field(default="quick", max_length=40)
    on: bool = True


class LocalAppCommand(BaseModel):
    text: str = Field(min_length=1, max_length=400)
    project_id: str = Field(default="quick", max_length=40)


@app.get("/api/local-apps")
def list_local_apps(project_id: str = "quick", scan: bool = False):
    """The apps on this computer, with whether each is mounted on the project. `scan` looks at the computer again first."""
    from biomni_ui.store import local_apps

    found = local_apps.refresh() if scan else None
    return {"apps": local_apps.listing(project_id), "scan": found, "supported": os.name == "nt"}


@app.post("/api/local-apps")
def add_local_app(body: LocalAppIn):
    from biomni_ui.store import local_apps

    try:
        return local_apps.add(body.name, body.path, body.args)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.delete("/api/local-apps/{app_id}")
def delete_local_app(app_id: str):
    from biomni_ui.store import local_apps

    if not local_apps.delete(app_id):
        raise HTTPException(status_code=404, detail="No such app")
    return {"ok": True}


@app.put("/api/local-apps/{app_id}/mount")
def mount_local_app(app_id: str, body: LocalAppMount):
    from biomni_ui.store import local_apps

    if not local_apps.mount(body.project_id, app_id, body.on):
        raise HTTPException(status_code=404, detail="No such app")
    return {"ok": True, "apps": local_apps.listing(body.project_id)}


@app.post("/api/local-apps/command")
def local_app_command(body: LocalAppCommand):
    """Carry out a command in words on the apps mounted on the project, for real: for example “打开酷我音乐放首周杰伦的歌”."""
    from biomni_ui.store import capabilities, local_apps

    result = local_apps.command(body.text, body.project_id)
    if result.get("app"):
        capabilities.record_call("user-" + time.strftime("%Y%m%d"), f"local_app:{result['app']}", {}, "" if result["ok"] else "Error", 0.0, failed=not result["ok"])
    return {**result, "apps": local_apps.listing(body.project_id)}


class FrameworkChoice(BaseModel):
    id: str = Field(min_length=1, max_length=20)


@app.get("/api/agent-frameworks")
def agent_frameworks(refresh: bool = False):
    """The engines that can run a task: the built-in Self-Bioscience Agent and the external frameworks, with whether each is installed here. `refresh` looks again."""
    from biomni_ui.agent import external_agents as ext

    from biomni_ui.store import capabilities

    stats = {r["name"]: {"runs": r["calls"], "failed": r["failed"], "avg_seconds": r["avg_seconds"], "rated_avg": r["rated_avg"], "rated_n": r["rated_n"], "last_used": r["last_used"]}
             for r in capabilities.rows(365) if r["kind"] == "framework"}
    return {"frameworks": [{**f, "stats": stats.get(f["id"])} for f in ext.detect(refresh=refresh)], "tier": ext.tier()}


@app.put("/api/agent-frameworks/selected")
def choose_agent_framework(body: FrameworkChoice):
    """Choose the engine for new tasks. An external framework must be installed; the choice is saved with the other preferences."""
    from biomni_ui.agent import external_agents as ext

    if body.id not in ext.BY_ID:
        raise HTTPException(status_code=400, detail="Unknown agent framework")
    row = next((r for r in ext.detect() if r["id"] == body.id), None)
    if row is None or not row["installed"]:
        raise HTTPException(status_code=400, detail=f"{ext.BY_ID[body.id]['name']} is not installed on this computer")
    prefs_store.save({"profile": {}, "prefs": {"agent_framework": body.id}})
    return {"selected": body.id, "frameworks": ext.detect()}


@app.get("/api/usage/files")
def file_usage_stats():
    """How much each paper, library file and Notion page has been used: read by the agent in a task, opened by the user. {item id: {agent, user, tasks, last_used, level 0-5}}.
    The id is the knowledge base's: paper:<id>, file:<library>:<path>, page:<id>."""
    from biomni_ui.store import capabilities

    return {"files": capabilities.file_usage(), "levels": list(capabilities.FILE_LEVELS)}


@app.get("/api/capabilities")
def capability_stats(days: int = Query(90, ge=1, le=3650), kind: str = Query("", max_length=20)):
    """The track record of the tools, skills, functions, connectors and apps the agent used in the last `days` days: calls, how often they worked, how fast, how the tasks that
    used them were rated and ended, and a 0 to 100 score. Best first. Read-only. Definitions: biomni_ui/store/capabilities.py."""
    from biomni_ui.store import capabilities

    rows = capabilities.rows(days)
    if kind:
        rows = [r for r in rows if r["kind"] == kind]
    kinds = sorted({r["kind"] for r in capabilities.rows(days)})
    return {"days": days, "kinds": kinds, "rows": rows, "min_calls": capabilities.MIN_CALLS, "advice": capabilities.advice()}


@app.get("/api/metrics")
def metrics_summary(days: int = Query(30, ge=1, le=3650)):
    """Speed, size and failure figures for the last `days` days, from the task history (read-only). Definitions: biomni_ui/metrics.py."""
    return ui_metrics.summarize_db(METRICS_DB, time.time() - days * 86400)


class PrefsIn(BaseModel):
    profile: dict = Field(default_factory=dict)
    prefs: dict = Field(default_factory=dict)


@app.get("/api/prefs")
def get_prefs():
    return {**prefs_store.load(), "areas": ui_prefs.AREAS}


@app.put("/api/prefs")
def put_prefs(body: PrefsIn):
    return {**prefs_store.save(body.model_dump()), "areas": ui_prefs.AREAS}


@app.get("/api/companion")
def get_companion():
    """Whether the floating ball is on the desktop; the page then leaves its own ball out (one ball, not two)."""
    from biomni_ui import companion

    from biomni_ui.core import profile as ui_profile

    return {"running": companion.is_running(), "mode": ui_profile.ball_mode(), "voice": companion.voice_on(), "hide_seq": companion.hide_seq()}


class BallVoiceIn(BaseModel):
    on: bool


@app.put("/api/companion/voice")
def put_companion_voice(body: BallVoiceIn):
    """The chat window says that a voice conversation is on (or over). It says so again every few seconds while it lasts. See companion.py."""
    from biomni_ui import companion

    companion.set_voice(body.on)
    return {"voice": companion.voice_on()}


@app.post("/api/companion/hide")
def post_companion_hide():
    """The chat window's button 'keep talking in the background': the desktop ball puts the window away without closing it."""
    from biomni_ui import companion

    return {"hide_seq": companion.request_hide()}


class BallIn(BaseModel):
    mode: str = Field(pattern="^(desktop|page|off)$")


@app.put("/api/ball")
def put_ball(body: BallIn):
    """Where the floating ball shows. One choice: the whole desktop, only this page, or off (off also stops the background jobs, as the old switch did)."""
    from biomni_ui import companion
    from biomni_ui.core import profile as ui_profile

    prefs_store.save({"profile": {}, "prefs": {"proactive": body.mode != "off", "ball_mode": body.mode}})
    if body.mode == "desktop":
        companion.ensure_running()
    return {"mode": ui_profile.ball_mode(), "running": companion.is_running()}


class OrbImageIn(BaseModel):
    png: str = Field(max_length=600_000)


@app.put("/api/orb-image")
def put_orb_image(body: OrbImageIn):
    """The picture of the floating ball as the page draws it. The ball on the desktop (companion.py) is a window of its own and shows this picture."""
    from biomni_ui import companion

    try:
        companion.save_orb_image(body.png)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True}


class JobIn(BaseModel):
    command: str
    title: str = ""
    conversation_id: str
    host_id: str = ""  # a remote host set up in the Compute panel; empty runs on this computer


class RemoteHostIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    host: str = Field(min_length=1, max_length=253)
    user: str = Field(min_length=1, max_length=64)
    port: int = Field(default=22, ge=1, le=65535)
    key_file: str = Field(default="", max_length=500)
    base_dir: str = Field(default="~", max_length=200)


@app.get("/api/jobs")
def list_jobs(conversation_id: str | None = None):
    from biomni_ui.automation import jobs  # background jobs: one shell command in a conversation's folder, behind the action rules

    return {"jobs": jobs.listing(conversation_id)}


@app.post("/api/jobs")
def start_job(body: JobIn):
    from biomni_ui.automation import jobs, remote

    folder = _session_folder(body.conversation_id)
    host = None
    if body.host_id:
        host = remote.get_host(body.host_id)
        if host is None:
            raise HTTPException(status_code=404, detail="No such remote host")
    try:
        return jobs.start(body.command, folder, title=body.title, conversation_id=body.conversation_id, host=host)
    except jobs.Refused as e:
        raise HTTPException(status_code=403, detail=str(e))
    except (ValueError, RuntimeError) as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/remote-hosts")
def list_remote_hosts():
    from biomni_ui.automation import remote

    return {"hosts": remote.list_hosts()}


@app.post("/api/remote-hosts")
def add_remote_host(body: RemoteHostIn):
    from biomni_ui.automation import remote

    try:
        remote.save_host(body.model_dump())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"hosts": remote.list_hosts()}


@app.delete("/api/remote-hosts/{host_id}")
def delete_remote_host(host_id: str):
    from biomni_ui.automation import remote

    if not remote.delete_host(host_id):
        raise HTTPException(status_code=404, detail="No such remote host")
    return {"hosts": remote.list_hosts()}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    from biomni_ui.automation import jobs

    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="No such job")
    return job


@app.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: str):
    from biomni_ui.automation import jobs

    job = jobs.cancel(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="No such job")
    return job


class SlurmJobIn(BaseModel):
    command: str
    conversation_id: str
    host_id: str
    title: str = ""
    name: str = "biomni"
    partition: str = ""
    time: str = ""
    cpus: int = 1
    mem: str = ""
    gpus: int = 0


def _slurm_call(fn, *args, **kwargs):
    """Run a Slurm operation and turn its errors into the right answers: refused by the action rules, a bad option, no such job, or the cluster."""
    from biomni_ui.automation import jobs, slurm

    try:
        return fn(*args, **kwargs)
    except jobs.Refused as e:
        raise HTTPException(status_code=403, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except slurm.SlurmError as e:
        raise HTTPException(status_code=502, detail=str(e))


@app.post("/api/slurm/jobs")
def submit_slurm_job(body: SlurmJobIn):
    """P2-5: hand a command to Slurm on a remote host and let go; follow it with /refresh, bring the results back with /fetch."""
    from biomni_ui.automation import remote, slurm

    host = remote.get_host(body.host_id)
    if host is None:
        raise HTTPException(status_code=404, detail="No such remote host")
    return _slurm_call(slurm.submit, host, body.command, _session_folder(body.conversation_id), body.title, body.conversation_id, name=body.name,
                       partition=body.partition, time_limit=body.time, cpus=body.cpus, mem=body.mem, gpus=body.gpus)


@app.post("/api/jobs/{job_id}/refresh")
def refresh_slurm_job(job_id: str, force: bool = False):
    from biomni_ui.automation import slurm

    return _slurm_call(slurm.refresh, job_id, force)


@app.get("/api/jobs/{job_id}/remote-log")
def slurm_job_log(job_id: str, lines: int = 200):
    from biomni_ui.automation import slurm

    return {"log": _slurm_call(slurm.tail_log, job_id, lines)}


@app.post("/api/jobs/{job_id}/fetch")
def fetch_slurm_results(job_id: str):
    from biomni_ui.automation import slurm

    return _slurm_call(slurm.fetch_results, job_id)


@app.get("/api/remote-hosts/{host_id}/slurm")
def probe_slurm_host(host_id: str):
    """Does the host have Slurm, and which partitions does it offer."""
    from biomni_ui.automation import remote, slurm

    host = remote.get_host(host_id)
    if host is None:
        raise HTTPException(status_code=404, detail="No such remote host")
    return slurm.probe(host)


class ConnectorIn(BaseModel):
    enabled: bool


@app.get("/api/connectors")
def get_connectors():
    from biomni_ui.store import connectors

    return {"connectors": connectors.listing()}


@app.put("/api/connectors/{group_id}")
def put_connector(group_id: str, body: ConnectorIn):
    from biomni_ui.store import connectors

    if not connectors.set_enabled(group_id, body.enabled):
        raise HTTPException(status_code=404, detail="No such database connector")
    return {"connectors": connectors.listing()}


class ConnectorAlwaysIn(BaseModel):
    allowed: bool


@app.put("/api/connectors/{group_id}/always")
def put_connector_always(group_id: str, body: ConnectorAlwaysIn):
    """Allow one database in every task, automatic ones included (a standing grant, the user's own choice in Settings)."""
    from biomni_ui.store import connectors

    if not connectors.set_always(group_id, body.allowed):
        raise HTTPException(status_code=404, detail="No such database connector")
    return {"connectors": connectors.listing()}


@app.get("/api/memory-notes")
def get_memory_notes(q: str = Query(default="", max_length=200), status: str = Query(default="", max_length=20)):
    """All notes, newest first; with q or status, only the matching ones."""
    from biomni_ui.store import notes

    if status and status not in notes.STATUSES:
        raise HTTPException(status_code=400, detail="status must be approved, proposed or archived")
    return {"items": notes.search(q, status or None)}


class MemoryNotePatch(BaseModel):
    text: str | None = Field(default=None, max_length=300)
    category: str | None = Field(default=None, max_length=40)
    project_id: str | None = Field(default=None, max_length=40)  # send null to make it apply to every project


@app.patch("/api/memory-notes/{item_id}")
def edit_memory_note(item_id: str, body: MemoryNotePatch):
    from biomni_ui.store import notes

    project_id = notes._UNSET
    if "project_id" in body.model_fields_set:
        project_id = body.project_id or None
        if project_id == "quick":
            project_id = None
        if project_id is not None and not any(p["id"] == project_id for p in store.list_projects()):
            raise HTTPException(status_code=400, detail="No such project")
    try:
        item = notes.update(item_id, text=body.text, category=body.category, project_id=project_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if item is None:
        raise HTTPException(status_code=404, detail="No such remembered item")
    return {"item": item, "items": notes.list_items()}


@app.delete("/api/memory-notes/{item_id}")
def delete_memory_note(item_id: str):
    from biomni_ui.store import notes

    if not notes.delete(item_id):
        raise HTTPException(status_code=404, detail="No such remembered item")
    return {"items": notes.list_items()}


class MemoryNoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=300)
    project_id: str | None = Field(default=None, max_length=40)  # None: every project
    category: str = Field(default="General", max_length=40)


@app.post("/api/memory-notes")
def add_memory_note(body: MemoryNoteIn):
    from biomni_ui.store import notes

    project_id = body.project_id or None
    if project_id == "quick":  # the quick-task area is not a project: its notes apply to every project
        project_id = None
    if project_id is not None and not any(p["id"] == project_id for p in store.list_projects()):
        raise HTTPException(status_code=400, detail="No such project")
    notes.add(body.text.strip(), project_id, category=body.category)
    return {"items": notes.list_items()}


@app.delete("/api/projects/{project_id}/memory")
def clear_project_memory(project_id: str):
    """Forget everything remembered for one project (notes for all projects are kept)."""
    from biomni_ui.store import notes

    return {"removed": notes.delete_project(project_id), "items": notes.list_items()}


@app.get("/api/projects/{project_id}/generated")
def project_generated_files(project_id: str):
    if project_id != "quick" and not any(p["id"] == project_id for p in store.list_projects()):
        raise HTTPException(status_code=404, detail="Project not found")
    return {"files": store.generated_files(project_id)}


@app.get("/api/projects/{project_id}/session-uploads")
def project_session_uploads(project_id: str):
    """The files and pictures uploaded in the sessions of a project (what each session's chat box received), each with its session: the project's files page lists them beside the
    files its tasks made."""
    if project_id != "quick" and not any(p["id"] == project_id for p in store.list_projects()):
        raise HTTPException(status_code=404, detail="Project not found")
    base = Path(_config().path) / "uploads"
    rows: list[dict] = []
    for c in store.list_conversations():
        pid = c.get("project_id") or "quick"
        if pid != project_id:
            continue
        try:
            folder = base / files.safe_scope(c["id"])
        except ValueError:
            continue
        if not folder.is_dir():
            continue
        for row in _upload_rows(folder, folder.name):
            rows.append({**row, "session_id": c["id"], "session_title": c.get("title") or ""})
    return {"files": sorted(rows, key=lambda x: -x.get("mtime", 0))}


@app.post("/api/memory-notes/{item_id}/approve")
def approve_memory_note(item_id: str):
    from biomni_ui.store import notes

    if not notes.approve(item_id):
        raise HTTPException(status_code=404, detail="No such remembered item")
    return {"items": notes.list_items()}


@app.get("/api/work-log")
def get_work_log(project_id: str = Query(default="", max_length=40), limit: int = Query(default=50, ge=1, le=200)):
    """What the tasks of a project (or of all projects) did, newest first: the project's own record of its work."""
    from biomni_ui.store import worklog

    return {"items": worklog.list_items(project_id or None, limit)}


@app.delete("/api/work-log")
def clear_work_log(project_id: str = Query(default="", max_length=40)):
    """Forget the work log of one project, or of all projects when no project is given."""
    from biomni_ui.store import worklog

    return {"removed": worklog.delete(project_id or None)}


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


@app.get("/api/projects/{project_id}/settings")
def get_project_settings(project_id: str):
    if project_id != "quick" and not any(p["id"] == project_id for p in store.list_projects()):
        raise HTTPException(status_code=404, detail="Project not found")
    return store.get_project_settings(project_id)


@app.put("/api/projects/{project_id}/settings")
def put_project_settings(project_id: str, body: ProjectSettingsIn):
    value = ui_prefs.clean_project_settings(body.model_dump())
    known = {s["id"] for s in skills.list()}
    value["skills"] = [x for x in value["skills"] if x in known]
    uploaded = {row["rel"] for row in list_uploads()}  # the project's files are upload paths relative to the uploads folder
    value["files"] = [x for x in value["files"] if x in uploaded]  # only files that are really uploaded
    if not store.set_project_settings(project_id, value):
        raise HTTPException(status_code=404, detail="Project not found")
    return value


class HiddenIn(BaseModel):
    hidden: bool


@app.put("/api/models/{model_id}/hidden")
def set_model_hidden(model_id: str, body: HiddenIn):
    if not models.set_hidden(model_id, body.hidden):
        raise HTTPException(status_code=400, detail="This model does not exist, or it cannot be hidden from the picker")
    return _models_view()


@app.get("/api/connections")
def connections():
    """What this installation is connected to, without exposing any secret."""
    return {
        "chatgpt": {"logged_in": _chatgpt_logged_in_fast()},
        "providers": providers.list(),
        "data_path": str(_config().path),
        "workdir": str(Path.cwd()),
    }


@app.get("/api/data/info")
def data_info():
    def folder_size(p: Path) -> int:
        return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0

    db = ROOT / "ui_data" / "biomni_ui.db"
    return {
        **store.data_info(),
        "db_bytes": db.stat().st_size if db.exists() else 0,
        "uploads_bytes": folder_size(Path(_config().path) / "uploads"),
        "published_bytes": folder_size(PUBLISHED_DIR),
    }


@app.get("/api/data/export")
def data_export():
    from fastapi.responses import Response

    body = json.dumps(store.export_all(), ensure_ascii=False)
    return Response(body, media_type="application/json", headers={"Content-Disposition": 'attachment; filename="biomni-lite-export.json"'})


class ClearIn(BaseModel):
    confirm: str


@app.post("/api/data/clear")
def data_clear(body: ClearIn):
    """Delete every conversation. Needs the exact confirmation word ("clear"; the old Chinese word is still accepted), and refuses while a task runs."""
    if body.confirm not in ("clear", "清空"):
        raise HTTPException(status_code=400, detail='Type "clear" to confirm')
    if manager.busy:
        raise HTTPException(status_code=409, detail="A task is running; stop it first")
    return {"deleted": store.delete_all_conversations()}


@app.get("/api/runtime")
def runtime_info():
    """What the agent's code runs on, for the compute panel."""
    import platform
    import sys

    cfg = _config()
    return {
        "python": platform.python_version(),
        "platform": f"{platform.system()} {platform.release()}",
        "executable": sys.executable,
        "workdir": str(Path.cwd()),
        "data_path": str(cfg.path),
        "timeout_seconds": getattr(cfg, "timeout_seconds", None),
        "model": (_active_entry() or {}).get("model", cfg.llm),
        "source": cfg.source,
    }


class LiteratureAccessIn(BaseModel):
    contact_email: str | None = Field(default=None, max_length=200)
    ncbi_api_key: str | None = Field(default=None, max_length=200)


@app.get("/api/literature-access")
def literature_access_get():
    """The contact email and whether the NCBI key is saved. The key itself is never returned."""
    from biomni_ui.core import literature_access

    return literature_access.public_state()


@app.put("/api/literature-access")
def literature_access_put(body: LiteratureAccessIn):
    from biomni_ui.core import literature_access

    return literature_access.update(body.contact_email, body.ncbi_api_key)


class ClassificationIn(BaseModel):
    enabled: bool | None = None
    provider: str | None = Field(default=None, max_length=20)
    base_url: str | None = Field(default=None, max_length=200)
    model: str | None = Field(default=None, max_length=60)
    route_tasks: bool | None = None
    select_capabilities: bool | None = None
    api_key: str | None = Field(default=None, max_length=300)


def _classification_view() -> dict:
    from biomni_ui.core import classification
    from biomni_ui.models import jev

    return {**classification.public_state(), "stats": jev.stats(), "recent": jev.recent(30)}


@app.get("/api/classification")
def classification_get():
    """The classification service (Jev): its settings, whether a key is saved (never the key), its counters, and the latest decisions (numbers only, never the text)."""
    return _classification_view()


@app.put("/api/classification")
def classification_put(body: ClassificationIn):
    from biomni_ui.core import classification
    from biomni_ui.models import jev

    try:
        classification.update(body.model_dump(exclude_unset=True))
    except ValueError as e:
        raise HTTPException(422, str(e))
    jev.reset()  # a new key or address starts with a closed breaker
    return _classification_view()


@app.post("/api/classification/test")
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


class PackagesIn(BaseModel):
    packages: list[str] = Field(min_length=1, max_length=40)


@app.post("/api/packages/install")
def packages_install(body: PackagesIn):
    """Installs the named packages into the Biomni environment, in the background. Only names the diagnostics report may be installed."""
    from biomni_ui.core import doctor, installer

    try:
        return installer.start(body.packages, doctor.installable_names())
    except (ValueError, RuntimeError) as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/packages/install")
def packages_install_status():
    from biomni_ui.core import installer

    return installer.status()


class ComputeHostIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    host: str = Field(min_length=1, max_length=253)
    user: str = Field(min_length=1, max_length=64)
    port: int = Field(default=22, ge=1, le=65535)


def _kernel_titles() -> dict[str, tuple[str, str]]:
    """conversation id -> (title, project id), for the conversations that have a kernel running."""
    rows = store._run("SELECT id, title, project_id FROM conversations ORDER BY updated DESC LIMIT 400")
    return {r["id"]: (r["title"] or "", r["project_id"] or "quick") for r in rows}


@app.get("/api/compute/notebooks")
def compute_notebooks(project_id: str = ""):
    """The computer's load and the running notebook kernels (the persistent Python and R sessions), for the Compute page."""
    from biomni_ui.tools import compute_status

    return compute_status.summary(project_id, _kernel_titles())


@app.post("/api/compute/notebooks/{pid}/stop")
def compute_notebook_stop(pid: int):
    """Stop one kernel; the conversation's next code step starts a fresh one (its variables are lost)."""
    from biomni_ui.tools import compute_status

    if not compute_status.stop(pid):
        raise HTTPException(status_code=404, detail="No such kernel")
    return {"ok": True}


@app.get("/api/compute/hosts")
def compute_hosts_list():
    from biomni_ui.core import compute_hosts

    return {"items": compute_hosts.list_hosts()}


@app.post("/api/compute/hosts")
def compute_hosts_add(body: ComputeHostIn):
    from biomni_ui.core import compute_hosts

    try:
        return compute_hosts.add_host(body.name, body.host, body.user, body.port)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.delete("/api/compute/hosts/{host_id}")
def compute_hosts_remove(host_id: str):
    from biomni_ui.core import compute_hosts

    try:
        compute_hosts.remove_host(host_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such host.")
    return {"ok": True}


@app.post("/api/compute/hosts/{host_id}/test")
def compute_hosts_test(host_id: str):
    """Connects with ssh and runs a single echo. Nothing is run on the host otherwise."""
    from biomni_ui.core import compute_hosts

    try:
        return compute_hosts.test_host(host_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such host.")


@app.get("/api/runtime/interpreters")
def runtime_interpreters():
    """The Python programs found on this computer, with their versions; the one the notebook runs on is marked."""
    from biomni_ui.core import interpreters

    return {"items": interpreters.list_interpreters()}


class NotebookPythonIn(BaseModel):
    path: str | None = Field(default=None, max_length=500)


@app.put("/api/runtime/interpreter")
def runtime_interpreter_put(body: NotebookPythonIn):
    """Chooses the Python the notebook's Python steps run on (one of the programs found here); no path goes back to the default."""
    from biomni_ui.core import interpreters

    try:
        interpreters.choose(body.path)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"items": interpreters.list_interpreters()}


@app.post("/api/files/zip")
def zip_files(body: ZipIn):
    """Several result files as one download (only files the workspace rules allow)."""
    import io as _io
    import zipfile

    buf = _io.BytesIO()
    names: set[str] = set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for path in body.paths[:100]:
            real = files.resolve(path, manager.roots)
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


@app.delete("/api/conversations/{conv_id}")
def delete_conversation(conv_id: str):
    if manager.running_in(conv_id):
        raise HTTPException(status_code=409, detail="A task is running in this conversation. Stop it first.")
    store.delete_conversation(conv_id)
    manager.forget_history(conv_id)  # its saved memory and unfinished work go with it
    return {"ok": True}


def _agent_tools(agent) -> list[dict]:
    reg = getattr(agent, "tool_registry", None)
    return list(getattr(reg, "tools", []) or [])


@app.get("/api/mentions")
def search_mentions(q: str = Query("", max_length=80)):
    if not manager.agent_ready:
        return []
    agent = manager.agent()
    return mentions.search(
        q,
        skills=skills,
        tools=_agent_tools(agent),
        data_lake=dict(getattr(agent, "data_lake_dict", {}) or {}),
        roots=manager.roots,
    )


@app.get("/api/resources")
def resources():
    """Everything the agent can use: tools (by module), datasets in the data lake, and software libraries."""
    if not manager.agent_ready:
        return {"ready": False, "tools": [], "data": [], "libraries": []}
    agent = manager.agent()
    tools = [
        {"name": t.get("name", ""), "description": (t.get("description") or "").strip()[:300], "module": str(t.get("module") or "")}
        for t in _agent_tools(agent)
    ]
    if not tools:  # the built-in agent has no tool list of its own: the specialist functions it finds with find_tools and runs with run_tool are the tools to show
        from biomni_ui.tools import biomni_tools

        tools = [{"name": t["name"], "description": " ".join(str(t.get("description") or "").split())[:300], "module": str(t.get("import") or ""), "status": str(t.get("status") or "available")} for t in biomni_tools.catalog()]
    try:  # static check of every stock tool (cached for a day): can it run here, and if not, why
        health = {r["name"]: r for r in tool_health.load(ROOT / "ui_data" / "tool_health.json")}
    except Exception:
        health = {}
    for t in tools:
        h = health.get(t["name"])
        t["status"] = h["status"] if h else (t.get("status") or "available")  # tools we added ourselves were run against the real services
        t["note"] = "; ".join(([f"missing: {', '.join(h['missing'])}"] if h and h["missing"] else []) + (h["needs"] if h else []))
    summary = tool_health.summary([{"status": t["status"]} for t in tools])
    data = [{"name": k, "description": (v or "").strip()[:300]} for k, v in dict(getattr(agent, "data_lake_dict", {}) or {}).items()]
    aliases = {"biopython": "bio", "scikit-learn": "sklearn", "scikit-bio": "skbio", "pyyaml": "yaml", "pillow": "pil", "opencv-python": "cv2", "python-docx": "docx", "python-pptx": "pptx"}

    def package_stats(name: str):
        from biomni_ui.store import capabilities

        low = name.lower()
        try:
            return capabilities.summary("package", names=sorted({low, low.replace("-", "_"), aliases.get(low, low), name}))
        except Exception:  # noqa: BLE001 - the record is an aid
            return None

    libs = [{"name": k, "description": (v or "").strip()[:300], "stats": package_stats(k)} for k, v in dict(getattr(agent, "library_content_dict", {}) or {}).items()]
    from biomni_ui.store import availability

    try:  # whether each is really on this computer: without it a missing program looked like an installed one
        found = {r["name"]: r for r in availability.rows()}
    except Exception as e:  # noqa: BLE001 - the page then says it could not check
        print(f"software check failed: {type(e).__name__}: {e}")
        found = {}
    for row in (*libs, *data):
        got = found.get(row["name"])
        if got:
            row.update({k: got[k] for k in ("kind", "installed", "method", "url", "platform")})
    return {"ready": True, "tools": tools, "data": data, "libraries": libs, "tool_summary": summary, "checked": bool(found)}


class SoftwareIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)


@app.post("/api/resources/preview")
def preview_software(body: SoftwareIn):
    """What installing one missing package or data file would do. Nothing is installed."""
    from biomni_ui.store import availability

    try:
        return availability.preview(body.name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"The check did not finish ({type(e).__name__}).") from e


@app.post("/api/resources/install")
def install_software(body: SoftwareIn):
    """Install one missing package or data file, because the researcher pressed the button. One at a time."""
    from biomni_ui.store import availability

    if manager.busy:
        raise HTTPException(status_code=409, detail="A task is running. Install after it finishes.")
    try:
        return availability.install(body.name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e


class SoftwareBatchIn(BaseModel):
    names: list[str] = Field(..., min_length=1, max_length=30)
    mirror: str = Field(default="official", max_length=32)


@app.post("/api/resources/install-batch")
def install_software_batch(body: SoftwareBatchIn):
    """One-click single or multi-select batch install of missing Python/R/data items with mirror & uv acceleration."""
    from biomni_ui.store import availability

    if manager.busy:
        raise HTTPException(status_code=409, detail="A task is running. Install after it finishes.")
    try:
        return availability.install_batch(body.names, mirror=body.mirror)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e


@app.get("/api/resources/install")
def software_install_status():
    from biomni_ui.store import availability

    return availability.status()


# ---- scheduled tasks and skill import ------------------------------------------------------------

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


class SkillImportIn(BaseModel):
    url: str = Field(min_length=8, max_length=2000)


class GitHubTokenIn(BaseModel):
    token: str | None = Field(default=None, max_length=300)


@app.get("/api/credentials/github")
def github_token_state():
    """Whether a GitHub token is stored. The value itself is never sent back to the page."""
    from biomni_ui.skills import github_skills

    return {"set": github_skills.get_token() is not None}


@app.put("/api/credentials/github")
def set_github_token(body: GitHubTokenIn):
    from biomni_ui.skills import github_skills

    return {"set": github_skills.set_token(body.token)}


@app.get("/api/skill-updates")  # not under /api/skills/: that prefix is taken by /api/skills/{skill_id}
def check_skill_updates():
    """Imported GitHub skills that changed upstream. Asks GitHub; changes nothing until the user applies them."""
    import httpx

    from biomni_ui.skills import github_skills

    try:
        rows = github_skills.check_updates(skills, token=github_skills.get_token())
    except (ValueError, httpx.HTTPError) as e:
        raise HTTPException(status_code=502, detail=str(e) or f"Could not reach GitHub ({type(e).__name__})") from e
    return {"updates": rows}


class SkillUpdateIn(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=50)


@app.post("/api/skill-updates/apply")
def apply_skill_updates(body: SkillUpdateIn):
    import httpx

    from biomni_ui.skills import github_skills

    try:
        done = github_skills.apply_updates(skills, body.ids, token=github_skills.get_token())
    except (ValueError, httpx.HTTPError) as e:
        raise HTTPException(status_code=502, detail=str(e) or f"Could not reach GitHub ({type(e).__name__})") from e
    _resync_skills()
    return {"updated": done}


def _project_exists(project_id: str | None) -> bool:
    return bool(project_id) and project_id != "quick" and any(p["id"] == project_id for p in store.list_projects())


def _own_project(job: dict) -> str:
    """The job's own project, made the first time (and again when the user deleted it). The job remembers it."""
    project_id = job.get("own_project")
    if not _project_exists(project_id):
        project_id = store.new_project_named(job.get("name") or job.get("prompt") or "")
        if job.get("id"):
            schedule_store.mark(job["id"], own_project=project_id, project_id=project_id, project_mode="own")
        job.update(own_project=project_id, project_id=project_id, project_mode="own")
    return project_id


def _schedule_project(job: dict) -> str:
    """Where a run of this job is kept (schedules.PROJECT_MODES). A chosen project that no longer exists gives way to a project of the job's own."""
    mode = schedules.project_mode(job)
    if mode == "shared":
        return store.ensure_scheduled_project()
    if mode == "existing" and _project_exists(job.get("project_id")):
        return job["project_id"]
    return _own_project(job)


def _start_scheduled(job: dict):
    """Start one scheduled run in auto mode. Raises schedules.SkipRun while a task is running, so the job is retried later."""
    project_id = _schedule_project(job)
    conversation_id = uuid.uuid4().hex[:12]
    store.create_conversation(conversation_id, project_id, job["prompt"])  # in its project before it starts: the run reads that project's memory and settings
    settings = store.get_project_settings(project_id)
    try:
        task = manager.start(job["prompt"], conversation_id, "", mode="auto",
                             tools_off={t for t in settings.get("tools_off") or [] if t in TOGGLEABLE_TOOLS}, effort_override=settings.get("effort") or None)
    except Busy as e:
        store.discard_empty_conversation(conversation_id)
        raise schedules.SkipRun(str(e)) from e
    except Exception:
        store.discard_empty_conversation(conversation_id)
        raise
    store.set_project(task.conversation_id, project_id)
    return task


def _schedule_spec(body: ScheduleIn) -> dict:
    try:
        return schedules.validate(body.kind, body.minutes, body.time, weekdays=body.weekdays, day=body.day, date=body.date, until=body.until)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


def _check_capacity(enabled: bool, job_id: str | None = None) -> None:
    """At most schedules.MAX_ACTIVE jobs can be on at once (T22). A job that is switched off does not count."""
    if enabled and schedule_store.active_count(exclude=job_id) >= schedules.MAX_ACTIVE:
        raise HTTPException(status_code=400, detail=f"At most {schedules.MAX_ACTIVE} scheduled jobs can be on at once. Turn one off first.")


def _schedule_row(job: dict, names: dict[str, str]) -> dict:
    """A job as the page shows it: where its runs go, by name (empty for a project that is only made at the next run)."""
    mode = schedules.project_mode(job)
    project_id = "scheduled" if mode == "shared" else job.get("own_project") if mode == "own" else job.get("project_id")
    return {**job, "project_mode": mode, "project_name": names.get(project_id or "", "")}


@app.get("/api/schedules")
def list_schedules():
    names = {p["id"]: p["name"] for p in store.list_projects() if not p["default"]}
    return [_schedule_row(j, names) for j in schedule_store.list()]


@app.get("/api/schedules/status")
def schedule_status():
    """Whether the scheduler is looking, when it last did, and which jobs are overdue (shown at the top of the Schedules page)."""
    return schedules.status(schedule_store)


@app.get("/api/schedules/upcoming")
def upcoming_schedule_runs(days: int = Query(default=14, ge=1, le=60)):
    """When the switched-on schedules will run in the next days (soonest first), for the agenda on the Schedules page."""
    return {"runs": schedules.upcoming(schedule_store.list(), time.time(), days)}


@app.post("/api/schedules")
def create_schedule(body: ScheduleIn):
    spec = _schedule_spec(body)
    _check_capacity(body.enabled)
    mode = _schedule_mode(body)
    job = schedule_store.create(body.name, body.prompt, body.project_id if mode == "existing" else None, spec, body.enabled, project_mode=mode)
    if mode == "own":
        _own_project(job)  # made now, so the user sees it and can give it its own background before the first run
    return job


@app.put("/api/schedules/{job_id}")
def update_schedule(job_id: str, body: ScheduleIn):
    spec = _schedule_spec(body)
    _check_capacity(body.enabled, job_id)
    before = schedule_store.get(job_id)
    if before is None:
        raise HTTPException(status_code=404, detail="Schedule not found")
    if body.project_mode is None and body.project_id in (None, before.get("project_id")):
        mode = schedules.project_mode(before)  # a change that says nothing about the project (switching on or off) leaves it
        body.project_id = before.get("project_id")
    else:
        mode = _schedule_mode(body)
    job = schedule_store.update(job_id, body.name, body.prompt, body.project_id if mode == "existing" else before.get("own_project") if mode == "own" else None,
                                spec, body.enabled, project_mode=mode)
    if job is None:
        raise HTTPException(status_code=404, detail="Schedule not found")
    if mode == "own" and job["name"] != before.get("name") and _project_exists(job.get("own_project")):
        names = {p["id"]: p["name"] for p in store.list_projects()}
        if names.get(job["own_project"]) == str(before.get("name"))[:40] and job["name"][:40] not in names.values():
            store.rename_project(job["own_project"], job["name"])  # the project keeps the job's name, unless the user gave it one of their own
    if mode == "own":
        _own_project(job)
    return job


def _schedule_mode(body: ScheduleIn) -> str:
    """The mode the request asks for. A request that names a project and no mode means that project; anything else is a project of the job's own."""
    chosen = body.project_mode or ("existing" if body.project_id not in (None, "", "quick", "scheduled") else "own")
    if chosen == "existing" and not _project_exists(body.project_id):
        raise HTTPException(status_code=400, detail="Choose a project for this schedule, or give it a project of its own.")
    return chosen


@app.post("/api/schedules/{job_id}/own-project")
def move_schedule_to_own_project(job_id: str):
    """Give a job a project of its own and move its earlier runs there: those still in the shared Scheduled project or the quick-task area. Sessions the user
    moved elsewhere stay where they are; nothing is deleted."""
    job = schedule_store.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Schedule not found")
    project_id = _own_project(job)
    schedule_store.mark(job_id, project_mode="own", project_id=project_id)
    ran = {str(r.get("conversation_id")) for r in job.get("history", []) if r.get("conversation_id")}
    ran |= {str(job["last_conversation_id"])} if job.get("last_conversation_id") else set()
    ran |= set(store.conversations_asking("scheduled", job["prompt"]))  # runs older than the job's history
    moved = sum(1 for cid in sorted(ran) if store.conversation_project(cid) in ("quick", "scheduled") and store.set_project(cid, project_id))  # set_project refuses a session that is gone
    return {"project_id": project_id, "moved": moved}


@app.delete("/api/schedules/{job_id}")
def delete_schedule(job_id: str):
    if not schedule_store.delete(job_id):
        raise HTTPException(status_code=404, detail="Schedule not found")
    return {"ok": True}


@app.post("/api/schedules/{job_id}/run")
def run_schedule_now(job_id: str):
    """A test run (试运行): the job runs now, for real, and the schedule itself is not moved. The history marks it as a test."""
    job = schedule_store.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Schedule not found")
    try:
        task = _start_scheduled(job)
    except schedules.SkipRun as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    now = time.time()
    schedule_store.mark(job_id, last_status="test run started", last_run=now, last_task_id=task.id, last_conversation_id=task.conversation_id)
    schedule_store.add_history(job_id, {"time": now, "status": "test", "task_id": task.id, "conversation_id": task.conversation_id})
    return {"id": task.id, "conversation_id": task.conversation_id}


class SkillUploadIn(BaseModel):
    filename: str = Field(default="SKILL.md", max_length=200)
    text: str = Field(min_length=10, max_length=200_000)


@app.post("/api/skills/upload")
def upload_skill(body: SkillUploadIn):
    """A skill file (SKILL.md or any Markdown file with a front matter block) chosen on this computer, saved as one of the user's skills."""
    try:
        _, skill = skill_import.save_text(skills, body.text, f"the file {body.filename}")
    except FileExistsError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    _resync_skills()
    return skill


@app.post("/api/skills/import")
def import_skill(body: SkillImportIn):
    import httpx

    try:
        from biomni_ui.skills import github_skills

        skill = skill_import.import_skill(skills, body.url, token=github_skills.get_token())
    except FileExistsError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"Could not download the file ({type(e).__name__})") from e
    _resync_skills()
    return skill


# ---- community hub (search, scan, install) ------------------------------------------------------

@app.get("/api/hub/search")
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


@app.post("/api/hub/refresh")
def hub_refresh():
    """Rebuild the skills index from GitHub in the background. The page follows the progress with /api/hub/status."""
    from biomni_ui.skills import hub

    return {"started": hub.start_refresh(), "status": hub.status()}


@app.get("/api/hub/status")
def hub_status():
    from biomni_ui.skills import hub

    return hub.status()


class HubRatingIn(BaseModel):
    url: str = Field(min_length=10, max_length=400)
    score: int | None = Field(None, ge=1, le=5)
    note: str = Field("", max_length=300)


@app.put("/api/hub/rating")
def put_hub_rating(body: HubRatingIn):
    """The user's own score and note for a skill. Stored on this computer only."""
    from biomni_ui.skills import hub

    try:
        return {"url": body.url, **hub.set_rating(body.url, body.score, body.note)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


class HubUrlIn(BaseModel):
    url: str = Field(min_length=10, max_length=400)
    force: bool = False


@app.post("/api/hub/inspect")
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


@app.post("/api/hub/install")
def hub_install(body: HubUrlIn):
    """Scan the skill and add it to the library when the install policy allows it. A caution verdict needs force (you confirm the findings);
    a dangerous verdict is refused whatever you send. Every attempt is written to the audit log."""
    import httpx

    from biomni_ui.skills import hub

    try:
        result = hub.install(body.url.strip(), force=body.force, store=skills, fetch_text=None)
    except PermissionError as e:
        import json as _json

        raise HTTPException(status_code=409, detail=_json.loads(str(e))) from e
    except FileExistsError as e:
        raise HTTPException(status_code=409, detail={"reason": str(e)}) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"Could not download the skill ({type(e).__name__})") from e
    _resync_skills()
    return result


# ---- software updates (in place; docs/UPDATES.md section 4) -------------------------------------

_GITHUB_INFO: dict[str, Any] = {"at": 0.0, "repo": "", "data": None}


@app.get("/api/github")
def github_info():
    """The project's public GitHub repository (the one updates come from): its address and its stars, read at most once an hour. The stars are None when GitHub cannot be reached;
    the address is always there, so the link works either way."""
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


@app.get("/api/update/status")
def update_status():
    from biomni_ui.core import updater

    return updater.status()


@app.post("/api/update/check")
def update_check():
    """Ask the update source for the newest release on the channel. Downloads and applies nothing."""
    import httpx

    from biomni_ui.core import updater

    try:
        return updater.check()
    except ValueError as e:
        if "answered 404" in str(e):  # the repository has no release yet: there is nothing newer, which is an answer and not a failure
            src = updater.load_source()
            current = _versioning.app_version()
            return {"channel": src["channel"], "repo": src["repo"], "current": current, "latest": current, "tag": "", "available": False, "no_release": True,
                    "name": "", "published_at": None, "notes": "", "page": f"https://github.com/{src['repo']}", "zip_url": "", "manifest_url": "", "checked_at": time.time()}
        raise HTTPException(status_code=502, detail=f"Could not check for updates: {str(e)[:200] or type(e).__name__}") from e
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"Could not check for updates: {str(e)[:200] or type(e).__name__}") from e


@app.post("/api/update/download")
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


class UpdateApplyIn(BaseModel):
    confirm: bool = False
    accept_unverified: bool = False  # a release without a checksum manifest is applied only when you accept that it cannot be verified


@app.post("/api/update/apply")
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


@app.post("/api/update/rollback")
def update_rollback(body: UpdateApplyIn):
    from biomni_ui.core import updater

    try:
        return updater.rollback(confirm=body.confirm)
    except PermissionError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


class UpdatePrefsIn(BaseModel):
    auto_check: bool | None = None
    auto_download: bool | None = None


@app.get("/api/update/auto")
def update_auto_state():
    from biomni_ui.core import updater

    return updater.get_auto_state()


@app.put("/api/update/prefs")
def update_auto_prefs(body: UpdatePrefsIn):
    from biomni_ui.core import updater

    patch = {k: v for k, v in body.model_dump().items() if v is not None}
    return {"ok": True, "prefs": updater.save_auto_prefs(patch), "auto": updater.get_auto_state()}


@app.post("/api/update/backup")
def update_backup_now():
    from biomni_ui.core import updater

    return {"ok": True, "backup": updater.create_pre_upgrade_backup()}


@app.post("/api/update/download-installer")
def update_download_installer():
    from biomni_ui.core import updater

    info = updater.status().get("last_check")
    if not info or not info.get("available"):
        try:
            info = updater.check()
        except Exception as e:
            raise HTTPException(status_code=502, detail=str(e)[:200]) from e
    if not info.get("available"):
        return {"started": False, "auto": updater.get_auto_state()}
    if not info.get("installer_url"):
        raise HTTPException(status_code=404, detail="No OS installer asset found on this release.")
    threading.Thread(target=updater.download_installer, args=(info,), daemon=True, name="mpb-installer-dl").start()
    return {"started": True, "auto": updater.get_auto_state()}


@app.post("/api/update/install-and-restart")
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


@app.get("/api/conversations/{cid}/notebook")
def session_notebook(cid: str):
    """The session as cells (questions, code steps with output, tool calls, answers), in order. Built from stored events only."""
    from biomni_ui.results import notebook

    conv = store.get_conversation(cid)
    if conv is None:
        raise HTTPException(status_code=404, detail="No such session")
    return {"title": conv.get("title", ""), "environment": notebook.environment(), "cells": notebook.build(conv)}


SESSION_CONTEXT_CHARS = 4000


def _session_digest(conversation_id: str) -> str:
    """The recent questions and answers of one earlier session, as context for a new task (capped in size). Empty if there is none."""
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
    return (f"The user referred to an earlier session “{conv.get('title', '')}”. Its recent exchanges follow, as context for this request "
            f"(do not repeat them unless asked):\n{body}")


def _adopt_draft(draft: str, conversation_id: str) -> tuple[str, str] | None:
    """Files uploaded in a chat that had no conversation yet move into that conversation's folder. Returns (old folder, new folder)."""
    src, dst = _upload_dir(draft), _upload_dir(conversation_id)
    for f in list(src.iterdir()):
        if f.is_file():
            target = dst / f.name
            if target.exists():
                target = dst / f"{f.stem}-{uuid.uuid4().hex[:6]}{f.suffix}"
            f.replace(target)
    try:
        src.rmdir()
    except OSError:
        pass
    return str(src), str(dst)


@app.post("/api/tasks")
def create_task(body: NewTask):
    project_id = store.conversation_project(body.conversation_id) if body.conversation_id else (body.project_id or "quick")
    new_cid = body.conversation_id
    mentions_in = [dict(m) for m in body.mentions]
    if not new_cid and body.draft_scope:
        new_cid = uuid.uuid4().hex[:12]
        moved = _adopt_draft(files.safe_scope(body.draft_scope), new_cid)
        if moved:  # picked files point at the new folder now
            mentions_in = [{**m, "id": str(m.get("id", "")).replace(moved[0], moved[1])} for m in mentions_in]
    if project_id != "quick" and not any(p["id"] == project_id for p in store.list_projects()):
        project_id = "quick"
    project = store.get_project_settings(project_id)
    mode = body.mode
    tools_off = {t for t in (project.get("tools_off") or []) if t in TOGGLEABLE_TOOLS}  # tools the project has switched off

    extra = ""
    if body.approval:
        extra = assist.approved_prompt(body.prompt, body.approval.plan, body.approval.answers)
    # skills the project attaches to every new task are mentioned like skills the user picked with "@"
    wanted = list(mentions_in)
    have = {(m.get("kind"), m.get("id")) for m in wanted}
    attached = list(project["skills"])
    wanted += [{"kind": "skill", "id": sid} for sid in dict.fromkeys(attached) if ("skill", sid) not in have]
    for m in wanted:  # a past session picked with "#": its recent exchanges go in as context
        if m.get("kind") == "session":
            digest = _session_digest(str(m.get("id") or ""))
            if digest:
                extra = "\n\n".join(x for x in (extra, digest) if x)
    if wanted and manager.agent_ready:
        agent = manager.agent()
        picked = mentions.to_prompt(
            wanted,
            skills=skills,
            tool_names={t.get("name", "") for t in _agent_tools(agent)},
            data_names=set(getattr(agent, "data_lake_dict", {}) or {}),
            roots=manager.roots,
        )
        extra = "\n\n".join(x for x in (extra, picked) if x)
    prefs = prefs_store.load()
    recent = store.recent_files(project_id, body.conversation_id) if prefs["prefs"]["use_last_results"] else []
    brief = ui_prefs.briefing(prefs, project, recent, question=body.prompt)
    extra = "\n\n".join(x for x in (extra, brief) if x)
    project_files = [str(_upload_dir() / f) for f in project.get("files", []) if (_upload_dir() / f).is_file()]  # rel paths: "scope/name" or a plain name
    if project_files:  # the project's own files: the agent opens them with python or bash when they are relevant
        extra = "\n\n".join(x for x in (extra, "Files this project has (uploaded for it; open them when relevant):\n" + "\n".join(f"- {p}" for p in project_files)) if x)
    pending, folder = [], None
    if body.conversation_id:  # comments left on result files since the last message go with this one
        from biomni_ui.store import annotations

        folder = workdir.conversation_dir(body.conversation_id)
        pending = annotations.take_pending(folder)
        extra = "\n\n".join(x for x in (extra, annotations.as_prompt_text(pending)) if x)
    made = None
    if not body.conversation_id and project_id != "quick":  # filed before it starts: the run reads its project's memory and settings at once
        made = new_cid = new_cid or uuid.uuid4().hex[:12]
        store.create_conversation(made, project_id, body.prompt)
    try:
        task = manager.start(body.prompt.strip(), new_cid, extra, mode=mode, tools_off=tools_off,
                             delegation=body.subagents, delegate_count=body.subagent_count if body.subagent_count is not None else project.get("subagent_count"),
                             effort_override=project.get("effort") or None)
    except Busy as e:
        if made:
            store.discard_empty_conversation(made)
        raise HTTPException(status_code=409, detail=str(e)) from e
    # What the task was given, for its Provenance (task_inputs.py): the picked files, data and sessions, and the project's files.
    from biomni_ui.store import task_inputs

    task_inputs.record(workdir.conversation_dir(task.conversation_id), task.id,
                       [*mentions_in, *({"kind": "project_file", "id": str(f)} for f in project.get("files", []))])
    if pending and folder is not None:
        from biomni_ui.store import annotations

        annotations.mark_sent(folder, [a["id"] for a in pending], task.id)
    if not body.conversation_id and project_id != "quick":
        store.set_project(task.conversation_id, project_id)
    return {"id": task.id, "conversation_id": task.conversation_id}


def _earlier_turns(conversation_id: str | None) -> list[tuple[str, str]]:
    conv = store.get_conversation(conversation_id) if conversation_id else None
    out = []
    for t in (conv or {}).get("tasks", []):
        answer = next((e["text"] for e in t["events"] if e["type"] == "answer"), "")
        if answer:
            out.append((t["prompt"], answer[:800]))
    return out[-3:]


@app.post("/api/plan")
def draft_plan(body: PlanRequest):
    """Draft a plan (and clarifying questions) for the user to edit and approve before anything runs."""
    if assist.is_continue(body.prompt):
        # "continue" carries on with the unfinished task itself (its work is in the resume journal). No plan is drafted from older
        # answers in the conversation, which is how a stale task could be picked up instead.
        conv = store.get_conversation(body.conversation_id) if body.conversation_id else None
        target = assist.continue_target((conv or {}).get("tasks", []))
        if target is not None:
            return {"simple": True, "questions": [], "plan": [], "continues": target["id"]}
    if body.mode == "auto" and assist.looks_simple(body.prompt):
        return {"simple": True, "questions": [], "plan": []}  # a plain question: no planner call, no plan
    from biomni_ui.agent import lane as _lanes

    if _lanes.enabled() and _lanes.simple_tier(body.prompt):
        return {"simple": True, "questions": [], "plan": []}  # a simple task (one thing to find or explain) is not planned, whichever mode: only medium and complex tasks have plans
    _llm()  # the agent must be ready; the plan itself is drafted by the planner model chosen in Settings (or the main model)
    llm = _planner_llm()
    try:
        return assist.draft_plan(llm, body.prompt.strip(), _earlier_turns(body.conversation_id))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Plan drafting failed: {type(e).__name__}: {e}") from e


@app.post("/api/tasks/{task_id}/cancel")
def cancel_task(task_id: str):
    if not manager.cancel(task_id):
        raise HTTPException(status_code=404, detail="Task not found or already finished")
    return {"ok": True}


class SteerIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


@app.post("/api/tasks/{task_id}/truncate")
def truncate_task(task_id: str):
    """Removes this task and every task after it in its conversation, so its question can be sent again, edited. 404 when the task is
    unknown; 409 while it or a task after it is still running."""
    task = store.get_task(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="No such task.")
    if manager.running_in(task["conversation_id"]):
        raise HTTPException(status_code=409, detail="A task in this conversation is running. Stop it first, then edit the question.")
    removed = store.truncate_from(task_id)
    manager.forget_history(task["conversation_id"])  # the agent's own memory of the conversation follows the stored one
    return {"ok": True, "removed": removed}


@app.post("/api/tasks/{task_id}/steer")
def steer_task(task_id: str, body: SteerIn):
    """A message to a task that is running now: the agent takes it in at its next round. 409 when the task is not running yet or has finished."""
    if not manager.steer(task_id, body.text):
        raise HTTPException(status_code=409, detail="The task is not running now; send the message after it finishes")
    return {"ok": True}


class PermissionAnswerIn(BaseModel):
    id: str = Field(min_length=4, max_length=40)
    choice: str = Field(pattern="^(once|conversation|project|global|deny)$")


@app.post("/api/tasks/{task_id}/permission")
def answer_permission(task_id: str, body: PermissionAnswerIn):
    """The user's answer to a database-permission request raised by a task (see permissions.py)."""
    from biomni_ui.core import permissions

    if not permissions.answer(body.id, body.choice):
        raise HTTPException(status_code=400, detail="Could not record the answer")
    return {"ok": True}


@app.get("/api/grants")
def list_grants():
    from biomni_ui.core import permissions

    return {"grants": permissions.listing(), "revision": permissions.revision()}


class ModelProtocolsIn(BaseModel):
    protocols: dict[str, str] = Field(default_factory=dict, max_length=50)  # host -> chat | messages | responses


@app.get("/api/model-protocols")
def get_model_protocols():
    """P2-1: which protocol each model endpoint speaks. A host not listed uses chat completions (the default)."""
    from biomni_ui.agent import turn

    return {"protocols": turn.load(), "choices": list(turn.PROTOCOLS), "suggested": turn.SUGGESTED}


@app.put("/api/model-protocols")
def put_model_protocols(body: ModelProtocolsIn):
    from biomni_ui.agent import turn

    try:
        return {"protocols": turn.save(body.protocols), "choices": list(turn.PROTOCOLS), "suggested": turn.SUGGESTED}
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


class NetworkPolicyIn(BaseModel):
    mode: str
    hosts: list[str] = Field(default_factory=list, max_length=200)


@app.get("/api/network-policy")
def get_network_policy():
    """P1-4: the Python session's network allowlist: the saved mode and hosts, the built-in list, and the hosts refused lately."""
    from biomni_ui.core import network_policy

    return {**network_policy.load(), "modes": list(network_policy.MODES), "builtin": list(network_policy.BUILTIN),
            "models": network_policy.provider_hosts(), "blocked": network_policy.recent_blocks()}


@app.put("/api/network-policy")
def put_network_policy(body: NetworkPolicyIn):
    from biomni_ui.core import network_policy

    try:
        return network_policy.save(body.mode, body.hosts)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.delete("/api/grants")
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


def _finished_task(task_id: str) -> tuple[dict, list[dict], list[tuple[str, str]]]:
    conv_task = store.get_task(task_id)
    if conv_task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if conv_task["status"] == "running":
        raise HTTPException(status_code=409, detail="The task is still running")
    conv = store.get_conversation(conv_task["conversation_id"])
    events, earlier = [], []
    for t in conv["tasks"]:
        if t["id"] == task_id:
            events = t["events"]
            break
        answer = next((e["text"] for e in t["events"] if e["type"] == "answer"), "")
        if answer:
            earlier.append((t["prompt"], answer[:800]))
    return conv_task, events, earlier


def _llm():
    if not manager.agent_ready:
        raise HTTPException(status_code=503, detail="The agent has not finished loading")
    return manager.agent().llm


@app.post("/api/tasks/{task_id}/review")
def review_task(task_id: str):
    task, events, earlier = _finished_task(task_id)
    s = ui_settings.load(SETTINGS_FILE)  # the reviewer model and level chosen in Settings (None: the main model)
    reviewer = _role_entry("reviewer_model_id")
    eff = s.get("reviewer_effort")
    llm = _build_llm(entry=reviewer, effort=eff, search=False) if (reviewer or eff) else _llm()
    try:
        text = assist.review(llm, task["prompt"], events, earlier)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Review call failed: {type(e).__name__}: {e}") from e
    return manager.add_event(task_id, {"type": "review", "text": text})


@app.post("/api/tasks/{task_id}/skill-draft")
def skill_draft(task_id: str):
    """A reusable skill drafted from this finished task: its method, generalised. Nothing is saved until the user reviews it."""
    task, events, earlier = _finished_task(task_id)
    code = [e.get("code", "") for e in events if e.get("type") == "code" and e.get("code")]
    answer = next((e.get("text", "") for e in events if e.get("type") == "answer"), "")
    llm = _llm()
    try:
        return assist.draft_skill(llm, task["prompt"], code, answer)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Drafting the skill failed: {type(e).__name__}: {e}") from e


@app.get("/api/tasks/{task_id}/skill-suggestion")
def get_task_skill_suggestion(task_id: str):
    """Zero-token rule check for whether a finished task contains reusable lessons worth saving as a skill."""
    from biomni_ui.skills import evolution

    task, events, _ = _finished_task(task_id)
    return evolution.analyze_task_for_skill(task["prompt"], events, skills.list())


@app.post("/api/tasks/{task_id}/skill-suggestion/draft")
def post_task_skill_evolution_draft(task_id: str):
    """Draft a new skill or diffed revision to an existing user skill. Never writes to disk until user confirms."""
    from biomni_ui.skills import evolution

    task, events, _ = _finished_task(task_id)
    all_skills = skills.list()
    analysis = evolution.analyze_task_for_skill(task["prompt"], events, all_skills)
    existing = skills.get(analysis["target_skill_id"]) if analysis.get("target_skill_id") else None
    llm = None
    try:
        llm = _llm()
    except Exception:
        llm = None
    return evolution.build_skill_evolution_draft(
        task["prompt"],
        events,
        existing_skill=existing,
        llm=llm,
        analysis=analysis,
    )


@app.post("/api/tasks/{task_id}/suggest")
def suggest_task(task_id: str):
    task, events, earlier = _finished_task(task_id)
    llm = _llm()
    try:
        items = assist.suggest(llm, task["prompt"], events, earlier)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Generating follow-up questions failed: {type(e).__name__}: {e}") from e
    return manager.add_event(task_id, {"type": "suggestions", "items": items})


class RefItem(BaseModel):
    kind: str
    id: str = Field(max_length=500)


class RefRequest(BaseModel):
    items: list[RefItem] = Field(max_length=60)


@app.post("/api/refs/resolve")
def resolve_refs(body: RefRequest):
    """Turn PMIDs / DOIs / URLs cited in an answer into title, authors, journal and year (cached)."""
    return resolver.resolve([i.model_dump() for i in body.items])


# ---- paper library (papers.py) -------------------------------------------------------------------------------------
# Three levels: the whole library, a project, a conversation. A paper is in the whole library once saved; project and conversation
# are links. PDFs are fetched only from open-access sources, each time the user asks for it.

class PaperIn(BaseModel):
    identifier: str = Field(min_length=1, max_length=400)
    conversation_id: str = Field(default="", max_length=80)
    project_id: str = Field(default="", max_length=80)


class PaperBatchIn(BaseModel):
    text: str = Field(min_length=1, max_length=20000)  # one identifier per line, or separated by commas or spaces
    conversation_id: str = Field(default="", max_length=80)
    project_id: str = Field(default="", max_length=80)


class PaperPatch(BaseModel):
    status: str | None = Field(default=None, max_length=20)
    tags: str | None = Field(default=None, max_length=400)
    note: str | None = Field(default=None, max_length=4000)
    rating: int | None = Field(default=None, ge=0, le=5)
    fields: dict[str, str] | None = None  # title, authors, journal, year, doi, abstract, volume, issue, pages


class PaperLinkIn(BaseModel):
    level: str = Field(max_length=20)
    ref_id: str = Field(min_length=1, max_length=80)


class PaperConfigIn(BaseModel):
    unpaywall_email: str | None = Field(default=None, max_length=200)
    auto_fulltext: bool | None = None  # look for the full text of a paper when it is saved
    zotero: dict | None = None
    paperqa: dict | None = None  # enabled, base_url, model, api_key: see papers_qa.py


def _paper_scope(level: str, ref_id: str) -> tuple[str | None, str | None]:
    if level in ("project", "conversation") and ref_id:
        return level, ref_id
    return None, None


@app.get("/api/papers/project-counts")
def paper_counts_by_project():
    """How many papers each project uses ({project id: n}), for the project list in the library's column. Papers that are in the trash are not counted."""
    from biomni_ui.papers import papers as ui_papers

    return {p["id"]: ui_papers.counts("project", p["id"])["all"] for p in store.list_projects() if p["id"] not in ("quick", "all")}


@app.get("/api/papers")
def list_saved_papers(status: str | None = None, q: str = "", level: str = "", ref_id: str = "", fulltext: bool = False):
    """`fulltext=true` searches the abstract, the note and the saved article text too (the knowledge base's SQLite FTS5 index)."""
    from biomni_ui.papers import papers as ui_papers

    lv, rid = _paper_scope(level, ref_id)
    return {"papers": ui_papers.list_papers(status, q, level=lv, ref_id=rid, fulltext=fulltext), "counts": ui_papers.counts(lv, rid)}


@app.post("/api/papers")
def save_paper(body: PaperIn):
    from biomni_ui.papers import papers as ui_papers

    try:
        return ui_papers.add(resolver, body.identifier, body.conversation_id, body.project_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.post("/api/papers/batch")
def save_papers_batch(body: PaperBatchIn):
    from biomni_ui.papers import papers as ui_papers

    items = ui_papers.split_identifiers(body.text)
    if not items:
        raise HTTPException(status_code=400, detail="Give at least one PMID, DOI or link.")
    results = ui_papers.add_many(resolver, items, body.conversation_id, body.project_id)
    return {"results": results, "added": sum(r["status"] == "added" for r in results), "counts": ui_papers.counts()}


@app.put("/api/papers/{paper_id}")
def update_saved_paper(paper_id: str, body: PaperPatch):
    from biomni_ui.papers import papers as ui_papers

    try:
        paper = ui_papers.update(paper_id, body.status, body.tags, body.note, fields=body.fields, rating=body.rating)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if paper is None:
        raise HTTPException(status_code=404, detail="No such paper")
    return paper


@app.delete("/api/papers/{paper_id}")
def delete_saved_paper(paper_id: str):
    """Move a paper to the trash. It can be restored from the trash; nothing is deleted yet."""
    from biomni_ui.papers import papers as ui_papers

    if not ui_papers.trash(paper_id):
        raise HTTPException(status_code=404, detail="No such paper")
    return {"ok": True}


@app.get("/api/papers/trash")
def list_trashed_papers():
    """回收站: the papers in the trash, newest first."""
    from biomni_ui.papers import papers as ui_papers

    return {"papers": ui_papers.list_trash()}


@app.post("/api/papers/{paper_id}/restore")
def restore_saved_paper(paper_id: str):
    from biomni_ui.papers import papers as ui_papers

    if not ui_papers.restore(paper_id):
        raise HTTPException(status_code=404, detail="No such paper in the trash")
    return {"ok": True}


@app.delete("/api/papers/{paper_id}/forever")
def purge_saved_paper(paper_id: str):
    """Delete a paper for good: its record, its links and its PDF and text files. This cannot be undone."""
    from biomni_ui.papers import papers as ui_papers

    if not ui_papers.remove(paper_id):
        raise HTTPException(status_code=404, detail="No such paper")
    return {"ok": True}


@app.post("/api/papers/{paper_id}/links")
def link_saved_paper(paper_id: str, body: PaperLinkIn):
    from biomni_ui.papers import papers as ui_papers

    try:
        ok = ui_papers.link(paper_id, body.level, body.ref_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if not ok:
        raise HTTPException(status_code=404, detail="No such paper")
    return {"links": ui_papers.links_of(paper_id)}


@app.delete("/api/papers/{paper_id}/links")
def unlink_saved_paper(paper_id: str, level: str, ref_id: str):
    from biomni_ui.papers import papers as ui_papers

    ui_papers.unlink(paper_id, level, ref_id)
    return {"links": ui_papers.links_of(paper_id)}


@app.post("/api/papers/{paper_id}/pdf/fetch")
def fetch_saved_paper_pdf(paper_id: str):
    """Look for an open-access PDF for this paper now (Europe PMC, then Unpaywall when an email is set in the paper settings)."""
    from biomni_ui.papers import papers as ui_papers

    email = ui_papers.load_config()["unpaywall_email"]
    result = ui_papers.fetch_pdf(paper_id, unpaywall_email=email)
    return {**result, "paper": ui_papers.get(paper_id)}


class PdfUrlIn(BaseModel):
    url: str = Field(min_length=8, max_length=1000)


@app.post("/api/papers/{paper_id}/pdf/url")
def attach_saved_paper_pdf_from_url(paper_id: str, body: PdfUrlIn):
    """The person found the PDF's address on the publisher's page: download it and keep it for the paper."""
    from biomni_ui.papers import papers as ui_papers

    try:
        paper = ui_papers.attach_from_url(paper_id, body.url)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if paper is None:
        raise HTTPException(status_code=404, detail="No such paper")
    return paper


@app.post("/api/papers/fulltext/batch")
def start_fulltext_batch():
    """Look for the full text of every saved paper that has none, in the background (one after another)."""
    from biomni_ui.papers import papers as ui_papers

    return ui_papers.start_batch()


@app.get("/api/papers/fulltext/batch")
def fulltext_batch_progress():
    from biomni_ui.papers import papers as ui_papers

    return {**ui_papers.BATCH, "missing": len(ui_papers.missing_fulltext())}


class PdfScanIn(BaseModel):
    folder: str = Field(default="", max_length=600)
    create: bool = False  # also add the papers that a PDF with a DOI belongs to but the library does not have


@app.post("/api/papers/pdfs/scan")
def scan_pdf_folder(body: PdfScanIn):
    """Match the PDFs of a folder (the PDF folder when none is given) to the papers of the library."""
    from biomni_ui.papers import papers as ui_papers
    from biomni_ui.papers import papers_match

    try:
        return papers_match.scan_folder(body.folder or str(ui_papers.pdf_dir()), create=body.create)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.post("/api/papers/pdfs/drop")
async def drop_pdf_into_library(file: UploadFile = File(...), create: bool = Query(True)):
    """A PDF dragged onto the paper library: attached to its paper, or (with a DOI in it) the paper is added first."""
    from biomni_ui.papers import papers_match

    data = await file.read()
    if len(data) > 60 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="The PDF is larger than 60 MB")
    res = papers_match.import_pdf(file.filename or "paper.pdf", data, create=create)
    return {k: res.get(k) for k in ("status", "paper", "by", "doi", "title", "error")}


@app.get("/api/pipelines/env")
def pipelines_environment():
    """Can a Nextflow pipeline run here and what is missing (WSL on Windows, Java, Nextflow, the ways to get a pipeline's tools), plus the way the person chose."""
    from biomni_ui.tools import pipelines_env, pipelines_setup

    env = pipelines_env.check()
    acts = [{k: v for k, v in a.items() if k != "steps"} for a in pipelines_setup.actions(env)]
    return {**env, "profile": pipelines_env.chosen_profile(), "actions": acts, "setup_jobs": pipelines_setup.status(), "default_folder": pipelines_setup.DEFAULT_FOLDER}


class PipelineSetupIn(BaseModel):
    confirm: bool = False
    second_confirm: bool = False
    folder: str = Field(default="", max_length=260)


@app.post("/api/pipelines/setup/{action_id}")
def run_pipeline_setup(action_id: str, body: PipelineSetupIn):
    """Run one install step of the Pipelines page in the background (the commands were shown and confirmed in the page)."""
    from biomni_ui.tools import pipelines_env, pipelines_setup

    try:
        return pipelines_setup.start(action_id, pipelines_env.check(), body.confirm, body.second_confirm, body.folder)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


class OptionalIds(BaseModel):
    ids: list[str] = Field(default_factory=list, max_length=40)
    confirm: bool = False
    mirror: str = Field(default="official", max_length=30)


class OptionalPackIn(BaseModel):
    pack_id: str = Field(max_length=40)
    confirm: bool = False
    mirror: str = Field(default="official", max_length=30)


class OptionalFolder(BaseModel):
    path: str = Field(max_length=260)
    add: bool = True


@app.get("/api/optional")
def optional_listing():
    """The optional packages and programs of the open-source Biomni that this Windows version does not ship, for the person to choose from (biomni_ui/store/optional_packages.py)."""
    from biomni_ui.store import optional_packages

    return optional_packages.listing()


@app.post("/api/optional/preview")
def optional_preview(body: OptionalIds):
    from biomni_ui.store import optional_packages

    try:
        return optional_packages.preview(body.ids, mirror=body.mirror)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.post("/api/optional/install")
def optional_install(body: OptionalIds):
    from biomni_ui.store import optional_packages

    try:
        return optional_packages.install(body.ids, body.confirm, mirror=body.mirror)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.post("/api/optional/packs/install")
def optional_pack_install(body: OptionalPackIn):
    from biomni_ui.store import optional_packages

    try:
        return optional_packages.install_pack(body.pack_id, body.confirm, mirror=body.mirror)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.post("/api/optional/folders")
def optional_folder(body: OptionalFolder):
    from biomni_ui.store import optional_packages

    try:
        return {"folders": optional_packages.mount_folder(body.path, body.add)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


class OptionalBootstrapIn(BaseModel):
    enabled: bool


class OptionalCliInstallIn(BaseModel):
    tool_id: str
    confirm: bool = True


@app.get("/api/optional/bootstrap")
def optional_bootstrap_get():
    from biomni_ui.store import optional_packages

    return optional_packages.bootstrap_status()


@app.put("/api/optional/bootstrap")
def optional_bootstrap_put(body: OptionalBootstrapIn):
    from biomni_ui.store import optional_packages

    return optional_packages.set_bootstrap_enabled(body.enabled)


@app.post("/api/optional/cli/install")
def optional_cli_install(body: OptionalCliInstallIn):
    from biomni_ui.store import optional_packages

    try:
        return optional_packages.install_cli_tool(body.tool_id, confirmed=body.confirm)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.get("/api/pipelines/setup")
def pipeline_setup_status():
    from biomni_ui.tools import pipelines_setup

    return pipelines_setup.status()


class PipelineProfileIn(BaseModel):
    profile: str = Field(pattern="^(conda|singularity|docker|local)$")


@app.put("/api/pipelines/profile")
def set_pipeline_profile(body: PipelineProfileIn):
    from biomni_ui.tools import pipelines_env

    pipelines_env.choose_profile(body.profile)
    return {"profile": body.profile}


class PdfLinksIn(BaseModel):
    text: str = Field(min_length=8, max_length=20000)  # addresses, one per line (anything around them is ignored)
    create: bool = True


@app.post("/api/papers/pdfs/links")
def import_pdf_links(body: PdfLinksIn):
    """Full-text addresses the person pasted: each is downloaded (a PDF, or an article page that points to one) and attached to its paper by the DOI in it, or the paper is added."""
    from biomni_ui.papers import papers_match

    results = papers_match.import_links(body.text, create=body.create)
    if not results:
        raise HTTPException(status_code=400, detail="No address (starting with http:// or https://) was found in the text.")
    return {"results": results}


@app.post("/api/papers/{paper_id}/pdf")
async def upload_saved_paper_pdf(paper_id: str, request: Request):
    """The user's own PDF, sent as the request body (application/pdf)."""
    from biomni_ui.papers import papers as ui_papers

    data = await request.body()
    try:
        paper = ui_papers.save_pdf(paper_id, data, "upload")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if paper is None:
        raise HTTPException(status_code=404, detail="No such paper")
    return paper


@app.get("/api/papers/{paper_id}/pdf")
def get_saved_paper_pdf(paper_id: str, download: bool = False):
    """The paper's PDF, shown in place (the page reads it in its own viewer); `download=1` saves it instead."""
    from biomni_ui.papers import papers as ui_papers

    path = ui_papers.pdf_file(paper_id)
    if path is None:
        raise HTTPException(status_code=404, detail="No PDF saved for this paper")
    from biomni_ui.store import capabilities as _use, kb as _kb

    _use.record_user_open(_kb.paper_item(paper_id))  # the user opened it
    if download:
        return FileResponse(path, media_type="application/pdf", filename=path.name)
    return FileResponse(path, media_type="application/pdf", content_disposition_type="inline", filename=path.name)  # saved from the viewer, it keeps its name


@app.get("/api/paper-files/naming")
def paper_file_naming():
    """The rule the library's PDF files are named by, and the files that do not follow it yet."""
    from biomni_ui.papers import papers as ui_papers
    from biomni_ui.papers import pdf_names

    return {"rule": pdf_names.RULE, "folder": str(ui_papers.pdf_dir()), "index": pdf_names.INDEX_NAME, "renames": ui_papers.pdf_renames()}


@app.post("/api/paper-files/rename")
def rename_paper_files():
    """Rename the library's PDFs to the rule and rewrite the list beside them. Nothing is deleted."""
    from biomni_ui.papers import papers as ui_papers

    return ui_papers.rename_pdfs()


@app.get("/api/papers/{paper_id}/text")
def get_saved_paper_text(paper_id: str):
    from fastapi.responses import PlainTextResponse

    from biomni_ui.papers import papers as ui_papers

    path = ui_papers.text_file(paper_id)
    if path is None:
        raise HTTPException(status_code=404, detail="No article text saved for this paper")
    return PlainTextResponse(path.read_text(encoding="utf-8"))


def _helper_llm():
    """The model for short writing jobs (a key-facts card): the fast helper when there is one, else the model the agent uses."""
    fast = getattr(manager, "fast_llm_factory", None)
    llm = fast() if fast else None
    if llm is None and manager.agent_ready:
        llm = manager.agent().llm
    return llm


class PaperImportIn(BaseModel):
    format: str = Field(..., max_length=20)
    text: str = Field(..., max_length=8 * 1024 * 1024)
    label: str = Field("", max_length=120)
    project_id: str = Field("", max_length=80)
    conversation_id: str = Field("", max_length=80)


class PaperMergeIn(BaseModel):
    keep: str = Field(..., max_length=80)
    drop: str = Field(..., max_length=80)


@app.post("/api/papers/import")
def import_saved_papers(body: PaperImportIn):
    """Bring in a library from RIS, BibTeX or EndNote XML text (the user's own file). Papers the library already has are not saved twice."""
    from biomni_ui.papers import paper_import

    try:
        records = paper_import.parse(body.format.strip().lower(), body.text)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if not records:
        raise HTTPException(status_code=400, detail="No record with a title or a DOI was found in the file.")
    return paper_import.import_records(records, label=body.label, project_id=body.project_id, conversation_id=body.conversation_id)


@app.get("/api/papers/duplicates")
def saved_paper_duplicates():
    from biomni_ui.papers import papers as ui_papers

    return {"groups": ui_papers.duplicate_groups()}


class CollectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    rule: dict | None = None  # a smart collection: tags, status, year_from, year_to, journal, words, doc_type, min_rating, has_pdf


class CollectionPatch(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    paper_ids: list[str] | None = Field(default=None, max_length=2000)
    rule: dict | None = None


@app.get("/api/collections")
def list_collections_endpoint():
    """合集: the library's collections, with how many papers each holds."""
    from biomni_ui.papers import collections as ui_collections

    return {"collections": ui_collections.list_collections()}


@app.post("/api/collections")
def create_collection_endpoint(body: CollectionIn):
    from biomni_ui.papers import collections as ui_collections

    try:
        return ui_collections.create(body.name, rule=body.rule)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.patch("/api/collections/{collection_id}")
def update_collection_endpoint(collection_id: str, body: CollectionPatch):
    from biomni_ui.papers import collections as ui_collections

    try:
        out = ui_collections.update(collection_id, name=body.name, paper_ids=body.paper_ids, rule=body.rule)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if out is None:
        raise HTTPException(status_code=404, detail="Collection not found")
    return out


@app.delete("/api/collections/{collection_id}")
def delete_collection_endpoint(collection_id: str):
    """Deletes the collection only. Its papers stay in the library."""
    from biomni_ui.papers import collections as ui_collections
    from biomni_ui.store import trash

    found = next((c for c in ui_collections.list_collections() if c["id"] == collection_id), None)
    if found is None or not ui_collections.delete(collection_id):
        raise HTTPException(status_code=404, detail="Collection not found")
    trash.put("collection", found["name"], f"{found['count']} papers", {"name": found["name"], "rule": found.get("rule"), "paper_ids": [] if found.get("rule") else found["paper_ids"]})
    return {"ok": True}


class LibraryTemplateIn(BaseModel):
    title: str = Field(max_length=200)
    group: str = Field(max_length=20)
    prompt: str = Field(max_length=8000)
    yields: str = Field(default="", max_length=400)


@app.get("/api/library/templates")
def list_library_templates():
    """The templates the user saved in the library (the built-in ones are in the web app)."""
    from biomni_ui.papers import library_templates as ui_templates

    return {"templates": ui_templates.list_templates()}


@app.post("/api/library/templates")
def create_library_template(body: LibraryTemplateIn):
    from biomni_ui.papers import library_templates as ui_templates

    try:
        return ui_templates.create(body.title, body.group, body.prompt, body.yields)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.put("/api/library/templates/{template_id}")
def update_library_template(template_id: str, body: LibraryTemplateIn):
    from biomni_ui.papers import library_templates as ui_templates

    try:
        out = ui_templates.update(template_id, body.title, body.group, body.prompt, body.yields)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if out is None:
        raise HTTPException(status_code=404, detail="Template not found")
    return out


@app.delete("/api/library/templates/{template_id}")
def delete_library_template(template_id: str):
    from biomni_ui.papers import library_templates as ui_templates
    from biomni_ui.store import trash

    found = next((t for t in ui_templates.list_templates() if t["id"] == template_id), None)
    if found is None or not ui_templates.delete(template_id):
        raise HTTPException(status_code=404, detail="Template not found")
    trash.put("template", found["title"], found.get("yields", ""), {k: found[k] for k in ("title", "group", "prompt", "yields")})
    return {"ok": True}


@app.get("/api/library/trash")
def get_library_trash():
    """回收站: everything deleted from the library (papers, folders, files, websites, templates, collections), newest first."""
    from biomni_ui.store import trash

    return {"items": trash.listing()}


@app.delete("/api/library/trash")
def empty_library_trash():
    """Deletes everything in the trash for good."""
    from biomni_ui.store import trash

    return {"deleted": trash.empty()}


@app.post("/api/library/trash/{tid}/restore")
def restore_from_library_trash(tid: str):
    from biomni_ui.store import trash

    try:
        return trash.restore(tid)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e


@app.delete("/api/library/trash/{tid}")
def purge_from_library_trash(tid: str):
    """Deletes one thing in the trash for good."""
    from biomni_ui.store import trash

    if not trash.purge(tid):
        raise HTTPException(status_code=404, detail="That is not in the trash.")
    return {"ok": True}


@app.get("/api/collections/{collection_id}/papers")
def collection_papers_endpoint(collection_id: str):
    from biomni_ui.papers import collections as ui_collections
    from biomni_ui.papers import papers as ui_papers

    found = [c for c in ui_collections.list_collections() if c["id"] == collection_id]
    if not found:
        raise HTTPException(status_code=404, detail="Collection not found")
    wanted = set(found[0]["paper_ids"])
    rows = [p for p in ui_papers.list_papers(limit=5000) if str(p.get("id")) in wanted]
    return {"collection": found[0], "papers": rows}


class PaperPreviewIn(BaseModel):
    text: str = Field(min_length=1, max_length=20000)


class PaperIdsIn(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=200)


@app.post("/api/papers/preview")
def preview_papers_to_save(body: PaperPreviewIn):
    """What saving these PMIDs, DOIs or links would add, with the ones the library already has marked. Nothing is saved."""
    from biomni_ui.papers import checks

    return {"items": checks.preview(body.text, resolver)}


@app.post("/api/papers/check-retractions")
def check_papers_for_retractions(body: PaperIdsIn):
    """Ask Crossref whether the papers (by their DOI) were retracted, corrected or put under an expression of concern. Started by the user."""
    from biomni_ui.papers import checks

    return {"results": checks.check_retractions(body.ids)}


@app.post("/api/papers/complete-details")
def complete_paper_details(body: PaperIdsIn):
    """Fill in the abstract, volume, issue, pages and publisher a saved paper is missing, from its DOI or PMID. Nothing already there is changed."""
    from biomni_ui.papers import checks

    return {"results": checks.complete_details(body.ids, resolver)}


@app.post("/api/papers/verify-authors")
def verify_paper_authors(body: PaperIdsIn):
    """Replace the guessed author names of these papers by the names their DOI or PMID gives, when the two lists describe the same authors."""
    from biomni_ui.papers import checks

    return {"results": checks.verify_all(body.ids, resolver)}


@app.post("/api/papers/merge")
def merge_saved_papers(body: PaperMergeIn):
    from biomni_ui.papers import papers as ui_papers

    try:
        paper = ui_papers.merge(body.keep, body.drop)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if paper is None:
        raise HTTPException(status_code=404, detail="One of the two papers does not exist")
    return {"paper": paper}


class PatentKeyIn(BaseModel):
    lens_token: str | None = Field(None, max_length=300)


@app.get("/api/patent-keys")
def get_patent_keys():
    """Which patent sources have a token (only a short hint of it is shown)."""
    from biomni_ui.papers import patents

    return patents.status()


@app.put("/api/patent-keys")
def put_patent_keys(body: PatentKeyIn):
    from biomni_ui.papers import patents

    try:
        return patents.set_token("lens", body.lens_token)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


class IdleIn(BaseModel):
    enabled: bool | None = None
    daily_budget: int | None = Field(None, ge=0, le=500)


class IdleWatchIn(BaseModel):
    project_id: str = Field(..., max_length=80)
    query: str = Field("", max_length=200)


@app.get("/api/idle")
def get_idle():
    from biomni_ui.agent import idle

    return idle.settings()


@app.put("/api/idle")
def put_idle(body: IdleIn):
    from biomni_ui.agent import idle

    return idle.save_settings(body.enabled, body.daily_budget)


@app.put("/api/idle/watch")
def put_idle_watch(body: IdleWatchIn):
    from biomni_ui.agent import idle

    try:
        idle.set_watch(body.project_id, body.query)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return idle.settings()


@app.delete("/api/idle/watch/{project_id}")
def delete_idle_watch(project_id: str):
    from biomni_ui.agent import idle

    if not idle.unwatch(project_id):
        raise HTTPException(status_code=404, detail="That project is not watched")
    return idle.settings()


@app.post("/api/idle/run")
def run_idle_now():
    """Run the idle work now (the digests that are due, and the reviews the budget allows) instead of waiting for the next check."""
    from biomni_ui.agent import idle

    return idle.run_due(lambda: _helper_llm(), now=None)


@app.get("/api/papers/{paper_id}/card")
def get_paper_card(paper_id: str):
    from biomni_ui.papers import paper_cards

    return {"card": paper_cards.get(paper_id)}


@app.post("/api/papers/{paper_id}/card")
def make_paper_card(paper_id: str):
    """Write the key-facts card from the paper's saved full text (the model reads it once; the user can then correct it)."""
    from biomni_ui.papers import paper_cards

    llm = _helper_llm()
    if llm is None:
        raise HTTPException(status_code=400, detail="Connect a model first (Settings → Models); the card is written by it.")
    try:
        return {"card": paper_cards.make(paper_id, llm)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.put("/api/papers/{paper_id}/card")
def edit_paper_card(paper_id: str, body: dict = Body(...)):
    from biomni_ui.papers import paper_cards, papers as ui_papers

    card = paper_cards.edit(paper_id, body)
    if card is None:
        raise HTTPException(status_code=404, detail="No card for this paper yet. Make one first.")
    ui_papers._index(paper_id)
    return {"card": card}


@app.delete("/api/papers/{paper_id}/card")
def delete_paper_card(paper_id: str):
    from biomni_ui.papers import paper_cards, papers as ui_papers

    if not paper_cards.delete(paper_id):
        raise HTTPException(status_code=404, detail="No card for this paper")
    ui_papers._index(paper_id)
    return {"ok": True}


# ---- knowledge base (kb.py): the saved papers and the files of the folders, in one index -----------------------------------

class KbLinkIn(BaseModel):
    id: str = Field(min_length=3, max_length=600)
    level: str = Field(max_length=20)
    ref_id: str = Field(min_length=1, max_length=80)


def _kb_scope(level: str, ref_id: str) -> tuple[str | None, str | None]:
    if level in ("project", "conversation") and ref_id:
        return level, ref_id
    return None, None


@app.get("/api/kb/search")
def kb_search(q: str = "", kind: str = "", level: str = "", ref_id: str = "", limit: int = 30):
    from biomni_ui.store import kb

    lv, rid = _kb_scope(level, ref_id)
    return {"results": kb.search(q, kind=kind, level=lv, ref_id=rid, limit=max(1, min(limit, 100)))}


class MountIn(BaseModel):
    kind: str
    ref: str
    project_id: str = ""
    mounted: bool | None = None
    base: bool | None = None


@app.get("/api/mounts")
def get_mounts(project_id: str = ""):
    """What a project works with, by kind: skills, MCP servers, database connectors, local apps, datasets and the agent's own tools (in groups). Each carries `base` (on every project
    unless it is taken off), `mounted` (on this project), a `category` where there is one, and `stats` (its track record: calls, how often it worked, how fast, its score)."""
    from biomni_ui.agent import tool_groups
    from biomni_ui.store import capabilities, connectors, local_apps, mounts
    from biomni_ui.tools import mcp_client

    pid = project_id or "quick"
    state = mounts.state(pid)

    def flags(kind: str, ref: str) -> dict:
        s = state.get(f"{kind}:{ref}") or {}
        base = bool(s.get("base", mounts.default_base(kind, ref)))
        return {"base": base, "mounted": bool(s.get("mounted", base))}

    def stats(kind: str, **pick) -> dict | None:
        try:
            return capabilities.summary(kind, **pick)
        except Exception:  # noqa: BLE001 - the record is an aid
            return None

    skill_rows = [{"id": s["id"], "title": s.get("title") or s["id"], "description": s.get("description", ""), "source": s.get("source", ""), "enabled": bool(s.get("enabled", True)),
                   "category": s.get("category") or "", "stats": stats("skill", names=[s["id"]]), **flags("skill", s["id"])} for s in skills.list()]
    mcp_kind = {"biorxiv": "Literature", "wiley": "Literature", "notion": "Notes", "clinical-trials": "Database", "chembl": "Database", "patsnap": "Patents"}
    mcp_twin = {"clinical-trials": "clinicaltrials", "chembl": "chembl"}  # a remote server that the app also has as a built-in database connector
    connector_ids = {c["id"] for c in connectors.listing()}
    mcp_rows = [{"id": s["id"], "name": s.get("name", s["id"]),
                 "note": s.get("note", "") + ("（内置数据库连接器里也有，两者可以并存）" if mcp_twin.get(s["id"]) in connector_ids else ""),
                 "enabled": bool(s.get("enabled")), "category": mcp_kind.get(s["id"], ""), "stats": stats("mcp", prefix=f"{s['id']}/"), **flags("mcp", s["id"])} for s in mcp_client.listing()]
    mcp_names = {m["id"]: m["name"] for m in mcp_rows}
    twin_of = {v: k for k, v in mcp_twin.items()}  # the built-in connector -> the MCP server of the same database
    connector_rows = [{"id": c["id"], "title": c["title"], "tools": len(c["tools"]), "enabled": c["enabled"], "category": c.get("kind") or "",
                       "mcp_twin": mcp_names.get(twin_of.get(c["id"], ""), ""),
                       "stats": stats("tool", names=list(c["tools"])) or stats("database", names=list(c["tools"])), **flags("connector", c["id"])} for c in connectors.listing()]
    app_rows = [{"id": a["id"], "name": a["name"], "kind": a.get("kind", ""), "category": a.get("kind", ""), "base": a.get("base", False), "mounted": a["mounted"], "uses": a.get("uses", 0),
                 "stats": stats("app", names=[f"local:{a['id']}"])} for a in local_apps.listing(pid)]
    dataset_rows: list[dict] = []
    if manager.agent_ready:  # the data lake catalogue is read from the agent; until it is loaded the list is empty
        from biomni_ui.store import availability

        lake = availability.data_folder()
        for name, desc in dict(getattr(manager.agent(), "data_lake_dict", {}) or {}).items():
            ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
            dataset_rows.append({"id": name, "title": name, "description": " ".join(str(desc or "").split())[:300], "category": ext, "missing": not (lake / name).exists(),
                                 "stats": stats("dataset", names=[name]), **flags("dataset", name)})
    from biomni_ui.agent import native_agent

    tool_names = [str(t.get("name") or "") for t in [*native_agent.ALL_TOOLS, *native_agent.SEARCH_FUNCS]]
    tool_rows = []
    for g in tool_groups.GROUPS:
        member = sorted(set(tool_groups.members(g["id"], tool_names)) | {t for t in g["tools"] if not t.endswith("*")})
        tool_rows.append({"id": g["id"], "title": g["title"], "description": g["description"], "category": g["category"], "protected": g["protected"], "tools": member,
                          "stats": stats("tool", names=member), **flags("tool", g["id"])})
    return {"project_id": pid, "skills": skill_rows, "mcp": mcp_rows, "connectors": connector_rows, "apps": app_rows, "datasets": dataset_rows, "tools": tool_rows,
            "auto_mount": mounts.auto_enabled()}


@app.put("/api/mounts")
def put_mount(body: MountIn):
    """Change one resource: `base` makes it a base resource (every project) or an optional one; `mounted` mounts it on, or takes it off, the project."""
    from biomni_ui.store import local_apps, mounts

    if body.kind not in mounts.KINDS:
        raise HTTPException(status_code=400, detail="Unknown kind")
    if body.base is not None:
        mounts.set_base(body.kind, body.ref, body.base)
    if body.mounted is not None:
        if body.kind == "app":
            if not local_apps.mount(body.project_id, body.ref, body.mounted):
                raise HTTPException(status_code=404, detail="No such app")
        else:
            mounts.set_mount(body.project_id, body.kind, body.ref, body.mounted)
    return get_mounts(body.project_id)


def _tool_descriptions() -> dict[str, str]:
    """name -> one-line description for the agent's own tools and the specialist functions (what the detail panel lists under a group)."""
    from biomni_ui.agent import native_agent

    out: dict[str, str] = {}
    try:
        from biomni_ui.tools import biomni_tools

        for t in biomni_tools.catalog():
            out[str(t.get("name") or "")] = " ".join(str(t.get("description") or "").split())
    except Exception:  # noqa: BLE001 - a missing catalogue only leaves the lines without text
        pass
    for t in [*native_agent.ALL_TOOLS, *native_agent.SEARCH_FUNCS]:
        out[str(t.get("name") or "")] = " ".join(str(t.get("description") or "").split())
    return out


@app.get("/api/mounts/detail")
def mount_detail(kind: str, ref: str, project_id: str = ""):
    """One resource in full, the same shape for every kind: what it is (`fields`), what is in it (`items`: a group's tools, an MCP server's tools), the long text if it has
    one (`body`: a skill's steps) and whether it can be edited."""
    from biomni_ui.agent import tool_groups
    from biomni_ui.store import connectors, local_apps, mounts
    from biomni_ui.tools import mcp_client

    if kind not in mounts.KINDS:
        raise HTTPException(status_code=400, detail="Unknown kind")
    row = next((r for r in (get_mounts(project_id).get({"skill": "skills", "mcp": "mcp", "connector": "connectors", "app": "apps", "dataset": "datasets", "tool": "tools"}[kind]) or []) if r["id"] == ref), None)
    if row is None:
        raise HTTPException(status_code=404, detail="No such resource")
    title = str(row.get("title") or row.get("name") or ref)
    detail: dict = {"kind": kind, "id": ref, "title": title, "description": str(row.get("description") or row.get("text") or row.get("note") or ""), "category": str(row.get("category") or ""),
                    "source": "", "fields": [], "items": [], "items_note": "", "body": "", "editable": False,
                    "base": bool(row.get("base")), "mounted": bool(row.get("mounted")), "stats": row.get("stats")}
    fields: list[dict] = detail["fields"]
    descriptions = _tool_descriptions() if kind in ("connector", "tool") else {}

    if kind == "skill":
        s = skills.get(ref) or {}
        detail["source"] = str(s.get("source") or "")
        detail["editable"] = s.get("source") == "mine"
        detail["body"] = str(s.get("body") or "")
        for label, key in (("When to use", "when_to_use"), ("Not for", "avoid"), ("Main dependencies", "uses"), ("Upstream / downstream", "chain")):
            if s.get(key):
                fields.append({"label": label, "value": str(s[key])})
    elif kind == "connector":
        group = next((g for g in connectors.GROUPS if g["id"] == ref), None) or {"tools": []}
        detail["items"] = [{"name": n, "text": descriptions.get(n, "")} for n in group["tools"]]
        fields.append({"label": "Switched on", "value": "yes" if row.get("enabled") else "no"})
        if row.get("mcp_twin"):
            fields.append({"label": "Also connected as", "value": f"{row['mcp_twin']} (MCP)"})
    elif kind == "tool":
        detail["items"] = [{"name": n, "text": descriptions.get(n, "")} for n in row.get("tools", [])]
        group = next((g for g in tool_groups.GROUPS if g["id"] == ref), None) or {}
        if group.get("protected"):
            fields.append({"label": "Protected", "value": "the agent cannot work without it"})
    elif kind == "mcp":
        server = next((s for s in mcp_client.listing() if s["id"] == ref), None)
        if server is not None:
            fields.append({"label": "Address", "value": str(server.get("url") or "")})  # the stored address never holds the key
            fields.append({"label": "Switched on", "value": "yes" if server.get("enabled") else "no"})
            if server.get("enabled"):
                full = next((s for s in mcp_client._load() if s.get("id") == ref), server)  # the stored record, with the key a call needs
                try:
                    detail["items"] = [{"name": str(t.get("name") or ""), "text": " ".join(str(t.get("description") or "").split())[:300]} for t in mcp_client.tools_of(full)]
                except Exception as e:  # noqa: BLE001 - the server may be down; the rest of the page still holds
                    detail["items_note"] = f"Could not read the tools: {mcp_client.scrub(str(e), str(full.get('key') or ''))[:160]}"
            else:
                detail["items_note"] = "Switch the connection on to see its tools."
    elif kind == "dataset":
        fields.append({"label": "File type", "value": str(row.get("category") or "")})
        detail["description"] = " ".join(str(dict(getattr(manager.agent(), "data_lake_dict", {}) or {}).get(ref) or "").split()) if manager.agent_ready else detail["description"]
    elif kind == "app":
        app_row = next((a for a in local_apps.listing(project_id or "quick") if a["id"] == ref), None) or {}
        detail["source"] = str(app_row.get("source") or "")
        fields.append({"label": "Path", "value": str(app_row.get("path") or "")})
        fields.append({"label": "Started", "value": f"{app_row.get('uses', 0)}×"})
        if app_row.get("actions"):
            fields.append({"label": "Can do", "value": ", ".join(app_row["actions"])})
    detail["fields"] = [f for f in fields if f["value"]]
    return detail


from biomni_ui.automation import run_styles as _run_styles  # noqa: E402


def _start_in_conversation(prompt: str, conversation_id: str):
    return manager.start(prompt, conversation_id, "", mode="auto")


def _judge_goal(goal: str, answer: str) -> dict:
    llm = _helper_llm()
    return assist.judge_goal(llm, goal, answer) if llm is not None else {}


_run_styles.START = _start_in_conversation
_run_styles.JUDGE = _judge_goal
_run_styles.RUNNING = lambda conversation_id: manager.running_in(conversation_id)


class RunStyleIn(BaseModel):
    conversation_id: str = Field(min_length=1, max_length=64)
    kind: str = Field(pattern="^(goal|loop)$")
    text: str = Field(min_length=1, max_length=20000)
    max_rounds: int = Field(default=5, ge=1, le=12)  # goal: follow-up rounds at most
    minutes: int = Field(default=60, ge=1, le=7 * 24 * 60)  # loop: every N minutes
    max_runs: int = Field(default=10, ge=1, le=200)  # loop: runs at most, the first one included


@app.post("/api/run-style")
def set_run_style(body: RunStyleIn):
    """Goal mode or loop mode for a conversation (see automation/run_styles.py): the first task has just been started in it by the page."""
    try:
        if body.kind == "goal":
            _run_styles.set_goal(body.conversation_id, body.text, body.max_rounds)
        else:
            _run_styles.set_loop(body.conversation_id, body.text, body.minutes, body.max_runs, first_ran=True)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return _run_styles.state(body.conversation_id)


@app.get("/api/run-style")
def get_run_style(conversation_id: str):
    return _run_styles.state(conversation_id)


@app.delete("/api/run-style")
def stop_run_style(conversation_id: str, kind: str):
    try:
        _run_styles.stop(conversation_id, kind)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return _run_styles.state(conversation_id)


from biomni_ui.agent import jobs as _jobs_mod  # noqa: E402


@app.get("/api/background-jobs")
def list_background_jobs(conversation_id: str = ""):
    """The background jobs of a conversation (or all), newest first, each with the end of its output."""
    rows = _jobs_mod.listing(conversation_id or None, 40)
    return {"jobs": [{**{k: j.get(k) for k in ("id", "conversation", "title", "status", "started", "ended", "exit", "log")}, "tail": _jobs_mod.tail(j, 600)} for j in rows]}


@app.post("/api/background-jobs/{job_id}/stop")
def stop_background_job(job_id: str):
    if not _jobs_mod.stop(job_id):
        raise HTTPException(status_code=404, detail="No such running job")
    return {"ok": True}


class OrganiseIn(BaseModel):
    kind: str
    project_id: str = ""


@app.post("/api/mounts/organise")
def organise_mounts(body: OrganiseIn):
    """Sort one kind by use: what has been used (and the user's own skills) becomes base, everything else an extension that the agent still reaches on demand. The track record
    decides, so run it when there is one; each flag can be changed back on the mounts page."""
    from biomni_ui.store import mounts

    if body.kind not in ("skill", "dataset", "connector"):
        raise HTTPException(status_code=400, detail="Only skills, datasets and database connectors can be sorted by use")
    rows = get_mounts(body.project_id)[{"skill": "skills", "dataset": "datasets", "connector": "connectors"}[body.kind]]
    used = [r for r in rows if r.get("stats")]
    if not used:
        raise HTTPException(status_code=409, detail="Nothing of this kind has been used yet, so there is nothing to sort by")
    for r in rows:
        keep = bool(r.get("stats")) or r.get("source") == "mine"
        mounts.set_base(body.kind, r["id"], keep)
    return get_mounts(body.project_id)


@app.get("/api/conversations/{conversation_id}/library")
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


@app.get("/api/kb/items")
def kb_items(kind: str = "", level: str = "", ref_id: str = "", limit: int = 200):
    from biomni_ui.store import kb

    lv, rid = _kb_scope(level, ref_id)
    return kb.items(kind=kind, level=lv, ref_id=rid, limit=max(1, min(limit, 500)))


@app.get("/api/kb/item")
def kb_item(id: str):
    from biomni_ui.store import kb

    try:
        row = kb.get(id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if row is None:
        raise HTTPException(status_code=404, detail="No such item")
    return {**row, "links": kb.links_of(id)}


@app.get("/api/kb/text")
def kb_text(id: str):
    from fastapi.responses import PlainTextResponse

    from biomni_ui.store import kb

    try:
        body = kb.text(id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return PlainTextResponse(body[:200000])


@app.post("/api/kb/links")
def kb_link(body: KbLinkIn):
    from biomni_ui.store import kb

    try:
        ok = kb.link(body.id, body.level, body.ref_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if not ok:
        raise HTTPException(status_code=404, detail="No such item")
    return {"links": kb.links_of(body.id)}


@app.delete("/api/kb/links")
def kb_unlink(id: str, level: str, ref_id: str):
    from biomni_ui.store import kb

    try:
        kb.unlink(id, level, ref_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"links": kb.links_of(id)}


@app.post("/api/kb/rebuild")
def kb_rebuild():
    """Rebuild the index from the papers, the folders and the Notion pages (nothing is removed from them)."""
    from biomni_ui.store import kb

    return kb.rebuild()


# ---- Notion (notion.py): the pages the user shares with an integration, read only when the user asks ------------------------

class NotionTokenIn(BaseModel):
    token: str = Field(default="", max_length=300)


@app.get("/api/notion")
def notion_status():
    from biomni_ui.store import notion

    return notion.status()


@app.put("/api/notion/token")
def notion_connect(body: NotionTokenIn):
    """Checks the integration token with Notion and keeps it on this computer. The token is never sent back."""
    from biomni_ui.store import notion

    try:
        return notion.connect(body.token)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.post("/api/notion/sync")
def notion_sync():
    """Starts reading the shared pages in the background. The page polls GET /api/notion for the progress."""
    from biomni_ui.store import notion

    try:
        return notion.start_sync()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.delete("/api/notion")
def notion_disconnect():
    """Forgets the token and the local copies of the pages. Nothing in Notion changes."""
    from biomni_ui.store import notion

    try:
        return notion.disconnect()
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e


@app.get("/api/paper-settings")
def get_papers_config():
    from biomni_ui.papers import papers as ui_papers

    return ui_papers.public_config()


@app.put("/api/paper-settings")
def put_papers_config(body: PaperConfigIn):
    from biomni_ui.papers import papers as ui_papers

    try:
        return ui_papers.save_config(body.model_dump(exclude_unset=True))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


class ZoteroPushIn(BaseModel):
    paper_ids: list[str] = Field(default_factory=list, max_length=200)
    level: str = Field(default="", max_length=20)  # or every paper of a project or conversation
    ref_id: str = Field(default="", max_length=80)


@app.post("/api/papers/zotero/test")
def test_zotero():
    from biomni_ui.papers import zotero_sync

    try:
        return zotero_sync.test_connection()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


class CslStyleIn(BaseModel):
    xml: str = Field(min_length=20, max_length=1024 * 1024)


@app.get("/api/library/csl-styles")
def list_csl_styles(q: str = "", limit: int = 40):
    """The citation styles: the ones researchers ask for most, the user's own, and a search over all ~10,000 (APA, Nature, GB/T 7714, a journal's own…)."""
    from biomni_ui.papers import csl_render

    if not csl_render.available():
        return {"available": False, "common": [], "mine": [], "results": [], "total": 0}
    return {"available": True, "common": csl_render.common(), "mine": csl_render.mine(), "results": csl_render.search(q, max(1, min(limit, 200))),
            "total": len(csl_render.catalog())}


@app.post("/api/library/csl-styles")
def add_csl_style(body: CslStyleIn):
    """Keep a .csl style file of the user's own (a journal's style that is not in the package). It is checked on a sample paper first."""
    from biomni_ui.papers import csl_render

    try:
        return csl_render.add_style(body.xml)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.delete("/api/library/csl-styles/{style_id}")
def delete_csl_style(style_id: str):
    from biomni_ui.papers import csl_render

    if not csl_render.remove_style(style_id):
        raise HTTPException(status_code=404, detail="No such style of your own")
    return {"ok": True}


@app.get("/api/papers/cite")
def cite_saved_papers(ids: str, style: str = "apa"):
    """The references of the chosen papers in a citation style, as plain text and as HTML (italics kept, for pasting into Word)."""
    from biomni_ui.papers import csl_render
    from biomni_ui.papers import papers as ui_papers

    chosen = [i for i in ids.split(",") if i.strip()][:2000]
    if not chosen:
        raise HTTPException(status_code=400, detail="Choose at least one paper.")
    rows = ui_papers.list_papers(limit=5000, ids=chosen)
    order = {pid: i for i, pid in enumerate(chosen)}
    rows.sort(key=lambda r: order.get(r["id"], 0))
    try:
        text = csl_render.render(rows, style)
        html = csl_render.render(rows, style, html=True)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"style": style, "count": len(rows), "text": "\n".join(text), "html": "<br>\n".join(html)}


class ZoteroPullIn(BaseModel):
    with_pdfs: bool = False
    limit: int = Field(default=200, ge=1, le=1000)
    project_id: str = Field(default="", max_length=80)


@app.post("/api/papers/zotero/pull")
def pull_from_zotero(body: ZoteroPullIn):
    """Bring the newest items of the user's Zotero library into the paper library. Papers already in the library are not saved twice."""
    from biomni_ui.papers import zotero_sync

    try:
        return zotero_sync.pull(body.limit, body.project_id, with_pdfs=body.with_pdfs)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.post("/api/papers/zotero/push")
def push_to_zotero(body: ZoteroPushIn):
    """Copy papers to the user's Zotero library: the ones listed, or all of a project or conversation."""
    from biomni_ui.papers import papers as ui_papers
    from biomni_ui.papers import zotero_sync

    ids = list(body.paper_ids)
    lv, rid = _paper_scope(body.level, body.ref_id)
    if not ids and lv:
        ids = [p["id"] for p in ui_papers.list_papers(level=lv, ref_id=rid, limit=200)]
    if not ids:
        raise HTTPException(status_code=400, detail="Choose the papers to push.")
    try:
        results = zotero_sync.push(ids)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"results": results, "pushed": sum(r["status"] == "pushed" for r in results)}


@app.get("/api/papers/{paper_id}/structure")
def paper_structure(paper_id: str, format: str = "json"):
    """P2-3: the structure of a saved paper's PDF: sections, tables with their captions, figure captions, and the text in reading order.
    `format=markdown` gives just the text (headings, body and tables as Markdown)."""
    from fastapi.responses import PlainTextResponse

    from biomni_ui.core import pdf_structure
    from biomni_ui.papers import papers as ui_papers

    pdf = ui_papers.pdf_file(paper_id)
    if pdf is None:
        raise HTTPException(status_code=404, detail="This paper has no saved PDF.")
    try:
        result = pdf_structure.extract(str(pdf))
    except Exception as e:  # a damaged or protected file
        raise HTTPException(status_code=422, detail=f"The PDF could not be read ({type(e).__name__}).") from e
    if format == "markdown":
        return PlainTextResponse(result["text"], media_type="text/markdown; charset=utf-8")
    return result


@app.get("/api/papers/graph")
def paper_citation_graph(id: str, limit: int = 15):
    """P1-6: what a paper cites and what cites it (OpenAlex), one hop each way. `id` is a DOI, a PMID or an OpenAlex id; ask again with
    another node's id to make it the centre."""
    from biomni_ui.papers import citation_graph

    try:
        return citation_graph.graph(id, limit)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:  # OpenAlex unreachable or slow: say so, the library itself is unaffected
        raise HTTPException(status_code=502, detail=f"OpenAlex could not be reached ({type(e).__name__}).") from e


@app.get("/api/papers/export")
def export_saved_papers(format: str = "bibtex", status: str | None = None, level: str = "", ref_id: str = "", ids: str = "", inline: bool = False):
    """The library (or one status, one project or conversation, or the papers in `ids`, comma separated) as BibTeX, RIS, CSL-JSON, GB/T 7714, APA,
    IEEE, Vancouver or Harvard. `inline=true` shows it in the page (to copy citations) instead of downloading a file."""
    from fastapi.responses import Response

    from biomni_ui.papers import papers as ui_papers

    fmt = {"bibtex": "bibtex", "bib": "bibtex", "ris": "ris", "csl": "csl", "csl-json": "csl", "gbt": "gbt", "gb/t": "gbt", "gb/t7714": "gbt"}.get(format.lower(), format.lower())
    lv, rid = _paper_scope(level, ref_id)
    chosen = [i for i in ids.split(",") if i.strip()][:2000] if ids.strip() else None
    try:
        text, media, ext = ui_papers.export(fmt, status, lv, rid, ids=chosen)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    disposition = "inline" if inline else f'attachment; filename="papers.{ext}"'
    return Response(content=text, media_type=media, headers={"Content-Disposition": disposition})


@app.get("/api/office-text")
def get_office_text(p: str = Query(...), start: int = Query(0, ge=0), max_chars: int = Query(60000, ge=1000, le=200000)):
    """The text of a .docx, .pptx, .xlsx, .pdf, .csv or .txt result, for the preview (U10). The same reader the agent uses, with the same guard."""
    real = files.resolve(p, manager.roots)
    if real is None:
        raise HTTPException(status_code=404, detail="File not found or access is not allowed")
    from biomni_ui import office as office_tools  # imported here: the preview is the only page that needs it
    return {"name": real.name, "text": office_tools.read_office(str(real), start, max_chars)}


@app.get("/api/files/sheet")
def get_file_as_sheet(p: str = Query(...), sheet: str = Query("", max_length=120), start: int = Query(0, ge=0), q: str = Query("", max_length=200)):
    """A spreadsheet (.xlsx, .xlsm, .xls, .csv, .tsv) as rows of cells with their look, a page at a time, with a search over the whole sheet (sheet_view.py)."""
    from biomni_ui.results import sheet_view

    real = files.resolve(p, manager.roots)
    if real is None:
        raise HTTPException(status_code=404, detail="File not found or access is not allowed")
    try:
        return sheet_view.view(real, sheet, start, query=q)
    except RuntimeError as e:
        raise HTTPException(status_code=501, detail=str(e)) from e
    except Exception as e:  # a damaged or locked file: said, not a crash
        raise HTTPException(status_code=400, detail=f"The spreadsheet could not be read: {type(e).__name__}: {str(e)[:200]}") from e


def _reviewable(p: str) -> Path:
    real = files.resolve(p, manager.roots)
    if real is None:
        raise HTTPException(status_code=404, detail="File not found or access is not allowed")
    return real


def _reviewer() -> str:
    """The name comments and tracked changes are signed with: the user's, from Settings."""
    profile = (prefs_store.load() or {}).get("profile") or {}
    last, first = str(profile.get("last_name") or "").strip(), str(profile.get("first_name") or "").strip()
    chinese = any("一" <= ch <= "鿿" for ch in last + first)
    return (last + first if chinese else " ".join(x for x in (first, last) if x)) or "审阅者"


@app.get("/api/files/docx")
def get_word_review(p: str = Query(...)):
    """A Word file as the page reviews it: text, comments and tracked changes (docx_review.py)."""
    from biomni_ui.results import docx_review

    try:
        return docx_review.read(_reviewable(p))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


class WordChangeIn(BaseModel):
    p: str = Field(min_length=1, max_length=1000)
    op: str = Field(pattern="^(comment|replace|accept|reject|accept_all|reject_all|delete_comment)$")
    version: str = Field(default="", max_length=40)
    para: int = -1
    start: int = Field(default=0, ge=0)
    quote: str = Field(default="", max_length=20000)
    text: str = Field(default="", max_length=20000)
    id: str = Field(default="", max_length=40)


@app.post("/api/files/docx")
def change_word_file(body: WordChangeIn):
    """Add a comment or a tracked change to a Word file, or accept / reject changes. The file as it was is kept beside it before the first change."""
    from biomni_ui.results import docx_review

    try:
        return docx_review.change(_reviewable(body.p), body.op, version=body.version, para=body.para, start=body.start, quote=body.quote, text=body.text, ident=body.id,
                                  author=_reviewer())
    except docx_review.Changed as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


def _pdf_to_review(p: str, paper: str) -> tuple[Path, Path]:
    """(the PDF, where its untouched copy goes) for a result or library file (`p`) or a paper of the paper library (`paper`)."""
    if paper:
        from biomni_ui.papers import papers as ui_papers

        path = ui_papers.pdf_file(paper)
        if path is None:
            raise HTTPException(status_code=404, detail="No PDF saved for this paper")
        return path, ROOT / "ui_data" / "papers_pdf_originals" / path.name  # kept apart, so the paper folder holds one file per paper
    real = _reviewable(p)
    from biomni_ui.results import docx_review

    original = real if real.stem.endswith(docx_review.BACKUP_MARK) else docx_review.backup_path(real)
    return real, original


@app.get("/api/pdf-review")
def get_pdf_review(p: str = Query("", max_length=1000), paper: str = Query("", max_length=64)):
    """A PDF as the page annotates it: page sizes and annotations (pdf_review.py)."""
    from biomni_ui.results import pdf_review

    try:
        return pdf_review.read(_pdf_to_review(p, paper)[0])
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.get("/api/pdf-review/page")
def get_pdf_page(n: int = Query(..., ge=0), zoom: float = Query(1.5, ge=0.3, le=5), p: str = Query("", max_length=1000), paper: str = Query("", max_length=64)):
    from biomni_ui.results import pdf_review

    try:
        data = pdf_review.picture(_pdf_to_review(p, paper)[0], n, zoom)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return Response(content=data, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})  # the address carries the file's version


@app.get("/api/pdf-review/words")
def get_pdf_words(n: int = Query(..., ge=0), p: str = Query("", max_length=1000), paper: str = Query("", max_length=64)):
    from biomni_ui.results import pdf_review

    try:
        return {"words": pdf_review.words(_pdf_to_review(p, paper)[0], n)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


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


@app.post("/api/pdf-review")
def change_pdf(body: PdfChangeIn):
    """Add or delete an annotation in a PDF. The file as it was is kept before the first change."""
    from biomni_ui.results import pdf_review

    path, original = _pdf_to_review(body.p, body.paper)
    try:
        return pdf_review.change(path, body.op, original=original, version=body.version, page=body.page, first=body.first, last=body.last, kind=body.kind, text=body.text,
                                 point=body.point, xref=body.xref, author=_reviewer())
    except pdf_review.Changed as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.get("/api/files/pdf")
def get_file_as_pdf(p: str = Query(...)):
    """A Word, PowerPoint or Excel file drawn as pages (a PDF made with LibreOffice and kept in a cache). 501 where LibreOffice is not installed: the page then shows the text."""
    from biomni_ui.results import office_pdf

    real = files.resolve(p, manager.roots)
    if real is None:
        raise HTTPException(status_code=404, detail="File not found or access is not allowed")
    try:
        pdf = office_pdf.to_pdf(real)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status_code=501, detail=str(e)) from e
    return FileResponse(pdf, media_type="application/pdf")


@app.get("/api/files")
def get_file(p: str = Query(...), download: bool = False):
    real = files.resolve(p, manager.roots)
    if real is None:
        raise HTTPException(status_code=404, detail="File not found or access is not allowed")
    headers = {"Content-Security-Policy": "sandbox"} if real.suffix.lower() == ".html" else {}
    return FileResponse(real, headers=headers, filename=real.name if download else None)


@app.get("/api/files/chem")
def chem_page(p: str = Query(...), offset: int = Query(0, ge=0), limit: int = Query(24, ge=1, le=60)):
    """The 2D drawings of one block of molecules in a .smi/.smiles result (see chem_view.py)."""
    from biomni_ui.results import chem_view

    real = files.resolve(p, manager.roots)
    if real is None or real.suffix.lower() not in chem_view.SUFFIXES:
        raise HTTPException(status_code=404, detail="File not found or access is not allowed")
    try:
        return chem_view.page(real, offset, limit)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


EDITABLE = (".md", ".txt")  # result text the Results panel can save from the app (the manuscript editor)


class FileTextIn(BaseModel):
    path: str = Field(min_length=1, max_length=500)
    text: str = Field(max_length=2_000_000)


@app.put("/api/conversations/{cid}/file-text")
def save_file_text(cid: str, body: FileTextIn):
    """Save an edited result (.md or .txt) of this session. What the file held is kept as a version first, so an edit can be undone
    from 'Details and versions'. A file outside the session folder, or of another type, is not written."""
    from biomni_ui.store import versions

    folder = _session_folder(cid)
    real = (folder / _in_session(folder, body.path)).resolve()
    if real.suffix.lower() not in EDITABLE or not real.is_file() or not real.is_relative_to(folder.resolve()):
        raise HTTPException(status_code=404, detail="No such file to edit")
    versions.record(folder, real, None, "before an edit in the app")
    tmp = real.with_name(real.name + ".tmp")
    tmp.write_text(body.text, encoding="utf-8")
    tmp.replace(real)
    version = versions.record(folder, real, None, "edited in the app")
    return {"ok": True, "version": version}


class OpenIn(BaseModel):
    path: str
    action: str = "open"  # "open": the program this machine uses for that file type; "folder": show it in the file manager


@app.post("/api/open")
def open_on_this_machine(body: OpenIn, request: Request):
    """Open a result file with the default program, or show it in its folder. The app runs on the user's own computer; only requests from it are served."""
    if not request.client or request.client.host not in ("127.0.0.1", "::1", "localhost"):
        raise HTTPException(status_code=403, detail="Files can only be opened on the computer running this app")
    real = files.resolve(body.path, manager.roots)
    if real is None:
        raise HTTPException(status_code=404, detail="File not found or access is not allowed")
    try:
        if body.action == "folder":
            subprocess.Popen(["explorer", f"/select,{real}"])
        else:
            os.startfile(str(real))  # type: ignore[attr-defined]  # Windows: the associated program
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Could not open: {type(e).__name__}: {e}") from e
    return {"ok": True, "path": str(real)}


def _upload_dir(scope: str | None = None) -> Path:
    """The uploads folder, or one conversation's folder inside it (scope = conversation id or draft id)."""
    d = Path(_config().path) / "uploads"
    if scope is not None:
        try:
            d = d / files.safe_scope(scope)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
    d.mkdir(parents=True, exist_ok=True)
    return d


def _upload_rows(folder: Path, scope: str) -> list[dict]:
    rows = []
    for p in folder.iterdir():
        if p.is_file() and p.suffix.lower() in files.ALLOWED_EXT:
            row = files.describe(p.resolve())
            row["scope"] = scope
            row["rel"] = p.name if scope == "" else f"{scope}/{p.name}"  # what a project's file list stores
            rows.append(row)
    return rows


@app.get("/api/uploads")
def list_uploads(scope: str | None = None):
    """With a scope: that conversation's (or draft's) files only, which is what its drive shows. Without one: every upload, for the Settings lists."""
    if scope is not None:
        return sorted(_upload_rows(_upload_dir(scope), files.safe_scope(scope)), key=lambda x: -x["mtime"])
    base = _upload_dir()
    rows = _upload_rows(base, "")
    for sub in base.iterdir():
        if sub.is_dir():
            rows += _upload_rows(sub, sub.name)
    return sorted(rows, key=lambda x: -x["mtime"])


@app.post("/api/uploads")
async def upload_file(file: UploadFile = File(...), scope: str | None = None):
    try:
        name = files.safe_upload_name(file.filename or "")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    dest = _upload_dir(scope or files.UNFILED) / name
    size = 0
    try:
        with dest.open("wb") as f:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > files.MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="File is larger than 100 MB")
                f.write(chunk)
    except HTTPException:
        dest.unlink(missing_ok=True)
        raise
    row = files.describe(dest.resolve())
    row["scope"] = dest.parent.name
    row["rel"] = f"{dest.parent.name}/{dest.name}"
    return row


@app.delete("/api/uploads/{name}")
def delete_upload(name: str, scope: str | None = None):
    try:
        safe = files.safe_upload_name(name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    target = _upload_dir(scope or files.UNFILED) / safe
    if not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    target.unlink()
    return {"ok": True}


class Feedback(BaseModel):
    vote: str | None = Field(default=None, pattern="^(up|down)$")


@app.post("/api/tasks/{task_id}/feedback")
def task_feedback(task_id: str, body: Feedback):
    """Record a thumbs up / down (or clear it with null); the latest feedback event of a task wins."""
    if store.get_task(task_id) is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return manager.add_event(task_id, {"type": "feedback", "vote": body.vote})


@app.post("/api/dream/run")
def run_dream():
    """Run one consolidation pass now (see dream.py): merges copies, applies the suggestion rules, judges the user's skills."""
    from biomni_ui.agent import dream

    return dream.run_once(skills, "manual", manager.agent().llm if manager.agent_ready else None)


class McpServerIn(BaseModel):
    name: str = Field(default="", max_length=80)
    url: str = Field(min_length=8, max_length=400)
    key: str = Field(default="", max_length=600)  # kept on this computer only; never returned in full
    header: str = Field(default="Authorization", max_length=60)
    note: str = Field(default="", max_length=300)
    preset_id: str | None = Field(default=None, max_length=40)


class McpEnabledIn(BaseModel):
    enabled: bool


@app.get("/api/mcp")
def get_mcp_servers():
    """The MCP servers the user has connected (no key in full), and the presets they can add."""
    from biomni_ui.tools import mcp_client

    return {"servers": mcp_client.listing(), "presets": mcp_client.presets()}


class PluginSwitchIn(BaseModel):
    enabled: bool


@app.get("/api/plugins")
def get_plugins():
    """Every plugin (plugins/<id>/plugin.json) with its switch, its last check and what it offers; the manifests that were skipped with the reason."""
    from biomni_ui.skills import plugins

    return plugins.status()


class PluginSettingsIn(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)


@app.put("/api/plugins/{plugin_id}/settings")
def set_plugin_settings(plugin_id: str, body: PluginSettingsIn):
    """The user's values for a capability plugin's settings (checked against the manifest; unknown keys are refused)."""
    from biomni_ui.skills import plugins

    try:
        plugins.save_plugin_settings(plugin_id, body.values)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such plugin.")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return plugins.status()


@app.put("/api/plugins/{plugin_id}/enabled")
def set_plugin_enabled(plugin_id: str, body: PluginSwitchIn):
    from biomni_ui.skills import plugins

    try:
        return plugins.set_enabled(plugin_id, body.enabled)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such plugin.")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/plugins/{plugin_id}/check")
def check_plugin(plugin_id: str):
    """Run one plugin's check now (a small, known call for a database; a server test for MCP). Only when the user asks."""
    from biomni_ui.skills import plugins

    try:
        return {"check": plugins.check(plugin_id), "plugins": plugins.status()["plugins"]}
    except KeyError:
        raise HTTPException(status_code=404, detail="No such plugin.")


# ---- your profile, the morning brief and what the app prepares (profile.py, brief.py) ----------------------------------------

class FeedbackIn(BaseModel):
    verdict: str


class ResumeIn(BaseModel):
    text: str = Field(default="", max_length=60000)


@app.get("/api/profile")
def get_profile():
    from biomni_ui.core import profile

    return profile.load()


@app.put("/api/profile")
def put_profile(body: dict = Body(...)):
    """Save the fields of the profile form. Only the fields the form has are accepted (see profile.save)."""
    from biomni_ui.core import profile

    try:
        return profile.save(body)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


def _propose_from_cv(text: str) -> dict:
    """The profile fields the model reads from a CV. Every failure becomes an HTTP error with its reason: an unhandled error would reach
    the browser without its CORS header, and the page would only show "Failed to fetch"."""
    from biomni_ui.core import profile

    try:
        llm = _helper_llm()
    except Exception as e:  # the agent could not be built: the reason is shown, not a bare server error
        raise HTTPException(status_code=503, detail=f"No model is ready: {type(e).__name__}: {str(e)[:200]}")
    if llm is None:  # the agent is still starting (or no model is set up): say so rather than fail on a missing model
        raise HTTPException(status_code=503, detail="The model is still starting. Wait a moment and try again, or choose a model in Settings → Models.")
    try:
        return profile.resume_proposal(text, llm, timeout=profile.CV_MODEL_SECONDS)
    except profile.CvModelTimeout as e:
        raise HTTPException(status_code=504, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"The model could not read this CV: {type(e).__name__}: {str(e)[:200]}")


@app.post("/api/profile/resume")
def read_resume(body: ResumeIn):
    """Propose profile fields from a pasted CV with the model you chose. Nothing is saved until you press Save."""
    return _propose_from_cv(body.text)


@app.post("/api/profile/resume/kept")
def read_resume_kept():
    """Propose the profile fields again from the CV kept for the agent. After a page reload the form is empty but the kept CV is not."""
    from biomni_ui.core import profile

    text = profile.kept_text()
    if not text:
        raise HTTPException(status_code=404, detail="No CV is kept.")
    return _propose_from_cv(text)


@app.get("/api/profile/cv")
def get_cv():
    """The CV the user chose to keep: name, size and date. None when none is kept."""
    from biomni_ui.core import profile

    return {"cv": profile.cv_info()}


@app.get("/api/profile/cv/file")
def get_cv_file():
    from biomni_ui.core import profile

    path = profile.cv_file()
    if path is None:
        raise HTTPException(status_code=404, detail="No CV is kept.")
    return FileResponse(path, filename=path.name)


@app.delete("/api/profile/cv")
def delete_cv():
    from biomni_ui.core import profile

    profile.remove_cv()
    return {"ok": True}


@app.post("/api/profile/resume/file")
def read_resume_file(file: UploadFile = File(...), keep: bool = Query(False)):
    """Read an uploaded CV (PDF, Word, PowerPoint or text) and propose profile fields with the model you chose. The file is not kept,
    and nothing is saved until you press Save."""
    from biomni_ui.core import profile

    name = file.filename or "cv.txt"
    try:
        data = file.file.read(profile.CV_MAX_BYTES + 1)
        text = profile.read_cv_file(name, data)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    proposal = _propose_from_cv(text)
    saved = profile.keep_cv(name, data, text) if keep else None  # kept only when the user asks: the file and its text
    return {**proposal, "text": text, "file": name, "chars": len(text), "saved": saved}


class OrcidIn(BaseModel):
    orcid: str = Field(max_length=200)


class WebAddressIn(BaseModel):
    url: str = Field(max_length=500)


class NameSearchIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    institution: str = Field(default="", max_length=200)


@app.post("/api/profile/import/orcid")
def import_orcid(body: OrcidIn):
    """The public ORCID record of an iD: name, current job, web address and publications. A proposal only; nothing is saved here."""
    import httpx

    from biomni_ui.core import profile_sources

    try:
        return profile_sources.fetch_orcid(profile_sources.clean_orcid(body.orcid))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"ORCID could not be reached ({type(e).__name__}). Check the connection, then try again.")


@app.post("/api/profile/import/website")
def import_website(body: WebAddressIn):
    """The fields a personal or lab web page gives, read with the model you chose (as for a CV). A proposal only."""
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
    return proposal


@app.post("/api/profile/import/search")
def import_search(body: NameSearchIn):
    """A web search by name (and institution), read with the model you chose. The results may be another person with the same name: check them."""
    from biomni_ui import web
    from biomni_ui.core import profile_sources

    query = " ".join(x for x in (body.name.strip(), body.institution.strip()) if x)
    rows, _used, errors = web.search_rows(query, 8)
    if not rows:
        reason = f" ({'; '.join(errors)})" if errors else ""
        raise HTTPException(status_code=400, detail=f"The web search found nothing for this name{reason}. Try the institution, or paste the text instead.")
    proposal = _propose_from_cv(profile_sources.search_text(body.name.strip(), body.institution.strip(), rows))
    proposal["source"] = "search"
    return proposal


@app.post("/api/profile/learn")
def learn_now():
    """Read your questions, library titles and watches again now (on this computer only) and return the topics found."""
    from biomni_ui.automation import brief

    return {"topics": brief.learn(), "focus": brief.focus_topics()}


@app.delete("/api/profile/learned/{topic}")
def forget_learned(topic: str):
    from biomni_ui.core import profile

    try:
        return profile.forget_topic(topic)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/profile/commitments/scan")
def scan_dates_now():
    """Read your unread messages from the last thirty days now (the model you chose as helper), and suggest the dates found."""
    from biomni_ui.agent import commitments

    try:
        return commitments.scan(_helper_llm())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/profile/proposals/{proposal_id}/accept")
def accept_date(proposal_id: str):
    from biomni_ui.agent import commitments

    try:
        return commitments.accept(proposal_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such suggestion.")


@app.post("/api/profile/proposals/{proposal_id}/reject")
def reject_date(proposal_id: str):
    from biomni_ui.agent import commitments

    try:
        return commitments.reject(proposal_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such suggestion.")


@app.get("/api/community/connectors")
def community_connectors_listing():
    """Remote connectors the vendors publish (community_connectors.json), checked on the vendor's own page."""
    from biomni_ui.skills import community_connectors

    return community_connectors.listing()


class CommunityKeyIn(BaseModel):
    key: str = Field(default="", max_length=400)


@app.post("/api/community/connectors/{entry_id}/add")
def add_community_connector(entry_id: str):
    """One click: add the connector to the MCP list and try it. It is switched on when its server answers; when the server asks for a
    key, the reply says so and the page asks for it once (see the connect route)."""
    from biomni_ui.skills import community_connectors

    try:
        added = community_connectors.add(entry_id)
        return {**added, **community_connectors.connect(entry_id)}
    except KeyError:
        raise HTTPException(status_code=404, detail="No such community connector.")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/community/connectors/{entry_id}/connect")
def connect_community_connector(entry_id: str, body: CommunityKeyIn):
    """Connect an added connector, with the key the server asked for (saved encrypted on this computer; never shown again)."""
    from biomni_ui.skills import community_connectors

    try:
        return community_connectors.connect(entry_id, body.key)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such community connector.")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/brief")
def brief_status():
    """How the brief is being adjusted from your feedback, and the topics the app is preparing for."""
    from biomni_ui.automation import brief

    return {"tuning": brief.tuning(), "focus": brief.focus_topics()}


@app.get("/api/proactive")
def proactive_status():
    """The background jobs of the proactive agent: what each reads, whether it reaches outside services, its switch and daily cap,
    and the activity log of the runs that found or wrote something."""
    from biomni_ui.automation import proactive_jobs

    return proactive_jobs.status()


class ProactiveJobIn(BaseModel):
    on: bool | None = None
    cap: int | None = Field(default=None, ge=0, le=100)


@app.put("/api/proactive/jobs/{job_id}")
def put_proactive_job(job_id: str, body: ProactiveJobIn):
    from biomni_ui.automation import proactive_jobs

    try:
        proactive_jobs.set_config(job_id, body.on, body.cap)
    except KeyError:
        raise HTTPException(status_code=404, detail="Unknown task.")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return proactive_jobs.status()


def _start_task_for_agent(prompt: str, project_id: str, conversation_id: str | None = None) -> dict:
    """The proactive agent's way to start a task in a project: the same path as a task started on the page (create_task). It runs in auto
    mode: the researcher asked for the task in the chat, so nothing waits for a plan to be approved or a card to be answered. A step that
    needs a permission the researcher has not already granted (a sensitive browser step: submit, buy, pay, send, delete or sign in) is refused
    and the agent says so. The browser and computer steps run without a question (see device_agent.ASK_EACH_STEP)."""
    try:
        return create_task(NewTask(prompt=prompt, project_id=project_id, mode="auto", conversation_id=conversation_id or None))
    except HTTPException as e:
        raise RuntimeError(f"The task was not started: {e.detail}") from e


def _start_agent_task(prompt: str, project_id: str, conversation_id: str | None, origin: str, extra: str) -> dict:
    """The proactive agent's task in a project: the full agent, in the conversation of the chat's thread when there is one. A turn of the
    proactive agent (origin "proactive") keeps its conversation out of the session list. It runs in auto mode: a task of the proactive agent
    never stops to ask. A sensitive browser step (submit, buy, pay, send, delete or sign in) is refused and the agent reports it; the browser and
    computer steps run without a question (see device_agent.ASK_EACH_STEP)."""
    if project_id != "quick" and not any(p["id"] == project_id for p in store.list_projects()):
        project_id = "quick"
    project = store.get_project_settings(project_id)
    tools_off = {t for t in (project.get("tools_off") or []) if t in TOGGLEABLE_TOOLS}
    mode = "auto"  # the proactive agent's tasks run without stopping to ask; only permissions already granted apply
    try:
        task = manager.start(prompt.strip(), conversation_id, extra, mode=mode, tools_off=tools_off, origin=origin,
                             effort_override=project.get("effort") or None)
    except Busy as e:
        raise RuntimeError(str(e)) from e
    if origin:
        store.mark_origin(task.conversation_id, origin)
    if not conversation_id and project_id != "quick":
        store.set_project(task.conversation_id, project_id)
    return {"id": task.id, "conversation_id": task.conversation_id}


from biomni_ui.agent import assistant as _assistant_mod  # noqa: E402

_assistant_mod.set_task_starter(_start_task_for_agent)
_assistant_mod.set_agent_starter(_start_agent_task)  # the chat's own turns run on the full agent (see assistant._agent_turn)
# The agent's hands on running tasks: a reminder (steer), a cancel before a restart, and the 主动模型 for the one-line diagnosis.
_assistant_mod.set_task_hooks(steer=lambda task_id, text: manager.steer(task_id, text), cancel=lambda task_id: manager.cancel(task_id),
                             draft=lambda task_id: (manager.get(task_id).draft if manager.get(task_id) else ""))  # P1-1: the live text of a running task
_assistant_mod.set_llm_factory(lambda: _proactive_llm())

from biomni_ui.agent import follow_through as _follow  # noqa: E402


def _wake_main_agent(thread_id: str, note: str) -> None:
    from biomni_ui.agent import orchestrator

    llm = _proactive_llm()
    aim = orchestrator.target(llm) if llm is not None else None
    if aim is not None:
        orchestrator.wake(llm, aim, thread_id, note)


_follow.START = lambda prompt, project_id, conversation_id: _start_agent_task(prompt, project_id, conversation_id or None, _assistant_mod.DISPATCHED, _assistant_mod.DISPATCH_NOTE)
_follow.JUDGE = lambda goal, answer: _judge_goal(goal, answer)
_follow.WAKE = _wake_main_agent


def _phone_answer(project_id: str, text: str, on_done, on_files=None, files=()) -> str:
    """A message from a paired phone chat: the main agent answers it, with the project that chat chose as its current one, as the app's own chat
    does. The reply is waited for and returned. Every task the main agent dispatched for the message is watched: on_done(answer) sends each
    answer to the phone when its task ends."""
    from biomni_ui.agent import assistant

    shown = attached = None
    if files:  # pictures and files sent from WeChat: the agent gets their description, or their place and text; the chat shows them
        from biomni_ui.routes.assistant import _attachments_of, _with_attachments

        shown, attached = text, _attachments_of(list(files))
        text = _with_attachments(text, list(files))
    view = assistant.chat(_proactive_llm(), project_id, text, None, wait=True, shown=shown, attachments=attached)
    messages = view.get("messages", [])
    working = [m for m in messages if (m.get("meta") or {}).get("task", {}).get("state") in assistant.RUNNING_TASK]
    for m in working:
        title = (m["meta"].get("title") or "").strip()
        # the phone gets the agent's short report of the answer, as the chat does, not the task's full answer (that stays in the task)
        assistant.watch_task(m["meta"]["task"]["id"], on_files=on_files, concise=True, title=title,
                             on_done=(lambda answer, _t=title: on_done(f"【{_t}】\n{answer}" if _t and len(working) > 1 else answer)))
    replies =[m["text"] for m in messages if m.get("role") == "assistant" and m.get("text") and not (m.get("meta") or {}).get("task")]
    if replies:
        return replies[-1]
    return "正在处理。结果好了会发到这里。" if working else ""


from biomni_ui.connect import channels as _channels  # noqa: E402
from biomni_ui.store import store as _store_module  # noqa: E402

_channels.set_hooks(_phone_answer, lambda: [{"id": p["id"], "name": p["name"]} for p in store.list_projects()])


def _task_ended(task_id: str, status: str) -> None:
    """A finished task is announced to the paired phones (when pushes are on), and, in a conversation with a goal, judged against the goal."""
    for fn in (_channels.task_finished, _run_styles.task_finished, _follow.task_finished):
        if fn is not _channels.task_finished and (os.environ.get("BIOMNI_UI_WORKER") or (fn is _follow.task_finished and os.environ.get("BIOMNI_UI_NO_BACKGROUND"))):
            continue  # a goal's next round and the follow-through are started by the server process, which holds the tasks
        try:
            fn(task_id, status)
        except Exception:  # noqa: BLE001 - one listener failing must not hide the task's end from the other
            continue


_store_module.STATUS_HOOK = _task_ended
if not (os.environ.get("BIOMNI_UI_WORKER") or os.environ.get("BIOMNI_UI_NO_BACKGROUND")):  # the Telegram poll runs in the server only (tests set BIOMNI_UI_NO_BACKGROUND, so they never poll a real account)
    _channels.start(threading.Event())
    _channels.start_feishu_connection()  # Feishu app's long connection, when an App ID and Secret are saved
    _channels.start_wechat_loop()  # personal WeChat's message loop, when a WeChat account is bound


class VoiceSpeakIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    role: str | None = Field(default=None, max_length=32)


@app.get("/api/voice")
def get_voice():
    """The speech settings: where replies are spoken and speech is heard, the roles, and the voices and models to choose from. The key is masked."""
    from biomni_ui.core import voice_settings

    return voice_settings.public()


@app.put("/api/voice")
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


@app.post("/api/voice/speak")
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


@app.post("/api/voice/transcribe")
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


@app.get("/api/voice/engines")
def voice_engines():
    """What speech can be used on this computer now: the offline recognition pack (installed or not, and how an install has got), the audio
    converter, and the voices Windows has."""
    from biomni_ui.voice import engines

    return engines.engines()


class ComponentExportIn(BaseModel):
    folder: str = Field(min_length=3, max_length=500)


class ComponentImportIn(BaseModel):
    path: str = Field(min_length=3, max_length=500)


@app.get("/api/components")
def list_components():
    """Every component the app downloads or deploys on request: what it is for, where it is, how big, whether it is installed, and what can be done with it."""
    from biomni_ui.store import components

    return {"components": components.listing()}


@app.post("/api/components/{cid}/export")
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


@app.post("/api/components/{cid}/import")
def import_component(cid: str, body: ComponentImportIn):
    """Put a component zip exported on another computer in place."""
    from biomni_ui.store import components

    try:
        return components.import_component(cid, body.path)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such component") from None
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.post("/api/voice/packs/install")
def voice_pack_install():
    """Starts installing the offline speech recognition pack (a small library and a model of about 230 MB). Only the researcher's click calls it."""
    from biomni_ui.voice import engines

    return engines.start_install()


@app.post("/api/voice/packs/cancel")
def voice_pack_cancel():
    from biomni_ui.voice import engines

    return engines.cancel_install()


@app.post("/api/voice/packs/remove")
def voice_pack_remove():
    """Deletes the downloaded model; the pack can be installed again later."""
    from biomni_ui.voice import engines

    return engines.remove_pack()


class LiveTestIn(BaseModel):
    provider: str | None = Field(default=None, max_length=40)  # the service to test; the chosen one when none is named


@app.post("/api/voice/live/test")
async def voice_live_test(body: LiveTestIn):
    """Tries the live voice service with the saved key and address: does it accept the session? Nothing is spoken or recorded."""
    from starlette.concurrency import run_in_threadpool

    from biomni_ui.core import voice_settings
    from biomni_ui.voice import live as _live

    return await run_in_threadpool(_live.test_connection, voice_settings.load(), body.provider)


@app.websocket("/api/voice/live")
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


@app.get("/api/messaging")
def get_messaging():
    """The messaging apps: which are on, what is saved (masked), the pairing code while it is good, and the paired chats."""
    return _channels.state()


@app.put("/api/messaging/options")
def put_messaging_options(body: MessagingOptionsIn):
    return _channels.set_push(body.push)  # declared before the {provider} route, so "options" is not read as an app


@app.put("/api/messaging/{provider}")
def put_messaging(provider: str, body: MessagingIn):
    try:
        out = _channels.save_provider(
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
        _channels.start_wechat_loop()
        _channels.start_feishu_connection()
    return out


@app.post("/api/messaging/test")
def test_messaging():
    return _channels.send_test()


@app.post("/api/messaging/pairing")
def new_messaging_pairing():
    return _channels.new_pair_code()


@app.delete("/api/messaging/chats/{provider}/{chat_id}")
def remove_messaging_chat(provider: str, chat_id: str):
    return _channels.unpair(provider, chat_id)


@app.post("/api/messaging/wechat/login")
def start_wechat_login():
    """Starts scan-to-bind for personal WeChat: returns the QR (SVG when available) and the link it encodes."""
    from biomni_ui.connect import wechat_ilink

    try:
        return _channels.wechat_login_start()
    except wechat_ilink.WeChatError as e:
        raise HTTPException(status_code=502, detail=str(e) or "Could not start WeChat login") from e


@app.get("/api/messaging/wechat/login")
def poll_wechat_login():
    """One status check of the scan-to-bind login in progress. Once confirmed, the account is bound and its messages are answered."""
    from biomni_ui.connect import wechat_ilink

    try:
        return _channels.wechat_login_poll()
    except wechat_ilink.WeChatError as e:
        raise HTTPException(status_code=502, detail=str(e) or "Could not check the WeChat login") from e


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


@app.get("/api/messaging/wechat/qr-page")
def wechat_qr_page():
    """A page that shows the WeChat scan-to-bind QR and follows the login until it is confirmed."""
    from fastapi.responses import HTMLResponse

    return HTMLResponse(_WECHAT_QR_PAGE)


@app.post("/api/messaging/feishu/event")
async def feishu_event(request: Request):
    """Feishu's event callback. It is reachable only where the researcher exposes this address; the verify token must match."""
    try:
        body = await request.json()
    except ValueError as e:
        raise HTTPException(status_code=400, detail="The body is not JSON") from e
    try:
        return _channels.feishu_event(body)
    except PermissionError as e:
        raise HTTPException(status_code=403, detail="The verify token does not match") from e


app.include_router(assistant_routes.router)  # P6-1: the proactive agent's routes (routes/assistant.py)


@app.post("/api/brief/compose")
def compose_brief_now():
    """Write today's brief now, if there is anything to put in it (normally it is written at the time set in your profile)."""
    from biomni_ui.automation import brief

    item = brief.compose()
    return {"item": item}


@app.post("/api/inbox/{item_id}/feedback")
def inbox_feedback(item_id: str, body: FeedbackIn):
    """Say whether an item (or the brief) was useful, not useful, or too many. The next briefs change accordingly."""
    from biomni_ui.automation import brief

    try:
        return brief.feedback(item_id, body.verdict)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such item.")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/mcp")
def add_mcp_server(body: McpServerIn):
    from biomni_ui.tools import mcp_client

    try:
        return mcp_client.add(body.name, body.url, body.key, body.header, body.note, body.preset_id)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@app.put("/api/mcp/{server_id}/enabled")
def set_mcp_enabled(server_id: str, body: McpEnabledIn):
    from biomni_ui.tools import mcp_client

    if not mcp_client.set_enabled(server_id, body.enabled):
        raise HTTPException(status_code=404, detail="No such server")
    return {"servers": mcp_client.listing()}


app.include_router(mcp_store_routes.router)  # P6-1: the store and the MCP sign-in (routes/mcp_store.py)

@app.delete("/api/mcp/{server_id}")
def delete_mcp_server(server_id: str):
    from biomni_ui.tools import mcp_client

    if not mcp_client.remove(server_id):
        raise HTTPException(status_code=404, detail="No such server")
    return {"servers": mcp_client.listing()}


@app.post("/api/mcp/{server_id}/test")
def test_mcp_server(server_id: str):
    """Connect to the server and list its tools, to check the address and the key."""
    from biomni_ui.tools import mcp_client

    try:
        return mcp_client.test_server(server_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Could not connect: {type(e).__name__}: {str(e)[:200]}") from e


class LibraryIn(BaseModel):
    path: str = Field(min_length=1, max_length=500)  # a full path of a folder; with `create`, also just the name of a new folder
    name: str = Field(default="", max_length=80)
    category: str = Field(default="other", min_length=1, max_length=40)
    create: bool = False  # make the folder when it does not exist (a plain name becomes a new folder in the category's own folder)


class LibraryNameIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class LibraryCategoryIn(BaseModel):
    name: str = Field(default="", max_length=40)


class LibraryMoveIn(BaseModel):
    category: str = Field(min_length=1, max_length=40)


@app.get("/api/library/categories")
def get_library_categories():
    from biomni_ui.store import libraries

    return {"categories": libraries.categories()}


@app.post("/api/library/categories")
def add_library_category(body: LibraryCategoryIn):
    from biomni_ui.store import libraries

    try:
        return {"category": libraries.add_category(body.name), "categories": libraries.categories()}
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@app.put("/api/library/categories/{cid}")
def rename_library_category(cid: str, body: LibraryCategoryIn):
    from biomni_ui.store import libraries

    try:
        if not libraries.rename_category(cid, body.name):
            raise HTTPException(status_code=404, detail="No such category")
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return {"categories": libraries.categories()}


class CategoryTopIn(BaseModel):
    top: bool


@app.put("/api/library/categories/{cid}/top")
def set_library_category_top(cid: str, body: CategoryTopIn):
    """Lift a category to the library's top level (beside the paper library) or put it back under Other materials."""
    from biomni_ui.store import libraries

    if not libraries.set_category_top(cid, body.top):
        raise HTTPException(status_code=404, detail="No such category")
    return {"categories": libraries.categories()}


@app.delete("/api/library/categories/{cid}")
def delete_library_category(cid: str):
    from biomni_ui.store import libraries

    try:
        if not libraries.delete_category(cid):
            raise HTTPException(status_code=404, detail="No such category")
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return {"categories": libraries.categories(), "libraries": libraries.libraries()}


@app.put("/api/libraries/{lib_id}")
def move_library(lib_id: str, body: LibraryMoveIn):
    """Moves a folder to another category."""
    from biomni_ui.store import libraries

    try:
        if not libraries.set_category(lib_id, body.category):
            raise HTTPException(status_code=404, detail="No such library")
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return {"libraries": libraries.libraries()}


class LibraryMetaIn(BaseModel):
    rel: str = Field(min_length=1, max_length=500)
    starred: bool | None = None
    note: str | None = Field(default=None, max_length=2000)


_INLINE_TYPES = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp",
                 ".txt": "text/plain; charset=utf-8", ".md": "text/plain; charset=utf-8", ".csv": "text/plain; charset=utf-8", ".tsv": "text/plain; charset=utf-8",
                 ".json": "text/plain; charset=utf-8", ".html": "text/plain; charset=utf-8", ".htm": "text/plain; charset=utf-8", ".xml": "text/plain; charset=utf-8"}


class LibraryPathsIn(BaseModel):
    root: str | None = Field(default=None, max_length=600)  # the main library folder ("" goes back to the default)
    category: str | None = Field(default=None, max_length=60)  # a sub-library, with the folder for its imported files in `path` ("" goes back to the default)
    extra: str | None = Field(default=None, max_length=30)  # "sites" or "research_templates": the folder of the websites or of the research templates, in `path`
    path: str = Field(default="", max_length=600)


class PickFolderIn(BaseModel):
    start: str = Field(default="", max_length=600)
    title: str = Field(default="Choose a folder", max_length=120)


@app.post("/api/system/pick-folder")
def pick_folder(body: PickFolderIn, request: Request):
    """Opens the system folder dialog on this computer and returns the folder chosen ("" when it was closed). Only for the page on this computer: the dialog would open on a desktop
    nobody at the other device can see."""
    from biomni_ui.core import folder_picker

    if not request.client or request.client.host not in ("127.0.0.1", "::1", "localhost"):
        raise HTTPException(status_code=403, detail="The folder dialog opens on the computer that runs the app. Type the path instead.")
    try:
        return {"path": folder_picker.pick(body.start, body.title)}
    except RuntimeError as e:
        raise HTTPException(status_code=501, detail=str(e)) from e


@app.get("/api/library/paths")
def get_library_paths():
    """The main library folder, and the folder of each sub-library: what Library home shows and the agent is told."""
    from biomni_ui.store import libraries

    libraries.ensure_extras()
    return libraries.paths()


@app.put("/api/library/paths")
def put_library_paths(body: LibraryPathsIn):
    from biomni_ui.store import libraries

    try:
        if body.root is not None:
            libraries.set_root(body.root)
        if body.extra:
            libraries.set_extra_path(body.extra, body.path)
        if body.category:
            return libraries.set_category_path(body.category, body.path)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return libraries.paths()


@app.get("/api/library-import-targets")
def library_import_targets():
    """For each category of the library: the folder that receives the files imported into it, and the folder that would be made when it has none."""
    from biomni_ui.store import libraries

    out = []
    for c in libraries.categories():
        target = libraries.import_target(c["id"], create=False)
        out.append({"category": c["id"], "name": c["name"], "target": target, "default_path": str(libraries.default_import_path(c["id"]))})
    return {"targets": out}


@app.put("/api/libraries/{lib_id}/import-target")
def set_library_import_target(lib_id: str):
    """Make this folder the one that receives the files imported into its category."""
    from biomni_ui.store import libraries

    if not libraries.set_import_target(lib_id):
        raise HTTPException(status_code=404, detail="No such library folder")
    return {"ok": True}


class LibraryImportIn(BaseModel):
    category: str = Field(min_length=1, max_length=60)
    source: str = Field(min_length=1, max_length=600)
    name: str = Field(default="", max_length=200)


@app.post("/api/libraries/import")
def import_into_library(body: LibraryImportIn):
    """Copy a file into a category of the library (its import folder) and index it."""
    from biomni_ui.store import libraries

    try:
        return libraries.import_file(body.category, body.source, body.name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


class SaveUrlIn(BaseModel):
    url: str = Field(min_length=8, max_length=2000)
    category: str = Field(default="", max_length=60)  # empty: regulations for a regulator's site, else other materials
    title: str = Field(default="", max_length=200)
    note: str = Field(default="", max_length=1000)
    attachments: bool = True  # also save the documents attached to a page


@app.post("/api/libraries/save-url")
def save_url_into_library(body: SaveUrlIn):
    """Keep a web page, a regulation or a document from the web in the library, with its address and date (web_save.py). Public addresses only."""
    from biomni_ui.store import web_save

    try:
        return web_save.save_url(body.url, body.category, body.title, body.note, body.attachments)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.post("/api/libraries/upload")
async def upload_into_library(category: str = Query(min_length=1, max_length=60), subdir: str = Query("", max_length=400), file: UploadFile = File(...)):
    """A file dragged onto the library (or chosen with Add file): saved into the category's import folder, under `subdir` when a whole folder was dropped, and indexed."""
    import tempfile

    from biomni_ui.store import libraries

    try:
        name = files.safe_upload_name(file.filename or "")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / name
        size = 0
        with src.open("wb") as f:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > files.MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="File is larger than 100 MB")
                f.write(chunk)
        try:
            return libraries.import_file(category, str(src), name, subdir=subdir)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e


class CategoryOrderIn(BaseModel):
    ids: list[str] = Field(max_length=200)


@app.put("/api/library/categories-order")
def order_library_categories(body: CategoryOrderIn):
    """The order of the categories, as dragged in the library's left column."""
    from biomni_ui.store import libraries

    return {"categories": libraries.reorder_categories(body.ids)}


@app.get("/api/libraries/{lib_id}/file")
def library_file(lib_id: str, rel: str = Query(min_length=1, max_length=500), download: bool = False):
    """One file of a library folder, to open or download. Only files inside the folder the user added; a page (HTML) is sent as plain text so
    nothing in it can run."""
    from biomni_ui.store import libraries

    target = libraries.file_path(lib_id, rel)
    if target is None:
        raise HTTPException(status_code=404, detail="That file is not in this library")
    from biomni_ui.store import capabilities as _use, kb as _kb

    _use.record_user_open(_kb.file_item(lib_id, rel))  # the user opened it
    media = _INLINE_TYPES.get(target.suffix.lower())
    if download or media is None:
        return FileResponse(target, filename=target.name, headers={"X-Content-Type-Options": "nosniff"})
    return FileResponse(target, media_type=media, headers={"X-Content-Type-Options": "nosniff", "Content-Disposition": "inline"})


@app.get("/api/libraries/{lib_id}/text")
def library_file_text(lib_id: str, rel: str = Query(min_length=1, max_length=500), chars: int = Query(default=20000, ge=1000, le=60000)):
    """The start of a file's text, for the preview."""
    from biomni_ui.store import libraries

    try:
        return libraries.excerpt(lib_id, rel, chars)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.put("/api/libraries/{lib_id}/meta")
def library_file_meta(lib_id: str, body: LibraryMetaIn):
    """Star a file or write a note on it."""
    from biomni_ui.store import libraries

    try:
        return libraries.set_meta(lib_id, body.rel, body.starred, body.note)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.get("/api/libraries/{lib_id}/files")
def list_library_files(lib_id: str):
    from biomni_ui.store import libraries

    if not any(x["id"] == lib_id for x in libraries.libraries()):
        raise HTTPException(status_code=404, detail="No such library")
    return {"files": libraries.files(lib_id)}


class ProjectLinkIn(BaseModel):
    kind: str = Field(max_length=20)  # "library" (a folder of a category) or "site"
    ref: str = Field(min_length=1, max_length=80)
    project: str = Field(min_length=1, max_length=80)
    on: bool = True


@app.get("/api/project-links")
def get_project_links(project: str = Query(min_length=1, max_length=80)):
    """What a project uses of the master library (level 1 of the library): the ids of its folders and websites. Its papers are kept with the papers."""
    from biomni_ui.store import project_links

    return project_links.of_project(project)


@app.put("/api/project-links")
def put_project_link(body: ProjectLinkIn):
    from biomni_ui.store import project_links

    try:
        return project_links.set_link(body.kind, body.ref, body.project, body.on)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.get("/api/libraries")
def get_libraries():
    from biomni_ui.store import libraries

    return {"libraries": libraries.libraries()}


@app.post("/api/libraries")
def add_library(body: LibraryIn):
    """Add a folder on this computer as a file library and index it."""
    from biomni_ui.store import libraries

    try:
        return libraries.add(body.path, body.name, body.category, body.create)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@app.put("/api/libraries/{lib_id}/name")
def rename_library(lib_id: str, body: LibraryNameIn):
    """Gives a folder another name in the app (the folder on disk keeps its name)."""
    from biomni_ui.store import libraries

    try:
        if not libraries.rename(lib_id, body.name):
            raise HTTPException(status_code=404, detail="No such library")
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return {"libraries": libraries.libraries()}


@app.post("/api/libraries/sync")
def sync_libraries():
    """Reads every folder of the library again (new and changed files are indexed, removed ones dropped), so the library home shows what is on disk now."""
    from biomni_ui.store import libraries

    for lib in libraries.libraries():
        try:
            libraries.reindex(lib["id"])
        except (ValueError, OSError):
            continue  # a folder that is gone is left in the list, so that the person can see it and decide
    return {"libraries": libraries.libraries(), "categories": libraries.categories()}


@app.delete("/api/libraries/{lib_id}/file")
def delete_library_file(lib_id: str, rel: str = Query(min_length=1, max_length=500)):
    """Deletes a file of a library folder: it goes to the library's trash and can be brought back."""
    from biomni_ui.store import libraries

    try:
        return libraries.delete_file(lib_id, rel)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.post("/api/libraries/{lib_id}/reindex")
def reindex_library(lib_id: str):
    from biomni_ui.store import libraries

    try:
        counts = libraries.reindex(lib_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    return {"counts": counts, "libraries": libraries.libraries()}


@app.delete("/api/libraries/{lib_id}")
def delete_library(lib_id: str):
    from biomni_ui.store import libraries, trash

    lib = next((x for x in libraries.libraries() if x["id"] == lib_id), None)
    if lib is None or not libraries.remove(lib_id):
        raise HTTPException(status_code=404, detail="No such library")
    trash.put("folder", lib["name"], lib["path"], {"name": lib["name"], "path": lib["path"], "category": lib["category"], "files": lib.get("files", 0)})
    from biomni_ui.store import project_links

    project_links.forget("library", lib_id)
    return {"libraries": libraries.libraries()}


@app.get("/api/libraries/search")
def search_libraries(q: str = Query(default="", max_length=200), limit: int = Query(default=10, ge=1, le=30), category: str = Query(default="", max_length=40),
                     library_id: str = Query(default="", max_length=40)):
    from biomni_ui.store import libraries

    return {"results": libraries.search(q, limit, category, library_id)}


@app.get("/api/code-review/log")
def get_code_review_log(limit: int = Query(default=100, ge=1, le=500)):
    """The recent decisions of the risk review of code before it runs (newest first). Read-only."""
    from biomni_ui.agent import code_review

    return code_review.recent(limit)


@app.get("/api/tools/catalog")
def get_tool_catalog(q: str = Query(default="", max_length=120), status: str = Query(default="", max_length=30), limit: int = Query(default=60, ge=1, le=200),
                     offset: int = Query(default=0, ge=0)):
    """A page of the specialist tool catalogue: name, module, short description, how many arguments, and whether it can run on this machine."""
    from biomni_ui.tools import biomni_tools

    rows = biomni_tools.catalog()
    words = [w for w in q.lower().split() if w]
    counts: dict[str, int] = {}
    for t in rows:
        counts[t["status"]] = counts.get(t["status"], 0) + 1
    picked = [t for t in rows if (not status or t["status"] == status) and all(w in (t["name"] + " " + t["description"]).lower() for w in words)]
    page = [{"name": t["name"], "module": t["import"], "description": t["description"][:240], "status": t["status"],
             "required": len(t["required"]), "optional": len(t["optional"])} for t in picked[offset: offset + limit]]
    return {"total": len(rows), "matched": len(picked), "statuses": counts, "tools": page}


@app.get("/api/tools/schema")
def get_tool_schema(name: str = Query(min_length=1, max_length=200)):
    """One tool's arguments as a JSON Schema, its full description, and what it returns."""
    from biomni_ui.tools import biomni_tools, registry

    entry = next((t for t in biomni_tools.catalog() if t["name"] == name), None)
    if entry is None:
        raise HTTPException(status_code=404, detail="This tool does not exist")
    return {"name": entry["name"], "module": entry["import"], "status": entry["status"], "description": entry["description"],
            "arguments": registry.schema_for(entry), "returns": registry.OUTPUT_SCHEMA}


@app.get("/api/eval/runs")
def list_eval_runs():
    """The saved evaluation runs (newest first) with their summary numbers. Nothing here starts a model call."""
    from biomni_ui.tools import evalbench, regression

    return {"runs": [r for r in (regression.run_summary(p) for p in regression.run_files(evalbench.RESULTS)) if r]}


@app.get("/api/eval/compare")
def compare_eval_runs(before: str = Query(min_length=1, max_length=120), after: str = Query(min_length=1, max_length=120)):
    """Two saved runs side by side: each metric, the questions that got worse, and the list of regressions."""
    from biomni_ui.tools import evalbench, regression

    b, a = regression.load_run(evalbench.RESULTS, before), regression.load_run(evalbench.RESULTS, after)
    if b is None or a is None:
        raise HTTPException(status_code=404, detail="One of these runs does not exist")
    return regression.compare(b, a)


@app.get("/api/tooluniverse")
def get_tooluniverse_status():
    """The ToolUniverse collection this app uses: installed version, number of tools, and the largest families."""
    from biomni_ui.tools import tooluniverse_gateway

    try:
        return tooluniverse_gateway.status()
    except Exception as e:  # shown as a message on the page, not as a failure of the page
        return {"version": "unknown", "count": 0, "families": [], "error": f"{type(e).__name__}: {str(e)[:160]}"}


@app.get("/api/tooluniverse/tools")
def list_tooluniverse_tools(q: str = Query(default="", max_length=200), offset: int = Query(default=0, ge=0), limit: int = Query(default=50, ge=1, le=100)):
    """A page of the ToolUniverse tools (name, short description, required arguments), filtered by the keywords. Shown on the Resources page."""
    from biomni_ui.tools import tooluniverse_gateway

    try:
        return tooluniverse_gateway.catalogue(q, offset, limit)
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"ToolUniverse could not be read: {type(e).__name__}: {str(e)[:160]}") from e


@app.get("/api/tooluniverse/search")
def search_tooluniverse(q: str = Query(default="", max_length=200), limit: int = Query(default=10, ge=1, le=50)):
    """Find ToolUniverse tools by keywords (the same search the agent uses)."""
    from biomni_ui.tools import tooluniverse_gateway

    return {"text": tooluniverse_gateway.tooluniverse_search(q, limit)}


app.include_router(inbox_routes.router)  # P6-1: the inbox and the memory passes (routes/inbox.py)
app.include_router(system_v2_routes.router)  # M0/M2: modular truth-matrix & runtime routes
app.include_router(knowledge_v2_routes.router)  # M4: KB autodiscover & hybrid bi-temporal memory
app.include_router(proactive_v2_routes.router)  # M5: live session bridge & folder watchers
app.include_router(science_v2_routes.router)  # M6/M7/M8: BFTS, figure critic, bio-model hub, exports


class Rating(BaseModel):
    score: int | None = Field(default=None, ge=1, le=5)  # 1 poor .. 5 excellent; null clears the score
    comment: str = Field(default="", max_length=1000)


@app.get("/api/tasks/{task_id}/rating")
def get_task_rating(task_id: str):
    from biomni_ui.agent import learning

    return {"rating": learning.rating_of(task_id)}


@app.post("/api/tasks/{task_id}/rating")
def rate_task(task_id: str, body: Rating):
    """The user's score and comment for a finished task. The score teaches the app (see learning.py): the notes this task was given are
    kept or retired, the comment becomes a note for the project, the skills it used are judged, and a well-rated task gets a candidate
    skill drafted in the background."""
    from biomni_ui.agent import learning

    task, events, _earlier = _finished_task(task_id)
    project_id = store.conversation_project(task["conversation_id"])
    if project_id == "quick":  # the quick project is "all projects" for notes, as in the runner
        project_id = None
    rating = learning.set_rating(task_id, body.score, body.comment)
    manager.add_event(task_id, {"type": "rating", "score": rating["score"], "comment": rating["comment"]})  # the page shows it after a reload
    learned = learning.apply_rating(task_id, body.score, body.comment, project_id, skills, learning.skills_used(events), prompt=task["prompt"] or "")
    if body.score is not None and body.score >= learning.HIGH:
        threading.Thread(target=_draft_skill_later, args=(task_id, task["prompt"], events, project_id), name="skill-draft", daemon=True).start()
    return {"rating": rating, "learned": learned}


def _draft_skill_later(task_id: str, prompt: str, events: list[dict], project_id: str | None = None) -> None:
    """A candidate skill from a well-rated task, in the background: a failed draft is only logged, the rating is kept either way."""
    from biomni_ui.agent import assist, learning

    try:
        if not manager.agent_ready:
            return
        sid = learning.draft_skill_for_task(store, skills, manager.agent().llm, task_id, prompt, events, assist.draft_skill, project_id)
        if sid:
            print(f"candidate skill {sid} drafted from task {task_id}")
    except Exception as e:  # logged, never shown as an error on the task
        print(f"skill draft skipped for {task_id}: {type(e).__name__}: {e}")


@app.get("/api/tasks/{task_id}/events")
async def task_events(request: Request, task_id: str, start: int = Query(0, alias="from"), last_event_id: str | None = Header(None)):
    """Live events of a task as server-sent events. It is an async generator that checks the task a few times a second and holds no
    worker thread while it waits, so many open streams cannot stall the other requests (they used to, one thread per stream)."""
    import asyncio

    task = manager.get(task_id)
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
                yield f"data: {json.dumps({'type': 'draft', 'text': live_window(draft)}, ensure_ascii=False)}\n\n"
                quiet = 0.0
            else:
                quiet += 0.25
                if quiet >= 15:  # a comment line keeps the connection open through proxies and idle timers
                    quiet = 0.0
                    yield ": ping\n\n"
            await asyncio.sleep(0.25)

    headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    return StreamingResponse(gen(), media_type="text/event-stream", headers=headers)


# ---- v0.1.7: Scientific Recipes, Missing-Pack Detection, Literature Extractor, Institutional Access, Reproducibility Bundles, EvalBench Lite ----

class RecipePrepareIn(BaseModel):
    params: dict[str, Any] = Field(default_factory=dict)


class DetectMissingIn(BaseModel):
    text: str = Field(default="", max_length=20000)


class ExtractorRunIn(BaseModel):
    paper_ids: list[str] = Field(default_factory=list, max_length=100)
    documents: list[dict[str, Any]] = Field(default_factory=list, max_length=100)
    columns: list[dict[str, str]] = Field(default_factory=list, max_length=25)
    use_llm: bool = False


class ExtractorExportIn(BaseModel):
    format: str = Field(default="xlsx", pattern="^(csv|xlsx)$")
    columns: list[dict[str, str]] = Field(default_factory=list)
    rows: list[dict[str, Any]] = Field(default_factory=list)


class InstitutionalIn(BaseModel):
    institution_name: str = Field(default="", max_length=160)
    ezproxy_prefix: str = Field(default="", max_length=400)
    openurl_base: str = Field(default="", max_length=400)


class PackImportIn(BaseModel):
    pack: dict[str, Any] = Field(default_factory=dict)


class EvalBenchRunIn(BaseModel):
    item_ids: list[str] = Field(default_factory=list, max_length=20)


@app.get("/api/scientific-recipes")
def list_scientific_recipes_api():
    from biomni_ui.agent import recipes

    return {"recipes": recipes.list_recipes()}


@app.post("/api/scientific-recipes/{recipe_id}/prepare")
def prepare_scientific_recipe_api(recipe_id: str, body: RecipePrepareIn):
    from biomni_ui.agent import recipes

    try:
        return recipes.prepare_recipe(recipe_id, body.params)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.post("/api/optional/detect-missing")
def detect_missing_pack_api(body: DetectMissingIn):
    from biomni_ui.store import optional_packages

    return {"match": optional_packages.detect_missing_pack(body.text)}


@app.get("/api/extractor/presets")
def get_extractor_presets():
    from biomni_ui.papers import extractor

    return {"presets": extractor.PRESETS}


@app.post("/api/extractor/run")
def run_extractor_api(body: ExtractorRunIn):
    from biomni_ui.papers import extractor

    docs: list[dict[str, Any]] = list(body.documents or [])
    if body.paper_ids:
        from biomni_ui.papers import papers as paper_store

        for pid in body.paper_ids:
            try:
                p = paper_store.get(pid)
            except Exception:
                p = None
            if not p:
                continue
            text = str(p.get("full_text") or p.get("abstract") or p.get("notes") or "")
            docs.append(
                {
                    "source_id": p.get("pmid") or p.get("doi") or p.get("id") or pid,
                    "title": p.get("title") or pid,
                    "year": str(p.get("year") or ""),
                    "text": text,
                }
            )
    if not docs:
        raise HTTPException(status_code=400, detail="Select at least one paper or paste source text.")
    llm = None
    if body.use_llm:
        try:
            llm = _llm()
        except Exception:
            llm = None
    try:
        return extractor.extract_dataset(docs, body.columns, llm=llm)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.post("/api/extractor/export")
def export_extractor_api(body: ExtractorExportIn):
    from biomni_ui.papers import extractor

    if body.format == "csv":
        data = extractor.export_csv_bytes(body.columns, body.rows)
        return Response(
            content=data,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="extracted_literature_dataset.csv"'},
        )
    data = extractor.export_xlsx_bytes(body.columns, body.rows)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="extracted_literature_dataset.xlsx"'},
    )


@app.get("/api/institutional-access")
def get_institutional_access():
    from biomni_ui.papers import institutional

    return institutional.load()


@app.put("/api/institutional-access")
def put_institutional_access(body: InstitutionalIn):
    from biomni_ui.papers import institutional

    try:
        return institutional.save(body.model_dump())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.get("/api/institutional-access/resolve")
def resolve_institutional_access(doi: str = "", pmid: str = "", url: str = ""):
    from biomni_ui.papers import institutional

    return institutional.resolve_links(doi=doi, pmid=pmid, url=url)


@app.get("/api/projects/{project_id}/reproducibility-bundle")
def download_reproducibility_bundle(project_id: str):
    from biomni_ui.store import repro_bundle

    proj = next((p for p in store.list_projects() if p["id"] == project_id), None)
    proj_name = proj["name"] if proj else project_id
    convs = []
    for summary in [c for c in store.list_conversations() if (c.get("project_id") or "quick") == project_id][:50]:
        full = store.get_conversation(summary["id"])
        if full:
            convs.append(full)
    blob = repro_bundle.build_reproducibility_bundle(
        project_id,
        project_name=proj_name,
        app_version=_versioning.app_version(),
        sessions=convs,
    )
    import re as _re

    safe_name = _re.sub(r"[^A-Za-z0-9._-]+", "_", project_id) or "project"
    return Response(
        content=blob,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}_reproducibility_bundle.zip"'},
    )


@app.get("/api/projects/{project_id}/pack")
def export_project_pack_api(project_id: str):
    from biomni_ui.store import repro_bundle

    proj = next((p for p in store.list_projects() if p["id"] == project_id), None)
    proj_name = proj["name"] if proj else project_id
    pack = repro_bundle.export_project_pack(
        project_id,
        name=proj_name,
        skills=skills.list(),
    )
    return pack


@app.post("/api/projects/{project_id}/pack/import")
def import_project_pack_api(project_id: str, body: PackImportIn):
    from biomni_ui.store import repro_bundle

    try:
        res = repro_bundle.import_project_pack(project_id, body.pack, skill_store=skills)
        if res.get("imported_skills"):
            _resync_skills()
        return res
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.get("/api/evalbench/suite")
def get_evalbench_suite():
    from biomni_ui.eval import evalbench_lite

    return {"suite": evalbench_lite.SUITE}


@app.get("/api/evalbench/runs")
def get_evalbench_runs():
    from biomni_ui.eval import evalbench_lite

    return {"runs": evalbench_lite.load_runs()}


@app.get("/api/perf")
def get_perf_stats():
    """Live harness performance, prompt-cache hit rate, warm kernel pool, and Rust accelerator status."""
    from biomni_ui.core import perf_stats

    return perf_stats.snapshot()


class OsOperatorIn(BaseModel):
    enabled: bool | None = None
    paused: bool | None = None


@app.get("/api/os-operator")
def get_os_operator():
    """Status of the OS-Level Proactive System Operator (highest-privilege mode, emergency pause, recent audit log)."""
    from biomni_ui.tools import os_operator

    return os_operator.status()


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


def _sync_local_profile_from_account(res: dict) -> None:
    """Gently pre-fill empty local researcher profile fields from verified cloud account."""
    try:
        user = res.get("user") if isinstance(res, dict) else None
        if not isinstance(user, dict):
            return
        cur_p = prefs_store.load()
        prof = cur_p.get("profile") or {}
        updates = {}
        if not prof.get("first_name") and str(user.get("name") or "").strip():
            updates["first_name"] = str(user["name"]).strip()[:40]
        if not prof.get("institution") and str(user.get("institution") or "").strip():
            updates["institution"] = str(user["institution"]).strip()[:120]
        if updates:
            prefs_store.save({"profile": updates, "prefs": {}})
    except Exception:
        pass


@app.get("/api/account")
def get_account_status():
    """Current verified Supabase user profile, authoritative tier entitlements & offline grace status."""
    from biomni_ui.core import account

    return account.status()


@app.post("/api/account/signup")
def post_account_signup(body: AccountSignupIn):
    """Register a new researcher account via Supabase Auth and send a real email verification link."""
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


@app.post("/api/account/signin")
def post_account_signin(body: AccountSigninIn):
    """Sign in with a verified Supabase email & password, syncing researcher_profiles and plan tier."""
    from biomni_ui.core import account

    try:
        res = account.signin(email=body.email, password=body.password)
        _sync_local_profile_from_account(res)
        return res
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.post("/api/account/resend")
def post_account_resend(body: AccountResendIn):
    """Resend the Supabase email verification link."""
    from biomni_ui.core import account

    try:
        return account.resend_verification(email=body.email, redirect_to=body.redirect_to)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.post("/api/account/callback")
def post_account_callback(body: AccountCallbackIn):
    """Complete email verification from the browser callback URL by verifying the JWT with Supabase."""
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


@app.post("/api/account/verify-otp")
def post_account_verify_otp(body: AccountVerifyOtpIn):
    """Verify a 6/8-digit email OTP code via Supabase Auth."""
    from biomni_ui.core import account

    try:
        res = account.verify_otp(email=body.email, token=body.token)
        _sync_local_profile_from_account(res)
        return res
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.post("/api/account/refresh")
def post_account_refresh():
    """Refresh Supabase JWT and sync authoritative plan tier from Postgres."""
    from biomni_ui.core import account

    try:
        return account.refresh_session()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.post("/api/account/signout")
def post_account_signout():
    from biomni_ui.core import account

    return account.sign_out()


@app.get("/api/account/registry.csv")
def get_account_registry_csv():
    from fastapi.responses import PlainTextResponse
    from biomni_ui.core import account

    return PlainTextResponse(account.export_registry_csv(), media_type="text/csv")


@app.put("/api/os-operator")
def put_os_operator(body: OsOperatorIn):
    """Toggle OS-Level System Operator highest-privilege mode or instant emergency pause."""
    from biomni_ui.tools import os_operator

    if body.paused is not None:
        os_operator.set_paused(bool(body.paused))
    if body.enabled is not None:
        new_tier = "system" if body.enabled else "auto"
        prefs_store.save({"profile": {}, "prefs": {"action_tier": new_tier}})
        if body.enabled:
            cur = ui_settings.load(SETTINGS_FILE)
            ui_settings.save(SETTINGS_FILE, cur, {"computer_control": True, "browser_control": True})
            os_operator.set_paused(False)
    return os_operator.status()


@app.get("/api/models/kilo-best")
def get_kilo_best(probe: bool = False):
    """Return curated Kilo free models, optionally running a live parallel speed/availability probe."""
    from biomni_ui.models import kilo_selector

    if probe:
        return kilo_selector.probe_best(timeout=8.0)
    curated = kilo_selector.list_curated()
    return {"recommended": curated[0], "candidates": curated, "probed_at": None}


@app.post("/api/models/kilo-auto-setup")
def post_kilo_auto_setup():
    """One-click beginner setup: ensure Kilo provider exists with consent, probe live free models, and activate the best one."""
    from biomni_ui.models import kilo_selector

    # 1. Ensure Kilo keyless provider exists and consent is accepted
    if providers.get("kilo") is None:
        try:
            providers.add("Kilo Gateway (free models, no account)", kilo_selector.KILO_BASE_URL, "", "kilo")
        except Exception:
            pass
    try:
        providers.set_consent("kilo", "yes")
    except Exception:
        pass

    # 2. Probe top free tool-capable Kilo models in parallel
    report = kilo_selector.probe_best(timeout=8.0)
    chosen = report["recommended"]

    # 3. Ensure top curated models are in models.json (skip duplicates quietly)
    existing = {m.get("model"): m for m in models.list() if (m.get("provider") or "") == "kilo"}
    active_entry = existing.get(chosen["model"])
    for cand in kilo_selector.list_curated()[:3]:
        if cand["model"] not in existing:
            try:
                added = models.add(cand["model"], cand["label"], cand["note"], "kilo")
                existing[cand["model"]] = added
            except ValueError:
                pass
    active_entry = existing.get(chosen["model"])
    if active_entry is None:
        try:
            active_entry = models.add(chosen["model"], chosen["label"], chosen["note"], "kilo")
        except ValueError:
            active_entry = next(iter(existing.values()), None)

    # 4. Activate chosen model in settings and warm up agent
    if active_entry is not None:
        cur = ui_settings.load(SETTINGS_FILE)
        ui_settings.save(
            SETTINGS_FILE,
            cur,
            {"source": "Custom", "model": active_entry["model"], "model_id": active_entry["id"]},
        )
        manager.reset_agent()
        threading.Thread(target=_warm, daemon=True, name="warm-up").start()

    return {
        "ok": True,
        "activated": active_entry,
        "recommended": chosen,
        "candidates": report["candidates"],
    }


@app.post("/api/evalbench/run")
def run_evalbench_api(body: EvalBenchRunIn):
    from biomni_ui.eval import evalbench_lite

    entry = _active_entry() or {}
    model_label = str(entry.get("name") or entry.get("model") or "active-model")
    try:
        llm = _llm()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"No ready model: {e}") from e
    try:
        return evalbench_lite.run_benchmark(
            llm,
            model_label=model_label,
            item_ids=body.item_ids or None,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


# ---------------------------------------------------------------------------
# v0.2.1 High-Speed Research Engine APIs (38 Cached Connectors, Citation Walk,
# Jev System-1 Screening, Artifact Provenance DAG, Execution Ports)
# ---------------------------------------------------------------------------


class ConnectorCallIn(BaseModel):
    params: dict[str, Any] = Field(default_factory=dict)


class ConnectorRouteIn(BaseModel):
    query: str = ""


class ExpandCitationsIn(BaseModel):
    doi: str
    n_backward: int = 15
    n_forward: int = 10


class VerifyDoisIn(BaseModel):
    dois: list[str] = Field(default_factory=list)


class ScreenPapersIn(BaseModel):
    papers: list[dict[str, Any]] = Field(default_factory=list)
    criterion: str
    max_workers: int = 4


@app.get("/api/fast-connectors")
def list_fast_connectors_api():
    from biomni_ui.core import http_cache
    from biomni_ui.tools import fast_connectors

    items = fast_connectors.list_connectors()
    domains: dict[str, int] = {}
    for c in items:
        d = str(c.get("domain") or "general")
        domains[d] = domains.get(d, 0) + 1
    return {
        "count": len(items),
        "domains": domains,
        "connectors": items,
        "cache": http_cache.cache_stats(),
    }


@app.post("/api/fast-connectors/{connector_id}/call")
def call_fast_connector_api(connector_id: str, body: ConnectorCallIn):
    from biomni_ui.core import http_cache
    from biomni_ui.tools import fast_connectors

    t0 = time.perf_counter()
    try:
        res = fast_connectors.call_connector(connector_id, body.params or {})
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return {
        "ok": not (isinstance(res, dict) and bool(res.get("error"))),
        "connector_id": connector_id,
        "elapsed_ms": elapsed_ms,
        "result": res,
        "cache": http_cache.cache_stats(),
    }


@app.post("/api/fast-connectors/route")
def route_connectors_api(body: ConnectorRouteIn):
    from biomni_ui.skills import skill_router

    catalog: list[dict[str, Any]] = []
    try:
        from biomni_ui.skills import skill_catalog

        catalog = skill_catalog.list_skills()
    except Exception:
        catalog = []
    return skill_router.render_routed_context(body.query or "", skill_catalog=catalog)


@app.post("/api/literature/expand-citations")
def expand_citations_api(body: ExpandCitationsIn):
    from biomni_ui.tools import fast_connectors

    t0 = time.perf_counter()
    res = fast_connectors.call_connector(
        "expand_citations",
        {"doi": body.doi, "n_backward": body.n_backward, "n_forward": body.n_forward},
    )
    return {"elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1), **(res if isinstance(res, dict) else {"result": res})}


@app.post("/api/literature/verify-dois")
def verify_dois_api(body: VerifyDoisIn):
    from biomni_ui.tools import fast_connectors

    t0 = time.perf_counter()
    res = fast_connectors.call_connector("verify_dois", {"dois": body.dois})
    return {"elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1), **(res if isinstance(res, dict) else {"result": res})}


@app.post("/api/literature/screen")
def screen_papers_api(body: ScreenPapersIn):
    from biomni_ui.papers import screening

    t0 = time.perf_counter()
    res = screening.screen_papers(body.papers, body.criterion, max_workers=max(1, min(body.max_workers, 8)))
    return {"elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1), **res}


@app.get("/api/provenance")
def get_provenance_api(conversation_id: str = "", path: str = ""):
    from biomni_ui.store import provenance

    if path.strip():
        rows = provenance.get_by_path(path.strip())
    elif conversation_id.strip():
        rows = provenance.list_for_conversation(conversation_id.strip())
    else:
        rows = []
    return {"count": len(rows), "records": rows}


@app.get("/api/execution-ports")
def list_execution_ports_api():
    from biomni_ui.agent import execution_port
    from biomni_ui.papers import screening

    ports = execution_port.list_execution_ports()
    jev = screening.detect_jev_provider()
    return {
        "ports": ports,
        "jev_provider": {
            "available": bool(jev),
            "provider": jev.get("provider") if isinstance(jev, dict) else None,
            "model": jev.get("model") if isinstance(jev, dict) else None,
            "supported_providers": list(screening.JEV_PROVIDERS.keys()),
        },
    }


@app.post("/api/perf/cache/prune")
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


try:
    from biomni_ui.core import perf_stats as _perf_stats

    _perf_stats.set_startup_ms((time.perf_counter() - _SERVER_IMPORT_T0) * 1000.0)
except Exception:
    pass


if __name__ == "__main__":
    from biomni_ui import companion as _ball
    from biomni_ui.core import profile as _profile

    if _profile.ball_mode() == "desktop":
        _ball.ensure_running()  # the floating ball on the desktop comes with the backend (not with the tests, which never run this)
    uvicorn.run(app, host=HOST, port=PORT, log_level="info")
