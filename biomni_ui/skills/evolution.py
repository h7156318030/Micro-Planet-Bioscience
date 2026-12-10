"""Hermes-style closed-loop self-improving skills engine.

Detects finished tasks that contain reusable workflow lessons (error recovery,
user mid-task steering, or complex multi-step execution) using zero LLM calls,
and drafts either a brand-new SKILL.md or a diffed revision to an existing user
skill. Never writes to disk without explicit user confirmation.
"""

from __future__ import annotations

import difflib
import re
from typing import Any

_ERROR_PATTERN = re.compile(
    r"(?:Traceback \(most recent call last\)|[A-Za-z]+Error:|Exception:|ModuleNotFoundError|FileNotFoundError|HTTP\s+[45]\d\d|Command failed|exit code [1-9])",
    re.IGNORECASE,
)
_TOKEN_RE = re.compile(r"[A-Za-z0-9_]{3,}|[\u4e00-\u9fff]{2,}")


def _keywords(text: str) -> set[str]:
    return {m.group(0).lower() for m in _TOKEN_RE.finditer(text or "")}


def _match_existing_skill(
    prompt: str,
    code_blocks: list[str],
    existing_skills: list[dict[str, Any]] | None,
) -> dict[str, Any] | None:
    """Find the closest user-editable skill if overlap is strong enough for a revision."""
    if not existing_skills:
        return None
    query_kw = _keywords(prompt + "\n" + "\n".join(code_blocks[:4]))
    if len(query_kw) < 2:
        return None

    best: tuple[float, dict[str, Any]] | None = None
    for s in existing_skills:
        # Only propose revising editable user skills (not read-only built-ins).
        if s.get("builtin") or s.get("source") == "builtin":
            continue
        skill_text = " ".join(
            str(s.get(k) or "") for k in ("id", "title", "description", "when_to_use", "category")
        )
        sk_kw = _keywords(skill_text)
        if not sk_kw:
            continue
        overlap = query_kw & sk_kw
        if len(overlap) < 2:
            continue
        score = len(overlap) / max(1, min(len(query_kw), len(sk_kw)))
        if score >= 0.35 and (best is None or score > best[0]):
            best = (score, s)
    return best[1] if best else None


