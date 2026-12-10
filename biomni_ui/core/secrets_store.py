"""Keep credentials out of plain text on this computer.

Values are encrypted with Windows DPAPI (CryptProtectData), which ties them to the current Windows user. Files are
written as `<name>.bin` under a `secrets` folder, atomically. This protects against casual reads, accidental copies into
logs or prompts, and backups of the data folder; it does NOT stop code running as the same user from decrypting them,
so the real isolation of the agent's shell is a separate job (environment whitelist, path guard, sandbox).

Off Windows there is no DPAPI here; the value is then stored as plain text with a marker, and a warning is logged.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_DIR = ROOT / "ui_data" / "secrets"
_PLAIN_MARK = b"PLAIN1:"
_DPAPI_MARK = b"DPAPI1:"


def _dpapi_available() -> bool:
    try:
        import win32crypt  # noqa: F401
    except ImportError:
        return False
    return os.name == "nt"


def protect(data: bytes) -> bytes:
    if _dpapi_available():
        import win32crypt

        return _DPAPI_MARK + win32crypt.CryptProtectData(data, "biomni-desk", None, None, None, 0)
    log.warning("DPAPI is not available here; a secret is stored as plain text")
    return _PLAIN_MARK + data


def unprotect(blob: bytes) -> bytes:
    if blob.startswith(_DPAPI_MARK):
        import win32crypt

        return win32crypt.CryptUnprotectData(blob[len(_DPAPI_MARK):], None, None, None, 0)[1]
    if blob.startswith(_PLAIN_MARK):
        return blob[len(_PLAIN_MARK):]
    raise ValueError("not a secrets file written by this program")


def path_for(name: str, base: Path | None = None) -> Path:
    return (base or DEFAULT_DIR) / f"{name}.bin"


def save_json(name: str, obj: Any, base: Path | None = None) -> None:
    target = path_for(name, base)
    target.parent.mkdir(parents=True, exist_ok=True)
    blob = protect(json.dumps(obj, ensure_ascii=False).encode("utf-8"))
    # A temp file of its own per writer (two writers sharing one name replaced each other's file), and a few tries at the replace: on Windows a virus scanner or the indexer
    # can hold the target for a moment and the replace is refused with "access denied". That refusal killed the WeChat polling thread (seen in the server log).
    tmp = target.with_name(f"{target.stem}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_bytes(blob)
    last: OSError | None = None
    for attempt in range(12):
        try:
            tmp.replace(target)
            return
        except PermissionError as e:
            last = e
            time.sleep(0.05 * (attempt + 1))
    try:
        target.write_bytes(blob)  # the file stays locked against replacing: write in place instead of losing the update
    except OSError:
        tmp.unlink(missing_ok=True)
        raise last or PermissionError(str(target))
    tmp.unlink(missing_ok=True)


def load_json(name: str, base: Path | None = None) -> Any | None:
    target = path_for(name, base)
    try:
        blob = target.read_bytes()
    except OSError:
        return None
    return json.loads(unprotect(blob).decode("utf-8"))


def exists(name: str, base: Path | None = None) -> bool:
    return path_for(name, base).is_file()


def delete(name: str, base: Path | None = None) -> None:
    try:
        path_for(name, base).unlink()
    except OSError:
        pass


def migrate_plain(plain: Path, name: str, base: Path | None = None) -> Any | None:
    """If a plain JSON file still holds credentials, move them into the encrypted store and remove the plain file.

    Returns the migrated object, or None when there was nothing to migrate. The plain file is removed only after the
    encrypted copy has been written and read back."""
    if not plain.is_file():
        return None
    try:
        obj = json.loads(plain.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    save_json(name, obj, base)
    if load_json(name, base) != obj:
        raise RuntimeError(f"migration of {name} did not read back; the plain file was kept")
    plain.unlink()
    return obj



# ---- environment of processes the agent runs ---------------------------------------------------------------------

# Names that look like credentials are not passed to the shell or the Python session the agent controls, unless they
# are listed in TOOL_TOKENS: the bundled tools cannot work without these, so they stay visible (a known residual risk).
_SECRET_NAME = re.compile(r"(?i)(key|token|secret|password|passwd|auth|cookie|credential)")
TOOL_TOKENS = frozenset({"SYNAPSE_AUTH_TOKEN", "PROTOCOLS_IO_ACCESS_TOKEN", "BIOMNI_PROTOCOLS_IO_ACCESS_TOKEN", "BIOMNI_OPENALEX_KEY"})


def child_environment(base: Mapping[str, str] | None = None) -> dict[str, str]:
    """A copy of the environment with model and other credentials removed (see TOOL_TOKENS)."""
    env = dict(os.environ if base is None else base)
    for name in [k for k in env if _SECRET_NAME.search(k) and k not in TOOL_TOKENS]:
        env.pop(name, None)
    return env
