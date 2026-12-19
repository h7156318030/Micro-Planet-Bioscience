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


@router.get("/api/bio-hub")
def api_bio_hub_list() -> dict[str, Any]:
    from biomni_ui.models import bio_hub

    items = bio_hub.list_models()
    ready = sum(1 for m in items if m["status"] == "ready")
    return {"models": items, "total": len(items), "ready": ready}


@router.post("/api/bio-hub/{model_id}/probe")
def api_bio_hub_probe(model_id: str) -> dict[str, Any]:
    from biomni_ui.models import bio_hub

    res = bio_hub.probe_model(model_id)
    if res.get("status") == "not_found":
        raise HTTPException(status_code=404, detail=res.get("error"))
    return res


@router.get("/.well-known/agent.json")
def api_a2a_agent_card() -> dict[str, Any]:
    from biomni_ui.export import rocrate

    return rocrate.a2a_agent_card()


@router.post("/api/export/marimo")
def api_export_marimo(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from biomni_ui.export import marimo_export

    src = marimo_export.build_marimo_notebook(str(body.get("title") or "Research Notebook"), list(body.get("cells") or []))
    return {"filename": "notebook.py", "content": src}


@router.post("/api/export/mvsj")
def api_export_mvsj(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from biomni_ui.export import molviewspec

    try:
        scene = molviewspec.build_mvsj_scene(
            pdb_id=body.get("pdb_id"),
            structure_url=body.get("structure_url"),
            highlight_residues=list(body.get("highlight_residues") or []),
            label=body.get("label"),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return scene


@router.post("/api/export/rocrate")
def api_export_rocrate(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from biomni_ui.export import rocrate

    return rocrate.build_rocrate_metadata(
        name=str(body.get("name") or "Research Bundle"),
        description=str(body.get("description") or ""),
        files=list(body.get("files") or []),
    )
