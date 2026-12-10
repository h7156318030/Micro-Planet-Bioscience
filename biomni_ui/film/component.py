"""The research-film component: the part of the film maker that is too big to ship with the app, installed on request.

The film maker is the open-source `@aipoch/research-film` package (Apache-2.0; third_party/aipoch/package: the code, a few MB, is part of the app). To run it needs three more things:

- its Node dependencies (zod, papaparse, fflate, sharp: about 40 MB), installed with npm into ui_data/film_component/node_modules;
- the narration voice (the Kokoro model and its runtime: about 125 MB), downloaded from the public sources the package pins (each file with its size and SHA-256), into
  ui_data/film_component/models;
- two copies of the package placed next to those dependencies: "standard" (unchanged) and "adapted" (the same code with this app's look, name and languages: the overlay in
  biomni_ui/film/adapted is put over a copy of it).

Someone who never makes a film never downloads any of it. `status()` says what is there; `start_install()` fetches the rest in the background (it can be cancelled and resumed: a
file that is already complete is not fetched again); `uninstall()` removes it all. Nothing here runs a film: see aipoch.py.
"""

from __future__ import annotations

import hashlib
import json
import platform
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent.parent
DIR = ROOT / "ui_data" / "film_component"
PACKAGE = ROOT / "third_party" / "aipoch" / "package"
CATALOG = Path(__file__).with_name("model_catalog.json")
OVERLAY = Path(__file__).with_name("adapted")
VARIANT_NAME = {"standard": "research-film", "adapted": "research-film-bio"}
NODE_MIN = (22, 13)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NPM_REGISTRIES = ("", "https://registry.npmmirror.com")  # the usual one, then a mirror


class Cancelled(Exception):
    pass


class InstallError(Exception):
    pass


# ---- what the machine has ------------------------------------------------------------------------------------------------------------


def node_path() -> str | None:
    return shutil.which("node")


def node_version() -> tuple[int, ...] | None:
    exe = node_path()
    if exe is None:
        return None
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=20, creationflags=NO_WINDOW).stdout.strip().lstrip("v")
        return tuple(int(x) for x in out.split(".")[:3])
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def target() -> str:
    """The platform name the narration catalog uses ("win32-x64", "darwin-arm64", ...)."""
    os_name = {"win32": "win32", "darwin": "darwin"}.get(sys.platform, "linux")
    machine = platform.machine().lower()
    arch = "arm64" if machine in ("arm64", "aarch64") else "x64"
    return f"{os_name}-{arch}"


def revision() -> str:
    return f"kokoro-node-v2-{target()}"


