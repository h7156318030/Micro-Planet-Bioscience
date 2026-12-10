"""Project-level Research World Model (persistent structured state per project).

Stores a project's research objective, hypotheses (with status, supporting and
counter evidence), citation-grounded findings, key data/script assets, and open
questions under ``ui_data/world_models/<project_id>.json`` alongside a readable
Markdown summary ``<project_id>.md``.

Design invariants:
- Anti-hallucination: any finding without at least one source citation is
  automatically marked ``verified = False``.
- Auditability: every mutation appends a snapshot to ``history`` (up to 20) so
  any change can be rolled back cleanly.
- Zero overhead when unused: ``render_prompt_brief`` returns ``""`` for empty
  projects so unrelated conversations pay zero prompt tokens.
"""

from __future__ import annotations

import copy
import json
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
WORLD_MODELS_DIR = ROOT / "ui_data" / "world_models"
MAX_HISTORY = 20

VALID_HYPOTHESIS_STATUS = ("untested", "supported", "weakened", "refuted")
VALID_CONFIDENCE = ("low", "medium", "high")
VALID_PRIORITY = ("low", "medium", "high")
VALID_QUESTION_STATUS = ("open", "resolved")
VALID_ASSET_KINDS = ("figure", "table", "script", "dataset", "report", "other")

_LOCK = threading.Lock()
_SAFE_ID_RE = re.compile(r"[^A-Za-z0-9._-]+")
_CITATION_RE = re.compile(
    r"\b(?:PMID\s*:\s*\d{5,9}|PMC\d{5,9}|NCT\d{8}|10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b",
    re.IGNORECASE,
)


def _safe_id(project_id: str) -> str:
    cleaned = _SAFE_ID_RE.sub("_", str(project_id or "quick").strip()).strip("._")
    return cleaned[:80] or "quick"


def _now() -> float:
    return round(time.time(), 3)


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def _clean_str(value: Any, max_len: int = 1200) -> str:
    return str(value or "").strip()[:max_len]


