"""Task-history measurements for the app's own use (read-only). The definitions are those of the baseline script:
only done tasks are timed; duration ends at the done event; model rounds are llm events. See scripts/baseline_metrics.py.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

VISIBLE = {"reasoning", "code", "tool", "plan", "answer"}


def pct(values: list[float], p: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    return round(s[min(len(s) - 1, int(len(s) * p))], 2)


def quartiles(values: list[float]) -> dict[str, float | None]:
    return {"p10": pct(values, 0.1), "p50": pct(values, 0.5), "p90": pct(values, 0.9)}


def _events_by_task(con: sqlite3.Connection, task_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    wanted = set(task_ids)
    for task_id, body in con.execute("SELECT task_id, body FROM events ORDER BY task_id, seq"):
        if task_id not in wanted:
            continue
        try:
            event = json.loads(body)
        except ValueError:
            continue
        out.setdefault(task_id, []).append(event)
    return out


def summarize(con: sqlite3.Connection, since: float | None = None) -> dict[str, Any]:
    """Compute the baseline numbers from an open connection. `since` is an epoch time: only tasks created at or after it count."""
    if since is None:
        rows = con.execute("SELECT id, status, created FROM tasks").fetchall()
    else:
        rows = con.execute("SELECT id, status, created FROM tasks WHERE created >= ?", (since,)).fetchall()
    statuses: dict[str, int] = {}
    for _id, status, _created in rows:
        statuses[status] = statuses.get(status, 0) + 1
    total = len(rows)
    done_ids = [r[0] for r in rows if r[1] == "done"]
    events = _events_by_task(con, [r[0] for r in rows])

    durations: list[float] = []
    first_visible: list[float] = []
    rounds: list[int] = []
    calls: list[int] = []
    input_tokens: list[int] = []
    per_round_input: list[int] = []
    output_tokens: list[int] = []
    reasoning_tokens: list[int] = []
    cached: list[int] = []
    llm_share: list[float] = []
    code_steps: list[int] = []
    for task_id in done_ids:
        ev = [e for e in events.get(task_id, []) if isinstance(e.get("ts"), (int, float))]
        if not ev:
            continue
        start = min(e["ts"] for e in ev)
        done_ts = [e["ts"] for e in ev if e.get("type") == "done"]
        if not done_ts:
            continue
        end = min(done_ts)
        duration = end - start
        durations.append(duration)
        visible = [e["ts"] for e in ev if e.get("type") in VISIBLE and e["ts"] <= end]
        if visible:
            first_visible.append(min(visible) - start)
        llm = [e for e in ev if e.get("type") == "llm"]
        rounds.append(len(llm))
        calls.append(sum(int(e.get("calls") or 0) for e in llm))
        code_steps.append(sum(1 for e in ev if e.get("type") == "code"))
        input_tokens.append(sum(int(e.get("input_tokens") or 0) for e in llm))
        output_tokens.append(sum(int(e.get("output_tokens") or 0) for e in llm))
        reasoning_tokens.append(sum(int(e.get("reasoning_tokens") or 0) for e in llm))
        cached_here = [e.get("cached_tokens") for e in llm if e.get("cached_tokens") is not None]
        if cached_here:
            cached.append(sum(int(x) for x in cached_here))
        per_round_input += [int(e.get("input_tokens") or 0) for e in llm]
        if duration > 5:
            llm_share.append(sum(float(e.get("seconds") or 0) for e in llm) / duration)

    ratings = con.execute("SELECT score FROM task_ratings WHERE score IS NOT NULL").fetchall()
    low = sum(1 for (score,) in ratings if score <= 2)
    total_in = sum(input_tokens)
    total_out = sum(output_tokens)
    return {
        "tasks_total": total,
        "statuses": statuses,
        "failed_or_interrupted_share": round((statuses.get("error", 0) + statuses.get("interrupted", 0)) / total, 3) if total else None,
        "done_timed": len(durations),
        "duration_seconds": quartiles(durations),
        "first_visible_seconds": quartiles(first_visible),
        "model_rounds_per_task": quartiles(rounds),
        "function_calls_per_task": quartiles(calls),
        "code_steps_per_task": quartiles(code_steps),
        "input_tokens_per_task": quartiles(input_tokens),
        "output_tokens_per_task": quartiles(output_tokens),
        "reasoning_tokens_per_task": quartiles(reasoning_tokens),
        "input_tokens_per_round": quartiles(per_round_input),
        "input_share_of_all_tokens": round(total_in / (total_in + total_out), 3) if (total_in + total_out) else None,
        "cached_tokens_per_task": quartiles(cached) if cached else "not recorded",
        "model_time_share_of_task": quartiles(llm_share),
        "ratings": {"count": len(ratings), "low_1_or_2": low},
    }



def summarize_db(path: str | Path, since: float | None = None) -> dict[str, Any]:
    """Open the database read-only and summarize it."""
    con = sqlite3.connect(f"file:{Path(path).resolve().as_posix()}?mode=ro", uri=True)
    try:
        return summarize(con, since)
    finally:
        con.close()


def token_totals(con: sqlite3.Connection, since: float | None = None) -> dict[str, Any]:
    """Tokens of the model calls recorded for the tasks since `since` (all tasks when None). A call whose provider reported no
    counts adds nothing; tokens_known says whether any count was reported at all."""
    if since is None:
        rows = con.execute("SELECT id FROM tasks").fetchall()
    else:
        rows = con.execute("SELECT id FROM tasks WHERE created >= ?", (since,)).fetchall()
    ids = [r[0] for r in rows]
    events = _events_by_task(con, ids) if ids else {}
    totals: dict[str, Any] = {"tasks": len(ids), "model_calls": 0, "input_tokens": 0, "output_tokens": 0,
                              "reasoning_tokens": 0, "cached_tokens": 0}
    for task_id in ids:
        for e in events.get(task_id, []):
            if e.get("type") != "llm":
                continue
            totals["model_calls"] += 1
            for key in ("input_tokens", "output_tokens", "reasoning_tokens", "cached_tokens"):
                totals[key] += int(e.get(key) or 0)
    totals["cached_share"] = round(totals["cached_tokens"] / totals["input_tokens"], 3) if totals["input_tokens"] else None
    totals["tokens_known"] = totals["input_tokens"] + totals["output_tokens"] > 0
    return totals


def token_totals_db(path: str | Path, since: float | None = None) -> dict[str, Any]:
    con = sqlite3.connect(f"file:{Path(path).resolve().as_posix()}?mode=ro", uri=True)
    try:
        return token_totals(con, since)
    finally:
        con.close()
