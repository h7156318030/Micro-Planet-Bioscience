"""Deterministic result-file hand-over (no extra model round).

A task writes many files on the way (downloads, previews, scripts, earlier versions); only a few are what the person asked for. Instead of sending the
finished answer back to the model to ask "which files are the result?", the answer itself says it: a file the answer names (as a whole file name, not as a
fragment of another word) is a result, unless it sits in a working folder. The runner turns that into the same `deliver` event the model's own
`deliver_files` call makes, so the results panel and the Files page use one signal.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Iterable

# Folders a run keeps its working files in (kept in step with web/src/lib/artifact-role.ts). A file here is never a result, even when the answer names it.
WORKING_FOLDER = re.compile(
    r"(^|[\\/])(work|execution_trace|checkpoints?|\.ipynb_checkpoints|__pycache__|node_modules|\.cache|cache|tmp|temp|scratch|pubmed_search_ids|jobs|"
    r"intermediate|intermediates|raw|assets|sources|renders?|previews?|downloads)[\\/]",
    re.IGNORECASE,
)
PLAN_DOCUMENT = re.compile(r"^plan\.md$", re.IGNORECASE)


def mentioned(answer: str, name: str) -> bool:
    """Whether the answer names this file: the whole file name, delimited. `a.png` is not in `data.png`, `report.pdf` is not in `report.pdf.bak`."""
    if not name or not answer:
        return False
    pattern = r"(?:^|[^\w.\-])" + re.escape(name) + r"(?![\w\-])(?!\.\w)"
    return re.search(pattern, answer, re.IGNORECASE) is not None


def pick_results(answer: str, files: Iterable[dict[str, Any]]) -> list[str]:
    """The paths (in the order the files were made, each once) of the files the answer names, leaving out working folders and the plan."""
    out: list[str] = []
    for f in files:
        path = str(f.get("path") or "")
        name = str(f.get("name") or Path(path).name)
        if not path or path in out or PLAN_DOCUMENT.match(name) or WORKING_FOLDER.search(path):
            continue
        if mentioned(answer, name):
            out.append(path)
    return out
