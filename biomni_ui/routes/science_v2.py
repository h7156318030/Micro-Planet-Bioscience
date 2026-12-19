"""Modular Science v2 routes (M6 BFTS & Figure Critic; extended by M7/M8)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException

from biomni_ui.agent import figure_critic
from biomni_ui.agent.hypothesis_tree import HypothesisTree

router = APIRouter(tags=["science_v2"])


@router.post("/api/science/bfts")
def api_science_bfts(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    question = str(body.get("question") or "").strip()
    branches = body.get("hypotheses") or []
    if not question:
        raise HTTPException(status_code=400, detail="question is required")
    tree = HypothesisTree(question, prune_threshold=float(body.get("prune_threshold", 0.28)))
    for h in branches[:4]:
        tree.branch(
            tree.root_id,
            str(h.get("statement") or ""),
            evidence_score=float(h.get("evidence_score", 0.5)),
            novelty_score=float(h.get("novelty_score", 0.5)),
            feasibility_score=float(h.get("feasibility_score", 0.5)),
            evidence_refs=list(h.get("evidence_refs") or []),
            notes=str(h.get("notes") or ""),
        )
    pruned = tree.prune_low_scoring()
    nxt = tree.select_next()
    return {
        "tree": tree.to_dict(),
        "pruned": pruned,
        "next_to_expand": nxt.to_dict() if nxt else None,
        "markdown": tree.render_markdown(),
    }


@router.post("/api/science/figure-critic")
def api_science_figure_critic(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    path = str(body.get("path") or "").strip()
    round_num = int(body.get("round") or 1)
    if not path:
        raise HTTPException(status_code=400, detail="path is required")
    return figure_critic.inspect_figure(path, round_num=round_num)
