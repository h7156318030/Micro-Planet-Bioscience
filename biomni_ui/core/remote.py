"""Remote access: let another device on your network use Biomni, with an access token (G8, redesign request).

Off by default. When it is on, the backend listens on the network (not only this computer) and every request from another
computer must carry the access token. The token is kept with Windows DPAPI in ui_data (core/secrets_store.py), like the
model keys. Requests from this computer never need the token.

Remote access lets the agent run code on this computer for whoever has the token, so the token is the only key: rotate
it if it may have been seen, and turn remote access off when you are not using it.
"""

from __future__ import annotations

import ipaddress
import logging
import re
import secrets
import socket
from typing import Any, Mapping

STATE_NAME = "remote_access"
TOKEN_BYTES = 24
HEADER = "x-biomni-token"
QUERY = "token"


def is_local(host: str | None) -> bool:
    """True for this computer's own addresses (loopback). Anything else is a remote device."""
    if not host:
        return False
    if host in ("localhost", "testclient"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def bind_host(enabled: bool) -> str:
    """The address the backend listens on: the whole network when remote access is on, this computer only otherwise."""
    return "0.0.0.0" if enabled else "127.0.0.1"


def new_token() -> str:
    return secrets.token_urlsafe(TOKEN_BYTES)


def authorized(client_host: str | None, headers: Mapping[str, str], query: Mapping[str, str], enabled: bool, token: str | None) -> bool:
    """Whether a request may go through. This computer always may. Another computer needs remote access on and the right token."""
    if is_local(client_host):
        return True
    if not enabled or not token:
        return False
    given = headers.get(HEADER) or query.get(QUERY) or ""
    return secrets.compare_digest(given.encode("utf-8"), token.encode("utf-8"))


def mask(token: str | None) -> str | None:
    """The token with most of it hidden, for showing in Settings."""
    if not token:
        return None
    return token[:4] + "…" + token[-4:]


def lan_addresses() -> list[str]:
    """This computer's IPv4 addresses on the local network, for the address another device should type."""
    out: list[str] = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in out and not ip.startswith("127."):
                out.append(ip)
    except OSError:
        pass
    return out


def public_view(state: Mapping[str, Any], listening_on: str) -> dict[str, Any]:
    """What Settings may show: the switch, whether a restart is needed, the masked token and the addresses."""
    enabled = bool(state.get("enabled"))
    return {
        "enabled": enabled,
        "listening_on": listening_on,
        "needs_restart": enabled != (listening_on == "0.0.0.0"),
        "token_masked": mask(state.get("token")),
        "addresses": lan_addresses() if enabled else [],
        "port": 8765,
        "web_port": 3001,
    }


def load_state() -> dict[str, Any]:
    """The saved switch and token (encrypted on disk). A missing or unreadable file means remote access is off, with no token."""
    from biomni_ui.core import secrets_store

    try:
        raw = secrets_store.load_json(STATE_NAME) or {}
    except Exception:  # an unreadable file must not stop the program; it simply reads as off
        raw = {}
    return {"enabled": bool(raw.get("enabled")), "token": raw.get("token") or None}


def save_state(state: Mapping[str, Any]) -> None:
    from biomni_ui.core import secrets_store

    secrets_store.save_json(STATE_NAME, {"enabled": bool(state.get("enabled")), "token": state.get("token") or None})


_TOKEN_IN_URL = re.compile(r"(token=)[^&\s\"']+")


def redact_token(text: str) -> str:
    """The text with an access token in an address replaced: a token written to a log would be a second copy of the key."""
    return _TOKEN_IN_URL.sub(r"\1***", text)


class RedactTokenFilter(logging.Filter):
    """Masks access tokens in the server's access log (the web page loads files with the token in the address)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(redact_token(a) if isinstance(a, str) else a for a in record.args)
        return True