def catalog_entry() -> dict[str, Any] | None:
    try:
        entries = json.loads(CATALOG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return next((e for e in entries if e.get("revision") == revision()), None)


def model_dir() -> Path:
    return DIR / "models" / "aipoch-narration" / revision()


def variant_dir(variant: str) -> Path:
    return DIR / "node_modules" / "@aipoch" / VARIANT_NAME[variant]


def package_dependencies() -> dict[str, str]:
    try:
        return dict(json.loads((PACKAGE / "package.json").read_text(encoding="utf-8")).get("dependencies") or {})
    except (OSError, ValueError):
        return {}


def _tree_size(path: Path) -> int:
    total = 0
    for p in path.rglob("*") if path.exists() else []:
        try:
            if p.is_file():
                total += p.stat().st_size
        except OSError:
            pass
    return total


def overlay_digest() -> str:
    """A fingerprint of the overlay and of the package it goes over: when it changes, the adapted copy is made again."""
    h = hashlib.sha256()
    for base in (OVERLAY, PACKAGE / "package.json"):
        files = sorted(p for p in (base.rglob("*") if base.is_dir() else [base]) if p.is_file() and "__pycache__" not in p.parts)
        for p in files:
            h.update(str(p.relative_to(base.parent if base.is_file() else base)).replace("\\", "/").encode())
            h.update(p.read_bytes())
    return h.hexdigest()[:16]


def _dependencies_present() -> bool:
    modules = DIR / "node_modules"
    return all((modules / name / "package.json").is_file() for name in package_dependencies()) and any((modules / "@img").glob("sharp-*")) if package_dependencies() else False


def _model_present() -> bool:
    entry = catalog_entry()
    if entry is None:
        return False
    base = model_dir()
    for a in entry["assets"]:
        f = base / a["file"]
        try:
            if not f.is_file() or f.stat().st_size != a["size"]:
                return False
        except OSError:
            return False
    return True


def _variants_present() -> tuple[bool, bool]:
    std = (variant_dir("standard") / "dist" / "index.js").is_file()
    stamp = variant_dir("adapted") / ".overlay"
    ada = (variant_dir("adapted") / "dist" / "index.js").is_file() and stamp.is_file() and stamp.read_text(encoding="utf-8").strip() == overlay_digest()
    return std, ada


def status() -> dict[str, Any]:
    """What is installed: {installed, parts: {node, dependencies, package, model}, size, supported, node, job}. `installed` is true when a film can be made."""
    v = node_version()
    node_ok = v is not None and v >= NODE_MIN
    std, ada = _variants_present()
    if not (std and ada) and _dependencies_present() and job()["state"] != "running":
        # the copies of the package are made from files that are part of the app, so a missing or outdated copy is not a download: make it again
        try:
            build_variants()
        except (InstallError, OSError):
            pass
        std, ada = _variants_present()
    parts = {"node": node_ok, "dependencies": _dependencies_present(), "package": std and ada, "model": _model_present()}
    entry = catalog_entry()
    return {
        "installed": all(parts.values()),
        "parts": parts,
        "supported": entry is not None,
        "node": ".".join(str(x) for x in v) if v else "",
        "node_needed": ".".join(str(x) for x in NODE_MIN),
        "download_bytes": sum(a["size"] for a in entry["assets"]) if entry else 0,
        "size": _tree_size(DIR),
        "job": job(),
    }


# ---- the copies of the package ---------------------------------------------------------------------------------------------------------


def _copy_tree(src: Path, dest: Path) -> None:
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(src, dest)


_build_lock = threading.Lock()


def build_variants() -> None:
    """Puts the standard package, and the adapted one (the overlay over a copy of it), next to the dependencies. The adapted copy is made again when the overlay changed. One at a time:
    the page asks for the status every second while a download runs, and a film starts meanwhile."""
    if not (PACKAGE / "dist" / "index.js").is_file():
        raise InstallError("The film package is missing from third_party/aipoch/package.")
    with _build_lock:
        std, ada = _variants_present()
        if not std:
            _copy_tree(PACKAGE, variant_dir("standard"))
        if not ada:
            dest = variant_dir("adapted")
            _copy_tree(PACKAGE, dest)
            apply_overlay(dest)
            (dest / ".overlay").write_text(overlay_digest(), encoding="utf-8")


def apply_overlay(package: Path) -> None:
    """The adapted package: the exact edits, the brand, the styles and the translations of biomni_ui/film/adapted made on a copy of the original (see that module). An edit whose text
    is not found raises InstallError, so that a package that changed is noticed and not half adapted."""
    from biomni_ui.film import adapted

    try:
        adapted.adapt(package)
    except ValueError as e:
        raise InstallError(str(e)) from e


# ---- downloading -----------------------------------------------------------------------------------------------------------------------

Fetch = Callable[[str, Path, int, str, Callable[[], bool], Callable[[int], None]], None]


def _candidates(url: str) -> list[str]:
    """The pinned address, then its mirrors: the same file under another host (Hugging Face: hf-mirror.com; unpkg: the npmmirror copy of the package)."""
    import re

    host = url.split("/")[2] if "//" in url else ""
    out = [url]
    if host == "huggingface.co":
        out.append(url.replace(host, "hf-mirror.com", 1))
    m = re.match(r"^https://unpkg\.com/((?:@[^/]+/)?[^@/]+)@([^/]+)/(.+)$", url)
    if m:
        out.append(f"https://registry.npmmirror.com/{m.group(1)}/{m.group(2)}/files/{m.group(3)}")
    return out


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url: str, dest: Path, size: int, sha256: str, cancelled: Callable[[], bool], on_bytes: Callable[[int], None]) -> None:
    """Fetches one file: to dest.part (an interrupted download goes on from where it stopped), checks its size and SHA-256, and only then puts it at `dest`. A pinned address that does not
    answer is retried at its mirror. Raises Cancelled, or InstallError with the reason."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    last = ""
    for address in _candidates(url):
        for attempt in range(3):
            if cancelled():
                raise Cancelled()
            have = part.stat().st_size if part.exists() else 0
            if have > size:
                part.unlink()
                have = 0
            try:
                req = urllib.request.Request(address, headers={"User-Agent": "film-component", **({"Range": f"bytes={have}-"} if have else {})})
                with urllib.request.urlopen(req, timeout=60) as r:
                    if have and r.status != 206:  # the server sent the whole file again
                        have = 0
                    with part.open("ab" if have else "wb") as out:
                        while True:
                            if cancelled():
                                raise Cancelled()
                            chunk = r.read(1 << 17)
                            if not chunk:
                                break
                            out.write(chunk)
                            on_bytes(len(chunk))
                got = part.stat().st_size
                if got != size:
                    last = f"{dest.name}: {got} bytes came, {size} were expected"
                    continue
                if sha256_of(part) != sha256:
                    part.unlink()
                    last = f"{dest.name}: the file does not match its checksum"
                    continue
                part.replace(dest)
                return
            except (urllib.error.URLError, OSError, TimeoutError) as e:
                last = f"{dest.name}: {type(e).__name__}: {str(e)[:120]}"
                time.sleep(0.5 * (attempt + 1))
    raise InstallError(last or f"{dest.name} could not be downloaded")


# ---- the installation ------------------------------------------------------------------------------------------------------------------

Runner = Callable[[list[str], Path, Callable[[], bool]], tuple[int, str]]


def run_command(cmd: list[str], cwd: Path, cancelled: Callable[[], bool]) -> tuple[int, str]:
    """Runs a command (npm) and returns (exit code, the last of its output). It is stopped when the install is cancelled."""
    proc = subprocess.Popen(cmd, cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
    out: list[str] = []
    reader = threading.Thread(target=lambda: out.extend(proc.stdout or []), daemon=True)  # type: ignore[arg-type]
    reader.start()
    deadline = time.time() + 900
    while proc.poll() is None:
        if cancelled() or time.time() > deadline:
            proc.kill()
            reader.join(2)
            if cancelled():
                raise Cancelled()
            return 124, "npm took too long"
        time.sleep(0.3)
    reader.join(5)
    return proc.returncode, "".join(out)[-600:]


_lock = threading.Lock()
_state: dict[str, Any] = {"state": "idle", "phase": "", "percent": 0.0, "message": "", "error": "", "started": 0.0}
_cancel = threading.Event()
_thread: threading.Thread | None = None


def job() -> dict[str, Any]:
    with _lock:
        return dict(_state)


def _set(**kw: Any) -> None:
    with _lock:
        _state.update(kw)


def install(runner: Runner = run_command, fetch: Fetch = download) -> None:
    """Installs what is missing (synchronously; start_install runs it in the background). Raises Cancelled or InstallError."""
    cancelled = _cancel.is_set
    entry = catalog_entry()
    if entry is None:
        raise InstallError(f"The narration voice is not available for this computer ({target()}).")
    v = node_version()
    if v is None:
        raise InstallError(f"Node.js {'.'.join(map(str, NODE_MIN))} or newer is needed to make a film; it is not installed. Install it from nodejs.org, then try again.")
    if v < NODE_MIN:
        raise InstallError(f"Node.js {'.'.join(map(str, v))} is installed; {'.'.join(map(str, NODE_MIN))} or newer is needed.")
    DIR.mkdir(parents=True, exist_ok=True)

    if not _dependencies_present():
        _set(phase="dependencies", message="Installing the film maker's libraries (npm)…", percent=2.0)
        deps = package_dependencies()
        (DIR / "package.json").write_text(json.dumps({"name": "film-component", "private": True, "dependencies": deps}, indent=1), encoding="utf-8")
        npm = shutil.which("npm")
        if npm is None:
            raise InstallError("npm was not found. It comes with Node.js: reinstall Node.js, then try again.")
        failure = ""
        for registry in NPM_REGISTRIES:
            cmd = [npm, "install", "--omit=dev", "--no-audit", "--no-fund", "--no-package-lock", "--loglevel=error"] + (["--registry", registry] if registry else [])
            code, tail = runner(cmd, DIR, cancelled)
            if code == 0 and _dependencies_present():
                failure = ""
                break
            failure = tail.strip() or f"npm stopped with code {code}"
        if failure:
            raise InstallError("The libraries could not be installed: " + failure[-300:])
    _set(percent=22.0)

    _set(phase="package", message="Putting the film maker in place…", percent=24.0)
    build_variants()

    total = sum(a["size"] for a in entry["assets"])
    done = 0
    base = model_dir()
    for a in entry["assets"]:
        if cancelled():
            raise Cancelled()
        dest = base / a["file"]
        _set(phase="model", message=f"Downloading the narration voice: {a['file']}", percent=25.0 + 73.0 * done / total)
        if dest.is_file() and dest.stat().st_size == a["size"] and sha256_of(dest) == a["sha256"]:
            done += a["size"]
            continue
        start = done

        def count(n: int, start: int = start) -> None:
            nonlocal done
            done += n
            _set(percent=25.0 + 73.0 * min(done, start + a["size"]) / total)

        fetch(a["url"], dest, a["size"], a["sha256"], cancelled, count)
        done = start + a["size"]
    (DIR / "component.json").write_text(json.dumps({"revision": revision(), "overlay": overlay_digest(), "installed": time.time()}), encoding="utf-8")
    _set(percent=100.0)


def start_install(runner: Runner = run_command, fetch: Fetch = download) -> dict[str, Any]:
    """Starts the installation in the background and returns the job. Raises ValueError when one is already running."""
    global _thread
    with _lock:
        if _state["state"] == "running":
            raise ValueError("The film component is already being installed.")
        _state.update(state="running", phase="starting", percent=0.0, message="Starting…", error="", started=time.time())
    _cancel.clear()

    def work() -> None:
        try:
            install(runner, fetch)
            _set(state="done", phase="done", message="Installed.", percent=100.0)
        except Cancelled:
            _set(state="cancelled", message="Cancelled. What was downloaded is kept; the next try goes on from there.")
        except InstallError as e:
            _set(state="failed", error=str(e), message="")
        except Exception as e:  # noqa: BLE001 - the reason is shown to the person
            _set(state="failed", error=f"{type(e).__name__}: {str(e)[:300]}", message="")

    _thread = threading.Thread(target=work, daemon=True)
    _thread.start()
    return job()


def cancel_install() -> bool:
    if job()["state"] != "running":
        return False
    _cancel.set()
    return True


def uninstall() -> bool:
    """Removes the downloaded part (the libraries, the copies of the package and the narration voice). Refused while an installation runs."""
    if job()["state"] == "running":
        return False
    if DIR.exists():
        shutil.rmtree(DIR, ignore_errors=True)
    _set(state="idle", phase="", percent=0.0, message="", error="")
    return True
