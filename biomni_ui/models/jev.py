"""A client for TypeSafe's Jev: typed, probabilistic answers to questions about a text (https://docs.typesafe.ai).

POST {base}/v1/systemone with {"model", "state", "questions": {id: {"type": "noul" | "choice" | "score", "instructions", "criteria"}}}, a Bearer key,
and answers back as {"answers": {id: ...}}: a noul gives {"noul": p}, a choice {"choice", "confidence", "probabilities"}, a score {"score", ...}.

This module only talks to the service. It keeps a short circuit breaker (three failures in a row: no calls for a minute, so a service that is down
adds no waiting to any task) and a log of the decisions (ui_data/classification.jsonl: purpose, model version, latency, the answers' numbers,
the reason for a fallback; never the text that was classified), because the numbers move between runs and versions and the log is how to check them.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any, Callable

import httpx

from biomni_ui.core import classification

LOG = Path(__file__).resolve().parent.parent.parent / "ui_data" / "classification.jsonl"
TIMEOUT = 6.0  # seconds for one request: a classification is a quick judgment, and the rules are the fallback
FAILURES_TO_OPEN = 3
OPEN_SECONDS = 60
MAX_TEXT = 1500  # characters of the user's message that are sent


class JevError(RuntimeError):
    """The service did not give a usable answer."""


class JevUnavailable(JevError):
    """Network, timeout, rate limit, overload or server error: worth skipping for a while."""


class JevRejected(JevError):
    """The request or the key was refused (400, 401, 403, 422): retrying the same request will not help."""


_lock = threading.Lock()
_state: dict[str, Any] = {"failures": 0, "open_until": 0.0, "calls": 0, "ok": 0, "fallbacks": 0, "last_error": ""}
_client_factory: Callable[[], httpx.Client] | None = None  # tests put a client with a mock transport here


def noul(instructions: str) -> dict[str, Any]:
    return {"type": "noul", "instructions": instructions}


def choice(instructions: str, options: dict[str, str]) -> dict[str, Any]:
    return {"type": "choice", "instructions": instructions, "criteria": options}


def _client() -> httpx.Client:
    return _client_factory() if _client_factory else httpx.Client(timeout=httpx.Timeout(TIMEOUT, connect=3.0))


def available() -> bool:
    """True when a request may be sent now: the service is configured and its breaker is closed."""
    return classification.active() and time.time() >= _state["open_until"]


def _note(ok: bool, error: str = "") -> None:
    with _lock:
        _state["calls"] += 1
        if ok:
            _state["ok"] += 1
            _state["failures"] = 0
        else:
            _state["failures"] += 1
            _state["last_error"] = error[:200]
            if _state["failures"] >= FAILURES_TO_OPEN:
                _state["open_until"] = time.time() + OPEN_SECONDS


def note_fallback() -> None:
    with _lock:
        _state["fallbacks"] += 1


def stats() -> dict[str, Any]:
    """The counters. Tasks may run in other processes than the one that serves the settings page, so the numbers come from the shared log (the last 500 rows);
    the pause is this process's own breaker."""
    rows = recent(500)
    calls = [r for r in rows if "ok" in r]
    failed = [r for r in calls if not r["ok"]]
    with _lock:
        paused = max(0, int(_state["open_until"] - time.time()))
        if not rows:
            return {"calls": _state["calls"], "ok": _state["ok"], "fallbacks": _state["fallbacks"], "last_error": _state["last_error"], "paused_seconds": paused}
    return {"calls": len(calls), "ok": sum(1 for r in calls if r["ok"]), "fallbacks": sum(1 for r in rows if r.get("source") not in (None, "jev")),
            "last_error": str(failed[0].get("error") or "") if failed else "", "paused_seconds": paused}


def reset() -> None:
    """Closes the breaker and clears the counters (after the key or the address changed, and for tests)."""
    with _lock:
        _state.update({"failures": 0, "open_until": 0.0, "calls": 0, "ok": 0, "fallbacks": 0, "last_error": ""})