def _clean_str_list(values: Any, max_items: int = 30, max_len: int = 300) -> list[str]:
    if not isinstance(values, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in values:
        s = _clean_str(item, max_len)
        if not s:
            continue
        key = s.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(s)
        if len(out) >= max_items:
            break
    return out


def _empty_model(project_id: str) -> dict[str, Any]:
    return {
        "project_id": _safe_id(project_id),
        "version": 0,
        "updated_at": 0.0,
        "objective": "",
        "hypotheses": [],
        "findings": [],
        "assets": [],
        "open_questions": [],
        "history": [],
    }


def _normalize_hypothesis(raw: dict[str, Any]) -> dict[str, Any] | None:
    statement = _clean_str(raw.get("statement"), 1000)
    if not statement:
        return None
    status = str(raw.get("status") or "untested").strip().lower()
    if status not in VALID_HYPOTHESIS_STATUS:
        status = "untested"
    confidence = str(raw.get("confidence") or "medium").strip().lower()
    if confidence not in VALID_CONFIDENCE:
        confidence = "medium"
    return {
        "id": _clean_str(raw.get("id"), 40) or _new_id("h"),
        "statement": statement,
        "status": status,
        "confidence": confidence,
        "supporting_evidence": _clean_str_list(raw.get("supporting_evidence"), 20, 300),
        "counter_evidence": _clean_str_list(raw.get("counter_evidence"), 20, 300),
        "next_test": _clean_str(raw.get("next_test"), 500),
        "updated_at": float(raw.get("updated_at") or _now()),
    }


def _normalize_finding(raw: dict[str, Any]) -> dict[str, Any] | None:
    claim = _clean_str(raw.get("claim"), 1200)
    if not claim:
        return None
    sources = _clean_str_list(raw.get("sources"), 20, 300)
    # Invariant: a finding with no source citation is ALWAYS unverified.
    verified = bool(raw.get("verified", True)) if sources else False
    return {
        "id": _clean_str(raw.get("id"), 40) or _new_id("f"),
        "claim": claim,
        "sources": sources,
        "task_id": _clean_str(raw.get("task_id"), 80),
        "verified": verified,
        "created_at": float(raw.get("created_at") or _now()),
    }


def _normalize_asset(raw: dict[str, Any]) -> dict[str, Any] | None:
    path = _clean_str(raw.get("path"), 400)
    if not path:
        return None
    kind = str(raw.get("kind") or "other").strip().lower()
    if kind not in VALID_ASSET_KINDS:
        kind = "other"
    return {
        "id": _clean_str(raw.get("id"), 40) or _new_id("a"),
        "path": path,
        "kind": kind,
        "summary": _clean_str(raw.get("summary"), 500),
        "task_id": _clean_str(raw.get("task_id"), 80),
        "created_at": float(raw.get("created_at") or _now()),
    }


def _normalize_question(raw: dict[str, Any]) -> dict[str, Any] | None:
    question = _clean_str(raw.get("question"), 800)
    if not question:
        return None
    priority = str(raw.get("priority") or "medium").strip().lower()
    if priority not in VALID_PRIORITY:
        priority = "medium"
    status = str(raw.get("status") or "open").strip().lower()
    if status not in VALID_QUESTION_STATUS:
        status = "open"
    return {
        "id": _clean_str(raw.get("id"), 40) or _new_id("q"),
        "question": question,
        "priority": priority,
        "status": status,
        "created_at": float(raw.get("created_at") or _now()),
    }


def _normalize_payload(project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    hyps: list[dict[str, Any]] = []
    for item in payload.get("hypotheses") or []:
        if isinstance(item, dict):
            norm = _normalize_hypothesis(item)
            if norm:
                hyps.append(norm)
    findings: list[dict[str, Any]] = []
    for item in payload.get("findings") or []:
        if isinstance(item, dict):
            norm = _normalize_finding(item)
            if norm:
                findings.append(norm)
    assets: list[dict[str, Any]] = []
    for item in payload.get("assets") or []:
        if isinstance(item, dict):
            norm = _normalize_asset(item)
            if norm:
                assets.append(norm)
    questions: list[dict[str, Any]] = []
    for item in payload.get("open_questions") or []:
        if isinstance(item, dict):
            norm = _normalize_question(item)
            if norm:
                questions.append(norm)
    return {
        "project_id": _safe_id(project_id),
        "objective": _clean_str(payload.get("objective"), 2000),
        "hypotheses": hyps[:100],
        "findings": findings[:200],
        "assets": assets[:100],
        "open_questions": questions[:100],
    }


def _snapshot_of(model: dict[str, Any]) -> dict[str, Any]:
    return {
        "objective": model.get("objective", ""),
        "hypotheses": copy.deepcopy(model.get("hypotheses", [])),
        "findings": copy.deepcopy(model.get("findings", [])),
        "assets": copy.deepcopy(model.get("assets", [])),
        "open_questions": copy.deepcopy(model.get("open_questions", [])),
    }


def _is_empty_snapshot(snap: dict[str, Any]) -> bool:
    return not (
        snap.get("objective")
        or snap.get("hypotheses")
        or snap.get("findings")
        or snap.get("assets")
        or snap.get("open_questions")
    )


def _model_path(project_id: str, base_dir: Path | None = None) -> Path:
    root = base_dir if base_dir is not None else WORLD_MODELS_DIR
    return root / f"{_safe_id(project_id)}.json"


def _markdown_path(project_id: str, base_dir: Path | None = None) -> Path:
    root = base_dir if base_dir is not None else WORLD_MODELS_DIR
    return root / f"{_safe_id(project_id)}.md"


def render_markdown(model: dict[str, Any]) -> str:
    """Render a human-readable Markdown export of the project's Research World Model."""
    lines = [
        f"# Research World Model — {model.get('project_id', 'quick')}",
        f"_Version {model.get('version', 0)}_",
        "",
    ]
    if model.get("objective"):
        lines += ["## Research Objective", model["objective"], ""]
    if model.get("hypotheses"):
        lines.append("## Hypotheses")
        for h in model["hypotheses"]:
            tag = f"[{h['status']} | confidence: {h['confidence']}]"
            lines.append(f"- **{h['statement']}** {tag}")
            if h.get("supporting_evidence"):
                lines.append(f"  - Supporting: {'; '.join(h['supporting_evidence'])}")
            if h.get("counter_evidence"):
                lines.append(f"  - Counter-evidence: {'; '.join(h['counter_evidence'])}")
            if h.get("next_test"):
                lines.append(f"  - Next falsification test: {h['next_test']}")
        lines.append("")
    if model.get("findings"):
        lines.append("## Findings")
        for f in model["findings"]:
            badge = "verified" if f.get("verified") else "unverified"
            src = f" ({', '.join(f['sources'])})" if f.get("sources") else " (no source)"
            lines.append(f"- [{badge}] {f['claim']}{src}")
        lines.append("")
    if model.get("assets"):
        lines.append("## Key Assets")
        for a in model["assets"]:
            summary = f" — {a['summary']}" if a.get("summary") else ""
            lines.append(f"- `{a['path']}` [{a['kind']}]{summary}")
        lines.append("")
    if model.get("open_questions"):
        lines.append("## Open Questions")
        for q in model["open_questions"]:
            lines.append(f"- [{q['status']} | {q['priority']}] {q['question']}")
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def load(project_id: str, *, base_dir: Path | None = None) -> dict[str, Any]:
    """Load the Research World Model for a project (returns an empty model if absent)."""
    path = _model_path(project_id, base_dir)
    if not path.exists():
        return _empty_model(project_id)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return _empty_model(project_id)
    except (OSError, ValueError):
        return _empty_model(project_id)
    norm = _normalize_payload(project_id, raw)
    history = raw.get("history") if isinstance(raw.get("history"), list) else []
    return {
        **norm,
        "version": int(raw.get("version") or 0),
        "updated_at": float(raw.get("updated_at") or 0.0),
        "history": history[-MAX_HISTORY:],
    }


def _write(model: dict[str, Any], base_dir: Path | None = None) -> None:
    path = _model_path(model["project_id"], base_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(model, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    md_path = _markdown_path(model["project_id"], base_dir)
    md_path.write_text(render_markdown(model), encoding="utf-8")


def save(
    project_id: str,
    payload: dict[str, Any],
    *,
    note: str = "manual_update",
    base_dir: Path | None = None,
) -> dict[str, Any]:
    """Replace the current model fields, snapshotting the previous version into history."""
    with _LOCK:
        cur = load(project_id, base_dir=base_dir)
        norm = _normalize_payload(project_id, payload)
        history = list(cur.get("history", []))
        if cur["version"] > 0 or not _is_empty_snapshot(_snapshot_of(cur)):
            history.append(
                {
                    "version": cur["version"],
                    "saved_at": cur.get("updated_at") or _now(),
                    "note": _clean_str(note, 120) or "update",
                    "snapshot": _snapshot_of(cur),
                }
            )
            history = history[-MAX_HISTORY:]
        updated = {
            **norm,
            "version": int(cur.get("version", 0)) + 1,
            "updated_at": _now(),
            "history": history,
        }
        _write(updated, base_dir=base_dir)
        return updated


def apply_delta(
    project_id: str,
    delta: dict[str, Any],
    *,
    note: str = "apply_delta",
    base_dir: Path | None = None,
) -> dict[str, Any]:
    """Merge new objective/hypotheses/findings/assets/open_questions with deduplication."""
    cur = load(project_id, base_dir=base_dir)
    merged = _snapshot_of(cur)

    if delta.get("objective") and _clean_str(delta["objective"], 2000):
        merged["objective"] = _clean_str(delta["objective"], 2000)

    existing_h = {h["statement"].lower(): i for i, h in enumerate(merged["hypotheses"])}
    for raw_h in delta.get("hypotheses") or []:
        if not isinstance(raw_h, dict):
            continue
        nh = _normalize_hypothesis(raw_h)
        if not nh:
            continue
        key = nh["statement"].lower()
        if key in existing_h:
            idx = existing_h[key]
            old = merged["hypotheses"][idx]
            old["status"] = nh["status"]
            old["confidence"] = nh["confidence"]
            old["supporting_evidence"] = _clean_str_list(
                old.get("supporting_evidence", []) + nh["supporting_evidence"], 20, 300
            )
            old["counter_evidence"] = _clean_str_list(
                old.get("counter_evidence", []) + nh["counter_evidence"], 20, 300
            )
            if nh.get("next_test"):
                old["next_test"] = nh["next_test"]
            old["updated_at"] = _now()
        else:
            existing_h[key] = len(merged["hypotheses"])
            merged["hypotheses"].append(nh)

    existing_f = {f["claim"].lower(): i for i, f in enumerate(merged["findings"])}
    for raw_f in delta.get("findings") or []:
        if not isinstance(raw_f, dict):
            continue
        nf = _normalize_finding(raw_f)
        if not nf:
            continue
        key = nf["claim"].lower()
        if key in existing_f:
            old = merged["findings"][existing_f[key]]
            old["sources"] = _clean_str_list(old.get("sources", []) + nf["sources"], 20, 300)
            old["verified"] = bool(old["sources"])
        else:
            existing_f[key] = len(merged["findings"])
            merged["findings"].append(nf)

    existing_a = {a["path"].lower(): i for i, a in enumerate(merged["assets"])}
    for raw_a in delta.get("assets") or []:
        if not isinstance(raw_a, dict):
            continue
        na = _normalize_asset(raw_a)
        if not na:
            continue
        key = na["path"].lower()
        if key in existing_a:
            old = merged["assets"][existing_a[key]]
            if na.get("summary"):
                old["summary"] = na["summary"]
        else:
            existing_a[key] = len(merged["assets"])
            merged["assets"].append(na)

    existing_q = {q["question"].lower() for q in merged["open_questions"]}
    for raw_q in delta.get("open_questions") or []:
        if not isinstance(raw_q, dict):
            continue
        nq = _normalize_question(raw_q)
        if not nq:
            continue
        if nq["question"].lower() not in existing_q:
            existing_q.add(nq["question"].lower())
            merged["open_questions"].append(nq)

    return save(project_id, merged, note=note, base_dir=base_dir)


def rollback(
    project_id: str,
    target_version: int | None = None,
    *,
    base_dir: Path | None = None,
) -> dict[str, Any]:
    """Restore a previous version snapshot (defaults to the latest history entry)."""
    with _LOCK:
        cur = load(project_id, base_dir=base_dir)
        history = list(cur.get("history", []))
        if not history:
            raise ValueError("No previous version available to roll back to.")
        chosen = None
        if target_version is None:
            chosen = history[-1]
        else:
            for item in reversed(history):
                if int(item.get("version", -1)) == int(target_version):
                    chosen = item
                    break
        if chosen is None or not isinstance(chosen.get("snapshot"), dict):
            raise ValueError(f"Version {target_version} not found in history.")
        history.append(
            {
                "version": cur["version"],
                "saved_at": cur.get("updated_at") or _now(),
                "note": f"before_rollback_to_v{chosen.get('version')}",
                "snapshot": _snapshot_of(cur),
            }
        )
        history = history[-MAX_HISTORY:]
        norm = _normalize_payload(project_id, chosen["snapshot"])
        restored = {
            **norm,
            "version": int(cur.get("version", 0)) + 1,
            "updated_at": _now(),
            "history": history,
        }
        _write(restored, base_dir=base_dir)
        return restored


def render_prompt_brief(
    project_id: str | None,
    *,
    max_chars: int = 2400,
    base_dir: Path | None = None,
) -> str:
    """Render a compact prompt block for agent injection; returns '' when empty."""
    if not project_id:
        return ""
    model = load(project_id, base_dir=base_dir)
    if _is_empty_snapshot(_snapshot_of(model)):
        return ""
    lines = ["## Project Research World Model (persistent structured state)"]
    if model.get("objective"):
        lines.append(f"Objective: {model['objective']}")
    if model.get("hypotheses"):
        lines.append("Hypotheses:")
        for h in model["hypotheses"][:8]:
            sup = f" | +{len(h['supporting_evidence'])}" if h.get("supporting_evidence") else ""
            ctr = f" | -{len(h['counter_evidence'])}" if h.get("counter_evidence") else ""
            lines.append(f"- [{h['status']}/{h['confidence']}{sup}{ctr}] {h['statement']}")
            if h.get("counter_evidence"):
                lines.append(f"  Counter-evidence: {'; '.join(h['counter_evidence'][:2])}")
    if model.get("findings"):
        verified = [f for f in model["findings"] if f.get("verified")]
        unverified = [f for f in model["findings"] if not f.get("verified")]
        lines.append("Verified findings:")
        for f in verified[:8]:
            lines.append(f"- {f['claim']} [{', '.join(f['sources'][:3])}]")
        if unverified:
            lines.append("Unverified notes (treat cautiously until cited):")
            for f in unverified[:3]:
                lines.append(f"- [unverified] {f['claim']}")
    if model.get("open_questions"):
        open_q = [q for q in model["open_questions"] if q.get("status") != "resolved"]
        if open_q:
            lines.append("Open questions:")
            for q in open_q[:6]:
                lines.append(f"- ({q['priority']}) {q['question']}")
    if model.get("assets"):
        lines.append("Key project files:")
        for a in model["assets"][:6]:
            desc = f" — {a['summary']}" if a.get("summary") else ""
            lines.append(f"- {a['path']} [{a['kind']}]{desc}")
    text = "\n".join(lines).strip()
    if len(text) > max_chars:
        text = text[: max_chars - 1].rstrip() + "…"
    return text


def _infer_asset_kind(path: str) -> str:
    ext = Path(path).suffix.lower()
    if ext in {".png", ".jpg", ".jpeg", ".svg", ".pdf"}:
        return "figure"
    if ext in {".csv", ".tsv", ".xlsx", ".xls", ".parquet"}:
        return "table"
    if ext in {".py", ".r", ".sh", ".ipynb"}:
        return "script"
    if ext in {".h5ad", ".rds", ".fastq", ".bam", ".vcf", ".gz"}:
        return "dataset"
    if ext in {".md", ".docx", ".html"}:
        return "report"
    return "other"


def extract_proposal_from_text(
    text: str,
    *,
    task_id: str = "",
    files: list[str] | None = None,
    question: str = "",
) -> dict[str, Any]:
    """Deterministically extract a structured World Model update proposal from a task answer.

    Never writes to disk; returns a reviewable delta dict for user confirmation.
    """
    body = str(text or "").strip()
    all_citations = _clean_str_list(
        [m.group(0).replace(" ", "") for m in _CITATION_RE.finditer(body)],
        max_items=20,
        max_len=120,
    )

    hypotheses: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    open_questions: list[dict[str, Any]] = []
    assets: list[dict[str, Any]] = []

    try:
        from biomni_ui.agent import hypothesis_debate as _debate

        parsed_debate = _debate.parse_debate_scorecard(body)
        if parsed_debate.get("hypotheses"):
            hypotheses.extend(parsed_debate["hypotheses"])
        if parsed_debate.get("open_questions"):
            open_questions.extend(parsed_debate["open_questions"])
    except Exception:
        pass

    seen_h_stmts = {h["statement"].lower() for h in hypotheses if h.get("statement")}
    seen_q_stmts = {q["question"].lower() for q in open_questions if q.get("question")}

    for raw_line in body.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        clean_line = re.sub(r"^[-*•\d.)\s]+", "", line).strip()
        clean_line = re.sub(r"\*\*(.*?)\*\*", r"\1", clean_line)
        if len(clean_line) < 12:
            continue
        line_cites = _clean_str_list(
            [m.group(0).replace(" ", "") for m in _CITATION_RE.finditer(clean_line)],
            max_items=8,
            max_len=120,
        )
        # Hypothesis lines (EN/ZH or Debate scorecard H1/H2 headers)
        h_match = re.match(
            r"^(?:H\d+\s*[:：\-]|Hypothesis\s*\d*\s*[:：\-]|假设\s*\d*\s*[:：\-])\s*(.+)$",
            clean_line,
            re.IGNORECASE,
        )
        if h_match:
            stmt = h_match.group(1).strip()
            if len(stmt) >= 10 and stmt[:600].lower() not in seen_h_stmts:
                seen_h_stmts.add(stmt[:600].lower())
                hypotheses.append(
                    {
                        "statement": stmt[:600],
                        "status": "untested",
                        "confidence": "medium",
                        "supporting_evidence": line_cites,
                        "counter_evidence": [],
                        "next_test": "",
                    }
                )
            continue

        # Open question lines
        q_match = re.match(
            r"^(?:Open\s+question\s*[:：\-]|Next\s+question\s*[:：\-]|待解问题\s*[:：\-]|后续问题\s*[:：\-])\s*(.+)$",
            clean_line,
            re.IGNORECASE,
        )
        if q_match:
            q_text = q_match.group(1).strip()[:500]
            if q_text.lower() not in seen_q_stmts:
                seen_q_stmts.add(q_text.lower())
                open_questions.append(
                    {
                        "question": q_text,
                        "priority": "medium",
                        "status": "open",
                    }
                )
            continue

        # Cited bullet findings
        if line_cites and (raw_line.lstrip().startswith(("-", "*", "•")) or re.match(r"^\d+[.)]\s", raw_line.lstrip())):
            findings.append(
                {
                    "claim": clean_line[:600],
                    "sources": line_cites,
                    "task_id": task_id,
                    "verified": True,
                }
            )

    # Fallback: if no bullet findings had inline citations, extract the first substantive summary sentence
    if not findings and body:
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", body) if len(p.strip()) >= 25]
        for para in paragraphs[:2]:
            if para.startswith("#") or para.startswith("```"):
                continue
            cleaned = re.sub(r"\s+", " ", re.sub(r"\*\*(.*?)\*\*", r"\1", para))[:500]
            p_cites = _clean_str_list(
                [m.group(0).replace(" ", "") for m in _CITATION_RE.finditer(para)],
                max_items=8,
                max_len=120,
            ) or all_citations[:5]
            findings.append(
                {
                    "claim": cleaned,
                    "sources": p_cites,
                    "task_id": task_id,
                    "verified": bool(p_cites),
                }
            )
            break

    for fpath in files or []:
        s = _clean_str(fpath, 400)
        if s:
            assets.append(
                {
                    "path": s,
                    "kind": _infer_asset_kind(s),
                    "summary": _clean_str(question, 200),
                    "task_id": task_id,
                }
            )

    return {
        "objective": "",
        "hypotheses": hypotheses[:10],
        "findings": findings[:10],
        "assets": assets[:15],
        "open_questions": open_questions[:10],
        "citations_found": all_citations,
    }
