"""Research films made by the research-film package of Open-Science (AIPOCH, Apache-2.0; third_party/aipoch/package). It writes the script (an explanation with drawn animations, or an
operation replay played in a re-creation of the app's window), speaks it, and builds a standalone HTML player and a source archive. We give it the frozen session as it asks for it,
answer its model calls with our own model, and report its progress. The code that runs it is run.mjs (Node 22+).

Two variants run the same package: "standard" (unchanged, in its own look, English) and "adapted" (the package with this app's overlay: this app's window, name and strings, and
English or Chinese narration; see component.py and adapted/). Everything the package needs besides its code (its libraries and the narration voice) is the film component, which is
downloaded when the person asks for it (component.py).
"""

from __future__ import annotations

import json
import queue
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from biomni_ui.film import component, source

ROOT = Path(__file__).resolve().parent.parent.parent
RUNNER = Path(__file__).resolve().parent / "aipoch" / "run.mjs"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# the package's phases, as the five steps the person sees (1 read, 2 write the script, 3 speak, 4 draw and build, 5 put it together)
PHASE_STEP = {"preparing": 1, "writing": 2, "loading": 3, "voice": 3, "alignment": 3, "mixing": 3, "build": 4, "publishing": 4, "verifying": 4, "repairing": 4, "rendering": 5, "encoding": 5,
              "completed": 5}
RECORDED = "Recorded output; its claims have not been independently verified."


class NotInstalled(ValueError):
    """The film component is not (fully) installed: the page offers to download it."""


def node() -> str | None:
    return component.node_path()


def available(variant: str = "adapted") -> tuple[bool, str]:
    """Whether a film can be made, and if not, why."""
    st = component.status()
    if not st["supported"]:
        return False, f"The narration voice is not available for this computer ({component.target()})."
    if not st["parts"]["node"]:
        return False, f"Node.js {st['node_needed']} or newer is needed to make a film" + (f" (this computer has {st['node']})." if st["node"] else " and is not installed.")
    if not st["installed"]:
        return False, "The film component is not installed yet."
    return True, ""


def require(variant: str, language: str) -> None:
    ok, why = available(variant)
    if not ok:
        raise NotInstalled(why)


