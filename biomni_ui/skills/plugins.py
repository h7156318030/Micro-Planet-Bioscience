"""Plugins: every outside connector the app uses is one folder under `plugins/`, described by a `plugin.json` manifest.

A manifest says what the connector is (id, title, kind), which tools it offers and where their functions live (`module:function`),
how the agent should find them (direct call, the words that call for them, the 1-hour cache), a small `probe` call that proves the
connector works, and, for an MCP server, the address. The rest of the app reads these manifests instead of keeping its own lists:
- the on/off switches in Settings → Connections and Library → Databases (`connectors.GROUPS`),
- the direct tools and their keywords (`native_agent.DIRECT_NAMES`, `DIRECT_KEYWORDS`),
- the cache list (`dbtools._CACHED_TOOLS`), the database tool schemas (`fast_tools.DB_TOOLS`),
- the MCP presets (`mcp_client.PRESETS`),
- the one plugin list shown in Settings (`status()`, `set_enabled()`, `check()`).

Kinds:
- "database": Python functions that ship with the app. Each is switched on or off per connector, and can be checked with its probe.
- "mcp": a remote MCP server. The user adds the key in Settings; the manifest gives the address and a note. A manifest of this kind
  never adds Python code.

Trust: only the `plugins/` folder inside the app is read, and code runs only from there. A manifest that fails validation is reported in
`status()` and skipped; the other plugins still load. Only `check()` and the MCP test use the network, and only when the user asks.
"""

from __future__ import annotations

import functools
import importlib
import importlib.util
import inspect
import json
import re
import sys
import threading
import time
import types
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent.parent / "plugins"
CHECKS = Path(__file__).resolve().parent.parent.parent / "ui_data" / "plugin_checks.json"
SCHEMA = 1
KINDS = ("database", "mcp", "knowledge", "capability")
# knowledge: a source the knowledge base searches (papers, folders, Notion pages)
# capability: a set of agent tools that ships with its own code, skill text and settings (office documents, video). The folder is the
#   unit: replacing it upgrades the capability; the user's settings are kept outside it, in ui_data/plugin_settings.json.
SETTING_TYPES = ("bool", "int", "choice", "text", "secret")
# secret: a key or token the plugin's code needs. It is kept encrypted in the secrets store (core/secrets_store.py), never in
#   plugin_settings.json, and no status or settings call returns its value: the page only learns whether one is set.
KB_KINDS = ("paper", "file", "page")
REQUIREMENTS = ("lens_token", "notion_token")  # what a plugin needs before it can work: a database probe, or a knowledge source
ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")
NAME_RE = re.compile(r"^[a-z_][a-z0-9_]{0,63}$")
MODULE_OK = re.compile(r"^biomni_ui\.[a-z_][a-z0-9_]*$")
FAIL_WORDS = ("没有返回", "不能运行", "无法加载", "失败", "出错", "报错", "did not return", "cannot run on this computer",
              "Could not load tool", "failed:", "No tool named", "Wrong arguments", "is switched off", "is not allowed for this task")
_lock = threading.Lock()
_loaded: tuple[list["Plugin"], list[str]] | None = None


@dataclass
class Tool:
    name: str
    function: str  # "module:attribute", both inside biomni_ui
    direct: bool = False
    keywords: tuple[str, ...] = ()
    cached: bool = False

    @property
    def module(self) -> str:
        return self.function.split(":", 1)[0]


@dataclass
class Plugin:
    id: str
    kind: str
    title: str
    order: int
    description: str = ""
    tools: tuple[Tool, ...] = ()
    probe: dict[str, Any] | None = None  # database: {"tool": name, "args": {...}}
    requires: str = ""  # database: a REQUIREMENTS entry the probe needs
    url: str = ""  # mcp only
    kb_kind: str = ""  # knowledge only: the knowledge base kind this source gives (paper, file or page)
    header: str = "Authorization"  # mcp only
    note: str = ""  # mcp only
    key_param: str = ""  # mcp only: when set, the key goes into the address as this query parameter (PatSnap: apikey)
    needs_address: bool = False  # mcp only: the vendor gives each server its own address, so the user must enter it
    path: str = ""
    version: str = ""  # capability only
    code: str = ""  # capability only: the Python file inside the plugin folder that holds the tools (SCHEMAS and functions)
    skill: str = ""  # capability only: a Markdown file inside the folder with the guidance the agent reads
    settings: tuple[dict[str, Any], ...] = ()  # capability only: what the user can adjust (see parse_setting)


