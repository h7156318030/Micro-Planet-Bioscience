"""Modular models, providers, OpenRouter catalog, ChatGPT auth, and model protocol routes."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

router = APIRouter(tags=["models"])


def _srv() -> Any:
    import biomni_ui.server as srv

    return srv

def _model_roles() -> dict:
    srv = _srv()
    saved = srv.ui_settings.load(srv.SETTINGS_FILE)
    out: dict = {k: saved.get(k) or None for k in (*srv.ui_settings.ROLE_KEYS, *srv.ui_settings.ROLE_EFFORT_KEYS)}
    out.update({k: saved.get(k, v) for k, v in srv.ui_settings.DEFAULTS.items()})
    return out


def _models_view() -> dict:
    srv = _srv()
    cfg = srv._config()
    active = srv._active_entry()
    names = {p["id"]: p["name"] for p in srv.providers.list()}
    rows = []
    for m in srv.models.list():
        orouter = srv._is_openrouter(m)
        info = srv.catalog.peek(m["model"]) if orouter else None
        options, current = srv._model_effort(m, info)
        rows.append({
            **m,
            "provider_name": names.get(m["provider"], m["provider"]) if m["source"] == "Custom" else "ChatGPT",
            "provider_ready": m["source"] == "Codex" or srv.providers.ready(m["provider"]),
            "effort_options": options,
            "effort": current,
            "available": (None if not srv.catalog.peek_ready() else info is not None) if orouter else None,
            "price": {"prompt": info["prompt_per_m"], "completion": info["completion_per_m"], "context": info["context"]} if info else None,
        })
    active_row = next((r for r in rows if active and r["id"] == active["id"]), None)
    return {
        "models": rows,
        "removed": len(srv.models.removed()),
        "active": {
            "id": active["id"] if active else None,
            "source": cfg.source,
            "model": cfg.llm,
            "reasoning_effort": (active_row or {}).get("effort") or srv._effort(),
            "effort_options": (active_row or {}).get("effort_options", []),
        },
        "custom_ready": srv._custom_ready(),
        "efforts": srv.effort_levels.offered(list(srv.EFFORTS)),
        "providers": srv.providers.list(),
        "roles": _model_roles(),
    }


_login: dict = {"device": None, "error": None, "started": 0.0}
_login_lock = threading.Lock()


def _provider_problem(entry: dict) -> str | None:
    """Why a model cannot be used right now (None: fine)."""
    srv = _srv()
    if entry["source"] != "Custom" or srv.providers.ready(entry["provider"]):
        return None
    p = srv.providers.get(entry["provider"])
    return f"The provider “{p['name'] if p else entry['provider']}” has no usable API key yet. Add one under Settings → Models."


def _ids_of(provider_id: str, refresh: bool = False) -> list[str]:
    """The model ids a provider lists, cached for five minutes. Raises RuntimeError with a readable reason."""
    import time
    from biomni_ui.models import catalog as ui_catalog

    srv = _srv()
    hit = srv._provider_models.get(provider_id)
    if hit and not refresh and time.time() - hit[0] < 300:
        return hit[1]
    p = srv.providers.get(provider_id)
    creds = srv.providers.credentials(provider_id)
    if p is None or creds is None:
        raise RuntimeError("This provider has no usable API key yet")
    ids = [i for i in srv.ui_providers.fetch_model_ids(creds[0], creds[1] if not p["local"] else None) if not ui_catalog.GPT_RE.search(i)]
    srv._provider_models[provider_id] = (time.time(), ids)
    return ids


def _chatgpt_view() -> dict:
    srv = _srv()
    with _login_lock:
        dev = _login["device"]
        pending = (
            {"user_code": dev["user_code"], "verification_url": dev["verification_url"]} if dev else None
        )
        return {"logged_in": srv._chatgpt_logged_in_fast(), "pending": pending, "error": _login["error"]}


def _login_worker(device: dict) -> None:
    srv = _srv()
    try:
        srv.chatgpt_api.poll_device_code(device)
        err = None
    except Exception as e:  # noqa: BLE001 - shown to the user as is
        err = str(e)
    with _login_lock:
        if _login["device"] is device:
            _login["device"], _login["error"] = None, err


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


class ActiveIn(BaseModel):
    id: str | None = None
    reasoning_effort: str | None = None
    confirm_paid: bool = False  # the user explicitly accepted that this model is billed per use


class ModelIn(BaseModel):
    model: str
    label: str = ""
    note: str = ""
    provider: str = "openrouter"


class EffortIn(BaseModel):
    effort: str


class ProviderIn(BaseModel):
    name: str = Field(default="", max_length=40)
    base_url: str = Field(default="", max_length=300)
    api_key: str = Field(default="", max_length=500)
    preset: str | None = None


class ConsentIn(BaseModel):
    value: str  # "yes" or "no"


class HiddenIn(BaseModel):
    hidden: bool


class ModelProtocolsIn(BaseModel):
    protocols: dict[str, str] = Field(default_factory=dict, max_length=50)  # host -> chat | messages | responses


@router.put("/api/model-roles")
def set_model_roles(body: RolesIn):
    srv = _srv()
    try:
        changes = srv.ui_settings.validate_roles(body.model_dump(exclude_unset=True), {m["id"] for m in srv.models.list()}, set(srv.effort_levels.ORDER))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    srv.ui_settings.save(srv.SETTINGS_FILE, srv.ui_settings.load(srv.SETTINGS_FILE), changes)
    return srv._models_view()


@router.get("/api/models")
def list_models():
    srv = _srv()
    return srv._models_view()


@router.put("/api/active")
def set_active(body: ActiveIn):
    """Switch the live model (and/or its reasoning effort) without rebuilding the agent. A task that is running keeps the model and effort it
    started with (it reads them once, when it starts); a task started after this uses the new choice. So this never waits for a task."""
    srv = _srv()
    cfg = srv._config()
    target = srv.models.get(body.id) if body.id else srv._active_entry()
    if body.id:
        if target is None:
            raise HTTPException(status_code=404, detail="This model does not exist")
        problem = _provider_problem(target)
        if problem:
            raise HTTPException(status_code=400, detail=problem)
        if target["cost"] == "paid" and not body.confirm_paid:
            raise HTTPException(status_code=409, detail=f"“{target['label']}” is a paid model billed per use. Confirm before you use it.")
        if srv._is_openrouter(target) and srv.catalog.available() and srv.catalog.get(target["model"]) is None:
            raise HTTPException(status_code=400, detail=f"“{target['label']}” is no longer listed on OpenRouter (it may have been retired), so it cannot be used. You can delete it.")
    changes: dict = {}
    if body.id and target:
        changes.update(source=target["source"], model=target["model"], model_id=target["id"])
    effort_for_build = None
    if body.reasoning_effort is not None:
        if target is None:
            raise HTTPException(status_code=400, detail="No model here can adjust reasoning effort")
        effort_for_build = srv._validated_effort(target, body.reasoning_effort, changes)
    if not changes and effort_for_build is None:
        return srv._models_view()
    try:
        new_llm = srv._build_llm(entry=target, effort=effort_for_build, search=True)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"This model cannot be used: {type(e).__name__}: {e}") from e
    if changes:
        srv.ui_settings.save(srv.SETTINGS_FILE, srv.ui_settings.load(srv.SETTINGS_FILE), changes)
        srv.ui_settings.apply(cfg, {k: v for k, v in changes.items() if k in ("source", "model")})
    if srv.manager.agent_ready:
        srv.manager.agent().llm = new_llm  # the agent reads self.llm on every call
    return srv._models_view()


@router.put("/api/models/{model_id}/effort")
def set_model_effort(model_id: str, body: EffortIn):
    """Set one model's reasoning effort. It never switches the model, so it can never start a paid one by accident. A running task keeps the
    effort it started with; the next task uses this one."""
    srv = _srv()
    entry = srv.models.get(model_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="This model does not exist")
    effort = srv._validated_effort(entry, body.effort)
    active = srv._active_entry()
    if active and active["id"] == entry["id"] and srv.manager.agent_ready:
        srv.manager.agent().llm = srv._build_llm(entry=entry, effort=effort, search=True)  # the very next model call uses it
    return srv._models_view()


@router.get("/api/catalog")
def model_catalog(q: str = Query("", max_length=80), free: bool = False, limit: int = Query(30, ge=1, le=100)):
    """Models that really exist on OpenRouter right now (searchable), with price, context size and supported efforts."""
    srv = _srv()
    rows = srv.catalog.search(q, free_only=free, limit=limit)
    if rows is None:
        return {"available": False, "results": [], "have": []}
    return {"available": True, "results": rows, "have": [m["model"] for m in srv.models.list()]}


@router.get("/api/providers")
def list_providers():
    srv = _srv()
    return {"providers": srv.providers.list(), "presets": srv.ui_providers.PRESETS}


@router.get("/api/call-counts")
def get_call_counts(kind: str = "tool", limit: int = 20):
    """How often the common ways were used: kind = tool | skill | func (counts only). (/api/usage is the model-usage page's endpoint.)"""
    from biomni_ui.core import usage

    if kind not in ("tool", "skill", "func"):
        raise HTTPException(status_code=400, detail="kind must be tool, skill or func")
    return {"kind": kind, "items": usage.store().top(kind, max(1, min(limit, 100)))}


@router.post("/api/providers")
def add_provider(body: ProviderIn):
    srv = _srv()
    try:
        return srv.providers.add(body.name, body.base_url, body.api_key, body.preset)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.patch("/api/providers/{provider_id}")
def update_provider(provider_id: str, body: ProviderIn):
    srv = _srv()
    if provider_id == srv.ui_providers.BUILTIN_ID:
        raise HTTPException(status_code=403, detail="This provider comes from .env. To change it, edit the .env file directly.")
    try:
        out = srv.providers.update(provider_id, name=body.name or None, base_url=body.base_url or None, api_key=body.api_key)
    except KeyError:
        raise HTTPException(status_code=404, detail="This provider does not exist") from None
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    srv._provider_models.pop(provider_id, None)
    return out


@router.delete("/api/providers/{provider_id}")
def delete_provider(provider_id: str):
    srv = _srv()
    if provider_id == srv.ui_providers.BUILTIN_ID:
        raise HTTPException(status_code=403, detail="This provider comes from .env and cannot be deleted here.")
    active = srv._active_entry()
    if active and active.get("provider") == provider_id:
        raise HTTPException(status_code=409, detail="A model from this provider is in use. Switch to another model first.")
    if not srv.providers.delete(provider_id):
        raise HTTPException(status_code=404, detail="This provider does not exist")
    removed = srv.models.delete_provider_models(provider_id)
    srv._provider_models.pop(provider_id, None)
    return {"ok": True, "models_removed": removed, **srv._models_view()}


@router.post("/api/providers/{provider_id}/consent")
def set_provider_consent(provider_id: str, body: ConsentIn):
    """The answer to 'use the free models of this service?' (a keyless provider sends what is typed to a third party)."""
    srv = _srv()
    if body.value not in ("yes", "no"):
        raise HTTPException(status_code=400, detail="The answer must be yes or no.")
    try:
        out = srv.providers.set_consent(provider_id, body.value)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such provider.") from None
    srv.manager.reset_agent()
    threading.Thread(target=srv._warm, daemon=True, name="warm-up").start()
    return out


@router.post("/api/providers/{provider_id}/test")
def test_provider(provider_id: str):
    """Ask the provider for its model list: proves the address is right and the key is accepted."""
    srv = _srv()
    import time

    t0 = time.time()
    try:
        ids = _ids_of(provider_id, refresh=True)
        return {"ok": True, "count": len(ids), "seconds": round(time.time() - t0, 1)}
    except RuntimeError as e:
        return {"ok": False, "error": str(e), "seconds": round(time.time() - t0, 1)}


@router.get("/api/providers/{provider_id}/models")
def provider_models(provider_id: str, q: str = Query("", max_length=80), free: bool = False, limit: int = Query(40, ge=1, le=200)):
    """Models a provider really offers, to pick from when adding one. Same result shape for every provider."""
    srv = _srv()
    p = srv.providers.get(provider_id)
    if p is None:
        raise HTTPException(status_code=404, detail="This provider does not exist")
    have = [m["model"] for m in srv.models.list() if m.get("provider") == provider_id]
    if srv._is_openrouter({"source": "Custom", "provider": provider_id}):
        rows = srv.catalog.search(q, free_only=free, limit=limit)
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


@router.post("/api/models")
def add_model(body: ModelIn):
    srv = _srv()
    name = body.model.strip()
    p = srv.providers.get(body.provider)
    if p is None:
        raise HTTPException(status_code=404, detail="This provider does not exist")
    info = None
    if srv._is_openrouter({"source": "Custom", "provider": body.provider}):
        info = srv.catalog.get(name)
        if srv.catalog.available() and info is None:
            raise HTTPException(status_code=400, detail="This model is not on OpenRouter (the name may be wrong, or it has been retired). Search above for one that exists.")
    else:
        try:
            ids = _ids_of(body.provider)
        except RuntimeError as e:
            raise HTTPException(status_code=400, detail=f"Cannot confirm that this model exists: {e}") from e
        if name not in ids:
            raise HTTPException(status_code=400, detail=f"“{p['name']}” has no model named {name} in its list. Search for one that exists.")
    try:
        entry = srv.models.add(name, body.label or (info or {}).get("name", ""), body.note, body.provider)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    full = srv.models.get(entry["id"]) or entry
    return {"added": {**entry, "cost": full.get("cost", "paid")}, "verified": True, **srv._models_view()}


@router.delete("/api/models/{model_id}")
def delete_model(model_id: str):
    srv = _srv()
    entry = srv.models.get(model_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="This model does not exist")
    if entry["source"] == "Codex":
        raise HTTPException(status_code=403, detail="ChatGPT is the main model and cannot be deleted (if you do not want to see it, just do not use it)")
    active = srv._active_entry()
    if active and active["id"] == entry["id"]:
        raise HTTPException(status_code=409, detail="This model is in use. Switch to another model first.")
    srv.models.delete(model_id)
    return srv._models_view()


@router.post("/api/models/restore")
def restore_models():
    """Bring back the built-in models that were deleted."""
    srv = _srv()
    return {"restored": srv.models.restore_defaults(), **srv._models_view()}


@router.post("/api/models/{model_id}/test")
def test_model(model_id: str, confirm_paid: bool = False):
    """One tiny call to check the model answers; does not change the live model."""
    srv = _srv()
    import time

    entry = srv.models.get(model_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="This model does not exist")
    problem = _provider_problem(entry)
    if problem:
        raise HTTPException(status_code=400, detail=problem)
    if entry["cost"] == "paid" and not confirm_paid:
        raise HTTPException(status_code=409, detail=f"“{entry['label']}” is a paid model. A test call is billed too, so confirm first.")
    t0 = time.time()
    try:
        reply = srv._build_llm(entry=entry).invoke([("human", "Reply with the single word: ok")])
        text = reply.content if isinstance(reply.content, str) else str(reply.content)
        return {"ok": True, "seconds": round(time.time() - t0, 1), "reply": text.strip()[:80]}
    except Exception as e:
        return {"ok": False, "seconds": round(time.time() - t0, 1), "error": f"{type(e).__name__}: {str(e)[:300]}"}


@router.get("/api/chatgpt")
def chatgpt_status():
    srv = _srv()
    return _chatgpt_view()


@router.post("/api/chatgpt/login")
def chatgpt_login():
    """Start the device-code sign-in; the user types the returned code at the returned address."""
    srv = _srv()
    try:
        device = srv.chatgpt_api.request_device_code()
    except srv.chatgpt_api.ChatGPTAuthError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    with _login_lock:
        _login.update(device=device, error=None)
    threading.Thread(target=_login_worker, args=(device,), daemon=True, name="chatgpt-login").start()
    return _chatgpt_view()


@router.post("/api/chatgpt/logout")
def chatgpt_logout():
    srv = _srv()
    srv.chatgpt_api.logout()
    with _login_lock:
        _login.update(device=None, error=None)
    return _chatgpt_view()


@router.put("/api/models/{model_id}/hidden")
def set_model_hidden(model_id: str, body: HiddenIn):
    srv = _srv()
    if not srv.models.set_hidden(model_id, body.hidden):
        raise HTTPException(status_code=400, detail="This model does not exist, or it cannot be hidden from the picker")
    return srv._models_view()


@router.get("/api/connections")
def connections():
    """What this installation is connected to, without exposing any secret."""
    srv = _srv()
    return {
        "chatgpt": {"logged_in": srv._chatgpt_logged_in_fast()},
        "providers": srv.providers.list(),
        "data_path": str(srv._config().path),
        "workdir": str(Path.cwd()),
    }


@router.get("/api/model-protocols")
def get_model_protocols():
    """P2-1: which protocol each model endpoint speaks. A host not listed uses chat completions (the default)."""
    from biomni_ui.agent import turn

    return {"protocols": turn.load(), "choices": list(turn.PROTOCOLS), "suggested": turn.SUGGESTED}


@router.put("/api/model-protocols")
def put_model_protocols(body: ModelProtocolsIn):
    from biomni_ui.agent import turn

    try:
        return {"protocols": turn.save(body.protocols), "choices": list(turn.PROTOCOLS), "suggested": turn.SUGGESTED}
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@router.get("/api/models/kilo-best")
def get_kilo_best(probe: bool = False):
    """Return curated Kilo free models, optionally running a live parallel speed/availability probe."""
    from biomni_ui.models import kilo_selector

    if probe:
        return kilo_selector.probe_best(timeout=8.0)
    curated = kilo_selector.list_curated()
    return {"recommended": curated[0], "candidates": curated, "probed_at": None}


@router.post("/api/models/kilo-auto-setup")
def post_kilo_auto_setup():
    """One-click beginner setup: ensure Kilo provider exists with consent, probe live free models, and activate the best one."""
    srv = _srv()
    from biomni_ui.models import kilo_selector

    # 1. Ensure Kilo keyless provider exists and consent is accepted
    if srv.providers.get("kilo") is None:
        try:
            srv.providers.add("Kilo Gateway (free models, no account)", kilo_selector.KILO_BASE_URL, "", "kilo")
        except Exception:
            pass
    try:
        srv.providers.set_consent("kilo", "yes")
    except Exception:
        pass

    # 2. Probe top free tool-capable Kilo models in parallel
    report = kilo_selector.probe_best(timeout=8.0)
    chosen = report["recommended"]

    # 3. Ensure top curated models are in models.json (skip duplicates quietly)
    existing = {m.get("model"): m for m in srv.models.list() if (m.get("provider") or "") == "kilo"}
    active_entry = existing.get(chosen["model"])
    for cand in kilo_selector.list_curated()[:3]:
        if cand["model"] not in existing:
            try:
                added = srv.models.add(cand["model"], cand["label"], cand["note"], "kilo")
                existing[cand["model"]] = added
            except ValueError:
                pass
    active_entry = existing.get(chosen["model"])
    if active_entry is None:
        try:
            active_entry = srv.models.add(chosen["model"], chosen["label"], chosen["note"], "kilo")
        except ValueError:
            active_entry = next(iter(existing.values()), None)

    # 4. Activate chosen model in settings and warm up agent
    if active_entry is not None:
        cur = srv.ui_settings.load(srv.SETTINGS_FILE)
        srv.ui_settings.save(
            srv.SETTINGS_FILE,
            cur,
            {"source": "Custom", "model": active_entry["model"], "model_id": active_entry["id"]},
        )
        srv.manager.reset_agent()
        threading.Thread(target=srv._warm, daemon=True, name="warm-up").start()

    return {
        "ok": True,
        "activated": active_entry,
        "recommended": chosen,
        "candidates": report["candidates"],
    }
