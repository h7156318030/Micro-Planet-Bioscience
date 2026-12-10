"""The step executor (new architecture, execution layer): a list of browser, Office or computer steps run in order WITHOUT asking the model between them.

The model writes the steps once; this runs them, checks each one, and comes back to the model only when it is done or when something did not
happen. Every step passes the same permission gate as a step called alone, so a list of steps is no way round a question to the researcher.

Each run is journaled in the task folder (execution_trace/runs/<id>.json), written after every step:
- pause: a stopped task leaves the run "paused" with the finished steps kept;
- resume: `resume` continues a run from its first step that is not done (the remaining steps can be replaced, to fix what failed);
- replay: `replay` runs the steps of an earlier run again from the start, with new `values` for its {{name}} placeholders, so a task done
  once can be done again without the model planning it.

It runs inside the app's own process: the browser and the Office programs are held there.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from biomni_ui.tools import outcome

MAX_STEPS = 30
STEP_TEXT = 300  # characters of a finished step's reply shown in the report
LAST_TEXT = 6000  # the last or failed step's reply, in full up to this: it is what the model judges
STORED_TEXT = 8000
_PLACEHOLDER = re.compile(r"\{\{\s*([A-Za-z0-9_一-鿿]+)\s*\}\}")
_ID = re.compile(r"^[a-f0-9]{8}$")
DONE, FAILED, REFUSED, PENDING = "done", "failed", "refused", "pending"

SPEC: dict[str, Any] = {
    "type": "function", "name": "run_steps",
    "description": ("Run several browser, Office or computer steps in order in ONE call, without thinking between them: use it when you already know every step and its arguments "
                    "(open a page, fill it by label with browser_form, wait for the confirmation, read it; or write a document, then save it). Each step is {tool, args, expect?}: "
                    "`expect` is text the step's reply must contain to count as done. The run stops at the first step that fails, is refused or misses its expected text, and says which; "
                    "fix it and call again with resume=<run id> and the remaining steps. Steps that depend on a ref number you have not read yet do not belong here. "
                    "To repeat an earlier run, give replay=<run id> and `values` for its {{name}} placeholders."),
    "parameters": {"type": "object", "properties": {
        "title": {"type": "string", "description": "A short human title of this step, in the user's language."},
        "steps": {"type": "array", "description": "The steps in order.", "items": {"type": "object", "properties": {
            "tool": {"type": "string"}, "args": {"type": "object"}, "expect": {"type": "string"}}, "required": ["tool", "args"]}},
        "values": {"type": "object", "description": "Values for {{name}} placeholders in the steps' arguments and expected texts."},
        "resume": {"type": "string", "description": "The id of a run to continue."},
        "replay": {"type": "string", "description": "The id of a run to do again from the start."},
    }, "required": ["title"], "additionalProperties": False},
}


class Problem(Exception):
    """The run cannot start as asked; the message says why. Nothing was run."""


def folder(cwd: Path) -> Path:
    return Path(cwd) / "execution_trace" / "runs"


def load(cwd: Path, run_id: str) -> dict[str, Any]:
    if not _ID.match(run_id or ""):
        raise Problem(f"There is no run “{run_id}” in this task folder.")
    try:
        return json.loads((folder(cwd) / f"{run_id}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Problem(f"There is no run “{run_id}” in this task folder.") from None


def save(cwd: Path, run: dict[str, Any]) -> None:
    where = folder(cwd)
    where.mkdir(parents=True, exist_ok=True)
    tmp = where / f"{run['id']}.tmp"
    tmp.write_text(json.dumps(run, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(where / f"{run['id']}.json")


def fill(value: Any, values: dict[str, Any], missing: set[str]) -> Any:
    """The value with its {{name}} placeholders replaced. Names with no value are collected in `missing`."""
    if isinstance(value, str):
        def one(m: re.Match) -> str:
            if m.group(1) in values:
                return str(values[m.group(1)])
            missing.add(m.group(1))
            return m.group(0)

        return _PLACEHOLDER.sub(one, value)
    if isinstance(value, list):
        return [fill(v, values, missing) for v in value]
    if isinstance(value, dict):
        return {k: fill(v, values, missing) for k, v in value.items()}
    return value


def _steps(raw: Any, allowed: set[str]) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or not raw:
        raise Problem("Give steps: a list of {tool, args, expect?}.")
    if len(raw) > MAX_STEPS:
        raise Problem(f"At most {MAX_STEPS} steps in one run.")
    out = []
    for n, item in enumerate(raw, 1):
        if not isinstance(item, dict) or not isinstance(item.get("args", {}), dict):
            raise Problem(f"Step {n} must be an object with tool and args.")
        tool = str(item.get("tool") or "")
        if tool not in allowed:
            raise Problem(f"Step {n} ({tool or 'no tool'}) cannot be run here. A run takes the browser, Office and computer tools that are switched on.")
        out.append({"tool": tool, "args": item.get("args") or {}, "expect": str(item.get("expect") or ""), "status": PENDING, "result": "", "seconds": 0})
    return out


def prepare(cwd: Path, args: dict[str, Any], allowed: set[str]) -> dict[str, Any]:
    """The run to execute (new, resumed or replayed), checked completely before anything is done."""
    values = args.get("values") if isinstance(args.get("values"), dict) else {}
    resume, replay = str(args.get("resume") or "").strip(), str(args.get("replay") or "").strip()
    if resume and replay:
        raise Problem("Give resume or replay, not both.")
    if resume:
        run = load(cwd, resume)
        kept = [s for s in run["steps"] if s["status"] == DONE]
        rest = _steps(args["steps"], allowed) if args.get("steps") else _steps([s for s in run["steps"] if s["status"] != DONE], allowed) if len(kept) < len(run["steps"]) else []
        if not rest:
            raise Problem(f"Every step of run {resume} is done already.")
        run["steps"] = kept + rest
        run["values"] = {**run.get("values", {}), **values}
    elif replay:
        earlier = load(cwd, replay)
        run = {"id": uuid.uuid4().hex[:8], "title": str(args.get("title") or earlier.get("title") or ""), "created": time.time(), "replay_of": replay,
               "steps": _steps(earlier["steps"], allowed), "values": values}
    else:
        run = {"id": uuid.uuid4().hex[:8], "title": str(args.get("title") or ""), "created": time.time(), "steps": _steps(args.get("steps"), allowed), "values": values}
    missing: set[str] = set()
    for s in run["steps"]:
        if s["status"] != DONE:
            fill(s["args"], run["values"], missing)
            fill(s["expect"], run["values"], missing)
    if missing:
        raise Problem("Give values for: " + ", ".join(sorted(missing)) + ".")
    return run


def execute(cwd: Path, args: dict[str, Any], *, allowed: set[str], gate: Callable[[str, dict[str, Any], int], str | None], call: Callable[[str, dict[str, Any]], str],
            cancel: Callable[[], bool], progress: Callable[[str], None] | None = None) -> str:
    """Run the steps and return the report the model reads. `gate` returns None when a step may run, else the refusal; `call` runs one step."""
    try:
        run = prepare(cwd, args, allowed)
    except Problem as e:
        return outcome.Failed(f"Refused: {e} Nothing was run.")
    total = len(run["steps"])
    run["status"] = "running"
    save(cwd, run)
    stopped, shown = "", ""
    for n, step in enumerate(run["steps"], 1):
        if step["status"] == DONE:
            continue
        if cancel():
            run["status"], stopped = "paused", f"Paused before step {n} of {total}."
            break
        real = fill(step["args"], run["values"], set())
        expect = fill(step["expect"], run["values"], set())
        if progress:
            progress(f"Step {n} of {total}: {step['tool']}")
        started = time.time()
        refused = gate(step["tool"], real, n)
        if refused is not None:
            step.update(status=REFUSED, result=refused[:STORED_TEXT])
        else:
            try:
                reply = call(step["tool"], real)
            except Exception as e:  # a tool that raises is a failed step, not a failed task
                reply = outcome.Failed(f"{step['tool']} failed: {type(e).__name__}: {str(e)[:200]}. The step may or may not have taken effect.")
            bad = outcome.failed(reply)
            if not bad and expect and expect not in reply:
                bad = True
                reply = f"{reply}\nThe expected text “{expect}” is not in this reply."
            step.update(status=FAILED if bad else DONE, result=str(reply)[:STORED_TEXT])
        step["seconds"] = round(time.time() - started, 1)
        save(cwd, run)
        if step["status"] != DONE:
            run["status"] = "stopped"
            stopped = f"Stopped at step {n} of {total} ({step['tool']}): " + ("it was refused." if step["status"] == REFUSED else "it did not succeed.")
            shown = step["result"]
            break
    else:
        run["status"] = "finished"
    save(cwd, run)
    done = sum(1 for s in run["steps"] if s["status"] == DONE)
    lines = [f"Run {run['id']}: {done} of {total} steps done."]
    for n, s in enumerate(run["steps"], 1):
        first = (s["result"].strip().splitlines() or [""])[0][:STEP_TEXT]
        lines.append(f"{n}. {s['tool']}: {s['status']}" + (f" ({s['seconds']} s) {first}" if s["status"] != PENDING else ""))
    if stopped:
        lines.append(stopped)
        if shown:
            lines.append("Its reply:\n" + shown[:LAST_TEXT])
        lines.append(f"Check what is on screen if the step may have partly happened. Then call run_steps with resume=\"{run['id']}\" (and new steps for what remains, if they must change), or go on step by step.")
        return outcome.Failed("\n".join(lines))
    last = next((s["result"] for s in reversed(run["steps"]) if s["status"] == DONE), "")
    lines.append("The last step's reply:\n" + last[:LAST_TEXT])
    return "\n".join(lines)


def listing(cwd: Path, limit: int = 30) -> list[dict[str, Any]]:
    """The runs of a task folder, newest first: id, title, state and how far each got."""
    rows = []
    for path in folder(cwd).glob("*.json"):
        try:
            run = json.loads(path.read_text(encoding="utf-8"))
            rows.append({"id": run["id"], "title": run.get("title", ""), "created": run.get("created", 0), "status": run.get("status", ""),
                         "done": sum(1 for s in run["steps"] if s["status"] == DONE), "total": len(run["steps"])})
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return sorted(rows, key=lambda r: r["created"], reverse=True)[:limit]
