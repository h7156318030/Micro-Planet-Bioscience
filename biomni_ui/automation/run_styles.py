"""Goal mode and loop mode: two ways to keep a conversation working after its first task, which are not the same thing.

Goal mode ends when the goal is reached. The person states what must be true at the end; when a task finishes, the helper model judges the answer against the goal
and, when something is still missing, a follow-up task in the same conversation does what is left. It stops when the goal is met, after the round cap, on an error,
or when the person stops it. The question each time is "is it done yet?", and the next task starts at once.

Loop mode ends on a count (or when stopped). The same instruction is run again every N minutes in the same conversation, whatever the last run found: watching a source,
checking a result that changes, a daily summary. The question each time is "what is it now?", and the next task waits for the clock.

Both keep their state in a small file (a restart does not forget them) and both only ever start a task in the conversation they belong to, in automatic mode, when no
task of that conversation is running.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any, Callable

from biomni_ui.store import notes

ROOT = Path(__file__).resolve().parent.parent.parent
MAX_ROUNDS = 12  # the most follow-up rounds a goal may run
MAX_RUNS = 200  # the most runs a loop may have
MIN_MINUTES = 1
MAX_MINUTES = 7 * 24 * 60
TICK = 15.0  # seconds between looks at the loops

_lock = threading.RLock()
# Set by the server: START(prompt, conversation_id) starts a task (raises on "busy"), JUDGE(goal, answer) -> {"met": bool, "missing": str}, RUNNING(conversation_id) -> bool.
START: Callable[[str, str], Any] | None = None
JUDGE: Callable[[str, str], dict[str, Any]] | None = None
RUNNING: Callable[[str], bool] | None = None
BUSY_WAIT = 3.0  # seconds between tries while the conversation is still finishing its last task
BUSY_TRIES = 40


def _path() -> Path:
    return Path(notes.STORE).parent / "run_styles.json"


def _load() -> dict[str, Any]:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    return {"goals": dict(data.get("goals") or {}), "loops": dict(data.get("loops") or {})}


def _save(data: dict[str, Any]) -> None:
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def state(conversation_id: str) -> dict[str, Any]:
    """What this conversation has: {"goal": record or None, "loop": record or None}."""
    with _lock:
        data = _load()
    return {"goal": data["goals"].get(conversation_id), "loop": data["loops"].get(conversation_id)}


def set_goal(conversation_id: str, goal: str, max_rounds: int = 5) -> dict[str, Any]:
    goal = " ".join((goal or "").split())[:2000]
    if not goal:
        raise ValueError("State the goal.")
    rounds = max(1, min(int(max_rounds or 5), MAX_ROUNDS))
    rec = {"goal": goal, "max_rounds": rounds, "round": 1, "status": "active", "note": "", "updated": time.time()}
    with _lock:
        data = _load()
        data["goals"][conversation_id] = rec
        _save(data)
    return rec


def set_loop(conversation_id: str, prompt: str, minutes: int, max_runs: int = 10, first_ran: bool = True) -> dict[str, Any]:
    prompt = (prompt or "").strip()[:20000]
    if not prompt:
        raise ValueError("Say what to repeat.")
    mins = int(minutes or 0)
    if not MIN_MINUTES <= mins <= MAX_MINUTES:
        raise ValueError(f"The interval is {MIN_MINUTES} to {MAX_MINUTES} minutes.")
    runs_cap = max(1, min(int(max_runs or 10), MAX_RUNS))
    now = time.time()
    rec = {"prompt": prompt, "minutes": mins, "max_runs": runs_cap, "runs": 1 if first_ran else 0, "next_run": now + mins * 60 if first_ran else now,
           "status": "active" if (not first_ran or runs_cap > 1) else "done", "last": "", "updated": now}
    with _lock:
        data = _load()
        data["loops"][conversation_id] = rec
        _save(data)
    return rec


def stop(conversation_id: str, kind: str) -> bool:
    """Stop a goal or a loop that is active. False when there was none."""
    key = {"goal": "goals", "loop": "loops"}.get(kind)
    if key is None:
        raise ValueError("kind is goal or loop")
    with _lock:
        data = _load()
        rec = data[key].get(conversation_id)
        if not rec or rec.get("status") != "active":
            return False
        rec["status"] = "stopped"
        rec["updated"] = time.time()
        _save(data)
    return True


def _update(conversation_id: str, key: str, **patch: Any) -> None:
    with _lock:
        data = _load()
        rec = data[key].get(conversation_id)
        if rec is None:
            return
        rec.update(patch)
        rec["updated"] = time.time()
        _save(data)


def _start_when_free(conversation_id: str, prompt: str) -> bool:
    """Start a task in the conversation, waiting while its last task is still finishing. False when it could not be started."""
    if START is None:
        return False
    for _ in range(BUSY_TRIES):
        if RUNNING is not None and RUNNING(conversation_id):
            time.sleep(BUSY_WAIT)
            continue
        try:
            START(prompt, conversation_id)
            return True
        except RuntimeError:  # busy: another task holds the one slot
            time.sleep(BUSY_WAIT)
    return False


def follow_up_prompt(goal: str, missing: str) -> str:
    left = f"What is still missing: {missing}\n" if missing else ""
    return (f"Goal: {goal}\n{left}Carry on until the goal is met: do only what is still missing, and when it is all done say so and give the final result. "
            "If something cannot be done, say exactly what and why instead of repeating it.")


def _answer_of(task_id: str) -> str:
    import sqlite3

    store_path = Path(notes.STORE)
    db_path = store_path if store_path != Path(notes.DEFAULT_STORE) else (ROOT / "ui_data" / "biomni_ui.db")
    if not db_path.exists():
        return ""
    db = sqlite3.connect(str(db_path))
    db.row_factory = sqlite3.Row
    try:
        row = db.execute("SELECT body FROM events WHERE task_id=? AND body LIKE '%\"type\": \"answer\"%' ORDER BY seq DESC LIMIT 1", (task_id,)).fetchone()
        return str(json.loads(row["body"]).get("text", "")) if row else ""
    except (ValueError, sqlite3.Error):
        return ""
    finally:
        db.close()


def _judge_and_continue(conversation_id: str, task_id: str) -> None:
    with _lock:
        rec = _load()["goals"].get(conversation_id)
    if not rec or rec.get("status") != "active":
        return
    answer = _answer_of(task_id)
    try:
        verdict = JUDGE(rec["goal"], answer) if JUDGE is not None else {}
    except Exception as e:  # noqa: BLE001 - no verdict: stop rather than loop blind
        _update(conversation_id, "goals", status="failed", note=f"Could not judge the result: {str(e)[:160]}")
        return
    if not verdict:
        _update(conversation_id, "goals", status="failed", note="No model was available to judge the result.")
        return
    if verdict.get("met"):
        _update(conversation_id, "goals", status="met", note=str(verdict.get("reason") or "")[:300])
        return
    if int(rec.get("round", 1)) >= int(rec.get("max_rounds", 1)):
        _update(conversation_id, "goals", status="exhausted", note=str(verdict.get("missing") or "")[:300])
        return
    with _lock:  # the person may have stopped it while the judge was working
        cur = _load()["goals"].get(conversation_id)
    if not cur or cur.get("status") != "active":
        return
    missing = str(verdict.get("missing") or "")[:600]
    _update(conversation_id, "goals", round=int(rec.get("round", 1)) + 1, note=missing)
    if not _start_when_free(conversation_id, follow_up_prompt(rec["goal"], missing)):
        _update(conversation_id, "goals", status="failed", note="The next round could not be started.")


def task_finished(task_id: str, status: str) -> None:
    """The status hook: a task of a conversation with an active goal ended. Done: the goal is judged on its own thread. Error or stopped: the goal stops there."""
    if status not in ("done", "error", "cancelled"):
        return
    db = notes._connect()
    try:
        row = db.execute("SELECT conversation_id FROM tasks WHERE id = ?", (task_id,)).fetchone()
    finally:
        db.close()
    conversation_id = row["conversation_id"] if row else ""
    if not conversation_id:
        return
    with _lock:
        rec = _load()["goals"].get(conversation_id)
    if not rec or rec.get("status") != "active":
        return
    if status != "done":
        _update(conversation_id, "goals", status="stopped", note="The task " + ("failed." if status == "error" else "was stopped."))
        return
    threading.Thread(target=_judge_and_continue, args=(conversation_id, task_id), name=f"goal-{conversation_id}", daemon=True).start()


def tick(now: float | None = None) -> int:
    """Run every loop that is due and whose conversation is free. Returns how many runs were started."""
    now = time.time() if now is None else now
    started = 0
    with _lock:
        due = [(c, dict(r)) for c, r in _load()["loops"].items() if r.get("status") == "active" and float(r.get("next_run", 0)) <= now]
    for conversation_id, rec in due:
        if RUNNING is not None and RUNNING(conversation_id):
            continue  # the last run is still going: wait, do not stack
        if START is None:
            break
        try:
            START(f"{rec['prompt']}\n\n(Run {int(rec['runs']) + 1} of a loop that repeats every {rec['minutes']} min; the earlier runs are in this conversation.)", conversation_id)
        except RuntimeError:
            continue  # busy: try again at the next look
        except Exception as e:  # noqa: BLE001 - a loop that cannot start stops with its reason
            _update(conversation_id, "loops", status="stopped", last=f"Could not start: {str(e)[:160]}")
            continue
        runs = int(rec["runs"]) + 1
        _update(conversation_id, "loops", runs=runs, next_run=now + int(rec["minutes"]) * 60, status="done" if runs >= int(rec["max_runs"]) else "active", last="")
        started += 1
    return started


def loop(stop_event: threading.Event) -> None:
    while not stop_event.wait(TICK):
        try:
            tick()
        except Exception:  # noqa: BLE001 - the clock keeps going
            continue


def start(stop_event: threading.Event) -> None:
    threading.Thread(target=loop, args=(stop_event,), name="run-styles", daemon=True).start()
