"""Progressive Skill & Connector Pre-Router (`select_skills` pattern from Open-Science).

Instead of stuffing dozens of skill guides and 40+ connector schemas into every system prompt
(burning 20k-40k input tokens and hurting tool selection accuracy), `select_for_query()` picks
the 0-3 most relevant skills and 0-4 most relevant fast connectors for the current user prompt.
"""

from __future__ import annotations

import re
from typing import Any, Callable

from biomni_ui.tools import fast_connectors

_TOKEN_RE = re.compile(r"[a-z0-9_+-]{2,}|[\u4e00-\u9fff]{2,}", re.I)

# High-precision bilingual domain keywords -> connector IDs
_DOMAIN_HINTS: dict[str, tuple[str, ...]] = {
    "pubmed": ("pubmed_search", "europepmc_search"),
    "paper": ("pubmed_search", "openalex_search", "expand_citations", "verify_dois"),
    "literature": ("pubmed_search", "europepmc_search", "openalex_search", "expand_citations"),
    "文献": ("pubmed_search", "europepmc_search", "openalex_search", "expand_citations"),
    "论文": ("pubmed_search", "openalex_search", "verify_dois"),
    "引文": ("expand_citations", "verify_dois", "crossref_lookup"),
    "doi": ("verify_dois", "expand_citations", "crossref_lookup"),
    "preprint": ("europepmc_search", "biorxiv_recent", "arxiv_search"),
    "biorxiv": ("biorxiv_recent", "europepmc_search"),
    "arxiv": ("arxiv_search",),
    "protein": ("uniprot_search", "uniprot_entry", "pdb_entry", "alphafold_prediction"),
    "蛋白": ("uniprot_search", "uniprot_entry", "alphafold_prediction"),
    "uniprot": ("uniprot_search", "uniprot_entry"),
    "pdb": ("pdb_entry", "alphafold_prediction"),
    "structure": ("pdb_entry", "alphafold_prediction"),
    "结构": ("pdb_entry", "alphafold_prediction"),
    "alphafold": ("alphafold_prediction", "pdb_entry"),
    "variant": ("clinvar_search", "ensembl_vep", "gnomad_gene"),
    "mutation": ("clinvar_search", "ensembl_vep", "cbioportal_studies"),
    "突变": ("clinvar_search", "ensembl_vep", "gnomad_gene"),
    "clinvar": ("clinvar_search",),
    "gnomad": ("gnomad_gene",),
    "gwas": ("gwas_associations",),
    "gene": ("ensembl_gene", "hgnc_gene", "mygene_query"),
    "基因": ("ensembl_gene", "hgnc_gene", "mygene_query"),
    "ensembl": ("ensembl_gene", "ensembl_vep"),
    "pathway": ("reactome_pathways", "enrichr_enrichment", "kegg_search"),
    "通路": ("reactome_pathways", "enrichr_enrichment", "kegg_search"),
    "enrichment": ("enrichr_enrichment", "reactome_pathways"),
    "富集": ("enrichr_enrichment", "reactome_pathways"),
    "ppi": ("string_interactions",),
    "interaction": ("string_interactions", "dgidb_interactions"),
    "drug": ("chembl_molecule", "opentargets_target", "openfda_drug_label", "dgidb_interactions"),
    "药物": ("chembl_molecule", "opentargets_target", "openfda_drug_label", "clinicaltrials_search"),
    "target": ("chembl_target", "opentargets_target", "dgidb_interactions"),
    "靶点": ("chembl_target", "opentargets_target", "dgidb_interactions"),
    "chembl": ("chembl_target", "chembl_molecule"),
    "smiles": ("pubchem_compound", "chembl_molecule"),
    "compound": ("pubchem_compound", "chembl_molecule"),
    "trial": ("clinicaltrials_search", "clinicaltrials_study"),
    "临床试验": ("clinicaltrials_search", "clinicaltrials_study"),
    "nct": ("clinicaltrials_study", "clinicaltrials_search"),
    "cancer": ("cbioportal_studies", "opentargets_target"),
    "肿瘤": ("cbioportal_studies", "opentargets_target", "clinicaltrials_search"),
    "tcga": ("cbioportal_studies",),
    "cell line": ("cellosaurus_search",),
    "细胞系": ("cellosaurus_search",),
    "geo": ("geo_search",),
    "rna-seq": ("geo_search", "enrichr_enrichment"),
    "scrna": ("geo_search",),
    "单细胞": ("geo_search",),
    "ontology": ("ols_ontology",),
    "news": ("exa_web_search",),
    "latest": ("exa_web_search", "pubmed_search"),
    "最新": ("exa_web_search", "pubmed_search"),
    "公司": ("exa_web_search", "clinicaltrials_search"),
    "管线": ("exa_web_search", "clinicaltrials_search", "opentargets_target"),
}


def _tokens(text: str) -> set[str]:
    return {m.group(0).lower() for m in _TOKEN_RE.finditer(text or "")}


