"""The connected-apps store (PLAN.md P9): a curated list of remote MCP servers, grouped by category, each with how it connects, and a sources
library: where to look for more apps, and how far each place has been checked. The app does the connecting itself; nothing here is a custom
integration. A server is added to the MCP list, signed in on or given its key, and switched on when it answers.

The catalog (app_store_catalog.json) is the only list of apps. An entry whose address is not https is left out. A source is a link to where
apps are published: "verified" (its address was checked against the vendor's page), "pending" (found, not yet confirmed), "none" (no official
remote address was found), or a community directory (to be checked by hand before anything is added from it).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

CATALOG = Path(__file__).resolve().parent / "app_store_catalog.json"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")
KEY_PARAM_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]{0,31}$")
AUTHS = ("dcr", "client", "none", "key")  # key: the researcher pastes the key the vendor gives (in a header, or in the address's query)
SOURCE_KINDS = ("official", "community")
SOURCE_STATUS = ("verified", "pending", "none")


def _sources(raw: Any) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for s in raw if isinstance(raw, list) else []:
        if not isinstance(s, dict) or not ID_RE.match(str(s.get("id", ""))) or not s.get("name"):
            continue
        if not re.match(r"^https://[^\s]+$", str(s.get("url", ""))) or s.get("kind") not in SOURCE_KINDS:
            continue
        status = str(s.get("status", ""))
        if (s.get("kind") == "official" and status not in SOURCE_STATUS) or (s.get("kind") == "community" and status):
            continue
        src: dict[str, str] = {
            "id": s["id"],
            "name": str(s["name"]),
            "url": s["url"],
            "kind": s["kind"],
            "status": status,
            "what": str(s.get("what", "")),
            "what_en": str(s.get("what_en", "")),
            "checked": str(s.get("checked", "")),
        }
        if s.get("name_en"):
            src["name_en"] = str(s["name_en"])
        out.append(src)
    return out


def catalog() -> dict[str, Any]:
    """The categories, the valid entries, the life packs, and the sources of the catalog."""
    try:
        data = json.loads(CATALOG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"checked_on": "", "note": "", "note_en": "", "categories": [], "packs": [], "entries": [], "sources": []}
    cats = [c for c in data.get("categories", []) if isinstance(c, dict) and c.get("id") and c.get("title")]
    known = {c["id"] for c in cats}
    entries = []
    for e in data.get("entries", []):
        if not isinstance(e, dict):
            continue
        if not ID_RE.match(str(e.get("id", ""))) or not re.match(r"^https://[^\s]+$", str(e.get("url", ""))):
            continue
        if e.get("auth") not in AUTHS or e.get("category") not in known or not e.get("name"):
            continue
        if e.get("key_param") and not KEY_PARAM_RE.match(str(e["key_param"])):
            continue
        entries.append(e)
    ids = {e["id"] for e in entries}
    packs = []
    for p in data.get("packs", []):  # life packs (P3-5): a few entries with one short instruction for the agent
        if not isinstance(p, dict) or not ID_RE.match(str(p.get("id", ""))) or not p.get("title"):
            continue
        packs.append({
            "id": p["id"],
            "title": str(p["title"]),
            "title_en": str(p.get("title_en", "")),
            "what": str(p.get("what", "")),
            "what_en": str(p.get("what_en", "")),
            "skill": str(p.get("skill", "")),
            "skill_en": str(p.get("skill_en", "")),
            "members": [m for m in p.get("members", []) if m in ids],
        })
    return {
        "checked_on": str(data.get("checked_on", "")),
        "note": str(data.get("note", "")),
        "note_en": str(data.get("note_en", "")),
        "categories": cats,
        "packs": packs,
        "entries": entries,
        "sources": _sources(data.get("sources")),
    }


def _entry(entry_id: str) -> dict[str, Any]:
    hit = next((e for e in catalog()["entries"] if e["id"] == entry_id), None)
    if hit is None:
        raise KeyError(entry_id)
    return hit


def listing() -> dict[str, Any]:
    """The catalog with each entry's state for this computer: not added, needs a client, needs a sign-in or a key, connected, or added but
    off; and the sources library."""
    from biomni_ui.tools import mcp_client, mcp_oauth

    data = catalog()
    servers = {s["id"]: s for s in mcp_client._load()}
    items = []
    for e in data["entries"]:
        s = servers.get(e["id"])
        if e["auth"] == "key":
            state = "not_added" if s is None else ("connected" if s.get("enabled") else "needs_key")
        elif s is None:
            state = "not_added"
        elif e["auth"] == "none":
            state = "connected" if s.get("enabled") else "added_off"
        elif mcp_oauth.connected(e["id"]):
            state = "connected" if s.get("enabled") else "needs_sign_in"
        elif mcp_oauth.configured(e["id"]):
            state = "needs_sign_in"
        else:
            state = "needs_client" if e["auth"] == "client" else "needs_sign_in"
        items.append({**e, "state": state})
    return {"checked_on": data["checked_on"], "note": data["note"], "note_en": data.get("note_en", ""), "categories": data["categories"], "packs": data["packs"], "items": items,
            "sources": data["sources"]}


def skills_in_use() -> list[dict[str, str]]:
    """The skill lines of the life packs that have at least one member connected (switched on). The agent is told these, so it uses the
    connected services as the pack says (PLAN.md P3-5)."""
    from biomni_ui.tools import mcp_client

    on = {s["id"] for s in mcp_client._load() if s.get("enabled")}
    return [{"pack": p["id"], "title": p["title"], "skill": p["skill"]} for p in catalog()["packs"] if any(m in on for m in p["members"])]


def _connect_with_key(e: dict[str, Any], key: str) -> dict[str, Any]:
    """A server that takes the key the vendor gives: in a header (a bearer token), or in the query of its address (Amap's key=…). The key is
    kept in the encrypted secrets store: the MCP list shows only the address, and the key never goes into the catalog."""
    from urllib.parse import urlencode

    from biomni_ui.tools import mcp_client

    key = (key or "").strip()
    if not key:
        return {"status": "needs_key", "message": e.get("note", "") or "Enter the key first."}
    url, token = e["url"], key
    if e.get("key_param"):
        url = url + "?" + urlencode({e["key_param"]: key})  # the MCP list takes the key out of the address and keeps it apart
        token = ""
    try:
        mcp_client.add(e["name"], url, token, e.get("header") or "Authorization", e.get("description", "")[:300], preset_id=e["id"])
    except ValueError as err:
        return {"status": "failed", "message": mcp_client.scrub(str(err), key)[:300]}
    try:
        mcp_client.test_server(e["id"])
    except (RuntimeError, ValueError) as err:
        mcp_client.set_enabled(e["id"], False)
        return {"status": "failed", "message": mcp_client.scrub(str(err), key)[:300]}
    mcp_client.set_enabled(e["id"], True)
    return {"status": "connected", "message": ""}


def connect(entry_id: str, redirect_uri: str, key: str = "") -> dict[str, Any]:
    """Connects one entry. Returns {status, url?, message?}:
    - none: added and switched on when it answers;
    - key: the key is needed first (status needs_key), then it is kept and the server is switched on when it answers;
    - dcr: the app registers itself, and the reply carries the sign-in address to open;
    - client: the server is added; the researcher sets up the client on the page, then signs in."""
    from biomni_ui.tools import mcp_client, mcp_connect, mcp_oauth

    e = _entry(entry_id)
    if e["auth"] == "key":
        return _connect_with_key(e, key)
    if not any(s["id"] == entry_id for s in mcp_client._load()):
        mcp_client.add(e["name"], e["url"], "", "Authorization", e.get("description", "")[:300], preset_id=entry_id)
    if e["auth"] == "none":
        try:
            mcp_client.test_server(entry_id)
        except (RuntimeError, ValueError) as err:
            mcp_client.set_enabled(entry_id, False)
            return {"status": "failed", "message": str(err)[:300]}
        mcp_client.set_enabled(entry_id, True)
        return {"status": "connected", "message": ""}
    mcp_client.set_oauth(entry_id, True)
    if e["auth"] == "dcr":
        url = mcp_connect.connect(entry_id, e["url"], redirect_uri)
        return {"status": "sign_in", "url": url, "message": ""}
    if mcp_oauth.configured(entry_id):
        return {"status": "sign_in", "url": mcp_oauth.start(entry_id, redirect_uri), "message": ""}
    return {"status": "needs_client", "message": e.get("note", "") or "This server needs an app or client set up first."}


def probe_entry(entry: dict[str, Any], timeout: float = 6.0) -> dict[str, Any]:
    """Live-probe one remote MCP endpoint to verify real reachability & auth mode (Zero-Facade Policy)."""
    import time
    import httpx

    url = str(entry.get("url") or "")
    auth = str(entry.get("auth") or "none")
    t0 = time.perf_counter()
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            if auth == "none":
                r = client.post(
                    url,
                    json={
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "initialize",
                        "params": {
                            "protocolVersion": "2024-11-05",
                            "capabilities": {},
                            "clientInfo": {"name": "mpb-probe", "version": "0.2.1"},
                        },
                    },
                    headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream"},
                )
                ms = round((time.perf_counter() - t0) * 1000.0, 1)
                return {
                    "id": entry["id"],
                    "auth": auth,
                    "reachable": r.status_code == 200,
                    "status": "verified_live" if r.status_code == 200 else "unreachable",
                    "http_status": r.status_code,
                    "latency_ms": ms,
                }
            r = client.get(url, headers={"Accept": "application/json"})
            ms = round((time.perf_counter() - t0) * 1000.0, 1)
            alive = r.status_code in (200, 401, 403, 405)
            st = "key_required" if auth == "key" else "auth_required"
            return {
                "id": entry["id"],
                "auth": auth,
                "reachable": alive,
                "status": st if alive else "unreachable",
                "http_status": r.status_code,
                "latency_ms": ms,
            }
    except Exception as ex:
        ms = round((time.perf_counter() - t0) * 1000.0, 1)
        return {
            "id": entry["id"],
            "auth": auth,
            "reachable": False,
            "status": "unreachable",
            "http_status": 0,
            "latency_ms": ms,
            "error": type(ex).__name__,
        }


def probe_all(timeout: float = 6.0) -> dict[str, Any]:
    """Concurrently probe every MCP App Store endpoint and return real reachability truth metrics."""
    import concurrent.futures

    entries = catalog()["entries"]
    results: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda e: probe_entry(e, timeout=timeout), entries))
    live_free = sum(1 for r in results if r["auth"] == "none" and r["reachable"])
    reachable = sum(1 for r in results if r["reachable"])
    return {
        "total": len(results),
        "reachable": reachable,
        "verified_zero_auth_live": live_free,
        "results": results,
    }


def connect_zero_auth_all(redirect_uri: str = "http://127.0.0.1:8765/api/mcp/oauth/callback") -> dict[str, Any]:
    """One-click connect all verified zero-auth biomedical MCP servers (Open Targets, PubMed, bioRxiv, ClinicalTrials, ChEMBL)."""
    results = []
    for e in catalog()["entries"]:
        if e.get("auth") != "none":
            continue
        res = connect(e["id"], redirect_uri)
        results.append({"id": e["id"], "name": e["name"], **res})
    return {
        "total": len(results),
        "connected": sum(1 for r in results if r.get("status") == "connected"),
        "results": results,
    }
