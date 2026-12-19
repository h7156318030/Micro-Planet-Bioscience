"""Connections to MCP servers (Model Context Protocol) over Streamable HTTP, so the agent can use a hosted tool service such as PatSnap's
patent search.

The app keeps a short list of servers in ui_data/mcp_servers.json: a name, an address, the headers the server needs (usually one key),
and whether it is switched on. A server that is off is never offered to the agent. The key is stored on this computer only, is never
shown in full in the app, and is not part of a release.

The client speaks JSON-RPC 2.0: initialize, then tools/list and tools/call. A reply may come as plain JSON or as an event stream; both are
read. Where the server gives a session id, it is sent back on every later call.
"""

from __future__ import annotations

import json
import re
import threading
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

import httpx

ROOT = Path(__file__).resolve().parent.parent.parent
STORE = ROOT / "ui_data" / "mcp_servers.json"
PROTOCOL = "2025-03-26"
TIMEOUT = 60
_lock = threading.Lock()

# Servers the app knows how to describe. The address is the one the vendor documents; a user may replace it with the one in their account.
from biomni_ui.skills import plugins as _plugins  # the presets are the mcp plugins in plugins/<id>/plugin.json
PRESETS: list[dict[str, Any]] = _plugins.mcp_presets()


KEYS_NAME = "mcp_keys"  # the servers' keys, in the encrypted store next to the server list (never in the plain file)


def _keys() -> dict[str, str]:
    from biomni_ui.core import secrets_store

    return {str(k): str(v) for k, v in (secrets_store.load_json(KEYS_NAME, STORE.parent) or {}).items()}


def _load() -> list[dict[str, Any]]:
    """The servers, each with its key. A key still found in the plain file (saved before keys were encrypted) is moved to the encrypted
    store, and the plain file is rewritten without it."""
    try:
        raw = json.loads(STORE.read_text(encoding="utf-8")).get("servers", [])
    except (OSError, ValueError):
        return []
    keys = _keys()
    migrated = False
    for s in raw:
        if s.get("key"):
            keys[str(s["id"])] = str(s["key"])
            migrated = True
    if migrated:
        _write_keys(keys)
        _write_file([{k: v for k, v in s.items() if k != "key"} for s in raw])
    return [{**s, "key": keys.get(str(s["id"]), "")} for s in raw]


def _write_keys(keys: dict[str, str]) -> None:
    from biomni_ui.core import secrets_store

    secrets_store.save_json(KEYS_NAME, {k: v for k, v in keys.items() if v}, STORE.parent)


def _write_file(servers: list[dict[str, Any]]) -> None:
    STORE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STORE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"servers": servers}, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STORE)


def _save(servers: list[dict[str, Any]]) -> None:
    """Saves the server list: keys go to the encrypted store, the plain file keeps everything else."""
    _write_keys({str(s["id"]): str(s.get("key") or "") for s in servers})
    _write_file([{k: v for k, v in s.items() if k != "key"} for s in servers])


def mask(key: str) -> str:
    key = key or ""
    return "" if not key else (key[:3] + "…" + key[-3:]) if len(key) > 10 else "•••"


def listing() -> list[dict[str, Any]]:
    """The servers for the app: no key in full, and the presets they came from."""
    out = []
    for s in _load():
        out.append({"id": s["id"], "name": s.get("name", s["id"]), "url": s.get("url", ""), "header": s.get("header", "Authorization"),
                    "key_hint": mask(s.get("key", "")), "enabled": bool(s.get("enabled")), "note": s.get("note", "")})
    return out


def presets() -> list[dict[str, Any]]:
    have = {s["id"] for s in _load()}
    return [{**p, "added": p["id"] in have} for p in PRESETS]


KEY_PARAM_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]{0,31}$")


def _scrub(text: str, key: str) -> str:
    """The text with the key taken out, as typed and as it appears in an address (error messages can quote an address)."""
    for secret in {key, quote(key, safe="")} - {""}:
        text = text.replace(secret, "•••")
    return text


def scrub(text: str, key: str) -> str:
    """Public form of _scrub: a message that may quote an address is shown without the key."""
    return _scrub(text, key)


def address_for(server: dict[str, Any]) -> str:
    """The address a call goes to. A key that the server wants inside its address (key_param, such as PatSnap's apikey) is added here,
    and only here: it is never part of the stored address or of any listing."""
    url, key, param = server["url"], server.get("key", ""), server.get("key_param", "")
    if not (param and key):
        return url
    return url + ("&" if "?" in url else "?") + urlencode({param: key})


