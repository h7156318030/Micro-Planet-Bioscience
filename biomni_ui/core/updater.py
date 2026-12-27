"""Updates in place, without reinstalling (see docs/UPDATES.md section 4).

check -> download -> verify -> stage -> apply -> restart -> (rollback). Each step is separate and visible; nothing is applied without
an explicit confirmation. Protected paths (the user's data, the environment, run records) are never written by an update.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from typing import Any, Callable

import httpx

from biomni_ui.store import versioning

ROOT = versioning.ROOT
UPDATES = ROOT / "ui_updates"
_BOOT_AT = time.time()


def _is_packaged_desktop(root: Path) -> bool:
    """True when `root` is the `app/` folder inside a packaged desktop installation (bundled `web/` + exe/launcher)."""
    parent = root.parent
    return (parent / "Micro-Planet-Bioscience.exe").is_file() or ((parent / "web").is_dir() and (parent / "launch.py").is_file())
DEFAULT_SOURCE = {"repo": "h7156318030/Micro-Planet-Bioscience", "channel": "stable"}  # the project's public repository (Apache-2.0)
# Folders at the top of an installation that belong to the user or the machine, never to the release.
TOP_PROTECTED = {"ui_data", ".venv", "execution_trace", "workspace", "uploads", "logs", "ui_updates", "data"}
# Folders that are never part of a release, wherever they are.
ANY_DEPTH_PROTECTED = {"node_modules", ".next", "__pycache__"}
PROTECTED_SUFFIXES = (".log", ".db", ".sqlite", ".sqlite3", ".out", ".err", ".pyc")
PROTECTED_NAMES = {"providers.json", "chatgpt_auth.json", "credentials.json"}
REQUIRED_IN_RELEASE = ("biomni_ui/server.py", "web/package.json", "pyproject.toml")


def is_protected(rel: Path) -> bool:
    """True for anything an update must leave alone: the user's data, environment, run records and secrets."""
    if rel.parts and rel.parts[0] in TOP_PROTECTED:
        return True
    if len(rel.parts) >= 2 and rel.parts[0] == "skills" and rel.parts[1] in {"custom", "user", "local"}:
        return True
    if any(part in ANY_DEPTH_PROTECTED for part in rel.parts):
        return True
    name = rel.name
    is_env_file = (name == ".env" or name.startswith(".env.")) and name != ".env.example"  # .env.example ships; real .env files never do
    return is_env_file or name.endswith(PROTECTED_SUFFIXES) or name in PROTECTED_NAMES