def _tool(raw: Any) -> Tool:
    if not isinstance(raw, dict):
        raise ValueError("a tool must be an object")
    name = str(raw.get("name", ""))
    if not NAME_RE.match(name):
        raise ValueError(f"tool name {name!r} is not a plain identifier")
    function = str(raw.get("function", ""))
    module, _, attr = function.partition(":")
    if not MODULE_OK.match(module) or not NAME_RE.match(attr):
        raise ValueError(f"tool {name}: function must look like biomni_ui.module:function, got {function!r}")
    keywords = raw.get("keywords", [])
    if not isinstance(keywords, list) or not all(isinstance(k, str) and k for k in keywords):
        raise ValueError(f"tool {name}: keywords must be a list of words")
    return Tool(name=name, function=function, direct=bool(raw.get("direct", False)),
                keywords=tuple(keywords), cached=bool(raw.get("cached", False)))


def _probe(raw: Any, names: set[str]) -> dict[str, Any]:
    if not isinstance(raw, dict) or not isinstance(raw.get("args", {}), dict):
        raise ValueError("probe must be {\"tool\": name, \"args\": {...}}")
    if str(raw.get("tool", "")) not in names:
        raise ValueError(f"probe tool {raw.get('tool')!r} is not one of this plugin's tools")
    return {"tool": str(raw["tool"]), "args": dict(raw.get("args", {}))}


def parse_setting(raw: Any) -> dict[str, Any]:
    """One adjustable setting of a capability: {key, label, type, default, options, min, max, hint}. Raises ValueError."""
    if not isinstance(raw, dict):
        raise ValueError("a setting must be an object")
    key = str(raw.get("key", ""))
    if not NAME_RE.match(key):
        raise ValueError(f"setting key {key!r} must be a plain identifier")
    kind = str(raw.get("type", ""))
    if kind not in SETTING_TYPES:
        raise ValueError(f"setting {key}: type must be one of {', '.join(SETTING_TYPES)}")
    label = str(raw.get("label", key)).strip()[:80] or key
    hint = str(raw.get("hint", "")).strip()[:200]
    default = raw.get("default")
    out: dict[str, Any] = {"key": key, "label": label, "type": kind, "hint": hint, "options": [], "min": None, "max": None}
    if kind == "bool":
        out["default"] = bool(default)
    elif kind == "int":
        lo, hi = raw.get("min", 0), raw.get("max", 100)
        if not isinstance(lo, int) or not isinstance(hi, int) or lo > hi:
            raise ValueError(f"setting {key}: min and max must be whole numbers with min <= max")
        if not isinstance(default, int) or isinstance(default, bool) or not lo <= default <= hi:
            raise ValueError(f"setting {key}: default must be a whole number between {lo} and {hi}")
        out.update(default=default, min=lo, max=hi)
    elif kind == "choice":
        options = raw.get("options", [])
        if not isinstance(options, list) or not options or not all(isinstance(o, str) and o for o in options):
            raise ValueError(f"setting {key}: a choice needs a list of options")
        if default not in options:
            raise ValueError(f"setting {key}: default must be one of its options")
        out.update(default=default, options=list(options))
    elif kind == "secret":
        out["default"] = ""  # a secret has no default: nothing about it is written into the manifest or the settings file
    else:
        out["default"] = str(default or "")[:200]
    return out


