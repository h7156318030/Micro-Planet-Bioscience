"""Modular Science v2 routes (M6 BFTS & Figure Critic; extended by M7/M8)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, HTTPException

from biomni_ui.agent import figure_critic
from biomni_ui.agent.hypothesis_tree import HypothesisTree

router = APIRouter(tags=["science_v2"])
HYPOTHESIS_TREES_DIR = Path(__file__).resolve().parents[2] / "ui_data" / "hypothesis_trees"
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")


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


@router.get("/api/science/bfts/{conversation_id}")
def api_science_bfts_get(conversation_id: str) -> dict[str, Any]:
    cid = (conversation_id or "").strip()
    if not cid or not _SAFE_ID_RE.fullmatch(cid) or ".." in cid:
        raise HTTPException(status_code=404, detail="Hypothesis tree not found")

    candidates = [HYPOTHESIS_TREES_DIR / f"{cid}.json"]
    try:
        from biomni_ui.core import paths

        data_trees = paths.data_dir() / "hypothesis_trees"
        if data_trees != HYPOTHESIS_TREES_DIR:
            candidates.append(data_trees / f"{cid}.json")
    except Exception:
        pass

    target = next((p for p in candidates if p.is_file()), None)
    if target is None:
        raise HTTPException(status_code=404, detail="Hypothesis tree not found")

    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise HTTPException(status_code=500, detail=f"Could not load hypothesis tree: {e}") from e
    if not isinstance(data, dict):
        raise HTTPException(status_code=500, detail="Invalid hypothesis tree payload")
    return data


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


@router.put("/api/bio-hub/{model_id}/config")
def api_bio_hub_config(model_id: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from biomni_ui.models import bio_hub

    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="JSON object required")
    endpoint = body.get("endpoint") if "endpoint" in body else None
    api_key = body.get("api_key") if "api_key" in body else None
    clear_key = bool(body.get("clear_key", False))
    if endpoint is not None and not isinstance(endpoint, str):
        raise HTTPException(status_code=400, detail="endpoint must be a string")
    if api_key is not None and not isinstance(api_key, str):
        raise HTTPException(status_code=400, detail="api_key must be a string")
    try:
        model = bio_hub.configure_model(
            model_id,
            endpoint=endpoint,
            api_key=api_key,
            clear_key=clear_key,
        )
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"ok": True, "model": model}


@router.post("/api/bio-hub/{model_id}/predict")
def api_bio_hub_predict(model_id: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    from biomni_ui.models import bio_hub

    if model_id not in bio_hub.REGISTRY:
        raise HTTPException(status_code=404, detail=f"Unknown model ID: {model_id}")
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="JSON object required")
    return bio_hub.infer_model(model_id, body)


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