def _split_address(url: str, key: str) -> tuple[str, str, str]:
    """(address, key, key parameter). An address pasted with its key in the query (…?apikey=…) is split, so the key is kept apart from
    the address. A pasted key that differs from the Key field is refused, rather than guessed at."""
    parts = urlsplit(url)
    if not parts.query:
        return url, key, ""
    pairs = parse_qsl(parts.query, keep_blank_values=True)
    if len(pairs) != 1:
        raise ValueError("Paste the address without its query parameters, and enter the key in the Key field.")
    param, value = pairs[0]
    if key and key != value:
        raise ValueError(f"The key in the address ({param}) does not match the Key field.")
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", "")), key or value, param


def add(name: str, url: str, key: str, header: str = "Authorization", note: str = "", preset_id: str | None = None) -> dict[str, Any]:
    url = (url or "").strip()
    if not re.match(r"^https://[^\s]+$", url):
        raise ValueError("The address must start with https://")
    address, key, pasted_param = _split_address(url, (key or "").strip())
    preset = next((p for p in PRESETS if p["id"] == preset_id), None) if preset_id else None
    key_param = pasted_param or str((preset or {}).get("key_param", "") or "")
    if key_param and not KEY_PARAM_RE.match(key_param):
        raise ValueError("The key parameter name must be a plain word, such as apikey.")
    with _lock:
        servers = _load()
        sid = preset_id or ("srv-" + uuid.uuid4().hex[:8])
        servers = [s for s in servers if s["id"] != sid]
        entry = {"id": sid, "name": (name or sid).strip()[:80], "url": address, "header": (header or "Authorization").strip()[:60],
                 "key": key, "key_param": key_param, "enabled": False, "note": note[:300]}
        servers.append(entry)
        _save(servers)
    return {"id": sid, "enabled": False}


def set_oauth(sid: str, on: bool) -> bool:
    """Mark a server as signed in with OAuth (its requests then carry the access token instead of a fixed key)."""
    with _lock:
        servers = _load()
        hit = next((s for s in servers if s["id"] == sid), None)
        if hit is None:
            return False
        hit["oauth"] = bool(on)
        _save(servers)
    return True


def set_enabled(sid: str, enabled: bool) -> bool:
    with _lock:
        servers = _load()
        hit = next((s for s in servers if s["id"] == sid), None)
        if hit is None:
            return False
        hit["enabled"] = bool(enabled)
        _save(servers)
    return True


def remove(sid: str) -> bool:
    with _lock:
        servers = _load()
        kept = [s for s in servers if s["id"] != sid]
        if len(kept) == len(servers):
            return False
        _save(kept)
    return True


def enabled_servers() -> list[dict[str, Any]]:
    """The servers switched on in Settings that the current task's project has mounted (every one when no project rule is active)."""
    from biomni_ui.store import mounts

    return [s for s in _load() if s.get("enabled") and mounts.active_on("mcp", str(s.get("id")))]


