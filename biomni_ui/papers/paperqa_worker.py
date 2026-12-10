"""PaperQA2 worker. It runs in the PaperQA2 virtual environment (ui_data/paperqa_venv), not in the app's own environment.

It reads one JSON request from stdin: the question, the papers (each with a file path, a citation and a document name), and the
model endpoint (an OpenAI-compatible base URL, a model name and a key). The key arrives on stdin, never on the command line.
It writes one JSON result to the file named in the request: the answer, the document names it drew on, and per-paper errors.

Nothing here is imported by the app itself, so the app runs without PaperQA2 installed.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path


async def _run(req: dict) -> dict:
    from paperqa import Docs, Settings

    llm = {
        "model_list": [
            {
                "model_name": "answer-llm",
                "litellm_params": {"model": f"openai/{req['model']}", "api_base": req["base_url"], "api_key": req["api_key"]},
            }
        ]
    }
    settings = Settings(
        llm="answer-llm",
        llm_config=llm,
        summary_llm="answer-llm",
        summary_llm_config=llm,
        embedding="sparse",  # local, no second key needed
        temperature=0.0,
        verbosity=0,
    )
    docs = Docs()
    errors: list[str] = []
    named: dict[str, str] = {}  # the name PaperQA2 gives a document -> the library's paper id (PaperQA2 names it its own way)
    for d in req["docs"]:
        try:
            name = await docs.aadd(Path(d["path"]), citation=d["citation"], settings=settings)
            if name:
                named[str(name)] = d["docname"]
        except Exception as e:  # one paper that cannot be read does not stop the others
            errors.append(f"{d['docname']}: {type(e).__name__}")
    if not docs.docs:
        return {"answer": "", "used": [], "errors": errors, "error": "None of the papers could be read."}
    answer = await docs.aquery(req["question"], settings=settings)
    used: list[str] = []
    for c in answer.contexts:
        pid = named.get(str(c.text.doc.docname))
        if pid and pid not in used:
            used.append(pid)
    names = dict(named)  # PaperQA2's own document name -> paper id, so the answer's citations can be replaced
    return {"answer": answer.answer or "", "used": used, "names": names, "errors": errors, "error": ""}


def main() -> int:
    req = json.loads(sys.stdin.read())
    out = Path(req["out"])
    try:
        result = asyncio.run(_run(req))
    except Exception as e:  # the app shows this reason; the key is never part of it
        result = {"answer": "", "used": [], "errors": [], "error": f"{type(e).__name__}: {str(e)[:300]}"}
    out.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
