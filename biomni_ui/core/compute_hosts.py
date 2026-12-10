"""Compute hosts: SSH machines the user adds. Adding one only records it. A test connects with ssh and runs a single echo; the
analyses themselves still run on this computer until a host is used for them."""

from __future__ import annotations

import re
import shutil
import subprocess
import uuid
from typing import Any

from biomni_ui.core import secrets_store

NAME = "compute-hosts"
_HOST = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]{0,252}$")
_USER = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._-]{0,63}$")


def list_hosts() -> list[dict[str, Any]]:
    return list(secrets_store.load_json(NAME) or [])


def add_host(name: str, host: str, user: str, port: int = 22) -> dict[str, Any]:
    name, host, user = name.strip(), host.strip(), user.strip()
    if not name or len(name) > 60:
        raise ValueError("Give the host a name of up to 60 characters.")
    if not _HOST.match(host):
        raise ValueError("The address must be a host name or an IP address.")
    if not _USER.match(user):
        raise ValueError("The user name contains characters SSH does not accept.")
    if not 1 <= port <= 65535:
        raise ValueError("The port must be between 1 and 65535.")
    entry = {"id": uuid.uuid4().hex[:12], "name": name, "host": host, "user": user, "port": port}
    secrets_store.save_json(NAME, list_hosts() + [entry])
    return entry


def remove_host(host_id: str) -> None:
    items = list_hosts()
    kept = [h for h in items if h["id"] != host_id]
    if len(kept) == len(items):
        raise KeyError(host_id)
    secrets_store.save_json(NAME, kept)


def test_host(host_id: str) -> dict[str, Any]:
    entry = next((h for h in list_hosts() if h["id"] == host_id), None)
    if entry is None:
        raise KeyError(host_id)
    ssh = shutil.which("ssh")
    if not ssh:
        return {"ok": False, "output": "The ssh program is not installed on this computer."}
    cmd = [ssh, "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "-p", str(entry["port"]),
           f"{entry['user']}@{entry['host']}", "echo ok"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        return {"ok": False, "output": "No answer within 30 seconds."}
    output = (r.stdout + r.stderr).strip()[-400:]
    return {"ok": r.returncode == 0 and "ok" in r.stdout, "output": output}