def parse(raw: Any, folder: Path) -> Plugin:
    """Validate one manifest. Raises ValueError with the reason; the caller reports it and moves on."""
    if not isinstance(raw, dict):
        raise ValueError("the manifest must be a JSON object")
    if raw.get("schema") != SCHEMA:
        raise ValueError(f"schema must be {SCHEMA}")
    pid = str(raw.get("id", ""))
    if not ID_RE.match(pid) or pid != folder.name:
        raise ValueError(f"id {pid!r} must match the folder name {folder.name!r} (lower-case letters, digits, - and _)")
    kind = str(raw.get("kind", ""))
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    title = str(raw.get("title", "")).strip()
    if not title or len(title) > 120:
        raise ValueError("title is required (at most 120 characters)")
    order = raw.get("order")
    if not isinstance(order, int) or isinstance(order, bool):
        raise ValueError("order must be an integer")
    description = str(raw.get("description", "")).strip()[:500]
    if kind == "database":
        tools_raw = raw.get("tools")
        if not isinstance(tools_raw, list) or not tools_raw:
            raise ValueError("a database plugin needs at least one tool")
        tools = tuple(_tool(t) for t in tools_raw)
        names = {t.name for t in tools}
        probe = _probe(raw["probe"], names) if raw.get("probe") is not None else None
        requires = str(raw.get("requires", "") or "")
        if requires and requires not in REQUIREMENTS:
            raise ValueError(f"requires must be one of {', '.join(REQUIREMENTS)}")
        return Plugin(id=pid, kind=kind, title=title, order=order, description=description, tools=tools, probe=probe,
                      requires=requires, path=str(folder))
    if kind == "knowledge":
        kb_kind = str(raw.get("kb_kind", ""))
        if kb_kind not in KB_KINDS:
            raise ValueError(f"kb_kind must be one of {', '.join(KB_KINDS)}")
        requires = str(raw.get("requires", "") or "")
        if requires and requires not in REQUIREMENTS:
            raise ValueError(f"requires must be one of {', '.join(REQUIREMENTS)}")
        return Plugin(id=pid, kind=kind, title=title, order=order, description=description, kb_kind=kb_kind, requires=requires,
                      path=str(folder))
    if kind == "capability":
        code = str(raw.get("code", ""))
        if not code or "/" in code or "\\" in code or not code.endswith(".py") or not (folder / code).is_file():
            raise ValueError("a capability plugin needs code: the name of a .py file inside its folder")
        skill = str(raw.get("skill", "") or "")
        if skill and ("/" in skill or "\\" in skill or not (folder / skill).is_file()):
            raise ValueError("skill must be the name of a Markdown file inside the folder")
        version = str(raw.get("version", "")).strip()[:32]
        if not version:
            raise ValueError("a capability plugin needs a version (for example 1.0.0)")
        settings_raw = raw.get("settings", [])
        if not isinstance(settings_raw, list):
            raise ValueError("settings must be a list")
        settings = tuple(parse_setting(s) for s in settings_raw)
        keys = [s["key"] for s in settings]
        if len(set(keys)) != len(keys):
            raise ValueError("two settings have the same key")
        return Plugin(id=pid, kind=kind, title=title, order=order, description=description, version=version, code=code,
                      skill=skill, settings=settings, path=str(folder))
    url = str(raw.get("url", "") or "")
    if url and not url.startswith("https://"):
        raise ValueError("an mcp plugin's address must start with https://")
    key_param = str(raw.get("key_param", "") or "")
    if key_param and not re.match(r"^[A-Za-z_][A-Za-z0-9_.-]{0,31}$", key_param):
        raise ValueError("key_param must be a plain parameter name, such as apikey")
    header = str(raw.get("header", "Authorization")).strip() or "Authorization"
    note = str(raw.get("note", "")).strip()[:500]
    # an empty address is allowed: the vendor gives each server its own address, which the user enters in Settings
    return Plugin(id=pid, kind=kind, title=title, order=order, description=description, url=url, header=header, note=note,
                  key_param=key_param, needs_address=not url, path=str(folder))


