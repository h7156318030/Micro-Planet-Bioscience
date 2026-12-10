"""Remote runs over ssh (2026-11-13, the last part of the compute layer). A background job can run on a host the user has set up: the
command goes through the system's OpenSSH client with the user's own key, in the host's folder. The app holds no password. The ssh
client runs in batch mode, so a host that asks for one (or for a new host key) fails at once instead of waiting; trust a host by
running `ssh <host> true` once in a terminal first.

A host is a profile in ui_data/remote_hosts.json: name, host, user, port, key_file (the path of the key, never its contents) and
base_dir (the folder the command starts in on that host). Every command passes the action rules first (jobs.start does that), the
same as a local one.

What this is not: it does not submit to a batch scheduler by itself. A command such as `sbatch --wait job.sh` runs like any other, and
the job ends when that command ends. It is not tested against a real cluster here; the tests use a stand-in for the ssh client.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import threading
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
HOSTS_FILE = ROOT / "ui_data" / "remote_hosts.json"
_LOCK = threading.Lock()
MAX_HOSTS = 50

_NAME = re.compile(r"^[^\x00-\x1f\x7f]{1,40}$")  # a label only: any printable characters, 1 to 40
_HOST = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]{0,252}$")  # a host name or an IP address; no spaces, no leading dash
_USER = re.compile(r"^[A-Za-z_][A-Za-z0-9._-]{0,63}$")
_ENV_KEEP = ("PATH", "HOME", "USERPROFILE", "SYSTEMROOT", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "SSH_AUTH_SOCK", "HOMEDRIVE", "HOMEPATH")


def ssh_exe() -> str:
    """The ssh client: the one on the PATH (OpenSSH ships with Windows 10 and later, and with Git for Windows)."""
    return "ssh"


def ssh_environment() -> dict[str, str]:
    """Only what ssh needs. The model keys and the other secrets the app holds are not passed to it."""
    return {k: v for k, v in os.environ.items() if k in _ENV_KEEP}


def _read() -> list[dict[str, Any]]:
    try:
        rows = json.loads(HOSTS_FILE.read_text(encoding="utf-8")).get("hosts", [])
    except (OSError, ValueError, AttributeError):
        return []
    return [r for r in rows if isinstance(r, dict) and r.get("id")]


def _write(rows: list[dict[str, Any]]) -> None:
    HOSTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = HOSTS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"hosts": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(HOSTS_FILE)


def list_hosts() -> list[dict[str, Any]]:
    return _read()


def get_host(host_id: str) -> dict[str, Any] | None:
    return next((r for r in _read() if r.get("id") == host_id), None)


def _clean(body: dict[str, Any]) -> dict[str, Any]:
    """The profile as it is stored. Raises ValueError with the reason when a field is not usable."""
    name = str(body.get("name") or "").strip()
    host = str(body.get("host") or "").strip()
    user = str(body.get("user") or "").strip()
    base_dir = str(body.get("base_dir") or "~").strip()
    key_file = str(body.get("key_file") or "").strip()
    try:
        port = int(body.get("port") or 22)
    except (TypeError, ValueError) as e:
        raise ValueError("The port must be a number.") from e
    if not _NAME.match(name):
        raise ValueError("A host needs a name of 1 to 40 characters, without control characters.")
    if not _HOST.match(host):
        raise ValueError("The host name or address is not valid.")
    if not _USER.match(user):
        raise ValueError("The user name is not valid.")
    if not 1 <= port <= 65535:
        raise ValueError("The port must be between 1 and 65535.")
    if not base_dir or len(base_dir) > 200 or "\n" in base_dir or "\r" in base_dir:
        raise ValueError("The folder on the host is not valid.")
    if key_file:
        if "\n" in key_file or not Path(key_file).is_file():
            raise ValueError("The key file was not found on this computer.")
    return {"name": name, "host": host, "user": user, "port": port, "key_file": key_file, "base_dir": base_dir}


def save_host(body: dict[str, Any], host_id: str | None = None) -> dict[str, Any]:
    clean = _clean(body)
    with _LOCK:
        rows = _read()
        if host_id is None:
            if len(rows) >= MAX_HOSTS:
                raise ValueError("At most 50 hosts can be set up.")
            clean["id"] = uuid.uuid4().hex[:8]
            rows.append(clean)
        else:
            row = next((r for r in rows if r.get("id") == host_id), None)
            if row is None:
                raise LookupError("No such host.")
            row.update(clean)
            clean = row
        _write(rows)
    return clean


def delete_host(host_id: str) -> bool:
    with _LOCK:
        rows = _read()
        kept = [r for r in rows if r.get("id") != host_id]
        if len(kept) == len(rows):
            return False
        _write(kept)
    return True


def _cd(base_dir: str) -> str:
    """`cd` to the host's folder. A leading ~ is expanded by the remote shell, so it is kept out of the quoting."""
    if base_dir == "~":
        return "cd ~"
    if base_dir.startswith("~/"):
        return "cd ~/" + shlex.quote(base_dir[2:])
    return "cd " + shlex.quote(base_dir)


def command_for(profile: dict[str, Any], command: str) -> list[str]:
    """The argument list that runs `command` on the host: the ssh client, batch mode, the port and key of the profile, then the
    user and host, then one remote command: change to the host folder and run the command in a login shell."""
    remote_cmd = f"{_cd(profile.get('base_dir') or '~')} && {command}"
    args = [ssh_exe(), "-o", "BatchMode=yes", "-o", "ConnectTimeout=20"]
    if int(profile.get("port") or 22) != 22:
        args += ["-p", str(int(profile["port"]))]
    if profile.get("key_file"):
        args += ["-i", str(profile["key_file"])]
    args += [f"{profile['user']}@{profile['host']}", f"bash -lc {shlex.quote(remote_cmd)}"]
    return args
