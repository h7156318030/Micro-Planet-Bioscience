"""One-click connection to a remote MCP server (PLAN.md P9): the app finds the server's sign-in addresses itself (the MCP authorization
standard: the server's 401 answer points to its resource metadata, which names the authorization server, whose metadata gives the
addresses), registers itself as a client when the server allows it (RFC 7591), and then the normal sign-in (mcp_oauth) runs.

Nothing here is specific to one vendor. A server that does not allow registration needs its client set up by hand (mcp_oauth.configure).
"""

from __future__ import annotations

import re
from typing import Any

import httpx

from biomni_ui.tools import mcp_oauth

WWW_RESOURCE = re.compile(r'resource_metadata="([^"]+)"')
PROTOCOL = "2025-06-18"


def _json_get(client: httpx.Client, url: str) -> dict[str, Any]:
    resp = client.get(url, headers={"Accept": "application/json"})
    if resp.status_code != 200:
        raise RuntimeError(f"{url} answered HTTP {resp.status_code}")
    return resp.json()


def discover(mcp_url: str) -> dict[str, str]:
    """The sign-in addresses of an MCP server: {auth_url, token_url, registration_url} ('' when it does not register apps)."""
    if not re.match(r"^https://[^\s]+$", mcp_url or ""):
        raise ValueError("The server address must start with https://")
    body = {"jsonrpc": "2.0", "id": 0, "method": "initialize",
            "params": {"protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": {"name": "biomni-desk", "version": "1"}}}
    with mcp_oauth._client() as client:
        probe = client.post(mcp_url, json=body, headers={"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": PROTOCOL})
        if probe.status_code not in (401, 403):
            raise RuntimeError(f"The server did not ask for a sign-in (HTTP {probe.status_code}).")
        pointer = WWW_RESOURCE.search(probe.headers.get("www-authenticate", ""))
        origin = re.match(r"^https://[^/]+", mcp_url).group(0)
        resource = _json_get(client, pointer.group(1) if pointer else f"{origin}/.well-known/oauth-protected-resource")
        issuers = resource.get("authorization_servers") or []
        if not issuers:
            raise RuntimeError("The server names no authorization server.")
        issuer = str(issuers[0]).rstrip("/")
        try:
            meta = _json_get(client, f"{issuer}/.well-known/oauth-authorization-server")
        except (RuntimeError, ValueError, httpx.HTTPError):
            meta = _json_get(client, f"{issuer}/.well-known/openid-configuration")
    return {"auth_url": str(meta.get("authorization_endpoint") or ""), "token_url": str(meta.get("token_endpoint") or ""),
            "registration_url": str(meta.get("registration_endpoint") or "")}


def register_client(registration_url: str, redirect_uri: str) -> str:
    """Registers this app with the authorization server (RFC 7591) and returns the new client ID."""
    with mcp_oauth._client() as client:
        resp = client.post(registration_url, json={"client_name": "Biomni-Desk", "redirect_uris": [redirect_uri],
                                                    "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
                                                    "token_endpoint_auth_method": "none"})
    if resp.status_code not in (200, 201):
        raise RuntimeError(f"The server would not register this app (HTTP {resp.status_code}).")
    client_id = str(resp.json().get("client_id") or "")
    if not client_id:
        raise RuntimeError("The server returned no client ID.")
    return client_id


def connect(server_id: str, mcp_url: str, redirect_uri: str) -> str:
    """Finds the sign-in, registers the app when needed, saves the settings (the server is for this address), and returns the address
    to sign in on. The researcher types nothing."""
    found = discover(mcp_url)
    if not found["auth_url"] or not found["token_url"]:
        raise RuntimeError("The sign-in addresses could not be found.")
    current = mcp_oauth._all().get(server_id, {})
    client_id = current.get("client_id", "")
    if not client_id:
        if not found["registration_url"]:
            raise RuntimeError("This server does not register apps by itself; its client has to be set up by hand.")
        client_id = register_client(found["registration_url"], redirect_uri)
    mcp_oauth._put(server_id, {**current, "auth_url": found["auth_url"], "token_url": found["token_url"], "client_id": client_id,
                               "resource": mcp_url})
    return mcp_oauth.start(server_id, redirect_uri)
