"""OAuth 2.0 sign-in for MCP connections (PLAN.md P3-1): the authorization-code flow with PKCE, a callback on this computer, and refresh.

The client secret and the tokens are kept in the encrypted store (core/secrets_store.py), never in mcp_servers.json. A server that uses
OAuth has no fixed key: its requests carry the current access token, which is refreshed shortly before it expires.
"""

from __future__ import annotations

import base64
import hashlib
import re
import secrets
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx

from biomni_ui.core import secrets_store

STORE_NAME = "mcp_oauth"
BASE: Path | None = None  # where the encrypted file lives (None: the app's default); tests point it at a temporary folder
TRANSPORT: httpx.BaseTransport | None = None  # tests replace the network with a fake transport
PENDING_TTL_S = 600  # a sign-in must finish within this many seconds of starting
REFRESH_MARGIN_S = 60  # an access token this close to its end is refreshed first
_pending: dict[str, dict[str, Any]] = {}  # state -> {server, verifier, created}
_SAFE_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")


def _all() -> dict[str, Any]:
    return secrets_store.load_json(STORE_NAME, BASE) or {}


def _put(server_id: str, data: dict[str, Any] | None) -> None:
    everything = _all()
    if data is None:
        everything.pop(server_id, None)
    else:
        everything[server_id] = data
    secrets_store.save_json(STORE_NAME, everything, BASE)


def _client() -> httpx.Client:
    return httpx.Client(timeout=20, transport=TRANSPORT)


def configure(server_id: str, auth_url: str, token_url: str, client_id: str, client_secret: str, scope: str = "") -> None:
    """Save the sign-in settings of one server (the client secret is encrypted). Tokens already held are kept."""
    if not _SAFE_ID.match(server_id or ""):
        raise ValueError("A server id is a plain word.")
    for label, url in (("The sign-in address", auth_url), ("The token address", token_url)):
        if not re.match(r"^https://[^\s]+$", url or ""):
            raise ValueError(f"{label} must start with https://")
    if not client_id.strip():
        raise ValueError("The client ID is needed.")
    current = _all().get(server_id, {})
    _put(server_id, {**current, "auth_url": auth_url.strip(), "token_url": token_url.strip(), "client_id": client_id.strip(),
                     "client_secret": client_secret.strip() or current.get("client_secret", ""), "scope": scope.strip()})


def configured(server_id: str) -> bool:
    return bool(_all().get(server_id, {}).get("client_id"))


def connected(server_id: str) -> bool:
    return bool(_all().get(server_id, {}).get("refresh_token") or _all().get(server_id, {}).get("access_token"))


def _challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def start(server_id: str, redirect_uri: str, now: float | None = None) -> str:
    """The address the researcher opens to sign in. The state and the PKCE verifier are kept here until the callback arrives."""
    now = time.time() if now is None else now
    cfg = _all().get(server_id, {})
    if not cfg.get("client_id"):
        raise ValueError("Enter the client ID and secret for this server first.")
    verifier = secrets.token_urlsafe(48)
    state = secrets.token_urlsafe(24)
    for old in [s for s, p in _pending.items() if now - p["created"] > PENDING_TTL_S]:
        _pending.pop(old, None)
    _pending[state] = {"server": server_id, "verifier": verifier, "created": now, "redirect": redirect_uri}
    params = {"response_type": "code", "client_id": cfg["client_id"], "redirect_uri": redirect_uri, "state": state,
              "code_challenge": _challenge(verifier), "code_challenge_method": "S256", "access_type": "offline", "prompt": "consent"}
    if cfg.get("scope"):
        params["scope"] = cfg["scope"]
    if cfg.get("resource"):  # RFC 8707: the sign-in is for this MCP server
        params["resource"] = cfg["resource"]
    return f"{cfg['auth_url']}?{urlencode(params)}"


def _store_tokens(server_id: str, body: dict[str, Any], now: float) -> None:
    if "access_token" not in body:
        raise RuntimeError("The sign-in did not return an access token.")
    current = _all().get(server_id, {})
    _put(server_id, {**current, "access_token": body["access_token"],
                     "refresh_token": body.get("refresh_token") or current.get("refresh_token", ""),
                     "expires_at": now + float(body.get("expires_in") or 3600)})


def finish(state: str, code: str, now: float | None = None) -> str:
    """The callback: exchanges the code for tokens and stores them. Returns the server id. A state that is unknown or too old is refused."""
    now = time.time() if now is None else now
    pending = _pending.pop(state, None)
    if pending is None or now - pending["created"] > PENDING_TTL_S:
        raise ValueError("This sign-in is unknown or has expired. Start it again.")
    cfg = _all().get(pending["server"], {})
    with _client() as client:
        resp = client.post(cfg["token_url"], data={"grant_type": "authorization_code", "code": code, "redirect_uri": pending["redirect"],
                                                    "client_id": cfg["client_id"], "client_secret": cfg.get("client_secret", ""),
                                                    "code_verifier": pending["verifier"],
                                                    **({"resource": cfg["resource"]} if cfg.get("resource") else {})})
    if resp.status_code >= 400:
        raise RuntimeError(f"The token address refused the sign-in (HTTP {resp.status_code}).")
    _store_tokens(pending["server"], resp.json(), now)
    return pending["server"]


def access_token(server_id: str, now: float | None = None) -> str | None:
    """A valid access token for the server, refreshed first when it is about to end. None when the server is not connected."""
    now = time.time() if now is None else now
    cfg = _all().get(server_id, {})
    if not cfg.get("access_token"):
        return None
    if float(cfg.get("expires_at") or 0) - now > REFRESH_MARGIN_S:
        return cfg["access_token"]
    if not cfg.get("refresh_token"):
        return None
    with _client() as client:
        resp = client.post(cfg["token_url"], data={"grant_type": "refresh_token", "refresh_token": cfg["refresh_token"],
                                                    "client_id": cfg["client_id"], "client_secret": cfg.get("client_secret", "")})
    if resp.status_code >= 400:
        return None  # the researcher signs in again; nothing is sent with an expired token
    _store_tokens(server_id, resp.json(), now)
    return _all()[server_id]["access_token"]


def disconnect(server_id: str) -> None:
    """Forget the tokens of one server (the settings stay, so it can be signed in again)."""
    current = _all().get(server_id, {})
    _put(server_id, {k: v for k, v in current.items() if k not in ("access_token", "refresh_token", "expires_at")} or None)


def status(server_id: str) -> dict[str, Any]:
    """What the settings page shows: the addresses and client ID, whether a secret is saved (never the secret itself), and whether it is signed in."""
    cfg = _all().get(server_id, {})
    return {"configured": bool(cfg.get("client_id")), "connected": connected(server_id), "auth_url": cfg.get("auth_url", ""),
            "token_url": cfg.get("token_url", ""), "client_id": cfg.get("client_id", ""), "scope": cfg.get("scope", ""),
            "secret_set": bool(cfg.get("client_secret"))}
