"""Updates in place, without reinstalling (see docs/UPDATES.md section 4).

check -> download -> verify -> stage -> apply -> restart -> (rollback). Each step is separate and visible; nothing is applied without
an explicit confirmation. Protected paths (the user's data, the environment, run records) are never written by an update.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import time
import zipfile
from pathlib import Path
from typing import Any, Callable

import httpx

from biomni_ui.store import versioning

ROOT = versioning.ROOT
UPDATES = ROOT / "ui_updates"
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
    assets = {a.get("name"): a for a in release.get("assets", [])}
    zip_asset = next((a for n, a in assets.items() if str(n).startswith("biomni-desk-") and str(n).endswith(".zip")), None)
    info = {
        "channel": src["channel"], "repo": src["repo"], "current": current, "latest": latest, "tag": tag,
        "available": is_newer(latest, current), "name": release.get("name") or tag, "published_at": release.get("published_at"),
        "notes": release.get("body") or "", "page": release.get("html_url") or "",
        "zip_url": (zip_asset or {}).get("browser_download_url") or release.get("zipball_url") or "",
        "manifest_url": (assets.get("manifest.json") or {}).get("browser_download_url") or "",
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
    return {"version": versioning.app_version(root), "schema": versioning.SCHEMA, "api": versioning.API,
            "data_schema": versioning.read_schema(root / "ui_data"), "source": load_source(), "last_check": read("last_check.json"),
            "pending": read("pending.json"), "snapshots": snapshots, "history": history}
