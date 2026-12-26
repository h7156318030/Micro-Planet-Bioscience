"""Code-Mode Biomedical SDK (`mpb`) — pre-injected into every Python kernel step.

Enables Programmatic Tool Calling (Anthropic PTC / Cloudflare Code Mode style):
instead of making N sequential LLM round-trips to query databases one by one,
the model executes a single Python block that fans out concurrently via
`mpb.parallel({...})`, filters/aggregates raw records in code, and returns only
the concise, citation-grounded result.
"""

from __future__ import annotations

import importlib.util
import types
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable

from biomni_ui import dbtools, lit

CUSTOM_TOOLS_DIR = Path(__file__).resolve().parents[2] / "ui_data" / "custom_tools"
custom = types.SimpleNamespace()


def load_custom_tools(*, tools_dir: Path | None = None) -> list[str]:
    """Dynamically load/hot-reload user-authored Python tools from ui_data/custom_tools/ into mpb.custom."""
    target = tools_dir if tools_dir is not None else CUSTOM_TOOLS_DIR
    loaded: list[str] = []
    # Clear previous entries so deletions are reflected immediately
    for attr in list(vars(custom).keys()):
        delattr(custom, attr)
    if not target.is_dir():
        return loaded
    for p in sorted(target.glob("*.py")):
        if p.name.startswith("_"):
            continue
        mod_name = f"mpb_custom_{p.stem}"
        try:
            spec = importlib.util.spec_from_file_location(mod_name, str(p))
            if spec is None or spec.loader is None:
                continue
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            setattr(custom, p.stem, mod)
            loaded.append(p.stem)
        except Exception:
            continue
    return loaded


load_custom_tools()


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


def fda_label(drug: str) -> str:
    from biomni_ui.tools import fast_connectors

    return fast_connectors.fda_drug_label(drug)


def paper_abstracts(pmids: str | list[str]) -> str:
    ids = pmids if isinstance(pmids, list) else [x.strip() for x in str(pmids).replace(";", ",").split(",") if x.strip()]
    return lit.paper_abstracts(ids)


def trial_details(nct_id: str) -> str:
    from biomni_ui.tools import fast_connectors

    res = fast_connectors.call_connector("clinicaltrials_study", {"nct_id": str(nct_id).strip().upper()})
    return str(res)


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


# ---- Literature original figures & Office document builders ----

def paper_figures(paper: str, out_dir: str = "figures", max_figures: int = 12) -> str:
    """Download original high-res figures & captions of an open-access PMC/PMID/DOI paper into PNGs."""
    from biomni_ui import paper_figures as _pf

    return _pf.paper_figures(paper, out_dir=out_dir, max_figures=max_figures)


def make_deck(
    title: str,
    slides: list[dict[str, Any]],
    filename: str = "",
    subtitle: str = "",
    theme: str = "light",
    accent: str = "",
) -> str:
    """Create a polished .pptx presentation (supports Chinese text and embedded PNG figures)."""
    from biomni_ui import report as _report

    return _report.make_deck(title, slides, filename=filename, subtitle=subtitle, theme=theme, accent=accent)


def make_docx(
    title: str,
    sections: list[dict[str, Any]],
    filename: str = "",
    subtitle: str = "",
    summary: str = "",
    sources: list[str] | None = None,
) -> str:
    """Create a formatted Word (.docx) report (supports headings, tables, embedded PNGs, Chinese text)."""
    from biomni_ui import office as _office

    return _office.make_docx(title, sections, filename=filename, subtitle=subtitle, summary=summary, sources=sources)


def make_xlsx(sheets: list[dict[str, Any]], filename: str = "") -> str:
    """Create a multi-sheet formatted Excel (.xlsx) workbook."""
    from biomni_ui import office as _office

    return _office.make_xlsx(sheets, filename=filename)


def make_pdf(
    title: str,
    sections: list[dict[str, Any]],
    filename: str = "",
    subtitle: str = "",
    summary: str = "",
    sources: list[str] | None = None,
) -> str:
    """Create an A4 PDF report (supports Chinese text, tables, and embedded PNGs)."""
    from biomni_ui import office as _office

    return _office.make_pdf(title, sections, filename=filename, subtitle=subtitle, summary=summary, sources=sources)


def read_office(path: str, sheet: str = "", max_chars: int = 30000) -> str:
    """Read text/tables from a .docx, .xlsx, .pptx, .pdf, .csv, or .tsv file."""
    from biomni_ui import office as _office

    return _office.read_office(path, sheet=sheet, max_chars=max_chars)


SDK_BRIEF = (
    "Code Mode (`mpb` is pre-loaded in `python`, and `import mpb` also works): for 2+ database/literature lookups or batch filtering, "
    "run ONE `python` step with `mpb.parallel({'k1': lambda: mpb.pubmed(...), 'k2': lambda: mpb.fda_label(...), ...})` "
    "to query concurrently, filter in Python, and print only the concise cited summary. "
    "Available `mpb` helpers: pubmed, paper_abstracts, openalex, open_targets, tractability, clinical_trials, trial_details, "
    "chembl, gnomad, clinvar, uniprot, pdb, alphafold, gtex, hpa, reactome, string_ppi, fda_label, fda_ae, pubchem, geo, "
    "mygene, cbioportal, interpro, enrichr, dgidb. "
    "For open-access paper figures use `mpb.paper_figures(pmid_or_pmcid)` (downloads original PMC PNGs + captions; never `import fitz` on Windows, use `pdfplumber` or `PyPDF2` if reading local PDFs). "
    "For Office deliverables use `mpb.make_deck` (.pptx), `mpb.make_docx` (.docx), `mpb.make_xlsx` (.xlsx), `mpb.make_pdf` (.pdf), `mpb.read_office`."
)


def help() -> str:  # noqa: A001
    return SDK_BRIEF