class McpSession:
    """One connection to one server: initialize once, then list tools and call them."""

    def __init__(self, server: dict[str, Any]):
        self.server = server
        self.session_id: str | None = None
        self.initialized = False
        self._id = 0

    def _headers(self) -> dict[str, str]:
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": PROTOCOL}
        key = self.server.get("key", "")
        if key and not self.server.get("key_param"):  # a key that travels in the address is not also sent as a header
            name = self.server.get("header") or "Authorization"
            h[name] = f"Bearer {key}" if name.lower() == "authorization" and not key.lower().startswith("bearer ") else key
        if self.server.get("oauth"):  # P3-1: a server signed in with OAuth sends its current access token (refreshed when near its end)
            from biomni_ui.tools import mcp_oauth

            token = mcp_oauth.access_token(self.server["id"])
            if token:
                h["Authorization"] = f"Bearer {token}"
        if self.session_id:
            h["Mcp-Session-Id"] = self.session_id
        return h

    @staticmethod
    def _parse(resp: httpx.Response, want_id: int | None) -> dict[str, Any] | None:
        text = resp.text or ""
        if "text/event-stream" in resp.headers.get("content-type", ""):
            for line in text.splitlines():
                if line.startswith("data:"):
                    try:
                        msg = json.loads(line[5:].strip())
                    except ValueError:
                        continue
                    if want_id is None or msg.get("id") == want_id:
                        return msg
            return None
        try:
            return json.loads(text) if text.strip() else None
        except ValueError:
            return None

    def _rpc(self, method: str, params: dict[str, Any] | None = None, notify: bool = False) -> dict[str, Any] | None:
        payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        want = None
        if not notify:
            self._id += 1
            payload["id"] = want = self._id
        key = self.server.get("key", "")
        try:
            with httpx.Client(timeout=TIMEOUT) as client:
                resp = client.post(address_for(self.server), json=payload, headers=self._headers())
        except httpx.HTTPError as e:  # the address may carry the key, so the message must not show it
            raise RuntimeError(_scrub(f"{type(e).__name__}: {e}", key)) from None
        sid = resp.headers.get("mcp-session-id")
        if sid:
            self.session_id = sid
        if resp.status_code >= 400:
            raise RuntimeError(_scrub(f"{self.server.get('name', 'MCP server')} answered {resp.status_code}: {resp.text[:200]}", key))
        if notify:
            return None
        msg = self._parse(resp, want)
        if msg is None:
            raise RuntimeError(f"{self.server.get('name', 'MCP server')} gave no reply to {method}")
        if "error" in msg:
            raise RuntimeError(f"{method} failed: {str(msg['error'])[:300]}")
        return msg.get("result") or {}

    def initialize(self) -> None:
        if self.initialized:
            return
        self._rpc("initialize", {"protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": {"name": "biomni-desk", "version": "1"}})
        self._rpc("notifications/initialized", notify=True)
        self.initialized = True

    def status_code(self) -> int:
        """The HTTP status of one initialize request: 401 or 403 when the server asks for a key, 200 when it answers."""
        payload = {"jsonrpc": "2.0", "id": 0, "method": "initialize",
                   "params": {"protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": {"name": "biomni-desk", "version": "1"}}}
        key = self.server.get("key", "")
        try:
            with httpx.Client(timeout=TIMEOUT) as client:
                resp = client.post(address_for(self.server), json=payload, headers=self._headers())
        except httpx.HTTPError as e:  # the address may carry the key, so the message must not show it
            raise RuntimeError(_scrub(f"{type(e).__name__}: {e}", key)) from None
        return resp.status_code

    def tools(self) -> list[dict[str, Any]]:
        self.initialize()
        return list(self._rpc("tools/list", {}).get("tools") or [])

    def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.initialize()
        return self._rpc("tools/call", {"name": name, "arguments": arguments})


def test_server(sid: str) -> dict[str, Any]:
    """Connect to one saved server and list its tools (for the Settings page's test button)."""
    hit = next((s for s in _load() if s["id"] == sid), None)
    if hit is None:
        raise ValueError("No such server")
    tools = McpSession(hit).tools()
    return {"ok": True, "tools": [{"name": t.get("name"), "description": " ".join(str(t.get("description", "")).split())[:200]} for t in tools]}


def result_text(result: dict[str, Any]) -> str:
    """The text of a tool result: its text parts, or the JSON of the whole result when it has no text."""
    parts = [str(c.get("text", "")) for c in (result.get("content") or []) if isinstance(c, dict) and c.get("type") == "text"]
    text = "\n".join(p for p in parts if p).strip() or json.dumps(result, ensure_ascii=False)
    if result.get("isError"):
        text = "The tool reported an error: " + text
    return text[:30000] + ("\n... (truncated)" if len(text) > 30000 else "")


WRITE_REFUSED = ("This tool is not marked read-only by its server, so it may change data outside the app. Do not run it directly: "
                 "propose it in the chat (app_propose with action mcp_write), and it runs only if the researcher says yes on the card.")
_READ_ONLY: dict[tuple[str, str], bool] = {}  # (server id, tool name) -> whether the server marks the tool read-only


def is_read_only(server: dict[str, Any], tool: str) -> bool:
    """True only when the server's own tool list marks this tool readOnlyHint. A tool not on the list is not read-only."""
    key = (server["id"], tool)
    if key not in _READ_ONLY:
        for t in McpSession(server).tools():
            name = str(t.get("name") or "")
            _READ_ONLY[(server["id"], name)] = (t.get("annotations") or {}).get("readOnlyHint") is True
    return _READ_ONLY.get(key, False)


def call_tool(server_id: str, tool: str, arguments: dict[str, Any] | None = None, approved: bool = False) -> str:
    """One call for the agent. Refuses a server that is switched off or unknown, and a tool the server does not mark read-only, unless the
    researcher has said yes to this exact call on its card in the chat (approved=True; P3-2)."""
    hit = next((s for s in enabled_servers() if s["id"] == server_id), None)
    if hit is None:
        known = [s["id"] for s in enabled_servers()]
        return f"MCP server {server_id!r} is not switched on in Settings. Switched on: {', '.join(known) or 'none'}."
    try:
        ro = is_read_only(hit, tool)
        if not approved and not ro:
            return WRITE_REFUSED
        from biomni_ui.core import tool_cache

        return tool_cache.get_or_run(
            "mcp",
            f"{server_id}:{tool}",
            arguments or {},
            lambda: result_text(McpSession(hit).call(tool, arguments or {})),
            read_only_hint=ro,
        )
    except (httpx.HTTPError, RuntimeError, ValueError) as e:
        return f"MCP call failed: {type(e).__name__}: {str(e)[:300]}"


