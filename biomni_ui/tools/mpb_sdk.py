"""Code-Mode Biomedical SDK (`mpb`) — pre-injected into every Python kernel step.

Enables Programmatic Tool Calling (Anthropic PTC / Cloudflare Code Mode style):
instead of making N sequential LLM round-trips to query databases one by one,
the model executes a single Python block that fans out concurrently via
`mpb.parallel({...})`, filters/aggregates raw records in code, and returns only
the concise, citation-grounded result.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable

from biomni_ui import dbtools, lit


def parallel(tasks: dict[str, Callable[[], Any]], *, max_workers: int = 8) -> dict[str, Any]:
    """Run named zero-arg callables concurrently and return {name: result_or_error}.

    Failures in one task are returned as an error string without aborting siblings.
    """
    if not tasks:
        return {}
    try:
        from biomni_ui.core import perf_stats

        perf_stats.record_parallel(len(tasks))
    except Exception:
        pass

    workers = max(1, min(int(max_workers or 8), len(tasks), 16))
    results: dict[str, Any] = {}
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="mpb-sdk") as ex:
        fmap = {ex.submit(fn): name for name, fn in tasks.items()}
        for fut in as_completed(fmap):
            name = fmap[fut]
            try:
                results[name] = fut.result()
            except Exception as e:
                results[name] = f"Error ({type(e).__name__}): {str(e)[:200]}"
    # Preserve insertion order of input dict for deterministic output
    return {k: results[k] for k in tasks}


# ---- Literature helpers ----

def pubmed(query: str, max_results: int = 10) -> str:
    return lit.pubmed_search(query, max_results=max_results)


def openalex(query: str, max_results: int = 8) -> str:
    return dbtools.openalex_works(query, max_results=max_results)


# ---- Biomedical database wrappers (all backed by shared pooled Sessions & TTL cache) ----

def open_targets(query: str, kind: str = "disease", top: int = 15) -> str:
    return dbtools.open_targets(query, kind=kind, top=top)


def tractability(gene: str) -> str:
    return dbtools.target_tractability(gene)


def clinical_trials(condition: str, intervention: str = "", status: str = "", max_results: int = 15) -> str:
    return dbtools.clinical_trials(condition, intervention=intervention, status=status, max_results=max_results)


def chembl(target: str, max_results: int = 15, standard_type: str = "IC50") -> str:
    return dbtools.chembl_target_compounds(target, max_results=max_results, standard_type=standard_type)


def gnomad(gene: str) -> str:
    return dbtools.gnomad_constraint(gene)


def clinvar(gene: str, max_results: int = 10) -> str:
    return dbtools.clinvar_variants(gene, max_results=max_results)


def uniprot(query: str, max_results: int = 5) -> str:
    return dbtools.uniprot_lookup(query, max_results=max_results)


def pdb(query: str, max_results: int = 5) -> str:
    return dbtools.pdb_structures(query, max_results=max_results)


def alphafold(uniprot_id: str) -> str:
    return dbtools.alphafold_structure(uniprot_id)


def gtex(gene: str, top: int = 12) -> str:
    return dbtools.gtex_expression(gene, top=top)


def hpa(gene: str) -> str:
    return dbtools.hpa_expression(gene)


def reactome(gene_or_term: str, max_results: int = 10) -> str:
    return dbtools.reactome_pathways(gene_or_term, max_results=max_results)


def string_ppi(gene: str, limit: int = 15, species: int = 9606) -> str:
    return dbtools.string_interactions(gene, limit=limit, species=species)


def fda_ae(drug: str, top: int = 15) -> str:
    return dbtools.fda_adverse_events(drug, top=top)


def pubchem(name: str) -> str:
    return dbtools.pubchem_compound(name)


def geo(query: str, max_results: int = 10, entry_type: str = "gse") -> str:
    return dbtools.geo_search(query, max_results=max_results, entry_type=entry_type)


def mygene(query: str, max_results: int = 5) -> str:
    return dbtools.mygene_lookup(query, max_results=max_results)


def cbioportal(keyword: str, max_results: int = 15) -> str:
    return dbtools.cbioportal_studies(keyword, max_results=max_results)


def interpro(uniprot_id: str, max_results: int = 25) -> str:
    return dbtools.interpro_domains(uniprot_id, max_results=max_results)


def enrichr(genes: str, library: str = "GO_Biological_Process_2023", max_results: int = 15) -> str:
    return dbtools.enrichr_enrichment(genes, library=library, max_results=max_results)


def dgidb(gene: str, max_results: int = 15) -> str:
    return dbtools.dgidb_interactions(gene, max_results=max_results)


SDK_BRIEF = (
    "Code Mode (`mpb` is pre-loaded in `python`): for 2+ database/literature lookups or batch filtering, "
    "run ONE `python` step with `mpb.parallel({'k1': lambda: mpb.pubmed(...), 'k2': lambda: mpb.open_targets(...), ...})` "
    "to query concurrently, filter in Python, and print only the concise cited summary. "
    "Available `mpb` helpers: pubmed, openalex, open_targets, tractability, clinical_trials, chembl, gnomad, clinvar, "
    "uniprot, pdb, alphafold, gtex, hpa, reactome, string_ppi, fda_ae, pubchem, geo, mygene, cbioportal, interpro, enrichr, dgidb."
)


def help() -> str:  # noqa: A001
    return SDK_BRIEF
