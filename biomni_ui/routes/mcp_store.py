"""Routes for the connected-apps store and the OAuth sign-in of MCP servers (P6-1: moved out of server.py; the paths are unchanged)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

router = APIRouter()


class McpOAuthIn(BaseModel):
    auth_url: str = Field(min_length=10, max_length=500)
    token_url: str = Field(min_length=10, max_length=500)
    client_id: str = Field(min_length=1, max_length=300)
    client_secret: str = Field(default="", max_length=500)  # blank keeps the one already saved
    scope: str = Field(default="", max_length=500)


# P3-1: sign in to an MCP server with OAuth (authorization code with PKCE). The callback is on this computer.
@router.put("/api/mcp/{server_id}/oauth")
def put_mcp_oauth(server_id: str, body: McpOAuthIn):
    from biomni_ui.tools import mcp_client, mcp_oauth

    if not any(s["id"] == server_id for s in mcp_client._load()):
        raise HTTPException(status_code=404, detail="No such server")
    try:
        mcp_oauth.configure(server_id, body.auth_url, body.token_url, body.client_id, body.client_secret, body.scope)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    mcp_client.set_oauth(server_id, True)
    return {"id": server_id, "configured": True}


# P9: the connected-apps store: the vendors' own remote servers, grouped by category, each connected in one step where the server allows it
@router.get("/api/store")
def get_app_store():
    from biomni_ui.connect import app_store

    return app_store.listing()


@router.post("/api/store/probe")
def probe_app_store():
    from biomni_ui.connect import app_store

    return app_store.probe_all()


@router.post("/api/store/connect-free")
def connect_free_mcp_servers(request: Request):
    from biomni_ui.connect import app_store

    redirect = str(request.base_url).rstrip("/") + "/api/mcp/oauth/callback"
    return app_store.connect_zero_auth_all(redirect)


class StoreConnectIn(BaseModel):
    key: str = Field(default="", max_length=500)  # for an app that takes a key the vendor gives; kept in the encrypted secrets store


@router.post("/api/store/{entry_id}/connect")
def connect_app_store(entry_id: str, request: Request, body: StoreConnectIn | None = None):
    from biomni_ui.connect import app_store

    redirect = str(request.base_url).rstrip("/") + "/api/mcp/oauth/callback"
    try:
        return app_store.connect(entry_id, redirect, body.key if body else "")
    except KeyError as e:
        raise HTTPException(status_code=404, detail="No such app in the store.") from e
    except (ValueError, RuntimeError) as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@router.get("/api/mcp/{server_id}/oauth")
def get_mcp_oauth(server_id: str):
    from biomni_ui.tools import mcp_oauth

    return mcp_oauth.status(server_id)


@router.get("/api/mcp/{server_id}/oauth/start")
def start_mcp_oauth(server_id: str, request: Request):
    from biomni_ui.tools import mcp_oauth

    redirect = str(request.base_url).rstrip("/") + "/api/mcp/oauth/callback"
    try:
        return {"url": mcp_oauth.start(server_id, redirect)}
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@router.get("/api/mcp/oauth/callback")
def mcp_oauth_callback(code: str = Query(default="", max_length=2000), state: str = Query(default="", max_length=300),
                       error: str = Query(default="", max_length=200)):
    from biomni_ui.tools import mcp_oauth

    if error or not code or not state:
        return HTMLResponse("<p>The sign-in was not completed. You can close this page and try again in Settings.</p>", status_code=400)
    try:
        server_id = mcp_oauth.finish(state, code)
        from biomni_ui.tools import mcp_client

        mcp_client.set_enabled(server_id, True)  # signed in: the server is switched on, as the store promised
    except (ValueError, RuntimeError) as e:
        return HTMLResponse(f"<p>{str(e)[:200]}</p><p>You can close this page and try again in Settings.</p>", status_code=400)
    return HTMLResponse(f"<p>Connected to {server_id}. You can close this page.</p>")


@router.delete("/api/mcp/{server_id}/oauth")
def delete_mcp_oauth(server_id: str):
    from biomni_ui.tools import mcp_oauth

    mcp_oauth.disconnect(server_id)
    return {"id": server_id, "connected": False}
