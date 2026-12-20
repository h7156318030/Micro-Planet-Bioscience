"""2026 Biomedical Foundation Model Hub (M7).

Zero-bloat HTTP adapter registry for modern bio-foundation models — never bundles
multi-GB weights into the desktop installer. Honestly reports whether each model
endpoint / API key is configured and probes live reachability.
"""

from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import httpx

SECRETS_FILE = Path(__file__).resolve().parents[2] / "ui_data" / "secrets" / "bio_hub.json"
_LOCK = threading.Lock()


def _secrets_path(secrets_file: str | Path | None = None) -> Path:
    return Path(secrets_file) if secrets_file is not None else SECRETS_FILE


def _load_saved_config(secrets_file: str | Path | None = None) -> dict[str, dict[str, str]]:
    path = _secrets_path(secrets_file)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {
                str(k): {str(fk): str(fv) for fk, fv in v.items() if isinstance(fv, str)}
                for k, v in raw.items()
                if isinstance(v, dict)
            }
    except (OSError, ValueError):
        pass
    return {}


def _save_config_file(data: dict[str, dict[str, str]], secrets_file: str | Path | None = None) -> None:
    path = _secrets_path(secrets_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def mask_api_key(key: str) -> str:
    k = (key or "").strip()
    if not k:
        return ""
    if len(k) <= 4:
        return "••••"
    return f"••••{k[-4:]}"


def _resolve_model_creds(spec: BioModelSpec, secrets_file: str | Path | None = None) -> dict[str, str]:
    saved = _load_saved_config(secrets_file).get(spec.id, {})
    saved_ep = (saved.get("endpoint") or "").strip()
    env_ep = (os.getenv(spec.env_endpoint) or "").strip()
    default_ep = spec.default_endpoint.strip()
    if saved_ep:
        endpoint, ep_source = saved_ep, "config"
    elif env_ep:
        endpoint, ep_source = env_ep, "env"
    elif default_ep:
        endpoint, ep_source = default_ep, "default"
    else:
        endpoint, ep_source = "", "none"

    saved_key = (saved.get("api_key") or "").strip()
    env_key = (os.getenv(spec.env_key) or "").strip()
    if saved_key:
        api_key, key_source = saved_key, "config"
    elif env_key:
        api_key, key_source = env_key, "env"
    else:
        api_key, key_source = "", "none"

    return {
        "endpoint": endpoint,
        "endpoint_source": ep_source,
        "api_key": api_key,
        "key_source": key_source,
    }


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


def _model_public_dict(spec: BioModelSpec, secrets_file: str | Path | None = None) -> dict[str, Any]:
    creds = _resolve_model_creds(spec, secrets_file=secrets_file)
    endpoint = creds["endpoint"]
    api_key = creds["api_key"]
    has_key = bool(api_key)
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
        "endpoint": endpoint,
        "endpoint_source": creds["endpoint_source"],
        "endpoint_configured": bool(endpoint),
        "key_configured": has_key,
        "has_key": has_key,
        "key_preview": mask_api_key(api_key),
        "key_source": creds["key_source"],
        "status": status,
        "note": note,
        "capabilities": list(spec.capabilities),
    })
    return d


def list_models(*, secrets_file: str | Path | None = None) -> list[dict[str, Any]]:
    """Return every registered Bio-Model with its real configuration status (Zero-Facade, masked keys)."""
    return [_model_public_dict(spec, secrets_file=secrets_file) for spec in REGISTRY.values()]


def configure_model(
    model_id: str,
    *,
    endpoint: str | None = None,
    api_key: str | None = None,
    clear_key: bool = False,
    secrets_file: str | Path | None = None,
) -> dict[str, Any]:
    """Persist per-model endpoint / API key overrides under ui_data/secrets/bio_hub.json."""
    spec = REGISTRY.get(model_id)
    if spec is None:
        raise KeyError(f"Unknown model ID: {model_id}")

    with _LOCK:
        cfg = _load_saved_config(secrets_file)
        cur = dict(cfg.get(model_id) or {})

        if endpoint is not None:
            ep = endpoint.strip()
            if not ep:
                cur.pop("endpoint", None)
            else:
                if not (ep.startswith("http://") or ep.startswith("https://")):
                    raise ValueError("Endpoint must start with http:// or https://")
                cur["endpoint"] = ep

        if clear_key:
            cur.pop("api_key", None)
        elif api_key is not None and api_key.strip():
            cur["api_key"] = api_key.strip()

        if cur:
            cfg[model_id] = cur
        else:
            cfg.pop(model_id, None)
        _save_config_file(cfg, secrets_file)

    return _model_public_dict(spec, secrets_file=secrets_file)


