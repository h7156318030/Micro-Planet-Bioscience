"""The session, frozen into records for a film: what was asked, what was run and what came back, what was answered, and the files that were made.

A record is {"id", "position", "kind", "task", "title", "text", "code", "language", "output", "elapsed", "file"}. `position` is its place in the session (strictly increasing);
`id` is what the model refers to. Nothing here is summarised: the text of a record is the text of the session (cut to a length a screen can hold, and marked as cut).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

MAX_CODE = 1800  # characters of code kept on a record
MAX_OUTPUT = 1600
MAX_TEXT = 3000
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")


def _cut(text: str, limit: int) -> tuple[str, bool]:
    text = (text or "").replace("\r\n", "\n").strip("\n")
    return (text[:limit].rstrip() + "…", True) if len(text) > limit else (text, False)


def _title_of(code: str) -> str:
    """An operation is titled by the first comment line of its code, which is how the agent names its steps; else the first line."""
    for line in (code or "").splitlines():
        s = line.strip()
        if s.startswith("#"):
            return s.lstrip("# ").strip()[:90]
        if s:
            return s[:90]
    return ""


def language_of(text: str) -> str:
    """"zh" when the session is written mostly in Chinese, else "en"."""
    letters = [c for c in text or "" if c.isalpha()]
    if not letters:
        return "en"
    return "zh" if sum(1 for c in letters if "一" <= c <= "鿿") / len(letters) >= 0.25 else "en"


def freeze(conversation: dict[str, Any]) -> dict[str, Any]:
    """The conversation (Store.get_conversation) as {"title", "language", "records": [...], "omitted": n, "files": [...]}."""
    records: list[dict[str, Any]] = []
    files: list[dict[str, Any]] = []
    omitted = 0

    def add(kind: str, task: str, **fields: Any) -> dict[str, Any]:
        rec = {"id": f"r{len(records) + 1}", "position": len(records) + 1, "kind": kind, "task": task, "title": "", "text": "", "code": "", "language": "", "output": "",
               "elapsed": None, "file": None, "cut": False}
        rec.update(fields)
        records.append(rec)
        return rec

    for task in conversation.get("tasks") or []:
        tid = str(task.get("id") or "")
        prompt, was_cut = _cut(str(task.get("prompt") or ""), MAX_TEXT)
        if prompt:
            add("request", tid, title="Request", text=prompt, cut=was_cut)
        pending: dict[str, Any] | None = None
        for ev in task.get("events") or []:
            kind = ev.get("type")
            if kind == "code":
                code, c1 = _cut(str(ev.get("code") or ""), MAX_CODE)
                pending = add("operation", tid, title=_title_of(str(ev.get("code") or "")), code=code, language=str(ev.get("language") or "python"), cut=c1)
            elif kind == "observation":
                out, c2 = _cut(str(ev.get("text") or ""), MAX_OUTPUT)
                if pending is not None and not pending["output"] and pending["task"] == tid:
                    pending["output"], pending["elapsed"] = out, ev.get("elapsed")
                    pending["cut"] = pending["cut"] or c2
                    pending = None
                elif out:
                    add("operation", tid, title="Result", output=out, elapsed=ev.get("elapsed"), cut=c2)
                for a in ev.get("artifacts") or []:
                    path = str(a.get("path") or "")
                    if path and not any(f["path"] == path for f in files):
                        f = {"name": a.get("name") or Path(path).name, "path": path, "kind": a.get("kind") or "", "image": path.lower().endswith(IMAGE_EXTS)}
                        files.append(f)
                        add("file", tid, title=str(f["name"]), file=f)
            elif kind == "answer":
                text, c3 = _cut(str(ev.get("text") or ""), MAX_TEXT)
                if text:
                    add("answer", tid, title="Answer", text=text, cut=c3)
            elif kind in ("reasoning", "llm", "status", "tools", "plan", "done", "suggestions", "subagent", "tool"):
                omitted += 1  # kept out of the film: the model's own thinking and the bookkeeping are not what a viewer needs to see
    language = language_of(" ".join(r["text"] for r in records if r["kind"] in ("request", "answer"))[:2000])
    return {"title": str(conversation.get("title") or ""), "language": language, "records": records, "omitted": omitted, "files": files}