def list_for_agent(server_id: str, query: str = "") -> str:
    """The tools of one connected app, the words narrowing them when given (a long app such as Notion has many tools)."""
    hit = next((s for s in enabled_servers() if s["id"] == server_id), None)
    if hit is None:
        return f"MCP server {server_id!r} is not switched on in Settings."
    return f"Tools on {hit.get('name', server_id)} (call one with mcp_call):\n" + search_tools(query, server_id, limit=40)


# ---- what the agent sees of the connected apps ------------------------------------------------------------------------------------
# Claude's way: the instructions name the connected apps (a short list), the agent searches an app's tools by words, and calls one by the
# name the search prints. A server's tool list is kept for a while, so a search does not wait on the network each time.
TOOLS_TTL = 600  # seconds a server's tool list is kept
_TOOLS: dict[str, tuple[float, list[dict[str, Any]]]] = {}


def tools_of(server: dict[str, Any]) -> list[dict[str, Any]]:
    """The server's tools: read from the server, and kept for ten minutes. The read-only marks are kept with them."""
    import time

    now = time.time()
    hit = _TOOLS.get(server["id"])
    if hit and now - hit[0] < TOOLS_TTL:
        return hit[1]
    tools = McpSession(server).tools()
    _TOOLS[server["id"]] = (now, tools)
    for t in tools:
        _READ_ONLY[(server["id"], str(t.get("name") or ""))] = (t.get("annotations") or {}).get("readOnlyHint") is True
    return tools


def _words(text: str) -> list[str]:
    return [w for w in re.split(r"[\s,，、;；/]+", (text or "").lower()) if w]


def search_tools(query: str, server_id: str = "", limit: int = 12) -> str:
    """The tools of the connected apps that match the words (all of them when no words are given), best matches first. Each line names the
    app and the tool, what it does and what it needs. The tool is then called with mcp_call."""
    servers = [s for s in enabled_servers() if not server_id or s["id"] == server_id]
    if not servers:
        return f"No connected app{' ' + server_id if server_id else ''} is switched on in Settings."
    words = _words(query)
    rows: list[tuple[int, str]] = []
    for s in servers:
        try:
            tools = tools_of(s)
        except (httpx.HTTPError, RuntimeError, ValueError) as e:
            rows.append((0, f"[{s['id']}] could not be read now: {type(e).__name__}: {str(e)[:160]}"))
            continue
        for t in tools:
            name = str(t.get("name") or "")
            desc = " ".join(str(t.get("description", "")).split())
            hay = f"{name} {desc}".lower()
            score = sum(1 for w in words if w in hay) if words else 1
            if words and not score:
                continue
            req = [str(r) for r in ((t.get("inputSchema") or {}).get("required") or [])]
            note = "" if (t.get("annotations") or {}).get("readOnlyHint") is True else " (changes data: proposed in the chat first)"
            rows.append((score, f"[{s['id']}] {name}: {desc[:160]}" + (f" (required: {', '.join(req)})" if req else "") + note))
    if not rows or all(score == 0 for score, _ in rows):
        return f"No tool of the connected apps matches {query!r}. Try other words."
    rows.sort(key=lambda r: -r[0])
    more = len(rows) - limit
    return "\n".join(line for _, line in rows[:limit]) + (f"\n... {more} more: use more words to narrow it." if more > 0 else "")


def connected_block() -> str:
    """The connected apps, for a task's instructions: name, id, what each is for, and its tool count when it is known. Nothing is read from the
    servers here, so a task starts at once."""
    servers = enabled_servers()
    if not servers:
        return ""
    lines = ["## Connected apps (switched on by the researcher)",
             "Find an app's tools with mcp_search (words about what you need), then call one with mcp_call by the tool name it prints. Do not say "
             "that an app is not connected, or that it has no tool for something, before you have searched it."]
    for s in servers:
        cached = _TOOLS.get(s["id"])
        count = f", {len(cached[1])} tools" if cached else ""
        lines.append(f"- {s.get('name', s['id'])} (id: {s['id']}): {s.get('note', '')}{count}")
    return "\n".join(lines)
