"""Film jobs: one film made in the background, in five steps, apart from the conversation (it is not a task of the session, uses no tool and adds nothing to the chat).

A job is a folder under ui_data/films/<id>/ with job.json (its state, kept after every step so a page that was closed can come back to it) and, when it is done, player.html (the
film: one file that plays by itself, with its narration, in any browser), sources.zip (everything it was made from) and session.json (the frozen session). A job that was running
when the server stopped is marked interrupted.

Two film makers run the same package (see aipoch.py): "adapted" (the default: the film is played in this app's own window, in its name and, when asked, in Chinese) and
"standard" (the package unchanged, in its own look, in English).
"""

from __future__ import annotations

import json
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from biomni_ui.film import aipoch, source

ROOT = Path(__file__).resolve().parent.parent.parent / "ui_data" / "films"
STEPS = ("read", "script", "speech", "draw", "compose")  # 1 read the session, 2 write the script, 3 speak it, 4 build the player, 5 put it together
KINDS = ("explain", "replay")
VARIANTS = ("adapted", "standard")
LANGUAGES = ("en", "zh")
_lock = threading.RLock()
_write_lock = threading.Lock()
_cancel: set[str] = set()
_threads: dict[str, threading.Thread] = {}


class Cancelled(Exception):
    pass


def _path(job_id: str) -> Path:
    return ROOT / job_id


def _read(job_id: str) -> dict[str, Any] | None:
    for _ in range(8):  # on Windows a file being replaced cannot be opened for a moment
        try:
            return json.loads((_path(job_id) / "job.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            time.sleep(0.02)
    return None


def _write(job: dict[str, Any]) -> None:
    folder = _path(job["id"])
    folder.mkdir(parents=True, exist_ok=True)
    with _write_lock:
        tmp = folder / "job.json.tmp"
        tmp.write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding="utf-8")
        for attempt in range(40):  # a page reading the file at that moment holds it on Windows: try again
            try:
                tmp.replace(folder / "job.json")
                return
            except PermissionError:
                if attempt == 39:
                    raise
                time.sleep(0.025)


def get(job_id: str) -> dict[str, Any] | None:
    job = _read(job_id)
    if job and job["state"] == "running":
        job["elapsed"] = round(time.time() - job["started"], 1)
        if job_id not in _threads or not _threads[job_id].is_alive():
            job.update(state="failed", error="The film was interrupted (the server stopped while it was being made).")
            _write(job)
    return job


def list_for(conversation_id: str) -> list[dict[str, Any]]:
    out = []
    for p in ROOT.glob("*/job.json") if ROOT.exists() else []:
        job = get(p.parent.name)
        if job and job.get("conversation_id") == conversation_id:
            out.append(job)
    return sorted(out, key=lambda j: j["started"], reverse=True)


def cancel(job_id: str) -> bool:
    job = get(job_id)
    if not job or job["state"] != "running":
        return False
    _cancel.add(job_id)
    return True


def delete(job_id: str) -> bool:
    job = get(job_id)
    if not job or job["state"] == "running":
        return False
    shutil.rmtree(_path(job_id), ignore_errors=True)
    return True


def player_path(job_id: str) -> Path | None:
    p = _path(job_id) / "player.html"
    return p if p.exists() else None


def start(conversation: dict[str, Any], kind: str, infer: Any, variant: str = "adapted", language: str = "en", voice: str = "auto") -> dict[str, Any]:
    """Starts a film in the background and returns its job at once. Raises ValueError for an unknown kind, an empty session, a film already being made for this session, or a film maker
    that is not installed (aipoch.NotInstalled)."""
    if kind not in KINDS:
        raise ValueError("The film is an explainer or a replay.")
    if variant not in VARIANTS:
        raise ValueError("Unknown film maker.")
    if language not in LANGUAGES:
        raise ValueError("The film is in English or in Chinese.")
    if variant == "standard":
        language = "en"  # the package unchanged narrates in English only
    aipoch.require(variant, language)
    cid = str(conversation["id"])
    with _lock:
        if any(j["state"] == "running" for j in list_for(cid)):
            raise ValueError("A film of this session is already being made.")
        frozen = source.freeze(conversation)
        if not any(r["kind"] in ("operation", "answer") for r in frozen["records"]):
            raise ValueError("This session has no work or answer to make a film of yet.")
        job = {"id": uuid.uuid4().hex[:12], "conversation_id": cid, "kind": kind, "variant": variant, "language": language, "voice": voice, "state": "running", "step": 1,
               "steps": len(STEPS), "label": "read", "started": time.time(), "elapsed": 0.0, "title": frozen["title"], "error": "", "seconds": 0.0, "player": False}
        _write(job)
        t = threading.Thread(target=_run, args=(job, conversation, infer), daemon=True)
        _threads[job["id"]] = t
        t.start()
    return job


def _step(job: dict[str, Any], n: int) -> None:
    if job["id"] in _cancel:
        raise Cancelled()
    job.update(step=n, label=STEPS[n - 1], elapsed=round(time.time() - job["started"], 1))
    _write(job)


def _run(job: dict[str, Any], conversation: dict[str, Any], infer: Any) -> None:
    """The film made by the research-film package: an HTML player (player.html) and its source archive (sources.zip)."""
    folder = _path(job["id"])
    try:
        _step(job, 1)
        aipoch.session_source(conversation, folder, job["kind"], job["language"])

        def phase(name: str, progress: dict[str, Any]) -> None:
            n = aipoch.PHASE_STEP.get(name)
            if n and n >= job["step"]:
                job.update(step=n, label=STEPS[n - 1], elapsed=round(time.time() - job["started"], 1))
                _write(job)

        result = aipoch.run(folder, infer, phase, lambda: job["id"] in _cancel, variant=job["variant"], language=job["language"], voice=job.get("voice") or "auto")
        for key, name in (("playerPath", "player.html"), ("sourcePath", "sources.zip")):
            src = Path(result.get(key) or "")
            if src.is_file() and src.resolve() != (folder / name).resolve():
                shutil.copyfile(src, folder / name)
        if not (folder / "player.html").exists():
            raise RuntimeError("The film package finished without a player.")
        aipoch.patch_player(folder / "player.html", job["language"], str(result.get("title") or job["title"]))
        job.update(state="done", step=5, label=STEPS[4], title=result.get("title") or job["title"], seconds=round(float(result.get("duration") or 0), 1), player=True, finished=time.time(),
                   elapsed=round(time.time() - job["started"], 1))
    except (Cancelled, InterruptedError):
        job.update(state="cancelled", finished=time.time())
    except Exception as e:  # noqa: BLE001 - the reason is shown to the person
        job.update(state="failed", error=str(e)[:400] or type(e).__name__, finished=time.time())
    finally:
        _cancel.discard(job["id"])
        shutil.rmtree(folder / "tmp", ignore_errors=True)
        _write(job)