def _read(root: Path) -> tuple[list[Plugin], list[str]]:
    plugins: list[Plugin] = []
    errors: list[str] = []
    if not root.is_dir():
        return plugins, [f"plugins folder not found: {root}"]
    for manifest in sorted(root.glob("*/plugin.json")):
        try:
            plugin = parse(json.loads(manifest.read_text(encoding="utf-8")), manifest.parent)
        except (OSError, ValueError) as e:  # json.JSONDecodeError is a ValueError
            errors.append(f"{manifest.parent.name}/{manifest.name}: {e}")
            continue
        plugins.append(plugin)
    plugins.sort(key=lambda p: (p.order, p.id))
    seen: dict[str, str] = {}
    for p in plugins:
        for t in p.tools:
            if t.name in seen:
                errors.append(f"{p.id}: tool {t.name} is already offered by {seen[t.name]}")
            seen.setdefault(t.name, p.id)
    ids = [p.id for p in plugins]
    dup = {i for i in ids if ids.count(i) > 1}
    if dup:
        errors.append(f"duplicate plugin ids: {', '.join(sorted(dup))}")
    return plugins, errors


def load(refresh: bool = False) -> tuple[list[Plugin], list[str]]:
    """The valid plugins (sorted by order) and the reasons some manifests were skipped. Read once; `refresh` reads again."""
    global _loaded
    with _lock:
        if _loaded is None or refresh:
            _loaded = _read(ROOT)
        return _loaded


def _of_kind(kind: str) -> list[Plugin]:
    return [p for p in load()[0] if p.kind == kind]


def database_groups() -> tuple[dict[str, Any], ...]:
    """The connector switches: {id, title, tools}, in the order of the manifests."""
    return tuple({"id": p.id, "title": p.title, "tools": tuple(t.name for t in p.tools)} for p in _of_kind("database"))


def tools() -> list[tuple[Plugin, Tool]]:
    return [(p, t) for p in _of_kind("database") for t in p.tools]


def direct_names() -> tuple[str, ...]:
    return tuple(t.name for _, t in tools() if t.direct)


def direct_keywords() -> dict[str, tuple[str, ...]]:
    return {t.name: t.keywords for _, t in tools() if t.direct and t.keywords}


def cached_names() -> tuple[str, ...]:
    return tuple(t.name for _, t in tools() if t.cached)


def module_tools(module: str) -> tuple[str, ...]:
    """The tools whose functions live in one module, in manifest order (the database tool schemas are built from these)."""
    return tuple(t.name for _, t in tools() if t.module == module)


def function_of(name: str) -> str | None:
    for _, t in tools():
        if t.name == name:
            return t.function
    return None


def mcp_presets() -> list[dict[str, Any]]:
    """The MCP servers the app knows how to describe, in the shape Settings → Connections uses."""
    return [{"id": p.id, "name": p.title, "url": p.url, "header": p.header, "note": p.note, "key_param": p.key_param,
             "needs_address": p.needs_address} for p in _of_kind("mcp")]


# ---- state, checks and switches -------------------------------------------------------------------------------------------