def analyze_task_for_skill(
    prompt: str,
    events: list[dict[str, Any]],
    existing_skills: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Rule-based zero-token check for whether a finished task warrants a skill suggestion."""
    has_answer = False
    steps = 0
    steers = 0
    error_indices: list[int] = []
    success_after_error = 0
    code_blocks: list[str] = []

    for idx, ev in enumerate(events or []):
        etype = str(ev.get("type") or "")
        if etype == "answer" and str(ev.get("text") or "").strip():
            has_answer = True
        elif etype == "steer" and str(ev.get("text") or "").strip():
            steers += 1
        elif etype == "code":
            steps += 1
            if ev.get("code"):
                code_blocks.append(str(ev["code"]))
        elif etype in ("tool", "tool_call"):
            steps += 1
        elif etype == "error":
            error_indices.append(idx)
        elif etype == "observation":
            obs_text = str(ev.get("text") or ev.get("output") or "")
            if _ERROR_PATTERN.search(obs_text):
                error_indices.append(idx)
            elif error_indices:
                success_after_error += 1

    # Count recovered errors: at least one error happened before final answer (or before a later clean observation)
    recovered_errors = len(error_indices) if (error_indices and (has_answer or success_after_error > 0)) else 0

    reasons: list[str] = []
    if has_answer and recovered_errors > 0:
        reasons.append("error_recovery")
    if has_answer and steers > 0:
        reasons.append("user_steered")
    if has_answer and steps >= 5:
        reasons.append("multi_step_workflow")

    should_suggest = bool(reasons)
    matched = _match_existing_skill(prompt, code_blocks, existing_skills) if should_suggest else None

    return {
        "should_suggest": should_suggest,
        "reasons": reasons,
        "action": "revise" if matched else "create",
        "target_skill_id": matched.get("id") if matched else None,
        "target_skill_title": matched.get("title") if matched else None,
        "stats": {
            "steps": steps,
            "recovered_errors": recovered_errors,
            "steers": steers,
        },
    }


def _extract_lessons(events: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    """Extract concise recovered-error notes and user steer directives from events."""
    error_notes: list[str] = []
    steer_notes: list[str] = []
    for ev in events or []:
        etype = str(ev.get("type") or "")
        if etype == "steer":
            txt = str(ev.get("text") or "").strip()
            if txt:
                steer_notes.append(txt[:240])
        elif etype in ("error", "observation"):
            txt = str(ev.get("text") or ev.get("output") or "")
            m = _ERROR_PATTERN.search(txt)
            if m:
                snippet = txt[max(0, m.start() - 40) : m.end() + 140].strip().replace("\n", " ")
                if snippet and snippet not in error_notes:
                    error_notes.append(snippet[:220])
    return error_notes[:4], steer_notes[:4]


def _slugify_title(prompt: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", prompt or "")[:5]
    if words:
        return "-".join(w.lower() for w in words)[:48]
    return "reusable-research-workflow"


def make_unified_diff(old_body: str, new_body: str, skill_id: str) -> str:
    diff_lines = list(
        difflib.unified_diff(
            (old_body or "").splitlines(),
            (new_body or "").splitlines(),
            fromfile=f"{skill_id}.md (current)",
            tofile=f"{skill_id}.md (proposed)",
            lineterm="",
            n=2,
        )
    )
    return "\n".join(diff_lines)


def build_skill_evolution_draft(
    prompt: str,
    events: list[dict[str, Any]],
    *,
    existing_skill: dict[str, Any] | None = None,
    llm: Any = None,
    analysis: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate a reviewable skill draft (create or revise with unified diff). Never writes to disk."""
    info = analysis or analyze_task_for_skill(prompt, events, [existing_skill] if existing_skill else None)
    code = [str(e.get("code") or "") for e in (events or []) if e.get("type") == "code" and e.get("code")]
    answer = next((str(e.get("text") or "") for e in reversed(events or []) if e.get("type") == "answer"), "")
    error_notes, steer_notes = _extract_lessons(events)

    draft: dict[str, str] | None = None
    if llm is not None:
        try:
            from biomni_ui.agent import assist

            draft = assist.draft_skill(llm, prompt, code, answer)
        except Exception:
            draft = None

    if draft is None:
        summary_line = (prompt or "Reusable research workflow").strip().splitlines()[0][:140]
        step_lines = [
            f"1. Define inputs and validate parameters for: {summary_line}",
            "2. Run the verified analysis/query workflow and check intermediate outputs.",
            "3. Verify citations, units, and output files before presenting the conclusion.",
        ]
        if code:
            step_lines.append(f"4. Reuse the verified code pattern ({len(code)} code step(s) captured from the run).")
        draft = {
            "title": existing_skill["title"] if existing_skill else _slugify_title(prompt),
            "description": existing_skill.get("description", "") if existing_skill else f"Reusable workflow for: {summary_line}",
            "category": existing_skill.get("category", "Research") if existing_skill else "Research",
            "when_to_use": existing_skill.get("when_to_use", "") if existing_skill else f"When asked to perform tasks similar to: {summary_line}",
            "avoid": existing_skill.get("avoid", "") if existing_skill else "Skip if the task requires a completely different assay or organism without matching data.",
            "body": "\n".join(step_lines),
        }

    # Append Hermes-style learned pitfalls & steering guardrails
    additions: list[str] = []
    if error_notes:
        additions.append("## Pitfalls & Verified Fixes")
        additions.extend(f"- Watch for and handle: `{note}`" for note in error_notes)
    if steer_notes:
        additions.append("## User Steering Constraints")
        additions.extend(f"- {note}" for note in steer_notes)

    extra_block = "\n".join(additions).strip()

    if existing_skill:
        old_body = str(existing_skill.get("body") or "").strip()
        proposed_body = old_body
        if extra_block and extra_block not in old_body:
            proposed_body = (old_body + "\n\n" + extra_block).strip() if old_body else extra_block
        elif not old_body:
            proposed_body = draft["body"]
        diff_text = make_unified_diff(old_body, proposed_body, str(existing_skill.get("id") or "skill"))
        return {
            "action": "revise",
            "target_skill_id": str(existing_skill.get("id") or ""),
            "title": str(existing_skill.get("title") or draft["title"]),
            "description": str(existing_skill.get("description") or draft["description"]),
            "category": str(existing_skill.get("category") or draft["category"]),
            "when_to_use": str(existing_skill.get("when_to_use") or draft["when_to_use"]),
            "avoid": str(existing_skill.get("avoid") or draft["avoid"]),
            "body": proposed_body,
            "diff": diff_text,
            "reasons": info.get("reasons", []),
        }

    final_body = draft["body"].strip()
    if extra_block:
        final_body = (final_body + "\n\n" + extra_block).strip()
    return {
        "action": "create",
        "target_skill_id": None,
        "title": draft["title"],
        "description": draft["description"],
        "category": draft["category"],
        "when_to_use": draft["when_to_use"],
        "avoid": draft["avoid"],
        "body": final_body,
        "diff": "",
        "reasons": info.get("reasons", []),
    }
