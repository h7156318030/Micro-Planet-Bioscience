"""P1-1: the fixed regression set. Two parts, both read-only on saved runs (nothing here starts a model call).

1. Question set: the 34 evalbench questions (evalbench_questions.json) plus the five large v4 tasks (regression_v4_tasks.json, the
   acceptance criteria of docs/PLATFORM_COMPARISON_V4_2026-11-15.md). `check_v4_deliverables` opens the files a v4 run made and
   judges each against its criteria with the delivery check, so the L3 defect (a Word report with headings and no text) is caught.
2. Comparison: `compare(before, after)` sets two evalbench runs side by side. A drop in facts, tool hits or sources, or a rise in
   unsupported identifiers, ungrounded numbers or errors beyond the tolerance, is listed as a regression.

Usage:  python -m biomni_ui.tools.regression compare <before.json> <after.json>
        python -m biomni_ui.tools.regression v4 <folder-with-the-run's-files> <L1|L2|L3|L4|L5>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

V4_TASKS = Path(__file__).resolve().parent / "regression_v4_tasks.json"

# metric -> (True when a higher value is better, tolerance before a change counts). Times are not judged: they depend on the machine.
METRICS: dict[str, tuple[bool, float]] = {
    "finished": (True, 0),
    "with_errors": (False, 0),
    "facts_rate": (True, 0.02),
    "tool_hit_rate": (True, 0.03),
    "source_rate": (True, 0.0),
    "unsupported_ids_total": (False, 0),
    "ungrounded_total": (False, 2),
}


def load_v4() -> list[dict[str, Any]]:
    return json.loads(V4_TASKS.read_text(encoding="utf-8"))["tasks"]


def _rows(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {r["id"]: r for r in data.get("rows", [])}


def compare(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """{"metrics": [...], "questions": [...], "regressions": [...]} for two saved evalbench runs (the parsed JSON files)."""
    b, a = before.get("summary") or {}, after.get("summary") or {}
    metrics, regressions = [], []
    for name, (higher_better, tolerance) in METRICS.items():
        if b.get(name) is None or a.get(name) is None:
            continue
        delta = round(a[name] - b[name], 3)
        worse = (-delta if higher_better else delta) > tolerance
        better = (delta if higher_better else -delta) > tolerance
        metrics.append({"metric": name, "before": b[name], "after": a[name], "delta": delta, "verdict": "worse" if worse else "better" if better else "same"})
        if worse:
            regressions.append(f"{name}: {b[name]} -> {a[name]}")
    brows, arows = _rows(before), _rows(after)
    questions = []
    for qid in sorted(set(brows) & set(arows)):
        x, y = brows[qid], arows[qid]
        notes = []
        if (y.get("facts_rate") or 0) < (x.get("facts_rate") or 0):
            notes.append(f"facts {x.get('facts_ok')}/{x.get('facts_total')} -> {y.get('facts_ok')}/{y.get('facts_total')}")
        if x.get("tool_hit") and y.get("tool_hit") is False:
            notes.append("expected tool no longer used")
        if x.get("source_ok") and y.get("source_ok") is False:
            notes.append("source no longer cited")
        if y.get("unsupported_ids", 0) > x.get("unsupported_ids", 0):
            notes.append(f"unsupported identifiers {x.get('unsupported_ids')} -> {y.get('unsupported_ids')}")
        if x.get("status") == "done" and y.get("status") != "done":
            notes.append(f"status done -> {y.get('status')}")
        if notes:
            questions.append({"id": qid, "category": y.get("category", ""), "notes": notes})
            regressions.append(f"{qid}: " + "; ".join(notes))
    missing = sorted(set(brows) - set(arows))
    return {"metrics": metrics, "questions": questions, "missing_in_after": missing, "regressions": regressions}


def run_files(folder: Path) -> list[Path]:
    """The saved evalbench runs in a folder, newest first."""
    try:
        return sorted((p for p in folder.glob("*.json") if p.is_file()), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return []


def run_summary(path: Path) -> dict[str, Any] | None:
    """{"name", "saved_at", "summary", "questions"} of one saved run, or None when the file is not a readable run."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        saved_at = path.stat().st_mtime
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("summary"), dict):
        return None
    return {"name": path.stem, "saved_at": saved_at, "summary": data["summary"], "questions": len(data.get("rows", []))}


def load_run(folder: Path, name: str) -> dict[str, Any] | None:
    """One saved run by its file name (letters, digits, dot, dash, underscore only, so no other path can be named)."""
    import re

    if not re.fullmatch(r"[A-Za-z0-9._-]{1,120}", name or "") or name.startswith("."):
        return None
    path = folder / (name + ".json")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def report_text(result: dict[str, Any]) -> str:
    lines = ["| metric | before | after | change |", "|---|---|---|---|"]
    for m in result["metrics"]:
        lines.append(f"| {m['metric']} | {m['before']} | {m['after']} | {m['verdict']} ({m['delta']:+}) |")
    if result["questions"]:
        lines += ["", "Questions that got worse:"] + [f"- {q['id']} ({q['category']}): {'; '.join(q['notes'])}" for q in result["questions"]]
    if result["missing_in_after"]:
        lines += ["", "Not run in the new run: " + ", ".join(result["missing_in_after"])]
    lines += ["", "Result: " + ("REGRESSION - " + str(len(result["regressions"])) + " finding(s)" if result["regressions"] else "no regression")]
    return "\n".join(lines)


def check_v4_deliverables(folder: Path, task_id: str) -> list[dict[str, Any]]:
    """For one v4 task, one record per required deliverable: {"file", "ok", "problem"}. A file is looked up by suffix in the folder."""
    from biomni_ui.store import delivery

    task = next((t for t in load_v4() if t["id"] == task_id), None)
    if task is None:
        raise KeyError(f"unknown v4 task {task_id}")
    found = [p for p in folder.rglob("*") if p.is_file()]
    out = []
    for need in task["deliverables"]:
        matches = [p for p in found if p.suffix.lower() == need["suffix"] and (not need.get("name_has") or need["name_has"].lower() in p.name.lower())]
        if not matches:
            out.append({"file": need["label"], "ok": False, "problem": "no such file was produced"})
            continue
        problems = [x for x in (delivery.check_file(p) for p in matches) if x]
        # one good file of the kind is enough; a duplicate that is empty does not hide it, but is reported
        out.append({"file": need["label"], "ok": len(problems) < len(matches), "problem": "; ".join(f"{x['file']}: {x['problem']}" for x in problems)})
    return out


def main(argv: list[str]) -> int:
    if len(argv) == 3 and argv[0] == "compare":
        result = compare(json.loads(Path(argv[1]).read_text(encoding="utf-8")), json.loads(Path(argv[2]).read_text(encoding="utf-8")))
        print(report_text(result))
        return 1 if result["regressions"] else 0
    if len(argv) == 3 and argv[0] == "v4":
        rows = check_v4_deliverables(Path(argv[1]), argv[2])
        for r in rows:
            print(("ok   " if r["ok"] else "FAIL ") + r["file"] + (f" - {r['problem']}" if r["problem"] else ""))
        return 0 if all(r["ok"] for r in rows) else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