def probe_model(
    model_id: str,
    *,
    timeout: float = 4.0,
    client: httpx.Client | None = None,
    secrets_file: str | Path | None = None,
) -> dict[str, Any]:
    """Perform a real, non-destructive HTTP reachability check for a Bio-Model."""
    spec = REGISTRY.get(model_id)
    if spec is None:
        return {"ok": False, "model_id": model_id, "status": "not_found", "error": "Unknown model ID"}
    creds = _resolve_model_creds(spec, secrets_file=secrets_file)
    endpoint = creds["endpoint"]
    api_key = creds["api_key"]
    if not endpoint:
        return {
            "ok": False,
            "model_id": model_id,
            "status": "endpoint_required",
            "error": f"Configure {spec.env_endpoint} first.",
        }
    test_url = f"{endpoint.rstrip('/')}/P04637" if model_id == "alphafold3" and "alphafold.ebi.ac.uk" in endpoint else endpoint
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    t0 = time.perf_counter()
    close_client = client is None
    cli = client or httpx.Client(timeout=timeout, follow_redirects=True)
    try:
        resp = cli.get(test_url, headers=headers)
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


_KEY_REQUIRED_MODELS = {"alphagenome", "evo-2", "esm3"}


def _build_adapter_request(model_id: str, endpoint: str, api_key: str, payload: dict[str, Any]) -> tuple[str, str, dict[str, str], dict[str, Any] | None]:
    """Return (method, url, headers, json_body) for each Bio-Model adapter."""
    headers: dict[str, str] = {"Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    if model_id == "alphafold3":
        if "alphafold.ebi.ac.uk" in endpoint:
            uid = str(payload.get("uniprot_id") or payload.get("accession") or payload.get("id") or "").strip().upper()
            if not uid:
                raise ValueError("Provide a UniProt accession ID (e.g., P04637).")
            return "GET", f"{endpoint.rstrip('/')}/{uid}", {"Accept": "application/json"}, None
        body = {
            "uniprot_id": payload.get("uniprot_id") or "",
            "sequence": payload.get("sequence") or "",
            "sequences": payload.get("sequences") or ([] if not payload.get("sequence") else [{"proteinChain": {"sequence": payload["sequence"]}}]),
            "ligands": payload.get("ligands") or [],
        }
        return "POST", endpoint, headers, {**body, **{k: v for k, v in payload.items() if k not in body}}

    if model_id == "boltz-2":
        sequences = payload.get("sequences")
        if not sequences and payload.get("sequence"):
            sequences = [{"protein": {"id": "A", "sequence": str(payload["sequence"])}}]
        ligands = payload.get("ligands")
        if not ligands and payload.get("smiles"):
            ligands = [{"ligand": {"id": "B", "smiles": str(payload["smiles"])}}]
        body = {
            "sequences": sequences or [],
            "ligands": ligands or [],
            "predict_affinity": bool(payload.get("predict_affinity", True)),
        }
        return "POST", endpoint, headers, {**body, **{k: v for k, v in payload.items() if k not in body}}

    if model_id == "alphagenome":
        if api_key:
            headers["x-goog-api-key"] = api_key
        body = {
            "chromosome": str(payload.get("chromosome") or payload.get("chrom") or "chr17"),
            "position": int(payload.get("position") or payload.get("pos") or 7674220),
            "ref": str(payload.get("ref") or "C"),
            "alt": str(payload.get("alt") or "T"),
            "organism": str(payload.get("organism") or "human"),
            "outputs": list(payload.get("outputs") or ["RNA_SEQ", "SPLICE", "ATAC"]),
        }
        return "POST", endpoint, headers, {**body, **{k: v for k, v in payload.items() if k not in body}}

    if model_id == "evo-2":
        body = {
            "sequence": str(payload.get("sequence") or payload.get("dna") or ""),
            "num_tokens": int(payload.get("num_tokens") or 128),
            "temperature": float(payload.get("temperature") or 1.0),
            "enable_sampled_probs": bool(payload.get("enable_sampled_probs", False)),
        }
        return "POST", endpoint, headers, {**body, **{k: v for k, v in payload.items() if k not in body}}

    if model_id == "esm3":
        body = {
            "sequence": str(payload.get("sequence") or ""),
            "task": str(payload.get("task") or "embeddings"),
            "num_steps": int(payload.get("num_steps") or 8),
        }
        return "POST", endpoint, headers, {**body, **{k: v for k, v in payload.items() if k not in body}}

    if model_id == "txgemma":
        smiles = str(payload.get("smiles") or "")
        prompt = str(payload.get("prompt") or (f"Predict ADMET and toxicity properties for SMILES: {smiles}" if smiles else ""))
        body = {
            "smiles": smiles,
            "task": str(payload.get("task") or "admet"),
            "prompt": prompt,
            "inputs": payload.get("inputs") or prompt or smiles,
        }
        return "POST", endpoint, headers, {**body, **{k: v for k, v in payload.items() if k not in body}}

    # cell2sentence
    body = {
        "cell_sentence": str(payload.get("cell_sentence") or payload.get("genes") or ""),
        "task": str(payload.get("task") or "cell_annotation"),
        "tissue": str(payload.get("tissue") or ""),
        "organism": str(payload.get("organism") or "Homo sapiens"),
    }
    return "POST", endpoint, headers, {**body, **{k: v for k, v in payload.items() if k not in body}}


def infer_model(
    model_id: str,
    payload: dict[str, Any],
    *,
    timeout: float = 30.0,
    client: httpx.Client | None = None,
    secrets_file: str | Path | None = None,
) -> dict[str, Any]:
    """Run live inference / lookup against a configured Bio-Model endpoint."""
    spec = REGISTRY.get(model_id)
    if spec is None:
        return {"ok": False, "model_id": model_id, "status": "not_found", "error": "Unknown model ID"}

    creds = _resolve_model_creds(spec, secrets_file=secrets_file)
    endpoint = creds["endpoint"]
    api_key = creds["api_key"]

    if not endpoint:
        return {
            "ok": False,
            "model_id": model_id,
            "status": "endpoint_required",
            "guidance": f"Set {spec.env_endpoint} (or configure an endpoint in Settings -> Models) to enable {spec.name}.",
            "docs_url": spec.docs_url,
            "error": f"Endpoint not configured for {spec.name}.",
        }

    if model_id in _KEY_REQUIRED_MODELS and not api_key:
        return {
            "ok": False,
            "model_id": model_id,
            "status": "key_required",
            "guidance": f"Configure {spec.env_key} in Settings -> Models to authenticate with {spec.name}.",
            "docs_url": spec.docs_url,
            "error": f"API key required for {spec.name}.",
        }

    try:
        method, url, headers, json_body = _build_adapter_request(model_id, endpoint, api_key, payload or {})
    except ValueError as e:
        return {
            "ok": False,
            "model_id": model_id,
            "status": "invalid_input",
            "error": str(e),
            "docs_url": spec.docs_url,
        }

    t0 = time.perf_counter()
    close_client = client is None
    cli = client or httpx.Client(timeout=timeout, follow_redirects=True)
    try:
        resp = cli.get(url, headers=headers) if method == "GET" else cli.post(url, headers=headers, json=json_body)
        ms = round((time.perf_counter() - t0) * 1000.0, 1)

        if resp.status_code in (401, 403):
            return {
                "ok": False,
                "model_id": model_id,
                "http_status": resp.status_code,
                "latency_ms": ms,
                "status": "key_required",
                "guidance": f"Authentication rejected (HTTP {resp.status_code}). Verify {spec.env_key} in Settings -> Models.",
                "docs_url": spec.docs_url,
                "error": f"HTTP {resp.status_code} unauthorized",
            }
        if resp.status_code == 429:
            return {
                "ok": False,
                "model_id": model_id,
                "http_status": 429,
                "latency_ms": ms,
                "status": "rate_limited",
                "retry_after": resp.headers.get("Retry-After", ""),
                "guidance": "Upstream API rate limit exceeded; please retry after cooldown.",
                "docs_url": spec.docs_url,
                "error": "HTTP 429 rate limited",
            }
        if resp.status_code == 404:
            return {
                "ok": False,
                "model_id": model_id,
                "http_status": 404,
                "latency_ms": ms,
                "status": "not_found",
                "docs_url": spec.docs_url,
                "error": f"Resource not found at {url}",
            }
        if resp.status_code >= 400:
            return {
                "ok": False,
                "model_id": model_id,
                "http_status": resp.status_code,
                "latency_ms": ms,
                "status": "upstream_error",
                "docs_url": spec.docs_url,
                "error": f"HTTP {resp.status_code}: {resp.text[:240]}",
            }

        try:
            data = resp.json()
        except ValueError:
            data = {"text": resp.text[:2000]}

        out: dict[str, Any] = {
            "ok": True,
            "model_id": model_id,
            "status": "ok",
            "http_status": resp.status_code,
            "latency_ms": ms,
            "data": data,
        }
        if model_id == "alphafold3" and isinstance(data, list) and data and isinstance(data[0], dict):
            entry = data[0]
            out["summary"] = {
                "entry_id": entry.get("entryId") or entry.get("uniprotAccession"),
                "gene": entry.get("gene"),
                "organism": entry.get("organismScientificName"),
                "description": entry.get("uniprotDescription"),
                "cif_url": entry.get("cifUrl"),
                "pdb_url": entry.get("pdbUrl"),
                "pae_image_url": entry.get("paeImageUrl"),
                "plddt": entry.get("globalMetricValue"),
                "version": entry.get("latestVersion"),
            }
        return out
    except httpx.TimeoutException as e:
        ms = round((time.perf_counter() - t0) * 1000.0, 1)
        return {
            "ok": False,
            "model_id": model_id,
            "latency_ms": ms,
            "status": "timeout",
            "guidance": "The upstream endpoint timed out. Retry or check endpoint health.",
            "docs_url": spec.docs_url,
            "error": f"Timeout: {e}",
        }
    except httpx.RequestError as e:
        ms = round((time.perf_counter() - t0) * 1000.0, 1)
        return {
            "ok": False,
            "model_id": model_id,
            "latency_ms": ms,
            "status": "unreachable",
            "guidance": "Could not reach the configured endpoint URL.",
            "docs_url": spec.docs_url,
            "error": f"{type(e).__name__}: {e}",
        }
    finally:
        if close_client:
            cli.close()
