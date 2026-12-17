"""Bounded Automated Review -> Targeted Fix -> Re-verify Loop with Content-Hash Stale Detection.

Inspired by Open-Science's `src/main/reviewer/` (`artifact-digest.ts`, `stale-reviews.ts`, `reviewer-fix-loop-owner.ts`):
- Computes a canonical SHA-256 content digest of the answer + referenced artifacts so stale reviews
  are automatically detected whenever a file or answer is edited.
- Runs a bounded review-and-fix loop (default max 2 repair rounds) when critical rubric checks fail
  (ungrounded claims, fabricated citations, retracted DOIs, or missing quantitative uncertainty).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

DEFAULT_RUBRIC = (
    "data_handling",
    "method_choice",
    "statistical_reporting",
    "source_reliability",
    "reasoning_chain",
)


def compute_artifact_digest(answer_text: str, artifact_paths: list[str | Path] | None = None) -> str:
    """Canonical SHA-256 digest of an answer and its delivered artifacts for stale-review detection."""
    h = hashlib.sha256()
    h.update((answer_text or "").encode("utf-8"))
    for raw in sorted(str(p) for p in (artifact_paths or [])):
        p = Path(raw)
        h.update(b"\x00" + raw.encode("utf-8"))
        if p.is_file():
            try:
                h.update(p.read_bytes()[:2_000_000])
            except OSError:
                pass
    return h.hexdigest()


def is_review_stale(recorded_digest: str, current_answer: str, artifact_paths: list[str | Path] | None = None) -> bool:
    return compute_artifact_digest(current_answer, artifact_paths) != (recorded_digest or "")


@dataclass
class ReviewAssessment:
    passed: bool
    verdict: str  # "pass" | "revise" | "fail"
    issues: list[str] = field(default_factory=list)
    rubric_scores: dict[str, str] = field(default_factory=dict)
    review_text: str = ""
    digest: str = ""


def parse_review_verdict(review_text: str) -> ReviewAssessment:
    """Parse structured pass/revise/fail signals from a scientific review."""
    txt = review_text or ""
    low = txt.lower()
    issues: list[str] = []
    for line in txt.splitlines():
        s = line.strip(" -*•\t")
        if any(tok in s.lower() for tok in ("fail", "unverified", "fabricated", "retracted", "incorrect", "missing ", "error:")):
            if len(s) > 10 and len(issues) < 8:
                issues.append(s[:220])
    has_fail = "fail" in low or "fabricated" in low or "retracted" in low
    has_doubt = "doubtful" in low or "needs revision" in low or "revise" in low
    if has_fail:
        verdict = "fail"
    elif has_doubt and issues:
        verdict = "revise"
    else:
        verdict = "pass"
    return ReviewAssessment(
        passed=(verdict == "pass"),
        verdict=verdict,
        issues=issues,
        review_text=txt,
    )


def run_review_fix_loop(
    *,
    initial_answer: str,
    review_fn: Callable[[str], str],
    fix_fn: Callable[[str, list[str]], str],
    artifact_paths: list[str | Path] | None = None,
    max_fix_rounds: int = 2,
) -> dict[str, Any]:
    """Run bounded Review -> Targeted Fix -> Re-verify loop and return full audit history."""
    answer = initial_answer
    history: list[dict[str, Any]] = []
    final_assessment = ReviewAssessment(passed=True, verdict="pass")

    for round_idx in range(max_fix_rounds + 1):
        digest = compute_artifact_digest(answer, artifact_paths)
        rev_text = review_fn(answer)
        assessment = parse_review_verdict(rev_text)
        assessment.digest = digest
        final_assessment = assessment
        history.append({
            "round": round_idx,
            "verdict": assessment.verdict,
            "passed": assessment.passed,
            "issues": assessment.issues,
            "digest": digest[:16],
        })
        if assessment.passed or round_idx >= max_fix_rounds:
            break
        revised = fix_fn(answer, assessment.issues)
        if not revised or revised.strip() == answer.strip():
            break
        answer = revised

    return {
        "final_answer": answer,
        "passed": final_assessment.passed,
        "verdict": final_assessment.verdict,
        "rounds_executed": len(history),
        "digest": final_assessment.digest,
        "history": history,
    }
