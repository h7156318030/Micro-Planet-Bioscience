"""2026 Biomedical Foundation Model Hub (M7).

Zero-bloat HTTP adapter registry for modern bio-foundation models — never bundles
multi-GB weights into the desktop installer. Honestly reports whether each model
endpoint / API key is configured and probes live reachability.
"""

from __future__ import annotations

import os
import time
from dataclasses import asdict, dataclass
from typing import Any

import httpx


@dataclass(frozen=True)
class BioModelSpec:
    id: str
    name: str
    modality: str
    provider: str
    description: str
    env_endpoint: str
    env_key: str
    default_endpoint: str
    docs_url: str
    capabilities: tuple[str, ...]


REGISTRY: dict[str, BioModelSpec] = {
    "boltz-2": BioModelSpec(
        id="boltz-2",
        name="Boltz-2",
        modality="Structure + Affinity",
        provider="MIT / Recursion (API or self-hosted)",
        description="Co-folds protein-ligand/DNA/RNA complexes and predicts binding affinity (IC50/pKd).",
        env_endpoint="BOLTZ2_API_URL",
        env_key="BOLTZ2_API_KEY",
        default_endpoint="",
        docs_url="https://github.com/jwohlwend/boltz",
        capabilities=("cofold", "affinity", "mmcif"),
    ),
    "alphafold3": BioModelSpec(
        id="alphafold3",
        name="AlphaFold 3 / Kinome",
        modality="Structure Prediction",
        provider="Google DeepMind (AFDB / Cloud)",
        description="Precomputed AlphaFold Database structures + self-hosted AF3 / Kinome pSer/pThr scoring.",
        env_endpoint="ALPHAFOLD3_API_URL",
        env_key="ALPHAFOLD3_API_KEY",
        default_endpoint="https://alphafold.ebi.ac.uk/api/prediction",
        docs_url="https://alphafold.ebi.ac.uk/",
        capabilities=("monomer_lookup", "plddt", "pae"),
    ),
    "alphagenome": BioModelSpec(
        id="alphagenome",
        name="AlphaGenome",
        modality="Variant & Regulatory DNA",
        provider="Google DeepMind API",
        description="Single-variant functional impact, splicing, chromatin, and expression predictions (GRCh38/mm10).",
        env_endpoint="ALPHAGENOME_API_URL",
        env_key="ALPHAGENOME_API_KEY",
        default_endpoint="",
        docs_url="https://deepmind.google/science/alphagenome/",
        capabilities=("variant_impact", "ism", "regulatory_tracks"),
    ),
    "evo-2": BioModelSpec(
        id="evo-2",
        name="Evo 2",
        modality="Genome Foundation Model",
        provider="Arc Institute / NVIDIA NIM",
        description="Zero-shot DNA variant likelihood scoring and long-context genomic sequence generation.",
        env_endpoint="EVO2_API_URL",
        env_key="NVIDIA_API_KEY",
        default_endpoint="",
        docs_url="https://github.com/ArcInstitute/evo2",
        capabilities=("variant_score", "sequence_generation"),
    ),
    "esm3": BioModelSpec(
        id="esm3",
        name="ESM3",
        modality="Protein Language & Design",
        provider="EvolutionaryScale Forge API",
        description="Multimodal protein sequence, structure, and function reasoning & inverse folding.",
        env_endpoint="ESM3_API_URL",
        env_key="ESM_API_KEY",
        default_endpoint="",
        docs_url="https://www.evolutionaryscale.ai/",
        capabilities=("embeddings", "design", "inverse_folding"),
    ),
    "txgemma": BioModelSpec(
        id="txgemma",
        name="TxGemma",
        modality="Therapeutics / ADMET",
        provider="Google Health AI / Local Ollama / HF",
        description="Small-molecule ADMET, toxicity, PK, and clinical trial success prediction on TDC tasks.",
        env_endpoint="TXGEMMA_API_URL",
        env_key="HF_TOKEN",
        default_endpoint="",
        docs_url="https://huggingface.co/collections/google/txgemma",
        capabilities=("admet", "toxicity", "smiles_qa"),
    ),
    "cell2sentence": BioModelSpec(
        id="cell2sentence",
        name="Cell2Sentence / CellGemma",
        modality="Single-Cell Transcriptomics",
        provider="Yale / Google (self-hosted or HF)",
        description="LLM reasoning over single-cell RNA-seq rank-ordered gene sentences for annotation & perturbation.",
        env_endpoint="CELL2SENTENCE_API_URL",
        env_key="HF_TOKEN",
        default_endpoint="",
        docs_url="https://github.com/vandijklab/cell2sentence",
        capabilities=("cell_annotation", "perturbation_prediction"),
    ),
}


def list_models() -> list[dict[str, Any]]:
    """Return every registered Bio-Model with its real configuration status (Zero-Facade)."""
    out: list[dict[str, Any]] = []
    for spec in REGISTRY.values():
        endpoint = (os.getenv(spec.env_endpoint) or spec.default_endpoint).strip()
        has_key = bool((os.getenv(spec.env_key) or "").strip())
        if spec.id == "alphafold3" and endpoint.startswith("https://alphafold.ebi.ac.uk"):
            status = "ready"
            note = "Public AlphaFold DB lookup ready (no API key required)."
        elif not endpoint:
            status = "endpoint_required"
            note = f"Set {spec.env_endpoint} (and {spec.env_key} if required) to enable live inference."
        elif not has_key:
            status = "key_required"
            note = f"Endpoint set; configure {spec.env_key} to authenticate."
        else:
            status = "ready"
            note = "Endpoint and credentials configured."
        d = asdict(spec)
        d.update({
            "endpoint_configured": bool(endpoint),
            "key_configured": has_key,
            "status": status,
            "note": note,
            "capabilities": list(spec.capabilities),
        })
        out.append(d)
    return out


def probe_model(model_id: str, *, timeout: float = 4.0, client: httpx.Client | None = None) -> dict[str, Any]:
    """Perform a real, non-destructive HTTP reachability check for a Bio-Model."""
    spec = REGISTRY.get(model_id)
    if spec is None:
        return {"ok": False, "model_id": model_id, "status": "not_found", "error": "Unknown model ID"}
    endpoint = (os.getenv(spec.env_endpoint) or spec.default_endpoint).strip()
    if not endpoint:
        return {
            "ok": False,
            "model_id": model_id,
            "status": "endpoint_required",
            "error": f"Configure {spec.env_endpoint} first.",
        }
    test_url = f"{endpoint.rstrip('/')}/P04637" if model_id == "alphafold3" and "alphafold.ebi.ac.uk" in endpoint else endpoint
    t0 = time.perf_counter()
    close_client = client is None
    cli = client or httpx.Client(timeout=timeout, follow_redirects=True)
    try:
        resp = cli.get(test_url)
        ms = round((time.perf_counter() - t0) * 1000.0, 1)
        return {
            "ok": 200 <= resp.status_code < 400,
            "model_id": model_id,
            "http_status": resp.status_code,
            "latency_ms": ms,
            "status": "online" if 200 <= resp.status_code < 400 else ("key_required" if resp.status_code in (401, 403) else "unreachable"),
        }
    except Exception as e:
        ms = round((time.perf_counter() - t0) * 1000.0, 1)
        return {"ok": False, "model_id": model_id, "latency_ms": ms, "status": "unreachable", "error": f"{type(e).__name__}: {e}"}
    finally:
        if close_client:
            cli.close()