def classify(state: Any, questions: dict[str, dict[str, Any]], *, purpose: str = "") -> dict[str, dict[str, Any]]:
    """The service's answers for the questions about `state` (a text, or a JSON value). Raises JevUnavailable or JevRejected; the caller falls back to its rules."""
    if not classification.active():
        raise JevUnavailable("The classification service is not set up.")
    if time.time() < _state["open_until"]:
        raise JevUnavailable("The classification service is paused after repeated failures.")
    cfg = classification.config()
    body = {"model": cfg["model"], "state": state[:MAX_TEXT] if isinstance(state, str) else state, "questions": questions}
    headers = {"Authorization": f"Bearer {classification.api_key()}", "Content-Type": "application/json"}
    url = f"{cfg['base_url'].rstrip('/')}/v1/systemone"
    started = time.time()
    last: Exception | None = None
    for attempt in range(2):  # one more try after a rate limit or an overload; the second is quick, never a long wait
        try:
            with _client() as client:
                resp = client.post(url, json=body, headers=headers)
        except httpx.HTTPError as e:
            last = JevUnavailable(f"{type(e).__name__}")
            break
        if resp.status_code in (429, 529) and attempt == 0:
            try:
                wait = min(1.5, float(resp.headers.get("retry-after", "0.5")))
            except ValueError:
                wait = 0.5
            time.sleep(wait)
            continue
        if resp.status_code == 200:
            try:
                data = resp.json()
                answers = data["answers"]
                if not isinstance(answers, dict):
                    raise ValueError("answers is not an object")
            except (ValueError, KeyError, TypeError) as e:
                last = JevUnavailable(f"unreadable answer ({type(e).__name__})")
                break
            _note(True)
            _log(purpose, cfg, str(data.get("model") or cfg["model"]), started, ok=True, answers=answers)
            return answers
        if resp.status_code in (400, 401, 403, 413, 415, 422):
            last = JevRejected(f"HTTP {resp.status_code}")
        else:
            last = JevUnavailable(f"HTTP {resp.status_code}")
        break
    err = last or JevUnavailable("no answer")
    _note(False, str(err))
    _log(purpose, cfg, cfg["model"], started, ok=False, error=str(err))
    raise err


def _summary(answers: dict[str, Any]) -> dict[str, Any]:
    """The numbers of the answers, for the log: a noul's probability, a choice's pick and its top probability."""
    out: dict[str, Any] = {}
    for key, a in answers.items():
        if not isinstance(a, dict):
            continue
        if a.get("type") == "noul" and isinstance(a.get("noul"), (int, float)):
            out[key] = round(float(a["noul"]), 3)
        elif a.get("type") == "choice":
            probs = a.get("probabilities") if isinstance(a.get("probabilities"), dict) else {}
            top = max(probs.values()) if probs else a.get("confidence")
            out[key] = {"choice": a.get("choice"), "p": round(float(top), 3) if isinstance(top, (int, float)) else None}
    return out


def _log(purpose: str, cfg: dict[str, Any], model: str, started: float, *, ok: bool, answers: dict[str, Any] | None = None, error: str = "") -> None:
    row = {"ts": round(time.time(), 1), "purpose": purpose, "model": model, "ms": int((time.time() - started) * 1000), "ok": ok}
    if answers is not None:
        row["answers"] = _summary(answers)
    if error:
        row["error"] = error
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass  # the log is an extra


def mark_decision(purpose: str, decision: str, source: str) -> None:
    """Records which lane or selection was finally used and whether the service or the rules decided (source: "jev", "rules" or "rules-after-failure")."""
    row = {"ts": round(time.time(), 1), "purpose": purpose, "decision": decision, "source": source}
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass


def recent(limit: int = 30) -> list[dict[str, Any]]:
    """The latest rows of the log, newest first."""
    try:
        lines = LOG.read_text(encoding="utf-8").splitlines()[-limit * 2:]
    except OSError:
        return []
    rows = []
    for line in reversed(lines):
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
        if len(rows) >= limit:
            break
    return rows
