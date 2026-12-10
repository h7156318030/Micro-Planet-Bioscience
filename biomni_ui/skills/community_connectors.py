"""The community list of remote connectors: each entry is a vendor's published address, checked on the vendor's own page.

Adding an entry stores its address (and nothing else) as a connector in the MCP list, switched off, so the user adds a key if one is
needed and switches it on. Only https addresses are accepted. Community entries never add Python code: a connector is an address, and
the agent calls it through the same MCP client as any other server. Skills are listed in the community hub (Library → Skills).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

CATALOG = Path(__file__).resolve().parent / "community_connectors.json"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")


def _entries() -> list[dict[str, Any]]:
    """The valid entries of the catalog. An entry without an https address, a plain id or a name is left out."""
    try:
        data = json.loads(CATALOG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for e in data.get("entries", []) if isinstance(data, dict) else []:
        if not isinstance(e, dict):
            continue
        eid, url, name = str(e.get("id", "")), str(e.get("url", "")), str(e.get("name", "")).strip()
        if not ID_RE.match(eid) or not re.match(r"^https://[^\s]+$", url) or not name:
            continue
        out.append({**e, "id": eid, "url": url, "name": name[:80]})
    return out


def listing() -> dict[str, Any]:
    """The community connectors, each with whether it is already in the MCP list, and the catalog's note."""
    from biomni_ui.tools import mcp_client

    try:
        note = str(json.loads(CATALOG.read_text(encoding="utf-8")).get("note", ""))
    except (OSError, ValueError, AttributeError):
        note = ""
    servers = {s["id"]: s for s in mcp_client._load()}
    out = []
    for e in _entries():
        s = servers.get(e["id"])
        out.append({**e, "added": s is not None, "enabled": bool(s and s.get("enabled")), "key_set": bool(s and s.get("key"))})
    return {"note": note, "entries": out}


def add(entry_id: str) -> dict[str, Any]:
    """Add one community connector to the MCP list: its address, switched off, with no key."""
    from biomni_ui.tools import mcp_client
    from biomni_ui.skills import plugins

    hit = next((e for e in _entries() if e["id"] == entry_id), None)
    if hit is None:
        raise KeyError(entry_id)
    if entry_id in {p.id for p in plugins.load()[0]}:
        raise ValueError("This name is already a plugin of the app; it is listed in the plugins above.")
    if any(s["id"] == entry_id for s in mcp_client._load()):
        raise ValueError("Already added. Switch it on in the MCP list.")
    note = " ".join(str(hit.get("description", "")).split())[:300]
    mcp_client.add(hit["name"], hit["url"], "", hit.get("header") or "Authorization", note, preset_id=entry_id)
    return {"id": entry_id, "added": True}


NEEDS_KEY = (401, 403)  # what a server answers when it wants a key


def connect(entry_id: str, key: str = "") -> dict[str, Any]:
    """Connect an added community connector in one step: a key given here is saved (encrypted), the server is asked whether it answers, and
    it is switched on only when it does. A server that answers 401 or 403 needs a key: it stays off and the caller asks for one."""
    from biomni_ui.tools import mcp_client

    hit = next((e for e in _entries() if e["id"] == entry_id), None)
    if hit is None:
        raise KeyError(entry_id)
    server = next((s for s in mcp_client._load() if s["id"] == entry_id), None)
    if server is None:
        raise ValueError("Add it first.")
    note = " ".join(str(hit.get("description", "")).split())[:300]
    if key.strip():  # saving the key replaces the entry (switched off); it is switched on below if the server answers
        mcp_client.add(hit["name"], hit["url"], key.strip(), hit.get("header") or "Authorization", note, preset_id=entry_id)
        server = next(s for s in mcp_client._load() if s["id"] == entry_id)
    session = mcp_client.McpSession(server)
    try:
        status = session.status_code()
        if status in NEEDS_KEY:
            mcp_client.set_enabled(entry_id, False)
            return {"id": entry_id, "connected": False, "needs_key": True, "error": ""}
        if status >= 400:
            mcp_client.set_enabled(entry_id, False)
            return {"id": entry_id, "connected": False, "needs_key": False, "error": f"HTTP {status}"}
        tools = session.tools()
    except RuntimeError as e:
        mcp_client.set_enabled(entry_id, False)
        return {"id": entry_id, "connected": False, "needs_key": False, "error": str(e)[:300]}
    mcp_client.set_enabled(entry_id, True)
    return {"id": entry_id, "connected": True, "needs_key": False, "error": "", "tools": len(tools)}