def _read_checks() -> dict[str, Any]:
    try:
        data = json.loads(CHECKS.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_check(pid: str, result: dict[str, Any]) -> None:
    with _lock:
        data = _read_checks()
        data[pid] = result
        CHECKS.parent.mkdir(parents=True, exist_ok=True)
        tmp = CHECKS.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(CHECKS)


def _mcp_entry(pid: str) -> dict[str, Any] | None:
    from biomni_ui.tools import mcp_client

    return next((s for s in mcp_client._load() if s.get("id") == pid), None)


def _requirement_met(requires: str) -> bool:
    """Whether what a plugin needs is there: a saved token. A plugin with no requirement is always ready."""
    if requires == "lens_token":
        from biomni_ui.papers import patents

        return bool(patents.status().get("lens", {}).get("set"))
    if requires == "notion_token":
        from biomni_ui.store import notion

        return bool(notion.status().get("connected"))
    return True


SWITCHES = Path(__file__).resolve().parent.parent.parent / "ui_data" / "plugin_switches.json"


def _switches() -> dict[str, bool]:
    try:
        data = json.loads(SWITCHES.read_text(encoding="utf-8"))
        return {str(k): bool(v) for k, v in data.items()} if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def knowledge_enabled(kb_kind: str) -> bool:
    """Whether the knowledge base may search the sources of this kind. A source is on unless its plugin is switched off."""
    for p in _of_kind("knowledge"):
        if p.kb_kind == kb_kind:
            return _switches().get(p.id, True)
    return True


def knowledge_kinds() -> tuple[str, ...]:
    """The knowledge base kinds that are switched on. A kind with no knowledge plugin (local folders, whose access is set in the
    file-library card) is on."""
    return tuple(k for k in KB_KINDS if knowledge_enabled(k))


def _state(p: Plugin, disabled: set[str]) -> dict[str, Any]:
    if p.kind in ("knowledge", "capability"):
        return {"enabled": _switches().get(p.id, True)}
    if p.kind == "database":
        return {"enabled": p.id not in disabled}
    entry = _mcp_entry(p.id)
    return {"enabled": bool(entry and entry.get("enabled")), "added": entry is not None,
            "key_set": bool(entry and entry.get("key"))}


def status() -> dict[str, Any]:
    """Every plugin with its switch state, its last check and what it offers. Shown in Settings → Connections."""
    from biomni_ui.store import connectors

    plugins, errors = load()
    disabled = connectors._disabled()
    checks = _read_checks()
    always = {g["id"]: bool(g["always"]) for g in connectors.listing()}
    out = []
    for p in plugins:
        item: dict[str, Any] = {"id": p.id, "kind": p.kind, "title": p.title, "order": p.order, "description": p.description,
                                "tools": [t.name for t in p.tools] if p.kind == "database" else [],
                                "check": checks.get(p.id), "checkable": p.kind == "mcp" or p.probe is not None,
                                **_state(p, disabled)}
        if p.kind == "capability":
            item.update(version=p.version, skill=bool(p.skill), checkable=False, tools=capability_tool_names(p),
                        settings=[_setting_view(p.id, s) for s in p.settings])
            out.append(item)
            continue
        if p.kind == "knowledge":
            from biomni_ui.store import kb

            item["kb_kind"] = p.kb_kind
            item["count"] = int(kb.items(kind=p.kb_kind, limit=1).get("counts", {}).get(p.kb_kind, 0)) if p.kb_kind else 0
            item["checkable"] = False
        if p.kind in ("database", "knowledge"):
            item["requires"] = p.requires
            item["requirement_met"] = _requirement_met(p.requires) if p.requires else True  # False: the page says "Needs token"
        if p.kind == "database":
            item["probe"] = p.probe["tool"] if p.probe else None
            item["always"] = always.get(p.id, False)
        elif p.kind == "mcp":
            item["url"] = p.url
            item["note"] = p.note
            item["needs_address"] = p.needs_address
            item["key_param"] = p.key_param
            entry = _mcp_entry(p.id) or {}
            item["key_hint"] = _mask(entry.get("key", ""))
        out.append(item)
    # servers the user added by hand are listed the same way as the shipped ones (switch, check, remove)
    from biomni_ui.tools import mcp_client

    manifest_ids = {p.id for p in plugins}
    for s in mcp_client._load():
        if s["id"] in manifest_ids:
            continue
        out.append({"id": s["id"], "kind": "mcp", "title": s.get("name", s["id"]), "order": 200, "description": "", "tools": [],
                    "check": checks.get(s["id"]), "checkable": True, "enabled": bool(s.get("enabled")), "added": True,
                    "key_set": bool(s.get("key")), "key_hint": _mask(s.get("key", "")), "url": s.get("url", ""),
                    "note": s.get("note", ""), "custom": True, "key_param": s.get("key_param", ""), "needs_address": False})
    return {"plugins": out, "errors": errors}


def _mask(key: str) -> str:
    from biomni_ui.tools import mcp_client

    return mcp_client.mask(key)


def set_enabled(pid: str, on: bool) -> dict[str, Any]:
    """Switch a plugin on or off. A database switch is the connector switch; an MCP plugin is switched after its key is added."""
    from biomni_ui.store import connectors
    from biomni_ui.tools import mcp_client

    p = next((x for x in load()[0] if x.id == pid), None)
    if p is None:
        from biomni_ui.tools import mcp_client

        if any(s["id"] == pid for s in mcp_client._load()):
            mcp_client.set_enabled(pid, on)
            return status()
        raise KeyError(pid)
    if p.kind in ("knowledge", "capability"):
        with _lock:
            data = _switches()
            data[pid] = bool(on)
            SWITCHES.parent.mkdir(parents=True, exist_ok=True)
            SWITCHES.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return status()
    if p.kind == "database":
        if not connectors.set_enabled(pid, on):
            raise KeyError(pid)
    else:
        if _mcp_entry(pid) is None:
            raise ValueError("Add this server with its key first (Settings → Connections).")
        if not mcp_client.set_enabled(pid, on):
            raise KeyError(pid)
    return status()


def _run_probe(p: Plugin) -> str:
    """Call the probe function once and return what it printed (the same call the agent would make)."""
    tool = p.probe["tool"]
    fn_path = next(t.function for t in p.tools if t.name == tool)
    module, attr = fn_path.split(":", 1)
    fn: Callable[..., Any] = getattr(importlib.import_module(module), attr)
    return str(fn(**p.probe["args"]))


def check(pid: str) -> dict[str, Any]:
    """Run a plugin's check now and keep the result: a database probe call, or a test of the MCP server. Only the user starts this."""
    from biomni_ui.tools import mcp_client

    p = next((x for x in load()[0] if x.id == pid), None)
    t0 = time.time()
    if p is None:
        from biomni_ui.tools import mcp_client

        if not any(s["id"] == pid for s in mcp_client._load()):
            raise KeyError(pid)
        try:
            res = mcp_client.test_server(pid)
            result = {"ok": bool(res.get("ok")), "detail": f"{len(res.get('tools', []))} tools answered"}
        except Exception as e:  # a failed check is kept with its reason, not raised
            result = {"ok": False, "detail": f"{type(e).__name__}: {str(e)[:200]}"}
        result = {**result, "checked": time.time(), "seconds": round(time.time() - t0, 1)}
        _write_check(pid, result)
        return result
    if p.kind == "mcp":
        if _mcp_entry(pid) is None:
            result = {"ok": False, "detail": "Not added yet: enter its address and key in Settings → Connections first."}
        else:
            try:
                res = mcp_client.test_server(pid)
                result = {"ok": bool(res.get("ok")), "detail": f"{len(res.get('tools', []))} tools answered"}
            except Exception as e:  # a failed check is kept with its reason, not raised
                result = {"ok": False, "detail": f"{type(e).__name__}: {str(e)[:200]}"}
    elif p.probe is None:
        result = {"ok": None, "detail": "No check is defined for this plugin."}
    elif not _requirement_met(p.requires):
        result = {"ok": None, "detail": "Add the token first (Settings → Connections), then check again."}
    else:
        disabled = set(_state_disabled())
        if p.id in disabled:
            result = {"ok": False, "detail": "Switched off: switch it on to check it."}
        else:
            try:
                out = _run_probe(p)
                ok = bool(out.strip()) and not any(w in out[:300] for w in FAIL_WORDS)
                result = {"ok": ok, "detail": " ".join(out.split())[:200]}
            except Exception as e:  # a failed probe is kept with its reason
                result = {"ok": False, "detail": f"{type(e).__name__}: {str(e)[:200]}"}
    result = {**result, "checked": time.time(), "seconds": round(time.time() - t0, 1)}
    _write_check(pid, result)
    return result


def _state_disabled() -> set[str]:
    from biomni_ui.store import connectors

    return connectors._disabled()


# ---- capability plugins: their settings and their tools --------------------------------------------------------------------

PLUGIN_SETTINGS = Path(__file__).resolve().parent.parent.parent / "ui_data" / "plugin_settings.json"  # the user's values, kept
# outside the plugin folders, so replacing a folder (an upgrade) keeps them
_cap_modules: dict[str, Any] = {}
_cap_errors: dict[str, str] = {}


def _saved_settings() -> dict[str, dict[str, Any]]:
    try:
        data = json.loads(PLUGIN_SETTINGS.read_text(encoding="utf-8"))
        return {str(k): v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _capability(pid: str) -> Plugin | None:
    return next((p for p in _of_kind("capability") if p.id == pid), None)


def plugin_settings(pid: str) -> dict[str, Any]:
    """The values of a capability's settings: the user's saved values, or the defaults in the manifest."""
    p = _capability(pid)
    if p is None:
        return {}
    saved = _saved_settings().get(pid, {})
    out: dict[str, Any] = {}
    for s in p.settings:
        if s["type"] == "secret":
            continue  # secrets are read only by the plugin's own code, through capability_secret
        value = saved.get(s["key"], s["default"])
        try:
            out[s["key"]] = _checked_value(s, value)
        except ValueError:
            out[s["key"]] = s["default"]  # a value that no longer fits the manifest falls back to its default
    return out


def _checked_value(s: dict[str, Any], value: Any) -> Any:
    if s["type"] == "bool":
        if not isinstance(value, bool):
            raise ValueError(f"{s['key']} must be on or off")
        return value
    if s["type"] == "int":
        if not isinstance(value, int) or isinstance(value, bool) or not s["min"] <= value <= s["max"]:
            raise ValueError(f"{s['key']} must be a whole number from {s['min']} to {s['max']}")
        return value
    if s["type"] == "choice":
        if value not in s["options"]:
            raise ValueError(f"{s['key']} must be one of {', '.join(s['options'])}")
        return value
    if not isinstance(value, str) or len(value) > 200:
        raise ValueError(f"{s['key']} must be text of at most 200 characters")
    return value


def _secret_name(pid: str) -> str:
    return f"plugin-{pid}"  # the name of the capability's file in the secrets store


def _save_secrets(pid: str, changes: dict[str, str | None]) -> None:
    """Write secret settings into the encrypted store: a text replaces the value, None removes it."""
    from biomni_ui.core import secrets_store

    with _lock:
        try:
            data = secrets_store.load_json(_secret_name(pid)) or {}
            for key, value in changes.items():
                if value is None:
                    data.pop(key, None)
                else:
                    data[key] = value
            if data:
                secrets_store.save_json(_secret_name(pid), data)
            else:
                secrets_store.delete(_secret_name(pid))
        except (OSError, ValueError, RuntimeError) as e:
            raise ValueError(f"the key could not be stored on this computer ({type(e).__name__})") from e


def capability_secret(pid: str, key: str) -> str | None:
    """The saved value of a secret setting, for the capability's own code (for example a key an online service needs). It is never
    returned to the page or to the agent. None when it is not set or the store cannot be read."""
    p = _capability(pid)
    if p is None or not any(s["key"] == key and s["type"] == "secret" for s in p.settings):
        return None
    from biomni_ui.core import secrets_store

    try:
        data = secrets_store.load_json(_secret_name(pid))
    except (OSError, ValueError, RuntimeError):
        return None
    value = data.get(key) if isinstance(data, dict) else None
    return value if isinstance(value, str) and value else None


def _setting_view(pid: str, s: dict[str, Any]) -> dict[str, Any]:
    """One setting as the settings page shows it. A secret shows only whether it is set."""
    if s["type"] == "secret":
        return {**s, "value": None, "set": capability_secret(pid, s["key"]) is not None}
    return {**s, "value": plugin_settings(pid).get(s["key"], s["default"])}


def save_plugin_settings(pid: str, values: dict[str, Any]) -> dict[str, Any]:
    """Save the user's values for a capability. Only the keys the manifest defines are accepted; each is checked against its type.
    A secret goes to the encrypted store: a text replaces it, an empty text keeps the saved one, and null removes it."""
    p = _capability(pid)
    if p is None:
        raise KeyError(pid)
    known = {s["key"]: s for s in p.settings}
    clean: dict[str, Any] = {}
    secret_changes: dict[str, str | None] = {}
    for key, value in (values or {}).items():
        if key not in known:
            raise ValueError(f"{key} is not a setting of {p.title}")
        if known[key]["type"] == "secret":
            if value is None:
                secret_changes[key] = None
            elif isinstance(value, str) and len(value) <= 500:
                if value.strip():
                    secret_changes[key] = value.strip()
            else:
                raise ValueError(f"{key} must be text of at most 500 characters")
            continue
        clean[key] = _checked_value(known[key], value)
    if secret_changes:
        _save_secrets(pid, secret_changes)
    with _lock:
        data = _saved_settings()
        data.setdefault(pid, {}).update(clean)
        PLUGIN_SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        PLUGIN_SETTINGS.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return plugin_settings(pid)


def capability_module(pid: str) -> Any:
    """The tools of a capability plugin, as a module the agent's registry can import: each SCHEMAS entry becomes a function here.
    The code is read from the plugin folder only. A switched-off capability answers with a sentence instead of running, and the
    user's settings fill in the arguments the agent did not give."""
    if pid in _cap_modules:
        return _cap_modules[pid]
    p = _capability(pid)
    if p is None:
        return None
    code_path = Path(p.path) / p.code
    try:
        spec = importlib.util.spec_from_file_location(f"biomni_plugin_{pid}_code", code_path)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot read {code_path}")
        code = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = code
        spec.loader.exec_module(code)
        schemas = list(getattr(code, "SCHEMAS", []))
        mod = types.ModuleType(f"biomni_plugin_{pid}")
        mod.SCHEMAS = []
        for schema in schemas:
            target = getattr(code, schema["name"])
            setattr(mod, schema["name"], _capability_call(pid, target))
            mod.SCHEMAS.append({**schema, "module": mod.__name__})
        sys.modules[mod.__name__] = mod
    except Exception as e:  # a broken capability is reported and skipped; the others still load
        _cap_errors[pid] = f"{type(e).__name__}: {str(e)[:300]}"
        return None
    _cap_errors.pop(pid, None)
    _cap_modules[pid] = mod
    return mod


IMPORT_DIR = Path(__file__).resolve().parent / "importable"  # one small module per capability, on the path of the agent's Python session and shell


def import_capability(name: str) -> Any:
    """`import biomni_plugin_<id>` outside the app (the agent's Python session, its shell, its background jobs): the module the app builds, put under that name.
    The instructions give the agent this import path (relevant.py, find_tools), so it has to work wherever the agent writes code."""
    pid = name.removeprefix("biomni_plugin_")
    mod = capability_module(pid)
    if mod is None:
        raise ImportError(f"the {pid} capability cannot be loaded: {capability_error(pid) or 'there is no such capability'}", name=name)
    sys.modules[name] = mod
    return mod


def _capability_call(pid: str, target: Callable[..., Any]) -> Callable[..., Any]:
    names = list(inspect.signature(target).parameters)

    @functools.wraps(target)
    def call(*args: Any, **kwargs: Any) -> Any:
        if not _switches().get(pid, True):
            return f"This capability is switched off in Settings → Connections ({pid}). Ask the user to switch it on."
        taken = set(names[: len(args)]) | set(kwargs)
        for key, value in plugin_settings(pid).items():
            if key in names and key not in taken:
                kwargs[key] = value
        return target(*args, **kwargs)

    return call


def capability_schemas() -> list[dict[str, Any]]:
    """The tool schemas of every capability plugin that loads, ready for the agent's registry (fast_tools adds them)."""
    out: list[dict[str, Any]] = []
    for p in _of_kind("capability"):
        mod = capability_module(p.id)
        if mod is not None:
            out.extend(dict(s) for s in mod.SCHEMAS)
    return out


def capability_tool_names(p: Plugin) -> list[str]:
    mod = capability_module(p.id)
    return [s["name"] for s in mod.SCHEMAS] if mod is not None else []


def capability_error(pid: str) -> str:
    return _cap_errors.get(pid, "")


def capability_skill_files() -> dict[str, Path]:
    """The guidance file of each capability plugin, by skill id ('<plugin id>-guide'). The skills list reads them as built-in skills."""
    return {f"{p.id}-guide": Path(p.path) / p.skill for p in _of_kind("capability") if p.skill}
