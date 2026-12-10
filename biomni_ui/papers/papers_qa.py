"""PaperQA2 for the app: answer a question from the full text of the papers in the library, with citations to those papers.

PaperQA2 runs in its own virtual environment (ui_data/paperqa_venv), started as a separate process with paperqa_worker.py. The app
does not import it. It is offered to the agent only when the user has switched it on in the paper settings and an OpenAI-compatible
model endpoint is available. The model endpoint is the user's own: a base URL, a model name and a key set in the paper settings, or,
when those are empty, the endpoint already in the app's .env file (BIOMNI_CUSTOM_BASE_URL, BIOMNI_CUSTOM_API_KEY).

Only papers with a saved PDF or article text are read. Their text goes to that model endpoint, as the question's context, so the
settings say so and the user switches it on.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import Any, Callable

from biomni_ui.papers import papers

ROOT = Path(__file__).resolve().parent.parent.parent
VENV_DIR = ROOT / "ui_data" / "paperqa_venv"
PYTHON = VENV_DIR / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
WORKER = Path(__file__).resolve().parent / "paperqa_worker.py"
DEFAULT_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"  # the free model the app's own .env comment lists as tested
MAX_DOCS = 12  # papers read for one question: each one costs model calls
TIMEOUT_SECONDS = 420


def _env(name: str) -> str:
    """A value from the app's .env file (the same file the app reads at start)."""
    try:
        for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip() == name:
                return value.strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def endpoint() -> dict[str, str] | None:
    """The model endpoint for PaperQA2, or None when there is none."""
    cfg = papers.load_config()["paperqa"]
    base = (cfg.get("base_url") or _env("BIOMNI_CUSTOM_BASE_URL")).rstrip("/")
    key = cfg.get("api_key") or _env("BIOMNI_CUSTOM_API_KEY")
    model = cfg.get("model") or (_env("BIOMNI_LLM") if _env("BIOMNI_LLM") not in ("", "default") else "") or DEFAULT_MODEL
    if not (base and key and model):
        return None
    return {"base_url": base, "api_key": key, "model": model}


def installed() -> bool:
    return PYTHON.is_file() and WORKER.is_file()


def available() -> bool:
    """True when the user has switched PaperQA2 on, it is installed, and a model endpoint exists. The agent is offered ask_papers only then."""
    return bool(papers.load_config()["paperqa"].get("enabled")) and installed() and endpoint() is not None


def citation_of(p: dict[str, Any]) -> str:
    who = papers.authors_of(p.get("authors", ""))
    names = ", ".join(who[:3]) + (" et al." if len(who) > 3 else "")
    journal = f". {p['journal']}" if p.get("journal") else ""
    doi = f" doi:{p['doi']}" if p.get("doi") else ""
    return f"{names or 'Unknown authors'} ({p.get('year') or 'n.d.'}). {p.get('title') or p.get('url')}{journal}.{doi}".strip()


def documents_for(level: str | None, ref_id: str | None) -> tuple[list[dict[str, Any]], list[str]]:
    """The readable items of the knowledge base in the scope (saved papers with text or a PDF, and files of a readable kind), as PaperQA2
    documents, and the titles of the readable ones beyond the limit. The item id is the document name."""
    from biomni_ui.store import kb

    readable = kb.documents(level, ref_id, limit=500)
    docs = [{"path": d["path"], "citation": d["citation"], "docname": d["item_id"], "paper_id": d["item_id"], "title": d["title"]}
            for d in readable[:MAX_DOCS]]
    readable_ids = {d["item_id"] for d in readable}
    # saved papers in the scope with no text or PDF yet are named too, so the answer can say why they were not read
    no_text = [i["title"] for i in kb.items(kind="paper", level=level, ref_id=ref_id, limit=500)["items"] if i["id"] not in readable_ids]
    skipped = [d["title"] for d in readable[MAX_DOCS:]] + no_text
    return docs, skipped


_CITE = re.compile(r"\(\s*([A-Za-z0-9_\-]+)\s+(?:chunk|pages?|p\.)[^)]*\)")


