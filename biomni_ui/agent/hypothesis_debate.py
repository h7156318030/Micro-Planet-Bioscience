"""Adversarial Hypothesis Generation & Red-Team Debate Mode (/debate).

Inspired by Google AI Co-Scientist: prevents confirmation bias on open-ended
mechanism or target-selection questions by forcing divergent competing
hypotheses, adversarial peer-review critique, explicit counter-evidence search
across biomedical databases, and a ranked scorecard with minimal falsification
experiments that can be imported directly into a project's Research World Model.
"""

from __future__ import annotations

import re
from typing import Any

_DEBATE_PREFIX_RE = re.compile(
    r"^\s*(?:/debate|/假设对抗|\[Hypothesis\s+Debate\]|【假设对抗】)\s*",
    re.IGNORECASE,
)
_CITATION_RE = re.compile(
    r"\b(?:PMID\s*:\s*\d{5,9}|PMC\d{5,9}|NCT\d{8}|10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b",
    re.IGNORECASE,
)
_HYP_HEADER_RE = re.compile(
    r"^(?:#{1,4}\s*)?(?:[-*•]\s*)?(?:\*\*)?(?:H(\d+)|Hypothesis\s*(\d+)|假设\s*(\d+))\s*[:：\-]\s*(.+?)(?:\*\*)?$",
    re.IGNORECASE,
)


def is_debate_prompt(prompt: str) -> bool:
    return bool(_DEBATE_PREFIX_RE.match(prompt or ""))


def strip_debate_prefix(prompt: str) -> str:
    return _DEBATE_PREFIX_RE.sub("", prompt or "").strip()


DEBATE_PROTOCOL = """## Adversarial Hypothesis Red-Team Debate Mode (/debate)
You are running a structured, anti-confirmation-bias hypothesis debate for a biomedical researcher.
Follow ALL four stages strictly using real literature and database tools (PubMed, Europe PMC, Open Targets, gnomAD, ClinicalTrials.gov, etc.):

1. **Divergent Competing Hypotheses (3–5 hypotheses)**:
   - Propose 3 to 5 genuinely distinct, mechanistic, falsifiable hypotheses (labeled `H1:`, `H2:`, `H3:`…).
   - Avoid restating the same mechanism with minor wording changes.

2. **Adversarial Red-Team Critique (Mandatory Falsification Search)**:
   - Switch into a skeptical Reviewer 2 persona for EACH hypothesis.
   - Explicitly search for **counter-evidence**, negative clinical trials, conflicting cohorts, confounding variables, and alternative explanations.
   - Never fabricate citations; only cite PMIDs, DOIs, or NCT IDs returned by your tool calls in this session.

3. **Ranked Hypothesis Scorecard**:
   - Rank hypotheses from strongest to weakest with a 1–5 score on: Novelty, Mechanistic Plausibility, Evidence Balance, and Falsifiability.
   - For each hypothesis, include structured lines so the user can import them into their Project Research World Model in one click:
     - `H1: <concise testable hypothesis statement>`
     - `Status: untested | supported | weakened | refuted`
     - `Confidence: high | medium | low`
     - `Supporting: <key evidence + PMID/DOI/NCT>`
     - `Counter-evidence: <conflicting findings, confounders, or negative trials + PMID/DOI/NCT>`
     - `Next falsification test: <minimal decisive experiment with expected positive vs negative outcome>`

4. **Open Questions**:
   - End with 2–4 concrete `Open question:` items that remain unresolved after the debate.
"""


def build_debate_instructions(prompt: str, *, world_model_brief: str = "") -> str:
    topic = strip_debate_prefix(prompt)
    parts = [DEBATE_PROTOCOL]
    if topic:
        parts.append(f"Debate focus: {topic}")
    if world_model_brief:
        parts.append("Existing Project Research World Model context to challenge or refine:\n" + world_model_brief)
    return "\n\n".join(parts)


def _extract_citations(text: str) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for m in _CITATION_RE.finditer(text or ""):
        val = m.group(0).replace(" ", "")
        if val.lower() not in seen:
            seen.add(val.lower())
            out.append(val)
    return out


def parse_debate_scorecard(text: str) -> dict[str, Any]:
    """Parse structured H1/H2... debate blocks into a World Model delta dict."""
    hypotheses: list[dict[str, Any]] = []
    open_questions: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None

    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        hm = _HYP_HEADER_RE.match(line)
        if hm:
            stmt = hm.group(4).strip().strip("*").strip()
            if current is not None:
                hypotheses.append(current)
            current = {
                "statement": stmt[:600],
                "status": "untested",
                "confidence": "medium",
                "supporting_evidence": _extract_citations(stmt),
                "counter_evidence": [],
                "next_test": "",
            }
            continue

        clean = re.sub(r"^(?:[-•]\s*|\*\s+)", "", line)
        clean_plain = re.sub(r"\*\*(.*?)\*\*", r"\1", clean).strip()

        qm = re.match(r"^(?:Open\s+question|待解问题)\s*[:：\-]\s*(.+)$", clean_plain, re.IGNORECASE)
        if qm:
            open_questions.append(
                {"question": qm.group(1).strip()[:500], "priority": "medium", "status": "open"}
            )
            continue

        if current is None:
            continue

        sm = re.match(r"^(?:Status|状态)\s*[:：\-]\s*(\w+)", clean_plain, re.IGNORECASE)
        if sm:
            val = sm.group(1).strip().lower()
            if val in ("untested", "supported", "weakened", "refuted"):
                current["status"] = val
            continue

        cm = re.match(r"^(?:Confidence|置信度)\s*[:：\-]\s*(\w+)", clean_plain, re.IGNORECASE)
        if cm:
            val = cm.group(1).strip().lower()
            if val in ("low", "medium", "high"):
                current["confidence"] = val
            continue

        sup_m = re.match(r"^(?:Supporting(?:\s+evidence)?|支持证据)\s*[:：\-]\s*(.+)$", clean_plain, re.IGNORECASE)
        if sup_m:
            val = sup_m.group(1).strip()
            cites = _extract_citations(val)
            current["supporting_evidence"].extend(cites if cites else [val[:240]])
            continue

        ctr_m = re.match(r"^(?:Counter[- ]?evidence|Red[- ]?team|反证|质疑)\s*[:：\-]\s*(.+)$", clean_plain, re.IGNORECASE)
        if ctr_m:
            val = ctr_m.group(1).strip()
            cites = _extract_citations(val)
            current["counter_evidence"].extend(cites if cites else [val[:240]])
            continue

        nt_m = re.match(r"^(?:Next\s+(?:falsification\s+)?test|Falsification\s+experiment|关键证伪实验|下一步实验)\s*[:：\-]\s*(.+)$", clean_plain, re.IGNORECASE)
        if nt_m:
            current["next_test"] = nt_m.group(1).strip()[:500]
            continue

    if current is not None:
        hypotheses.append(current)

    return {
        "hypotheses": hypotheses[:10],
        "open_questions": open_questions[:10],
    }