def session_source(conversation: dict[str, Any], directory: Path, kind: str, language: str = "en") -> dict[str, Any]:
    """The conversation as the package's frozen source (session.json): the messages, and for a replay the ordered evidence (requests, answers, the code that ran with its output,
    result files). Image results are copied into directory/files."""
    frozen = source.freeze(conversation)
    messages: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    clock = 1_700_000_000_000
    (directory / "files").mkdir(parents=True, exist_ok=True)
    for task in conversation.get("tasks") or []:
        tid = str(task.get("id") or len(messages))
        prompt = str(task.get("prompt") or "").strip()
        user_id = f"user-{tid}"
        agent_id = f"agent-{tid}"
        recs = [r for r in frozen["records"] if r["task"] == tid]
        answer = next((r["text"] for r in recs if r["kind"] == "answer"), "")
        art_ids = []
        for r in recs:
            if r["kind"] == "file" and r["file"]:
                art_ids.append(f"file-{tid}-{len(art_ids)}")
        if prompt:
            messages.append({"i": len(messages), "id": user_id, "role": "user", "md": prompt, "artifactIds": []})
            clock += 1000
            events.append({"id": f"message:{user_id}", "messageId": user_id, "kind": "human-input", "title": "User request", "text": prompt, "recordedAt": clock})
        n_exec = 0
        n_file = 0
        for r in recs:
            clock += 1000
            if r["kind"] == "operation" and (r["code"] or r["output"]):
                n_exec += 1
                events.append({"id": f"run:{tid}-{n_exec}", "messageId": agent_id, "kind": "execution", "title": r["title"] or "Code", "status": "completed",
                               "text": f"{r['language'] or 'python'}\n{r['code']}"[:4000], "recordedAt": clock,
                               "execution": {"code": r["code"], "output": r["output"], "language": r["language"] or "python"}})
            elif r["kind"] == "file" and r["file"]:
                aid = art_ids[n_file]
                n_file += 1
                f = r["file"]
                ev = {"id": f"result:{agent_id}:{aid}", "messageId": agent_id, "kind": "result", "title": f["name"], "text": f"{f['name']}\n{RECORDED}", "artifactId": aid, "recordedAt": clock}
                path = Path(f.get("path") or "")
                if path.is_file() and path.suffix.lower() in (".md", ".txt", ".csv", ".tsv"):
                    try:
                        ev["previewText"] = path.read_text(encoding="utf-8", errors="replace")[:1800]
                    except OSError:
                        pass
                if path.is_file() and f.get("image"):
                    try:
                        shutil.copyfile(path, directory / "files" / f"{aid}{path.suffix.lower()}")
                    except OSError:
                        pass
                events.append(ev)
        if answer:
            messages.append({"i": len(messages), "id": agent_id, "role": "agent", "md": answer, "artifactIds": art_ids})
            clock += 1000
            events.append({"id": f"message:{agent_id}", "messageId": agent_id, "kind": "agent-message", "title": "Agent response", "text": answer, "recordedAt": clock})
    data: dict[str, Any] = {
        "sessionTitle": frozen["title"], "project": str(conversation.get("project_id") or "project"), "messages": messages,
        "provenance": {"projectId": str(conversation.get("project_id") or "project"), "sessionId": str(conversation["id"]), "sourceRevision": 1, "sourceClaimsIndependentlyVerified": False,
                       "mode": "operation-replay" if kind == "replay" else "research-explanation"},
    }
    if kind == "replay":
        data["replay"] = {"schemaVersion": 1, "events": events, "omissions": []}
    (directory / "session.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def python_exe() -> str:
    return sys.executable


def run(directory: Path, infer: Callable[[str, str], str], on_phase: Callable[[str, dict[str, Any]], None], cancelled: Callable[[], bool], variant: str = "adapted", language: str = "en",
        voice: str = "auto") -> dict[str, Any]:
    """Runs the package on the staged job directory. `infer(system, user)` answers its model calls. Returns its result (playerPath, sourcePath, duration, title).
    Raises RuntimeError with the package's own message when it fails."""
    ok, why = available(variant)
    if not ok:
        raise RuntimeError(why)
    if variant == "adapted":
        component.build_variants()  # the adapted copy is made again when the overlay changed
    config = {"directory": str(directory), "package": str(component.variant_dir(variant)), "modelRoot": str(component.DIR / "models" / "aipoch-narration"), "revision": component.revision(),
              "language": language, "voice": voice, "python": python_exe(), "root": str(ROOT)}
    (directory / "config.json").write_text(json.dumps(config), encoding="utf-8")
    proc = subprocess.Popen([node(), str(RUNNER), str(directory / "config.json")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                            creationflags=NO_WINDOW, cwd=str(ROOT))
    lines: queue.Queue[str | None] = queue.Queue()
    errors: list[str] = []

    def pump(stream, sink):
        for line in stream:
            sink(line)
        sink(None)

    threading.Thread(target=pump, args=(proc.stdout, lambda l: lines.put(l)), daemon=True).start()
    threading.Thread(target=pump, args=(proc.stderr, lambda l: errors.append(l) if l else None), daemon=True).start()
    lock = threading.Lock()

    def send(message: dict[str, Any]) -> None:
        with lock:
            try:
                proc.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
                proc.stdin.flush()
            except OSError:
                pass

    def answer(message: dict[str, Any]) -> None:
        try:
            payload = message.get("payload")
            user = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
            send({"id": message["id"], "text": infer(str(message.get("system") or ""), user)})
        except Exception as e:  # noqa: BLE001 - the package decides what a failed call means
            send({"id": message["id"], "error": str(e)[:300] or type(e).__name__})

    result: dict[str, Any] | None = None
    failure = ""
    told_cancel = False
    try:
        while True:
            if cancelled() and not told_cancel:
                told_cancel = True
                send({"type": "cancel"})
                time.sleep(0.5)
                proc.terminate()
            try:
                line = lines.get(timeout=0.5)
            except queue.Empty:
                continue
            if line is None:
                break
            try:
                message = json.loads(line)
            except ValueError:
                continue
            kind = message.get("type")
            if kind == "infer":
                threading.Thread(target=answer, args=(message,), daemon=True).start()
            elif kind == "progress":
                on_phase(message["progress"].get("phase", ""), message["progress"])
            elif kind == "result":
                result = message["result"]
            elif kind == "error":
                failure = str(message.get("message") or "")
    finally:
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            try:
                if stream:
                    stream.close()
            except OSError:
                pass
    if cancelled():
        raise InterruptedError("cancelled")
    if result is None:
        raise RuntimeError(failure or ("".join(errors)[-300:].strip()) or "The film package stopped without a result.")
    return result


SHIM = "<script>window.__name=window.__name||function(f){return f};var __name=window.__name;</script>"


def patch_player(path: Path, language: str = "en", title: str = "") -> None:
    """Makes the package's player ready to be opened anywhere, and says in what language it is. The explanation player calls a helper (__name) that its bundler leaves to the page that hosts it
    (the desktop app defines it); a plain browser does not, and the player stays blank: the helper is defined at the top of the file. A Chinese film sets its language (the window's labels
    are translated by the player: adapted/i18n.js), and the page gets the film's title."""
    import html
    import re

    text = path.read_text(encoding="utf-8")
    if "window.__name=" in text[:6000]:
        return
    head = '<meta charset="utf-8">'
    at = text.find(head)
    at = at + len(head) if at >= 0 else 0
    inject = SHIM + ('<script>window.FILM_LANG="zh";</script>' if language == "zh" else "")
    text = text[:at] + inject + text[at:]
    if language == "zh":
        text = text.replace('<html lang="en">', '<html lang="zh-CN">', 1)
    if title:
        text = re.sub(r"<title>.*?</title>", lambda _m: f"<title>{html.escape(title)}</title>", text, count=1, flags=re.S)
    path.write_text(text, encoding="utf-8")