def _numbered(answer: str, sources: list[dict[str, Any]], names: dict[str, str]) -> str:
    """PaperQA2 cites by its own document names, e.g. (wei2023invivocrispr chunk 1). Each becomes [n], the paper's place in the sources list."""
    order = {src["paper_id"]: i + 1 for i, src in enumerate(sources)}

    def repl(m: re.Match) -> str:
        pid = names.get(m.group(1))
        return f"[{order[pid]}]" if pid in order else m.group(0)

    return _CITE.sub(repl, answer)


def ask(question: str, level: str | None, ref_id: str | None, runner: Callable[..., Any] | None = None) -> dict[str, Any]:
    """Answer one question from the papers of a scope. Returns {answer, sources, errors, error, skipped}."""
    if not installed():
        return {"error": "PaperQA2 is not installed. Install it into ui_data/paperqa_venv first (see the survey document)."}
    ep = endpoint()
    if ep is None:
        return {"error": "PaperQA2 has no model endpoint. Set the base URL, model and key in the paper settings."}
    docs, skipped = documents_for(level, ref_id)
    if not docs:
        return {"error": "None of the papers in this scope has full text or a PDF yet. Find full text for them first.", "skipped": skipped}
    fd, out_name = tempfile.mkstemp(prefix="paperqa_", suffix=".json")
    os.close(fd)
    request = {"question": question.strip()[:2000], "docs": [{k: d[k] for k in ("path", "citation", "docname")} for d in docs],
               "base_url": ep["base_url"], "api_key": ep["api_key"], "model": ep["model"], "out": out_name}
    run = runner or subprocess.run
    try:
        proc = run(
            [str(PYTHON), str(WORKER)],
            input=json.dumps(request, ensure_ascii=False),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=TIMEOUT_SECONDS,
            env={**os.environ, "PYTHONUTF8": "1"},
        )
    except subprocess.TimeoutExpired:
        Path(out_name).unlink(missing_ok=True)  # an empty paperqa_*.json was left in the temp folder each time
        return {"error": f"PaperQA2 did not finish within {TIMEOUT_SECONDS // 60} minutes.", "skipped": skipped}
    except OSError as e:
        Path(out_name).unlink(missing_ok=True)
        return {"error": f"PaperQA2 could not start: {type(e).__name__}", "skipped": skipped}
    try:
        result = json.loads(Path(out_name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        lines = (proc.stderr or "").strip().splitlines()
        result = {"error": ("PaperQA2 returned no answer. " + (lines[-1][:200] if lines else "")).strip()}
    finally:
        Path(out_name).unlink(missing_ok=True)
    titles = {d["docname"]: d["title"] for d in docs}
    sources = [{"paper_id": name, "title": titles.get(name, name)} for name in result.get("used", []) if name in titles]
    answer = _numbered(result.get("answer") or "", sources, result.get("names") or {})
    return {
        "answer": answer.strip(),
        "sources": sources,
        "errors": result.get("errors", []),
        "error": result.get("error", ""),
        "skipped": skipped,
        "read": len(docs),
    }


def agent_text(question: str, scope: str = "auto") -> str:
    """ask_papers for the agent: the answer, its sources, and what could not be read."""
    conv, proj = papers.context()
    if scope == "conversation" or (scope == "auto" and conv):
        level, ref = ("conversation", conv) if conv else (None, None)
        if not conv:
            return "There is no conversation here; use scope all for the whole library."
    elif scope == "project" or (scope == "auto" and proj):
        level, ref = ("project", proj) if proj else (None, None)
        if not proj:
            return "There is no project here; use scope all for the whole library."
    else:
        level, ref = None, None
    result = ask(question, level, ref)
    if result.get("error"):
        note = f" {len(result['skipped'])} paper(s) in this scope have no text yet." if result.get("skipped") else ""
        return f"Not answered: {result['error']}{note}"
    lines = [result["answer"] or "(no answer)"]
    if result["sources"]:
        lines.append("\nPapers the answer drew on:")
        lines += [f"- {s['title']}" for s in result["sources"]]
    if result["skipped"]:
        lines.append(f"\nNot read ({len(result['skipped'])}): no full text or PDF saved yet.")
    if result["errors"]:
        lines.append(f"\nCould not read ({len(result['errors'])}): " + "; ".join(result["errors"])[:300])
    return "\n".join(lines)
