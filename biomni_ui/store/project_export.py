"""One zip of a whole project: what it holds (settings, memory notes, plan), every session in the form of the session's audit export, and its uploaded files.

The zip is written to a temporary file session by session, so a project with hundreds of sessions does not have to fit in memory.
"""

from __future__ import annotations

import io
import json
import os
import re
import tempfile
import time
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from biomni_ui.store import audit_export

README = """# Project export

- project.json: the project, its settings, memory notes and plan, and the list of sessions in this zip.
- sessions/<number>_<title>/: one session each. transcript.md is the questions and answers; replay.html shows the steps; files/ holds the result files.
- project_files/: the files uploaded for the project.
- Anything that could not be exported is listed under "problems" in project.json.
"""


def safe_name(text: str, limit: int = 40) -> str:
    """A part of a file name: the characters a file system refuses are replaced."""
    return re.sub(r'[\\/:*?"<>|\x00-\x1f\s]+', "_", str(text or "")).strip("._")[:limit].rstrip("._") or "project"


def write(*, project: dict[str, Any], settings: dict[str, Any], notes: list[dict[str, Any]], plan: dict[str, Any], conversation_ids: list[str],
          load: Callable[[str], dict[str, Any] | None], roots: list[Path], uploads: list[Path]) -> str:
    """Writes the zip to a temporary file and returns its path (the caller removes it, see remove)."""
    handle, path = tempfile.mkstemp(prefix="biomni-project-", suffix=".zip")
    os.close(handle)
    sessions: list[dict[str, Any]] = []
    problems: list[str] = []
    try:
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as out:
            for number, cid in enumerate(conversation_ids, start=1):
                try:
                    conv = load(cid)
                    if conv is None:
                        continue
                    folder = f"sessions/{number:04d}_{safe_name(conv.get('title') or cid)}"
                    with zipfile.ZipFile(io.BytesIO(audit_export.build(conv, roots))) as one:
                        for name in one.namelist():
                            out.writestr(f"{folder}/{name}", one.read(name))
                    sessions.append({"id": cid, "title": conv.get("title"), "folder": folder, "tasks": len(conv.get("tasks") or [])})
                except Exception as e:  # one session that cannot be read does not lose the rest: it is named in project.json
                    problems.append(f"session {cid}: {type(e).__name__}: {str(e)[:200]}")
            seen: set[str] = set()
            for upload in uploads:
                name = f"project_files/{upload.name}"
                if name in seen:
                    name = f"project_files/{upload.parent.name}_{upload.name}"
                seen.add(name)
                try:
                    out.write(upload, name)
                except OSError as e:
                    problems.append(f"file {upload.name}: {type(e).__name__}")
            about = {"exported": time.strftime("%Y-%m-%dT%H:%M:%S"), "project": project, "settings": settings, "notes": notes, "plan": plan,
                     "sessions": sessions, "problems": problems}
            out.writestr("project.json", json.dumps(about, ensure_ascii=False, indent=2, default=str))
            out.writestr("README.md", README)
    except BaseException:
        remove(path)
        raise
    return path


def remove(path: str) -> None:
    try:
        os.unlink(path)
    except OSError:
        pass