def select_connectors(query: str, max_items: int = 4) -> list[str]:
    """Select the top 0..max_items fast connectors for a prompt (zero extra LLM latency)."""
    q = (query or "").strip().lower()
    if not q:
        return []
    scores: dict[str, float] = {}
    qtoks = _tokens(q)

    # 1. High-precision bilingual hint hits
    for kw, cids in _DOMAIN_HINTS.items():
        if kw in q:
            for rank, cid in enumerate(cids):
                scores[cid] = scores.get(cid, 0.0) + (3.0 - rank * 0.4)

    # 2. Direct token overlap against connector registry metadata
    for cid, spec in fast_connectors.REGISTRY.items():
        hay = _tokens(f"{cid} {spec.domain} {spec.description} {spec.use_when}")
        overlap = len(qtoks & hay)
        if overlap:
            scores[cid] = scores.get(cid, 0.0) + overlap * 1.2

    # 3. Direct identifier detectors (NCT, PMID, DOI, PDB, UniProt, ENSG)
    if re.search(r"\bNCT\d{8}\b", query, re.I):
        scores["clinicaltrials_study"] = scores.get("clinicaltrials_study", 0.0) + 8.0
    if re.search(r"\b10\.\d{4,9}/\S+", query):
        scores["verify_dois"] = scores.get("verify_dois", 0.0) + 6.0
        scores["expand_citations"] = scores.get("expand_citations", 0.0) + 5.0
    if re.search(r"\bENSG\d{11}\b", query):
        scores["opentargets_target"] = scores.get("opentargets_target", 0.0) + 7.0

    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    return [cid for cid, sc in ranked if sc >= 1.2][:max_items]


def select_skills(query: str, catalog: list[dict[str, Any]], max_items: int = 3) -> list[str]:
    """Select 0..3 applicable skills from a compact catalog [{id, title, description, tags}]."""
    q = (query or "").strip().lower()
    if not q or not catalog:
        return []
    qtoks = _tokens(q)
    scored: list[tuple[float, str]] = []
    for item in catalog:
        sid = str(item.get("id") or "").strip()
        if not sid:
            continue
        blob = f"{sid} {item.get('title', '')} {item.get('name', '')} {item.get('description', '')} {' '.join(item.get('tags') or [])}"
        htoks = _tokens(blob)
        overlap = len(qtoks & htoks)
        bonus = 2.0 if sid.lower() in q else 0.0
        score = overlap + bonus
        if score >= 1.5:
            scored.append((score, sid))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [sid for _, sid in scored[:max_items]]


def _render_skill_manual(sid: str, skill: dict[str, Any]) -> str:
    """Format a loaded skill record into a compact agent manual."""
    from biomni_ui.skills import skills as _skills_mod

    body = str(skill.get("body") or "").strip()
    if not body:
        return ""
    meta = {k: str(skill.get(k) or "") for k in _skills_mod.FIELDS}
    if not meta.get("title"):
        meta["title"] = str(skill.get("title") or skill.get("name") or sid)
    return _skills_mod.render_for_agent(meta, body).strip()


def render_routed_context(
    query: str,
    skill_catalog: list[dict[str, Any]] | None = None,
    *,
    skill_loader: Callable[[str], dict[str, Any] | None] | None = None,
    max_manual_chars: int = 6000,
) -> dict[str, Any]:
    """Return routed connectors, routed skills, and the compact progressive doc snippet."""
    cids = select_connectors(query, max_items=4)
    sids = select_skills(query, skill_catalog or [], max_items=3)
    connector_doc = fast_connectors.render_connector_skill_doc(cids) if cids else ""

    manuals: list[str] = []
    manual_chars = 0
    budget = max(0, min(int(max_manual_chars), 6000))
    if skill_loader is not None and sids and budget > 0:
        for sid in sids:
            try:
                loaded = skill_loader(sid)
            except Exception:
                loaded = None
            if not isinstance(loaded, dict) or loaded.get("enabled") is False:
                continue
            rendered = _render_skill_manual(sid, loaded)
            if not rendered:
                continue
            sep = 2 if manuals else 0
            remaining = budget - manual_chars - sep
            if remaining <= 0:
                break
            if len(rendered) <= remaining:
                manuals.append(rendered)
                manual_chars += sep + len(rendered)
            elif remaining >= 80:
                suffix = "\n...(truncated)"
                trimmed = rendered[: max(0, remaining - len(suffix))].rstrip() + suffix
                manuals.append(trimmed)
                manual_chars += sep + len(trimmed)
                break
            else:
                break

    manual_block = "\n\n".join(manuals)
    manual_chars = len(manual_block)
    if connector_doc and manual_block:
        prompt_snippet = f"{connector_doc}\n\n## Routed Skill Manuals\n{manual_block}"
    elif manual_block:
        prompt_snippet = f"## Routed Skill Manuals\n{manual_block}"
    else:
        prompt_snippet = connector_doc

    return {
        "connectors": cids,
        "skills": sids,
        "prompt_snippet": prompt_snippet,
        "manual_chars": manual_chars,
    }