def version_tuple(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", str(v).lstrip("v")))


def is_newer(candidate: str, current: str) -> bool:
    return version_tuple(candidate) > version_tuple(current)


def load_source() -> dict[str, str]:
    """Where updates come from: the repository and the channel. Set by a file on the machine, never from the page."""
    try:
        data = json.loads((UPDATES / "source.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    out = {**DEFAULT_SOURCE, **{k: v for k, v in data.items() if k in DEFAULT_SOURCE}}
    if out["channel"] not in ("stable", "preview"):
        out["channel"] = "stable"
    return out


def _log(event: dict[str, Any], root: Path = ROOT) -> None:
    path = root / "ui_updates" / "history.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"at": time.time(), **event}, ensure_ascii=False) + "\n")


def _get_json(url: str) -> Any:
    with httpx.Client(timeout=30, follow_redirects=True) as client:
        r = client.get(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "Biomni-Desk updater"})
    if r.status_code != 200:
        raise ValueError(f"The update source answered {r.status_code}.")
    return r.json()


def _get_bytes(url: str) -> bytes:
    with httpx.Client(timeout=300, follow_redirects=True) as client:
        r = client.get(url, headers={"User-Agent": "Biomni-Desk updater"})
    if r.status_code != 200:
        raise ValueError(f"The download answered {r.status_code}.")
    return r.content


def check(root: Path = ROOT, fetch_json: Callable[[str], Any] = _get_json, current: str | None = None) -> dict[str, Any]:
    """Ask the update source for the newest release on the channel. Downloads nothing and applies nothing."""
    src = load_source()
    current = current or versioning.app_version(root)
    if src["channel"] == "stable":
        release = fetch_json(f"https://api.github.com/repos/{src['repo']}/releases/latest")
    else:
        releases = fetch_json(f"https://api.github.com/repos/{src['repo']}/releases?per_page=20")
        release = next((r for r in releases if not r.get("draft")), None)
        if release is None:
            raise ValueError("The update source has no release.")
    tag = str(release.get("tag_name") or "")
    latest = tag.lstrip("v")
    assets = {str(a.get("name") or ""): a for a in release.get("assets", [])}
    zip_asset = next((a for n, a in assets.items() if (n.startswith("biomni-desk-") or n.startswith("mpb-patch-")) and n.endswith(".zip")), None)
    installer_asset, installer_sha_asset = _pick_os_installer_asset(assets)
    info = {
        "channel": src["channel"], "repo": src["repo"], "current": current, "latest": latest, "tag": tag,
        "available": is_newer(latest, current), "name": release.get("name") or tag, "published_at": release.get("published_at"),
        "notes": release.get("body") or "", "page": release.get("html_url") or "",
        "zip_url": (zip_asset or {}).get("browser_download_url") or release.get("zipball_url") or "",
        "manifest_url": (assets.get("manifest.json") or {}).get("browser_download_url") or "",
        "installer_name": (installer_asset or {}).get("name") or "",
        "installer_url": (installer_asset or {}).get("browser_download_url") or "",
        "installer_size": int((installer_asset or {}).get("size") or 0),
        "installer_sha256_url": (installer_sha_asset or {}).get("browser_download_url") or "",
        "checked_at": time.time(),
    }
    (root / "ui_updates").mkdir(parents=True, exist_ok=True)
    (root / "ui_updates" / "last_check.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    return info


def download(info: dict[str, Any], root: Path = ROOT, fetch_bytes: Callable[[str], bytes] = _get_bytes,
             fetch_json: Callable[[str], Any] = _get_json) -> dict[str, Any]:
    """Download the release zip into ui_updates/downloads and check it against manifest.json. A release without a manifest is kept,
    but marked unverified: the user must confirm it before it is applied."""
    if not info.get("zip_url"):
        raise ValueError("This release has no downloadable archive.")
    expected = None
    if info.get("manifest_url"):
        manifest = fetch_json(info["manifest_url"])
        expected = str(manifest.get("sha256") or "")
    data = fetch_bytes(info["zip_url"])
    digest = hashlib.sha256(data).hexdigest()
    if expected and digest != expected:
        raise ValueError("The download does not match its checksum. It was discarded and nothing was changed.")
    dest = root / "ui_updates" / "downloads"
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / f"biomni-desk-{info['latest']}.zip"
    path.write_bytes(data)
    return {"path": str(path), "sha256": digest, "verified": bool(expected), "bytes": len(data)}


def stage(zip_path: Path, version: str, root: Path = ROOT) -> Path:
    """Unpack the release into ui_updates/staging/<version>, drop the archive's top folder, and check that it is a complete release."""
    target = root / "ui_updates" / "staging" / version
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    with zipfile.ZipFile(zip_path) as zf:
        for member in zf.namelist():
            if member.startswith("/") or ".." in Path(member).parts:
                raise ValueError(f"The archive has an unsafe path: {member}")
        names = [n for n in zf.namelist() if not n.endswith("/")]
        tops = {Path(n).parts[0] for n in names if Path(n).parts}
        strip = len(tops) == 1 and all(len(Path(n).parts) > 1 for n in names)
        for member in zf.infolist():
            parts = Path(member.filename).parts
            if not parts or member.is_dir():
                continue
            rel = Path(*parts[1:]) if strip else Path(*parts)
            if not rel.parts:
                continue
            dest = target / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(member) as src, dest.open("wb") as out:
                shutil.copyfileobj(src, out)
    for required in REQUIRED_IN_RELEASE:
        if not (target / required).is_file():
            shutil.rmtree(target)
            raise ValueError(f"The release is incomplete: {required} is missing.")
    found = versioning.app_version(target)
    if found != version:
        shutil.rmtree(target)
        raise ValueError(f"The release says it is version {found}, not {version}.")
    return target


def _code_files(base: Path) -> dict[str, Path]:
    """The release's files under base, with protected folders pruned during the walk (so the environment is never scanned)."""
    import os

    out: dict[str, Path] = {}
    if not base.is_dir():
        return out
    for dirpath, dirnames, filenames in os.walk(base):
        rel_dir = Path(dirpath).relative_to(base)
        dirnames[:] = [d for d in dirnames if not is_protected(rel_dir / d)]
        for f in filenames:
            rel = rel_dir / f
            if not is_protected(rel):
                out[rel.as_posix()] = Path(dirpath) / f
    return out


def apply(staged: Path, root: Path = ROOT, confirm: bool = False) -> dict[str, Any]:
    """Replace the code with the staged release. Keeps a snapshot of the old code for rollback. Writes ui_updates/pending.json.
    Protected paths are never written. Files the new release no longer has are removed, so no stale module is left behind."""
    if not confirm:
        raise PermissionError("Applying an update needs your confirmation.")
    if _is_packaged_desktop(root):
        raise RuntimeError(
            "Packaged desktop installations must be updated with the full platform installer (.exe/.dmg) "
            "so the bundled frontend and desktop shell are updated together."
        )
    current = versioning.app_version(root)
    new = versioning.app_version(staged)
    if not is_newer(new, current):
        raise ValueError(f"The staged release ({new}) is not newer than the installed one ({current}).")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    snap = root / "ui_updates" / "rollback" / f"{stamp}-from-{current}"
    old_files = _code_files(root)
    for rel, path in old_files.items():
        dest = snap / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, dest)
    new_files = _code_files(staged)
    deps_changed = _text(root / "requirements.txt") != _text(staged / "requirements.txt")
    web_changed = _web_fingerprint(root) != _web_fingerprint(staged)
    pending = {"from": current, "to": new, "snapshot": str(snap), "deps_changed": deps_changed, "web_changed": web_changed, "state": "applying", "at": time.time()}
    _write_pending(root, pending)
    for rel, path in new_files.items():
        dest = root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, dest)
    for rel in set(old_files) - set(new_files):
        try:
            (root / rel).unlink()
        except OSError:
            pass
    pending["state"] = "applied"
    _write_pending(root, pending)
    _log({"event": "applied", "from": current, "to": new, "snapshot": str(snap), "deps_changed": deps_changed, "web_changed": web_changed}, root)
    return pending


def _text(path: Path) -> str:
    """The text of a file, or "" when it does not exist (a missing file is a change, not an error)."""
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def _web_fingerprint(base: Path) -> str:
    h = hashlib.sha256()
    for rel in ("web/package.json", "web/package-lock.json"):
        p = base / rel
        if p.is_file():
            h.update(p.read_bytes())
    src = base / "web" / "src"
    if src.is_dir():
        for p in sorted(src.rglob("*")):
            if p.is_file():
                h.update(p.relative_to(base).as_posix().encode())
                h.update(p.read_bytes())
    return h.hexdigest()


def _write_pending(root: Path, data: dict[str, Any] | None) -> None:
    path = root / "ui_updates" / "pending.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if data is None:
        path.unlink(missing_ok=True)
    else:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def finish_steps(root: Path = ROOT, run: Callable[..., Any] | None = None) -> dict[str, Any]:
    """After the files are replaced: install the dependencies (when requirements.txt changed) into the existing environment, and rebuild
    the web app (when its source changed). Runs in the background; each step's result is kept in pending.json. Nothing is uninstalled."""
    import subprocess

    run = run or subprocess.run
    pending_path = root / "ui_updates" / "pending.json"
    try:
        pending = json.loads(pending_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    pending["state"] = "finishing"
    _write_pending(root, pending)
    steps: list[dict[str, Any]] = []
    if pending.get("deps_changed"):
        py = root / ".venv" / ("Scripts/python.exe" if (root / ".venv" / "Scripts").exists() else "bin/python")
        if py.is_file():
            r = run([str(py), "-m", "pip", "install", "-r", "requirements.txt"], cwd=str(root), capture_output=True, text=True, timeout=3600)
            steps.append({"step": "dependencies", "ok": r.returncode == 0, "tail": ((r.stdout or "") + (r.stderr or ""))[-600:]})
        else:
            steps.append({"step": "dependencies", "ok": False, "tail": "No environment found: run the install script once."})
    if pending.get("web_changed"):
        import shutil as _shutil

        npm = _shutil.which("npm")
        if npm and (root / "web" / "package.json").is_file():
            r = run([npm, "run", "build"], cwd=str(root / "web"), capture_output=True, text=True, timeout=1800)
            steps.append({"step": "web build", "ok": r.returncode == 0, "tail": ((r.stdout or "") + (r.stderr or ""))[-600:]})
        else:
            steps.append({"step": "web build", "ok": False, "tail": "npm is not available: run npm run build in the web folder."})
    pending["steps"] = steps
    pending["state"] = "finished" if all(s["ok"] for s in steps) else ("needs_attention" if steps else "finished")
    _write_pending(root, pending)
    _log({"event": "finished", "to": pending.get("to"), "steps": [{"step": s["step"], "ok": s["ok"]} for s in steps]}, root)
    return pending


def rollback(root: Path = ROOT, confirm: bool = False) -> dict[str, Any]:
    """Put back the code from the newest snapshot. User data is never touched."""
    if not confirm:
        raise PermissionError("Rolling back needs your confirmation.")
    snaps = sorted(p for p in (root / "ui_updates" / "rollback").glob("*") if p.is_dir()) if (root / "ui_updates" / "rollback").exists() else []
    if not snaps:
        raise FileNotFoundError("There is no earlier version to roll back to.")
    snap = snaps[-1]
    snap_files = {p.relative_to(snap).as_posix(): p for p in snap.rglob("*") if p.is_file()}
    current_files = _code_files(root)
    for rel, path in snap_files.items():
        dest = root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, dest)
    for rel in set(current_files) - set(snap_files):
        try:
            (root / rel).unlink()
        except OSError:
            pass
    _write_pending(root, None)
    _log({"event": "rolled_back", "to_snapshot": str(snap)}, root)
    return {"restored_from": str(snap), "version": versioning.app_version(root)}


def status(root: Path = ROOT) -> dict[str, Any]:
    def read(name: str) -> Any:
        try:
            return json.loads((root / "ui_updates" / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    history = []
    try:
        lines = (root / "ui_updates" / "history.jsonl").read_text(encoding="utf-8").splitlines()
        history = [json.loads(line) for line in lines[-20:] if line.strip()]
    except (OSError, ValueError):
        pass
    snapshots = sorted(p.name for p in (root / "ui_updates" / "rollback").glob("*")) if (root / "ui_updates" / "rollback").exists() else []
    backups_dir = root / "ui_data" / "backups"
    backups = sorted(p.name for p in backups_dir.glob("pre-upgrade-*.zip")) if backups_dir.is_dir() else []
    current_ver = versioning.app_version(root)
    pending = read("pending.json")
    if (
        isinstance(pending, dict)
        and pending.get("state") in ("applied", "finished")
        and pending.get("to") == current_ver
        and float(pending.get("at") or 0) < _BOOT_AT
    ):
        _write_pending(root, None)
        pending = None
    return {
        "version": current_ver,
        "schema": versioning.SCHEMA,
        "api": versioning.API,
        "data_schema": versioning.read_schema(root / "ui_data"),
        "source": load_source(),
        "last_check": read("last_check.json"),
        "pending": pending,
        "snapshots": snapshots,
        "backups": backups[-5:],
        "history": history,
        "auto": get_auto_state(root),
    }


# ---------------------------------------------------------------------------
# v0.2.1 Autonomous Background Auto-Updater + Zero-Data-Loss Pre-Upgrade Guard
# ---------------------------------------------------------------------------

_AUTO_LOCK = threading.Lock()
_AUTO_STARTED = False
_PAUSE_EVENT = threading.Event()
_CANCEL_EVENT = threading.Event()
_DOWNLOAD_ACTIVE = False
_AUTO_STATE: dict[str, Any] = {
    "phase": "idle",  # idle | checking | available | downloading | paused | ready_to_install | installing | up_to_date | error
    "current": "",
    "latest": "",
    "name": "",
    "notes": "",
    "page": "",
    "installer_name": "",
    "installer_path": "",
    "sha256": "",
    "verified": False,
    "downloaded_bytes": 0,
    "total_bytes": 0,
    "percent": 0.0,
    "speed_bps": 0.0,
    "eta_seconds": None,
    "resumable": False,
    "retries": 0,
    "checked_at": None,
    "last_backup": None,
    "error": "",
}
AUTO_PREFS_DEFAULT = {"auto_check": True, "auto_download": True}
AUTO_CHECK_INTERVAL_SECONDS = 12 * 3600


def _pick_os_installer_asset(assets: dict[str, dict[str, Any]], *, system_name: str | None = None, machine: str | None = None) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Select the matching OS installer asset (.exe for Windows, .dmg for macOS) and its .sha256 sidecar."""
    sys_name = (system_name or platform.system()).lower()
    arch = (machine or platform.machine()).lower()
    chosen: dict[str, Any] | None = None
    if "darwin" in sys_name or "mac" in sys_name:
        want_arm = "arm" in arch or "aarch64" in arch
        if want_arm:
            chosen = next((a for n, a in assets.items() if n.lower().endswith(".dmg") and "arm64" in n.lower()), None)
        else:
            chosen = next((a for n, a in assets.items() if n.lower().endswith(".dmg") and ("x64" in n.lower() or "x86_64" in n.lower())), None)
        if chosen is None:
            chosen = next((a for n, a in assets.items() if n.lower().endswith(".dmg")), None)
    elif sys_name.startswith("win"):
        chosen = next((a for n, a in assets.items() if n.lower().endswith(".exe") and "setup" in n.lower()), None)
        if chosen is None:
            chosen = next((a for n, a in assets.items() if n.lower().endswith(".exe")), None)
    if chosen is None:
        return None, None
    cname = str(chosen.get("name") or "")
    sha_asset = assets.get(f"{cname}.sha256")
    return chosen, sha_asset


def parse_sha256_text(raw: str) -> str:
    """Extract a canonical 64-char hex SHA-256 digest from a .sha256 sidecar file."""
    m = re.search(r"\b([a-fA-F0-9]{64})\b", raw or "")
    return m.group(1).lower() if m else ""


def load_auto_prefs(root: Path = ROOT) -> dict[str, bool]:
    path = root / "ui_data" / "auto_update_prefs.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {
            "auto_check": bool(data.get("auto_check", True)),
            "auto_download": bool(data.get("auto_download", True)),
        }
    except (OSError, ValueError):
        return dict(AUTO_PREFS_DEFAULT)


def save_auto_prefs(patch: dict[str, Any], root: Path = ROOT) -> dict[str, bool]:
    cur = load_auto_prefs(root)
    for k in ("auto_check", "auto_download"):
        if k in patch:
            cur[k] = bool(patch[k])
    path = root / "ui_data" / "auto_update_prefs.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cur, indent=2), encoding="utf-8")
    return cur


def _checkpoint_sqlite_dbs(data_dir: Path) -> list[str]:
    """Flush all SQLite WAL journals under ui_data so zero uncommitted transactions are lost on upgrade."""
    flushed: list[str] = []
    if not data_dir.is_dir():
        return flushed
    for db_file in sorted(data_dir.glob("*.db")) + sorted(data_dir.glob("*.sqlite")) + sorted(data_dir.glob("*.sqlite3")):
        if not db_file.is_file():
            continue
        conn = None
        try:
            conn = sqlite3.connect(str(db_file), timeout=5.0)
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            flushed.append(db_file.name)
        except Exception:
            pass
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
    return flushed


def create_pre_upgrade_backup(root: Path = ROOT, max_keep: int = 3) -> dict[str, Any]:
    """Flush SQLite WAL journals and save a verified core-data snapshot under ui_data/backups/ before upgrading."""
    data_dir = root / "ui_data"
    backups_dir = data_dir / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)

    flushed = _checkpoint_sqlite_dbs(data_dir)
    ver = versioning.app_version(root)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    zip_path = backups_dir / f"pre-upgrade-v{ver}-{stamp}.zip"

    include_exts = {".db", ".sqlite", ".sqlite3", ".json", ".jsonl", ".csv", ".md"}
    skip_dirs = {"backups", "packages", "tools_bin", "pdf_structure_cache", "cache"}
    saved_files: list[str] = []

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        if data_dir.is_dir():
            for item in sorted(data_dir.rglob("*")):
                if not item.is_file():
                    continue
                rel = item.relative_to(data_dir)
                if any(part in skip_dirs for part in rel.parts):
                    continue
                if item.suffix.lower() not in include_exts:
                    continue
                # Skip huge cache DBs (>50 MB) that can be regenerated, always keep core app DBs & configs
                if item.name == "http_cache.db" and item.stat().st_size > 20 * 1024 * 1024:
                    continue
                try:
                    zf.write(item, arcname=rel.as_posix())
                    saved_files.append(rel.as_posix())
                except OSError:
                    pass

    # Rotate old backups, keeping newest `max_keep`
    existing = sorted(backups_dir.glob("pre-upgrade-*.zip"))
    for old in existing[:-max_keep]:
        try:
            old.unlink()
        except OSError:
            pass

    info = {
        "path": str(zip_path),
        "name": zip_path.name,
        "bytes": zip_path.stat().st_size if zip_path.is_file() else 0,
        "files_count": len(saved_files),
        "wal_flushed": flushed,
        "created_at": time.time(),
    }
    with _AUTO_LOCK:
        _AUTO_STATE["last_backup"] = info
    _log({"event": "pre_upgrade_backup", "name": zip_path.name, "files": len(saved_files), "bytes": info["bytes"]}, root)
    return info


def get_auto_state(root: Path = ROOT) -> dict[str, Any]:
    with _AUTO_LOCK:
        st = dict(_AUTO_STATE)
    st["current"] = versioning.app_version(root)
    st["prefs"] = load_auto_prefs(root)
    # Rehydrate ready installer or paused partial download already on disk
    if st["phase"] in ("idle", "available") and not st.get("installer_path"):
        try:
            last = json.loads((root / "ui_updates" / "last_check.json").read_text(encoding="utf-8"))
            iname = str(last.get("installer_name") or "")
            if last.get("available") and iname and is_newer(str(last.get("latest") or ""), st["current"]):
                cand = root / "ui_updates" / "downloads" / iname
                meta = root / "ui_updates" / "downloads" / f"{iname}.verified.json"
                part = root / "ui_updates" / "downloads" / f"{iname}.part"
                if cand.is_file() and meta.is_file():
                    mdata = json.loads(meta.read_text(encoding="utf-8"))
                    if mdata.get("verified"):
                        size = cand.stat().st_size
                        st.update({
                            "phase": "ready_to_install",
                            "latest": str(last.get("latest") or ""),
                            "name": str(last.get("name") or ""),
                            "notes": str(last.get("notes") or ""),
                            "page": str(last.get("page") or ""),
                            "installer_name": iname,
                            "installer_path": str(cand),
                            "sha256": str(mdata.get("sha256") or ""),
                            "verified": True,
                            "downloaded_bytes": size,
                            "total_bytes": size,
                            "percent": 100.0,
                            "speed_bps": 0.0,
                            "eta_seconds": 0,
                            "resumable": True,
                        })
                elif part.is_file() and part.stat().st_size > 0:
                    done = part.stat().st_size
                    tot = int(last.get("installer_size") or 0)
                    pct = round((done / tot) * 100.0, 1) if tot > 0 else 0.0
                    st.update({
                        "phase": "paused",
                        "latest": str(last.get("latest") or ""),
                        "name": str(last.get("name") or ""),
                        "notes": str(last.get("notes") or ""),
                        "page": str(last.get("page") or ""),
                        "installer_name": iname,
                        "downloaded_bytes": done,
                        "total_bytes": tot,
                        "percent": min(99.9, pct),
                        "speed_bps": 0.0,
                        "eta_seconds": None,
                        "resumable": True,
                    })
        except (OSError, ValueError):
            pass
    return st


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def _parse_content_range_total(header_val: str) -> int:
    m = re.search(r"/(\d+)$", (header_val or "").strip())
    return int(m.group(1)) if m else 0


def pause_installer_download(root: Path = ROOT) -> dict[str, Any]:
    """Pause an active installer download while preserving the partial file for HTTP Range resume."""
    _PAUSE_EVENT.set()
    with _AUTO_LOCK:
        if _AUTO_STATE.get("phase") == "downloading":
            _AUTO_STATE["phase"] = "paused"
            _AUTO_STATE["speed_bps"] = 0.0
            _AUTO_STATE["eta_seconds"] = None
            _AUTO_STATE["resumable"] = True
    return get_auto_state(root)


def cancel_installer_download(root: Path = ROOT) -> dict[str, Any]:
    """Cancel an active or paused installer download and remove its partial file."""
    _CANCEL_EVENT.set()
    _PAUSE_EVENT.clear()
    iname = ""
    with _AUTO_LOCK:
        iname = str(_AUTO_STATE.get("installer_name") or "")
        _AUTO_STATE.update({
            "phase": "available" if _AUTO_STATE.get("latest") else "idle",
            "downloaded_bytes": 0,
            "percent": 0.0,
            "speed_bps": 0.0,
            "eta_seconds": None,
            "resumable": False,
            "retries": 0,
            "error": "",
        })
    if iname:
        part = root / "ui_updates" / "downloads" / f"{iname}.part"
        for _ in range(5):
            try:
                part.unlink(missing_ok=True)
                break
            except OSError:
                time.sleep(0.08)
    return get_auto_state(root)


def start_installer_download_async(info: dict[str, Any], root: Path = ROOT) -> dict[str, Any]:
    """Start or resume installer download on a background daemon thread (single-flight)."""
    global _DOWNLOAD_ACTIVE
    with _AUTO_LOCK:
        if _DOWNLOAD_ACTIVE and _AUTO_STATE.get("phase") == "downloading":
            return {"started": False, "already_running": True, "auto": dict(_AUTO_STATE)}
        _AUTO_STATE["phase"] = "downloading"
        _AUTO_STATE["latest"] = str(info.get("latest") or _AUTO_STATE.get("latest") or "")
        _AUTO_STATE["installer_name"] = str(info.get("installer_name") or _AUTO_STATE.get("installer_name") or "")
        _AUTO_STATE["error"] = None
        _AUTO_STATE["resumable"] = True
    _PAUSE_EVENT.clear()
    _CANCEL_EVENT.clear()

    def _run() -> None:
        try:
            download_installer(info, root)
        except Exception:
            pass

    threading.Thread(target=_run, daemon=True, name="mpb-installer-dl").start()
    time.sleep(0.05)
    return {"started": True, "auto": get_auto_state(root)}


def _download_parallel_chunks(
    url: str,
    part_path: Path,
    total_bytes: int,
    headers: dict[str, str],
    on_progress: Callable[[int, int], None],
    *,
    workers: int = 6,
    client_factory: Callable[[], httpx.Client] | None = None,
) -> bool:
    """Download a large installer using concurrent HTTP Range requests; returns True on full success."""
    from concurrent.futures import ThreadPoolExecutor

    if total_bytes <= 0 or workers < 2:
        return False
    part_path.parent.mkdir(parents=True, exist_ok=True)
    with part_path.open("wb") as fh:
        fh.truncate(total_bytes)

    chunk_size = (total_bytes + workers - 1) // workers
    ranges = [(i * chunk_size, min(total_bytes - 1, (i + 1) * chunk_size - 1)) for i in range(workers) if i * chunk_size < total_bytes]
    progress_lock = threading.Lock()
    state = {"done": 0}

    def _make_client() -> httpx.Client:
        if client_factory is not None:
            return client_factory()
        timeout = httpx.Timeout(connect=20.0, read=60.0, write=30.0, pool=20.0)
        return httpx.Client(timeout=timeout, follow_redirects=True, trust_env=True)

    def _fetch_range(bounds: tuple[int, int]) -> bool:
        start, end = bounds
        req_headers = {**headers, "Range": f"bytes={start}-{end}"}
        written = 0
        expected = end - start + 1
        try:
            with _make_client() as client:
                with client.stream("GET", url, headers=req_headers) as resp:
                    if resp.status_code != 206:
                        return False
                    with part_path.open("r+b") as out_f:
                        out_f.seek(start)
                        for data in resp.iter_bytes(chunk_size=262144):
                            if _CANCEL_EVENT.is_set() or _PAUSE_EVENT.is_set():
                                return False
                            if not data:
                                continue
                            out_f.write(data)
                            written += len(data)
                            with progress_lock:
                                state["done"] += len(data)
                                on_progress(state["done"], total_bytes)
                        out_f.flush()
            return written == expected
        except Exception:
            return False

    try:
        with ThreadPoolExecutor(max_workers=len(ranges), thread_name_prefix="mpb-dl") as ex:
            results = list(ex.map(_fetch_range, ranges))
        if all(results) and state["done"] == total_bytes and not _CANCEL_EVENT.is_set() and not _PAUSE_EVENT.is_set():
            return True
    except Exception:
        pass
    try:
        part_path.unlink(missing_ok=True)
    except OSError:
        pass
    return False


def download_installer(
    info: dict[str, Any],
    root: Path = ROOT,
    *,
    fetch_text: Callable[[str], str] | None = None,
    stream_to_file: Callable[[str, Path, Callable[[int, int], None]], tuple[str, int]] | None = None,
    max_retries: int = 3,
) -> dict[str, Any]:
    """Download the verified OS installer (.exe/.dmg) with live progress, speed/ETA, pause/cancel, HTTP Range resume, and SHA-256 verification."""
    global _DOWNLOAD_ACTIVE
    url = str(info.get("installer_url") or "").strip()
    name = str(info.get("installer_name") or "").strip()
    if not url or not name:
        raise ValueError("This release does not include a matching installer for this operating system.")

    with _AUTO_LOCK:
        if _DOWNLOAD_ACTIVE:
            return {"path": str(_AUTO_STATE.get("installer_path") or ""), "name": name, "already_running": True}
        _DOWNLOAD_ACTIVE = True

    _PAUSE_EVENT.clear()
    _CANCEL_EVENT.clear()

    dl_dir = root / "ui_updates" / "downloads"
    dl_dir.mkdir(parents=True, exist_ok=True)
    final_path = dl_dir / name
    part_path = dl_dir / f"{name}.part"
    meta_path = dl_dir / f"{name}.verified.json"

    try:
        expected_sha = ""
        sha_url = str(info.get("installer_sha256_url") or "").strip()
        if sha_url:
            if fetch_text is not None:
                expected_sha = parse_sha256_text(fetch_text(sha_url))
            else:
                try:
                    with httpx.Client(timeout=30, follow_redirects=True) as client:
                        r = client.get(sha_url, headers={"User-Agent": "Micro-Planet-Bioscience updater"})
                        if r.status_code == 200:
                            expected_sha = parse_sha256_text(r.text)
                except Exception:
                    expected_sha = ""

        # Reuse already-downloaded file if its SHA-256 already matches!
        if final_path.is_file() and expected_sha:
            if _sha256_file(final_path) == expected_sha:
                size = final_path.stat().st_size
                meta = {"sha256": expected_sha, "verified": True, "bytes": size, "version": info.get("latest"), "at": time.time()}
                meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
                with _AUTO_LOCK:
                    _AUTO_STATE.update({
                        "phase": "ready_to_install",
                        "latest": str(info.get("latest") or ""),
                        "name": str(info.get("name") or ""),
                        "notes": str(info.get("notes") or ""),
                        "page": str(info.get("page") or ""),
                        "installer_name": name,
                        "installer_path": str(final_path),
                        "sha256": expected_sha,
                        "verified": True,
                        "downloaded_bytes": size,
                        "total_bytes": size,
                        "percent": 100.0,
                        "speed_bps": 0.0,
                        "eta_seconds": 0,
                        "resumable": True,
                        "retries": 0,
                        "error": "",
                    })
                return {"path": str(final_path), "name": name, "sha256": expected_sha, "verified": True, "bytes": size}

        total_expected = int(info.get("installer_size") or 0)
        existing_bytes = part_path.stat().st_size if part_path.is_file() else 0
        if total_expected > 0 and existing_bytes > total_expected:
            part_path.unlink(missing_ok=True)
            existing_bytes = 0

        with _AUTO_LOCK:
            _AUTO_STATE.update({
                "phase": "downloading",
                "latest": str(info.get("latest") or ""),
                "name": str(info.get("name") or ""),
                "notes": str(info.get("notes") or ""),
                "page": str(info.get("page") or ""),
                "installer_name": name,
                "downloaded_bytes": existing_bytes,
                "total_bytes": total_expected,
                "percent": round((existing_bytes / total_expected) * 100.0, 1) if total_expected > 0 else 0.0,
                "speed_bps": 0.0,
                "eta_seconds": None,
                "resumable": True,
                "retries": 0,
                "error": "",
            })

        speed_state = {"last_t": time.monotonic(), "last_bytes": existing_bytes, "ema_bps": 0.0}

        def on_progress(done: int, total: int) -> None:
            tot = total or total_expected
            pct = round((done / tot) * 100.0, 1) if tot > 0 else 0.0
            now = time.monotonic()
            dt = now - speed_state["last_t"]
            if dt >= 0.45:
                delta_b = max(0, done - speed_state["last_bytes"])
                inst_bps = delta_b / dt
                speed_state["ema_bps"] = inst_bps if speed_state["ema_bps"] <= 0 else (0.35 * inst_bps + 0.65 * speed_state["ema_bps"])
                speed_state["last_t"] = now
                speed_state["last_bytes"] = done
            bps = speed_state["ema_bps"]
            eta = int((tot - done) / bps) if (tot > done and bps > 100) else None
            with _AUTO_LOCK:
                _AUTO_STATE["downloaded_bytes"] = done
                _AUTO_STATE["total_bytes"] = tot
                _AUTO_STATE["percent"] = min(100.0, pct)
                _AUTO_STATE["speed_bps"] = round(bps, 1)
                _AUTO_STATE["eta_seconds"] = eta

        if stream_to_file is not None:
            actual_sha, size = stream_to_file(url, part_path, on_progress)
        else:
            attempt = 0
            parallel_done = False
            initial_offset = part_path.stat().st_size if part_path.is_file() else 0
            if initial_offset == 0 and not _CANCEL_EVENT.is_set() and not _PAUSE_EVENT.is_set():
                probe_headers = {"User-Agent": "Micro-Planet-Bioscience updater"}
                try:
                    with httpx.Client(timeout=httpx.Timeout(15.0), follow_redirects=True, trust_env=True) as client:
                        head = client.head(url, headers=probe_headers)
                        cl = int(head.headers.get("content-length") or 0)
                        accepts = "bytes" in str(head.headers.get("accept-ranges") or "").lower()
                        final_url = str(head.url)
                    if accepts and cl >= 8 * 1024 * 1024:
                        total_expected = cl
                        with _AUTO_LOCK:
                            _AUTO_STATE["resumable"] = True
                            _AUTO_STATE["total_bytes"] = cl
                        parallel_done = _download_parallel_chunks(final_url, part_path, cl, probe_headers, on_progress, workers=6)
                except Exception:
                    parallel_done = False
            while not parallel_done:
                if _CANCEL_EVENT.is_set():
                    part_path.unlink(missing_ok=True)
                    with _AUTO_LOCK:
                        _AUTO_STATE.update({"phase": "available", "downloaded_bytes": 0, "percent": 0.0, "speed_bps": 0.0, "eta_seconds": None, "error": ""})
                    return {"paused": False, "cancelled": True, "name": name}
                if _PAUSE_EVENT.is_set():
                    with _AUTO_LOCK:
                        _AUTO_STATE.update({"phase": "paused", "speed_bps": 0.0, "eta_seconds": None, "resumable": True, "error": ""})
                    return {"paused": True, "cancelled": False, "name": name, "bytes": part_path.stat().st_size if part_path.is_file() else 0}

                offset = part_path.stat().st_size if part_path.is_file() else 0
                if total_expected > 0 and offset == total_expected:
                    break
                req_headers = {"User-Agent": "Micro-Planet-Bioscience updater"}
                if offset > 0:
                    req_headers["Range"] = f"bytes={offset}-"

                try:
                    timeout = httpx.Timeout(connect=30.0, read=60.0, write=30.0, pool=30.0)
                    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
                        with client.stream("GET", url, headers=req_headers) as resp:
                            if resp.status_code == 416:
                                if total_expected > 0 and offset >= total_expected:
                                    break
                                part_path.unlink(missing_ok=True)
                                offset = 0
                                continue
                            if resp.status_code not in (200, 206):
                                raise ValueError(f"Installer download failed with HTTP {resp.status_code}.")

                            is_partial = resp.status_code == 206 and offset > 0
                            supports_range = is_partial or ("bytes" in str(resp.headers.get("accept-ranges") or "").lower())
                            if is_partial:
                                cr_total = _parse_content_range_total(str(resp.headers.get("content-range") or ""))
                                cl = int(resp.headers.get("content-length") or 0)
                                tot = cr_total or (offset + cl if cl > 0 else total_expected)
                                mode = "ab"
                                size = offset
                            else:
                                cl = int(resp.headers.get("content-length") or 0)
                                tot = cl or total_expected
                                mode = "wb"
                                size = 0

                            if tot > 0:
                                total_expected = tot
                            with _AUTO_LOCK:
                                _AUTO_STATE["resumable"] = supports_range
                                _AUTO_STATE["total_bytes"] = total_expected

                            speed_state["last_t"] = time.monotonic()
                            speed_state["last_bytes"] = size

                            with part_path.open(mode) as out_f:
                                for chunk in resp.iter_bytes(chunk_size=262144):
                                    if _CANCEL_EVENT.is_set():
                                        break
                                    if _PAUSE_EVENT.is_set():
                                        break
                                    if not chunk:
                                        continue
                                    out_f.write(chunk)
                                    size += len(chunk)
                                    on_progress(size, total_expected)
                                out_f.flush()

                    if _CANCEL_EVENT.is_set():
                        part_path.unlink(missing_ok=True)
                        with _AUTO_LOCK:
                            _AUTO_STATE.update({"phase": "available", "downloaded_bytes": 0, "percent": 0.0, "speed_bps": 0.0, "eta_seconds": None, "error": ""})
                        return {"paused": False, "cancelled": True, "name": name}
                    if _PAUSE_EVENT.is_set():
                        with _AUTO_LOCK:
                            _AUTO_STATE.update({"phase": "paused", "speed_bps": 0.0, "eta_seconds": None, "resumable": True, "error": ""})
                        return {"paused": True, "cancelled": False, "name": name, "bytes": size}
                    if total_expected > 0 and size < total_expected:
                        raise httpx.RemoteProtocolError(f"Incomplete download ({size}/{total_expected} bytes)")
                    break
                except (httpx.HTTPError, OSError) as exc:
                    attempt += 1
                    with _AUTO_LOCK:
                        _AUTO_STATE["retries"] = attempt
                        _AUTO_STATE["speed_bps"] = 0.0
                        _AUTO_STATE["eta_seconds"] = None
                    if attempt > max_retries:
                        raise ValueError(f"Download interrupted after {max_retries} retries: {exc}") from exc
                    # Wait briefly (interruptible by pause/cancel) before resuming from .part via Range
                    for _ in range(int(min(5.0, 1.5 * attempt) * 5)):
                        if _PAUSE_EVENT.is_set() or _CANCEL_EVENT.is_set():
                            break
                        time.sleep(0.2)

            size = part_path.stat().st_size if part_path.is_file() else 0
            actual_sha = _sha256_file(part_path)

        if expected_sha and actual_sha.lower() != expected_sha.lower():
            part_path.unlink(missing_ok=True)
            raise ValueError("Installer SHA-256 verification failed! The corrupted file was discarded.")

        shutil.move(str(part_path), str(final_path))
        verified = bool(expected_sha)
        meta = {"sha256": actual_sha.lower(), "verified": verified, "bytes": size, "version": info.get("latest"), "at": time.time()}
        meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        with _AUTO_LOCK:
            _AUTO_STATE.update({
                "phase": "ready_to_install",
                "installer_path": str(final_path),
                "sha256": actual_sha.lower(),
                "verified": verified,
                "downloaded_bytes": size,
                "total_bytes": size,
                "percent": 100.0,
                "speed_bps": 0.0,
                "eta_seconds": 0,
                "resumable": True,
                "retries": 0,
                "error": "",
            })
        _log({"event": "installer_downloaded", "version": info.get("latest"), "name": name, "verified": verified, "bytes": size}, root)
        return {"path": str(final_path), "name": name, "sha256": actual_sha.lower(), "verified": verified, "bytes": size}
    except Exception as e:
        # Preserve .part file on network/transient errors so user can resume cleanly!
        done_now = part_path.stat().st_size if part_path.is_file() else 0
        with _AUTO_LOCK:
            _AUTO_STATE.update({
                "phase": "error",
                "downloaded_bytes": done_now,
                "speed_bps": 0.0,
                "eta_seconds": None,
                "resumable": done_now > 0,
                "error": str(e)[:240],
            })
        raise
    finally:
        with _AUTO_LOCK:
            _DOWNLOAD_ACTIVE = False


def check_and_prepare_auto_update(root: Path = ROOT, *, silent_download: bool | None = None) -> dict[str, Any]:
    """Check GitHub Releases and (when enabled & a newer installer exists) silently download + verify it."""
    prefs = load_auto_prefs(root)
    do_download = prefs["auto_download"] if silent_download is None else silent_download
    with _AUTO_LOCK:
        _AUTO_STATE["phase"] = "checking"
        _AUTO_STATE["error"] = ""
    try:
        info = check(root)
        with _AUTO_LOCK:
            _AUTO_STATE["checked_at"] = info.get("checked_at")
            _AUTO_STATE["latest"] = str(info.get("latest") or "")
            _AUTO_STATE["name"] = str(info.get("name") or "")
            _AUTO_STATE["notes"] = str(info.get("notes") or "")
            _AUTO_STATE["page"] = str(info.get("page") or "")
            _AUTO_STATE["installer_name"] = str(info.get("installer_name") or "")
        if not info.get("available"):
            with _AUTO_LOCK:
                _AUTO_STATE["phase"] = "up_to_date"
            return get_auto_state(root)
        if do_download and info.get("installer_url"):
            download_installer(info, root)
        else:
            with _AUTO_LOCK:
                _AUTO_STATE["phase"] = "available"
        return get_auto_state(root)
    except Exception as e:
        with _AUTO_LOCK:
            _AUTO_STATE["phase"] = "error"
            _AUTO_STATE["error"] = str(e)[:240]
        return get_auto_state(root)


def start_background_auto_updater(root: Path = ROOT) -> None:
    """Launch non-blocking background auto-check + silent download loop (15s after boot, then every 12h)."""
    global _AUTO_STARTED
    if os.environ.get("BIOMNI_DISABLE_AUTO_UPDATE", "").strip() in ("1", "true", "yes"):
        return
    with _AUTO_LOCK:
        if _AUTO_STARTED:
            return
        _AUTO_STARTED = True

    def _loop() -> None:
        time.sleep(15.0)
        while True:
            try:
                prefs = load_auto_prefs(root)
                if prefs.get("auto_check", True):
                    check_and_prepare_auto_update(root)
            except Exception:
                pass
            time.sleep(AUTO_CHECK_INTERVAL_SECONDS)

    threading.Thread(target=_loop, daemon=True, name="mpb-auto-updater").start()


def install_and_restart(root: Path = ROOT, *, confirm: bool = False, dry_run: bool = False, backup: bool = False) -> dict[str, Any]:
    """Flush SQLite WAL instantly, optionally snapshot data, launch fast silent NSIS installer, and schedule restart."""
    if not confirm:
        raise PermissionError("Installing an update requires explicit confirmation.")
    st = get_auto_state(root)
    installer_path = Path(str(st.get("installer_path") or ""))
    if not installer_path.is_file():
        raise FileNotFoundError("No verified installer is downloaded yet. Run Download first.")

    snap: dict[str, Any] | None = None
    if backup:
        snap = create_pre_upgrade_backup(root)
    else:
        _checkpoint_sqlite_dbs(root / "ui_data")
    _write_pending(root, None)
    with _AUTO_LOCK:
        _AUTO_STATE["phase"] = "installing"
    _log(
        {
            "event": "install_and_restart",
            "from": st.get("current"),
            "to": st.get("latest"),
            "installer": installer_path.name,
            "backup": snap["name"] if snap else "skipped",
        },
        root,
    )

    if dry_run:
        return {"ok": True, "dry_run": True, "installer": str(installer_path), "backup": snap}

    sys_name = platform.system().lower()
    if sys_name.startswith("win") and installer_path.suffix.lower() == ".exe":
        # Detect installed app executable and target directory (supports custom drives like G:\Micro-Planet-Bioscience)
        app_exe = root.parent / "Micro-Planet-Bioscience.exe"
        if not app_exe.is_file():
            app_exe = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Micro-Planet-Bioscience" / "Micro-Planet-Bioscience.exe"
        install_dir = app_exe.parent
        helper = Path(tempfile.gettempdir()) / f"mpb_auto_upgrade_{int(time.time())}.ps1"
        ps_script = (
            "$log = Join-Path $env:TEMP 'mpb_auto_upgrade.log'\n"
            "function Log($m) { Add-Content -LiteralPath $log -Value ('[' + (Get-Date -Format 'HH:mm:ss') + '] ' + $m) -ErrorAction SilentlyContinue }\n"
            "Log 'starting upgrade'\n"
            "Start-Sleep -Milliseconds 900\n"
            f"$inst = '{str(installer_path).replace(chr(39), chr(39)*2)}'\n"
            f"$exe  = '{str(app_exe).replace(chr(39), chr(39)*2)}'\n"
            f"$dir  = '{str(install_dir).replace(chr(39), chr(39)*2)}'\n"
            "Log \"closing processes under $dir\"\n"
            "Get-Process | Where-Object { $_.Id -ne $PID -and $_.Path -and $_.Path.StartsWith($dir + '\\', 'OrdinalIgnoreCase') } | Stop-Process -Force -ErrorAction SilentlyContinue\n"
            "Get-Process -Name 'Micro-Planet-Bioscience' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue\n"
            "Start-Sleep -Milliseconds 900\n"
            "Log \"running installer $inst /S /D=$dir\"\n"
            "$cmdLine = '\"' + $inst + '\" /S /D=' + $dir\n"
            "cmd.exe /c $cmdLine\n"
            "$code = $LASTEXITCODE\n"
            "Log \"installer exit code: $code\"\n"
            "if ($code -eq 0 -and (Test-Path $exe)) {\n"
            "    Start-Sleep -Milliseconds 600\n"
            "    Log \"relaunching $exe\"\n"
            "    Start-Process -FilePath $exe\n"
            "}\n"
            "Remove-Item -LiteralPath $MyInvocation.MyCommand.Path -Force -ErrorAction SilentlyContinue\n"
        )
        helper.write_text(ps_script, encoding="utf-8")
        subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-File", str(helper)],
            creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )
        # Exit current backend cleanly after HTTP response is flushed
        def _exit_soon() -> None:
            time.sleep(0.8)
            os._exit(0)
        threading.Thread(target=_exit_soon, daemon=True).start()
        return {"ok": True, "mode": "windows_silent_relaunch", "installer": str(installer_path), "backup": snap}

    if ("darwin" in sys_name or "mac" in sys_name) and installer_path.suffix.lower() == ".dmg":
        subprocess.Popen(["open", str(installer_path)])
        return {"ok": True, "mode": "macos_dmg_opened", "installer": str(installer_path), "backup": snap}

    raise ValueError(f"Unsupported installer format for {platform.system()}: {installer_path.name}")


def restart_app(root: Path = ROOT, *, dry_run: bool = False) -> dict[str, Any]:
    """Flush SQLite WAL journals and relaunch the desktop app (or local launcher) cleanly."""
    _checkpoint_sqlite_dbs(root / "ui_data")
    sys_name = platform.system().lower()
    if dry_run:
        return {"ok": True, "mode": "dry_run"}

    if sys_name.startswith("win"):
        app_exe = root.parent / "Micro-Planet-Bioscience.exe"
        if not app_exe.is_file():
            app_exe = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Micro-Planet-Bioscience" / "Micro-Planet-Bioscience.exe"
        if app_exe.is_file():
            helper = Path(tempfile.gettempdir()) / f"mpb_restart_{int(time.time())}.ps1"
            ps_script = (
                "Start-Sleep -Milliseconds 1200\n"
                f"$exe = '{str(app_exe).replace(chr(39), chr(39)*2)}'\n"
                "Get-Process -Name 'Micro-Planet-Bioscience' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue\n"
                "Start-Sleep -Milliseconds 600\n"
                "if (Test-Path $exe) { Start-Process -FilePath $exe }\n"
                "Remove-Item -LiteralPath $MyInvocation.MyCommand.Path -Force -ErrorAction SilentlyContinue\n"
            )
            helper.write_text(ps_script, encoding="utf-8")
            subprocess.Popen(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-File", str(helper)],
                creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
            )
            mode = "windows_desktop_relaunch"
        else:
            mode = "process_exit_only"
    elif "darwin" in sys_name or "mac" in sys_name:
        app_bundle = Path("/Applications/Micro-Planet Bioscience.app")
        if app_bundle.exists():
            subprocess.Popen(["sh", "-c", f"sleep 1.2 && open -a '{app_bundle}'"])
            mode = "macos_app_relaunch"
        else:
            mode = "process_exit_only"
    else:
        mode = "process_exit_only"

    def _exit_soon() -> None:
        time.sleep(0.8)
        os._exit(0)

    threading.Thread(target=_exit_soon, daemon=True, name="mpb-restart-exit").start()
    return {"ok": True, "mode": mode}
