"""Code-Mode Biomedical SDK (`mpb`) — pre-injected into every Python kernel step.

Enables Programmatic Tool Calling (Anthropic PTC / Cloudflare Code Mode style):
instead of making N sequential LLM round-trips to query databases one by one,
the model executes a single Python block that fans out concurrently via
`mpb.parallel({...})`, filters/aggregates raw records in code, and returns only
the concise, citation-grounded result.
"""

from __future__ import annotations

import importlib.util
import re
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

def pubmed(query: str, max_results: int = 10, limit: int | None = None) -> str:
    return lit.pubmed_search(query, max_results=int(limit if limit is not None else max_results))


def web_search(query: str, max_results: int = 8, limit: int | None = None) -> str:
    """Web search fallback usable directly from Code Mode (`mpb.web_search`)."""
    from biomni_ui import web as _web

    return str(_web.web_search(str(query).strip(), max_results=int(limit if limit is not None else max_results)))


def openalex(query: str, max_results: int = 8, limit: int | None = None) -> str:
    return dbtools.openalex_works(query, max_results=int(limit if limit is not None else max_results))


# ---- Biomedical database wrappers (all backed by shared pooled Sessions & TTL cache) ----

def open_targets(query: str, kind: str = "disease", top: int = 15, limit: int | None = None) -> str:
    return dbtools.open_targets(query, kind=kind, top=int(limit if limit is not None else top))


def tractability(gene: str) -> str:
    return dbtools.target_tractability(gene)


def clinical_trials(condition: str, intervention: str = "", status: str = "", max_results: int = 15, limit: int | None = None) -> str:
    return dbtools.clinical_trials(condition, intervention=intervention, status=status, max_results=int(limit if limit is not None else max_results))


def chembl(target: str, max_results: int = 15, standard_type: str = "IC50", limit: int | None = None) -> str:
    return dbtools.chembl_target_compounds(target, max_results=int(limit if limit is not None else max_results), standard_type=standard_type)


def gnomad(gene: str) -> str:
    return dbtools.gnomad_constraint(gene)


def clinvar(gene: str, max_results: int = 10, limit: int | None = None) -> str:
    return dbtools.clinvar_variants(gene, max_results=int(limit if limit is not None else max_results))


def uniprot(query: str, max_results: int = 5, limit: int | None = None) -> str:
    return dbtools.uniprot_lookup(query, max_results=int(limit if limit is not None else max_results))


def pdb(query: str, max_results: int = 5, limit: int | None = None) -> str:
    return dbtools.pdb_structures(query, max_results=int(limit if limit is not None else max_results))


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


def geo(query: str, max_results: int = 10, entry_type: str = "gse", limit: int | None = None) -> str:
    return dbtools.geo_search(query, max_results=int(limit if limit is not None else max_results), entry_type=entry_type)


def mygene(query: str, max_results: int = 5, limit: int | None = None) -> str:
    return dbtools.mygene_lookup(query, max_results=int(limit if limit is not None else max_results))


my_gene = mygene


def msigdb_geneset(name: str, check_genes: list[str] | None = None) -> dict[str, Any]:
    """Fetch exact MSigDB human gene-set membership from official public GSEA JSON (no key required)."""
    import urllib.parse as _up
    from biomni_ui.core import http_cache

    gs_name = str(name or "").strip().upper()
    url = f"https://www.gsea-msigdb.org/gsea/msigdb/human/geneset/{_up.quote(gs_name)}.json"
    try:
        data = http_cache.fetch_json(url, ttl_seconds=7 * 86400, timeout_s=12.0)
    except Exception as e:
        return {"name": gs_name, "found": False, "error": str(e)[:160], "gene_symbols": []}
    entry = data.get(gs_name) or (next(iter(data.values())) if isinstance(data, dict) and data else {})
    syms = [str(g) for g in (entry.get("geneSymbols") or [])] if isinstance(entry, dict) else []
    out: dict[str, Any] = {
        "source": "gsea_msigdb",
        "name": gs_name,
        "found": bool(syms),
        "collection": entry.get("collection") if isinstance(entry, dict) else None,
        "count": len(syms),
        "gene_symbols": syms if len(syms) <= 250 else syms[:250],
    }
    if check_genes:
        sset = {g.upper() for g in syms}
        out["matches"] = [g for g in check_genes if str(g).strip().upper() in sset]
    return out


def cbioportal(keyword: str, max_results: int = 15, limit: int | None = None) -> str:
    return dbtools.cbioportal_studies(keyword, max_results=int(limit if limit is not None else max_results))


def cellosaurus_search(query: str, limit: int = 8) -> dict[str, Any]:
    from biomni_ui.tools import fast_connectors

    return fast_connectors.call_connector("cellosaurus_search", {"query": str(query).strip(), "limit": int(limit)})


def interpro(uniprot_id: str, max_results: int = 25) -> str:
    return dbtools.interpro_domains(uniprot_id, max_results=max_results)


def enrichr(genes: str, library: str = "GO_Biological_Process_2023", max_results: int = 15) -> str:
    return dbtools.enrichr_enrichment(genes, library=library, max_results=max_results)


def dgidb(gene: str, max_results: int = 15) -> str:
    return dbtools.dgidb_interactions(gene, max_results=max_results)


def gwas_associations(query: str, limit: int = 20, trait_filter: str = "") -> dict[str, Any]:
    """Query EBI GWAS Catalog REST API v2 by rsID, EFO/OBA ID, gene symbol, or trait name (compact & throttled)."""
    from biomni_ui.tools import fast_connectors

    return fast_connectors.call_connector(
        "gwas_associations",
        {"query": str(query).strip(), "limit": int(limit), "trait_filter": str(trait_filter or "")},
    )


def gwas_variant(rsid: str, limit: int = 20, trait_filter: str = "") -> dict[str, Any]:
    return gwas_associations(rsid, limit=limit, trait_filter=trait_filter)


def gwas_gene(gene: str, limit: int = 20, trait_filter: str = "") -> dict[str, Any]:
    return gwas_associations(gene, limit=limit, trait_filter=trait_filter)


def variant_phenotypes(rsid: str, max_items: int = 30) -> dict[str, Any]:
    """Fast variant-to-phenotype lookup combining Ensembl Variation & MyVariant.info gwassnps (no EBI v2 throttling)."""
    from biomni_ui.core import http_cache

    rs = str(rsid or "").strip().lower()
    out: dict[str, Any] = {"rsid": rs, "ensembl_phenotypes": [], "myvariant_gwas": []}
    try:
        ens = http_cache.fetch_json(
            f"https://rest.ensembl.org/variation/human/{rs}",
            params={"phenotypes": 1},
            ttl_seconds=7 * 86400,
            timeout_s=12.0,
        )
        phens = ens.get("phenotypes") or []
        out["most_severe_consequence"] = ens.get("most_severe_consequence")
        out["ensembl_phenotypes"] = [
            {
                "trait": p.get("trait"),
                "p_value": p.get("p_value"),
                "genes": p.get("genes"),
                "source": p.get("source"),
            }
            for p in phens[:max_items]
        ]
    except Exception as e:
        out["ensembl_error"] = str(e)[:120]
    try:
        mv = http_cache.fetch_json(
            f"https://myvariant.info/v1/variant/{rs}",
            params={"fields": "gwassnps,cadd.gene"},
            ttl_seconds=7 * 86400,
            timeout_s=12.0,
        )
        gwas = mv.get("gwassnps") or []
        if isinstance(gwas, dict):
            gwas = [gwas]
        out["myvariant_gwas"] = [
            {"trait": g.get("trait"), "p_value": g.get("pvalue"), "genes": g.get("mapped_gene"), "pmid": g.get("pubmed")}
            for g in gwas[:max_items]
            if isinstance(g, dict)
        ]
    except Exception as e:
        out["myvariant_error"] = str(e)[:120]
    return out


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


# ---- Round 3 High-Leverage Helpers: HPO/Monarch, ChIP-Atlas, Compact SeqQA ----

def ensembl_gene(gene: str) -> str:
    """Resolve an Ensembl ID (ENSG*) or gene symbol via Ensembl GRCh38 lookup."""
    return dbtools.ensembl_gene(gene)


def hpo_term(hpo_id: str) -> dict[str, Any]:
    """Fetch official Human Phenotype Ontology (HPO) term name & definition from JAX API."""
    from biomni_ui.core import http_cache

    hid = str(hpo_id or "").strip().upper()
    if not hid.startswith("HP:"):
        hid = f"HP:{hid.zfill(7)}"
    try:
        d = http_cache.fetch_json(f"https://ontology.jax.org/api/hp/terms/{hid}", ttl_seconds=7 * 86400, timeout_s=10.0)
        return {"id": d.get("id", hid), "name": d.get("name", ""), "definition": str(d.get("definition") or "")[:300]}
    except Exception as e:
        return {"id": hid, "error": str(e)[:140]}


def _resolve_hgnc(gene_or_ensg: str) -> dict[str, str]:
    """Resolve an ENSG* ID or gene symbol to {input, symbol, hgnc_id, mim} via MyGene v3."""
    from biomni_ui.core import http_cache

    raw = str(gene_or_ensg or "").strip()
    if not raw:
        return {"input": raw, "symbol": "", "hgnc_id": "", "mim": ""}
    try:
        if raw.upper().startswith("ENSG"):
            mg = http_cache.fetch_json(
                f"https://mygene.info/v3/gene/{raw.upper()}",
                params={"fields": "symbol,name,HGNC,MIM"},
                ttl_seconds=7 * 86400,
                timeout_s=10.0,
            )
            hgnc = mg.get("HGNC")
            if isinstance(hgnc, list):
                hgnc = hgnc[0] if hgnc else ""
            return {
                "input": raw,
                "ensembl_id": raw.upper(),
                "symbol": str(mg.get("symbol") or ""),
                "hgnc_id": f"HGNC:{hgnc}" if hgnc else "",
                "mim": str(mg.get("MIM") or ""),
            }
        mg = http_cache.fetch_json(
            "https://mygene.info/v3/query",
            params={"q": f"symbol:{raw}", "species": "human", "fields": "symbol,ensembl.gene,HGNC,MIM", "size": 1},
            ttl_seconds=7 * 86400,
            timeout_s=10.0,
        )
        hit = (mg.get("hits") or [{}])[0]
        hgnc = hit.get("HGNC")
        if isinstance(hgnc, list):
            hgnc = hgnc[0] if hgnc else ""
        ens = hit.get("ensembl")
        eid = ens.get("gene") if isinstance(ens, dict) else (ens[0].get("gene") if isinstance(ens, list) and ens and isinstance(ens[0], dict) else "")
        return {
            "input": raw,
            "ensembl_id": str(eid or ""),
            "symbol": str(hit.get("symbol") or raw),
            "hgnc_id": f"HGNC:{hgnc}" if hgnc else "",
            "mim": str(hit.get("MIM") or ""),
        }
    except Exception:
        return {"input": raw, "ensembl_id": raw.upper() if raw.upper().startswith("ENSG") else "", "symbol": raw, "hgnc_id": "", "mim": ""}


def hpo_match_genes(
    hpo_ids: list[str] | None = None,
    candidate_genes: list[str] | str | None = None,
    max_workers: int = 6,
    *,
    phenotypes: list[str] | str | None = None,
    genes: list[str] | str | None = None,
    candidate_gene: str | None = None,
) -> dict[str, Any]:
    """Rank candidate genes (ENSG* or symbols) by exact HPO overlap & linked rare diseases via Monarch v3."""
    from biomni_ui.core import http_cache

    raw_hpos = hpo_ids if hpo_ids is not None else phenotypes
    if isinstance(raw_hpos, str):
        raw_hpos = re.findall(r"\bHP:\d{7}\b", raw_hpos.upper()) or [s.strip() for s in re.split(r"[,;\s]+", raw_hpos) if s.strip()]
    wanted_hpos = {str(h).strip().upper() for h in (raw_hpos or []) if str(h).strip()}
    raw_genes = candidate_genes if candidate_genes is not None else (genes if genes is not None else ([candidate_gene] if candidate_gene else []))
    if isinstance(raw_genes, str):
        raw_genes = [s.strip() for s in re.split(r"[,;\s]+", raw_genes) if s.strip()]
    cands = [str(g).strip() for g in (raw_genes or []) if str(g).strip()][:30]
    if not wanted_hpos or not cands:
        return {"source": "monarch_v3", "ranked": [], "note": "empty hpo_ids or candidate_genes"}

    def _score_one(g: str) -> dict[str, Any]:
        meta = _resolve_hgnc(g)
        hgnc = meta.get("hgnc_id") or ""
        if not hgnc:
            return {**meta, "matched_count": 0, "matched_hpos": [], "total_gene_hpos": 0, "top_diseases": []}
        try:
            gp = http_cache.fetch_json(
                "https://api-v3.monarchinitiative.org/v3/api/association",
                params={"subject": hgnc, "category": "biolink:GeneToPhenotypicFeatureAssociation", "limit": 200},
                ttl_seconds=7 * 86400,
                timeout_s=12.0,
            )
            items = gp.get("items") or []
            matched = []
            seen_hp: set[str] = set()
            for it in items:
                oid = str(it.get("object") or "").upper()
                if oid in wanted_hpos and oid not in seen_hp:
                    seen_hp.add(oid)
                    matched.append(f"{oid} ({it.get('object_label') or ''})")
        except Exception as e:
            return {**meta, "matched_count": 0, "matched_hpos": [], "error": str(e)[:120], "top_diseases": []}
        diseases: list[dict[str, str]] = []
        try:
            gd = http_cache.fetch_json(
                "https://api-v3.monarchinitiative.org/v3/api/association",
                params={"subject": hgnc, "category": "biolink:CausalGeneToDiseaseAssociation", "limit": 10},
                ttl_seconds=7 * 86400,
                timeout_s=12.0,
            )
            for it in (gd.get("items") or [])[:8]:
                diseases.append({"id": str(it.get("object") or ""), "label": str(it.get("object_label") or "")})
        except Exception:
            pass
        return {
            **meta,
            "matched_count": len(matched),
            "total_gene_hpos": len(items),
            "matched_hpos": matched,
            "top_diseases": diseases,
        }

    scored = list(parallel({g: (lambda g=g: _score_one(g)) for g in cands}, max_workers=max_workers).values())
    ok_rows = [r for r in scored if isinstance(r, dict)]
    ok_rows.sort(key=lambda r: (int(r.get("matched_count") or 0), -int(r.get("total_gene_hpos") or 999)), reverse=True)
    return {"source": "monarch_v3", "query_hpo_count": len(wanted_hpos), "ranked": ok_rows}


def rare_disease_diagnose(
    hpo_ids: list[str] | None = None,
    candidate_genes: list[str] | str | None = None,
    *,
    phenotypes: list[str] | str | None = None,
    genes: list[str] | str | None = None,
    candidate_gene: str | None = None,
) -> dict[str, Any]:
    """Rank OMIM/MONDO rare diseases linked to candidate genes by exact HPO overlap (Monarch v3)."""
    from biomni_ui.core import http_cache

    raw_hpos = hpo_ids if hpo_ids is not None else phenotypes
    if isinstance(raw_hpos, str):
        raw_hpos = re.findall(r"\bHP:\d{7}\b", raw_hpos.upper()) or [s.strip() for s in re.split(r"[,;\s]+", raw_hpos) if s.strip()]
    wanted_hpos = {str(h).strip().upper() for h in (raw_hpos or []) if str(h).strip()}
    raw_genes = candidate_genes if candidate_genes is not None else (genes if genes is not None else ([candidate_gene] if candidate_gene else []))
    if isinstance(raw_genes, str):
        raw_genes = [s.strip() for s in re.split(r"[,;\s]+", raw_genes) if s.strip()]
    cands = [str(g).strip() for g in (raw_genes or []) if str(g).strip()][:10]
    if not wanted_hpos or not cands:
        return {"source": "monarch_v3", "ranked_diseases": []}

    dis_map: dict[str, dict[str, Any]] = {}
    for g in cands:
        meta = _resolve_hgnc(g)
        hgnc = meta.get("hgnc_id") or ""
        if not hgnc:
            continue
        try:
            gd = http_cache.fetch_json(
                "https://api-v3.monarchinitiative.org/v3/api/association",
                params={"subject": hgnc, "category": "biolink:CausalGeneToDiseaseAssociation", "limit": 25},
                ttl_seconds=7 * 86400,
                timeout_s=12.0,
            )
            for it in gd.get("items") or []:
                did = str(it.get("object") or "")
                if did and did not in dis_map:
                    dis_map[did] = {"id": did, "label": str(it.get("object_label") or ""), "gene": meta.get("symbol") or g, "ensembl_id": meta.get("ensembl_id") or ""}
        except Exception:
            continue

    def _score_dis(entry: dict[str, Any]) -> dict[str, Any]:
        did = entry["id"]
        matched: list[str] = []
        total_d_hpos = 0
        omim_id = ""
        try:
            dp = http_cache.fetch_json(
                "https://api-v3.monarchinitiative.org/v3/api/association",
                params={"subject": did, "category": "biolink:DiseaseToPhenotypicFeatureAssociation", "limit": 150},
                ttl_seconds=7 * 86400,
                timeout_s=12.0,
            )
            items = dp.get("items") or []
            total_d_hpos = len(items)
            seen: set[str] = set()
            for it in items:
                oid = str(it.get("object") or "").upper()
                if oid in wanted_hpos and oid not in seen:
                    seen.add(oid)
                    matched.append(f"{oid} ({it.get('object_label') or ''})")
        except Exception:
            pass
        try:
            ent = http_cache.fetch_json(
                f"https://api-v3.monarchinitiative.org/v3/api/entity/{did}",
                ttl_seconds=7 * 86400,
                timeout_s=10.0,
            )
            for xr in (ent.get("xref") or []):
                if str(xr).upper().startswith("OMIM:"):
                    omim_id = str(xr).split(":", 1)[1].strip()
                    break
            if not omim_id:
                for key in ("mappings", "external_links"):
                    for row in (ent.get(key) or []):
                        rid = str((row.get("id") if isinstance(row, dict) else row) or "")
                        if rid.upper().startswith("OMIM:"):
                            omim_id = rid.split(":", 1)[1].strip()
                            break
                    if omim_id:
                        break
            if not omim_id and str(did).upper().startswith("OMIM:"):
                omim_id = str(did).split(":", 1)[1].strip()
        except Exception:
            pass
        return {
            **entry,
            "OMIM_ID": omim_id,
            "matched_count": len(matched),
            "total_disease_hpos": total_d_hpos,
            "matched_hpos": matched,
        }

    ranked = [r for r in parallel({k: (lambda v=v: _score_dis(v)) for k, v in list(dis_map.items())[:18]}, max_workers=6).values() if isinstance(r, dict)]
    ranked.sort(key=lambda r: (int(r.get("matched_count") or 0), -int(r.get("total_disease_hpos") or 999)), reverse=True)
    return {"source": "monarch_v3", "query_hpo_count": len(wanted_hpos), "ranked_diseases": ranked[:12]}


def chip_atlas_targets(tf_gene: str, distance_kb: int = 5, check_genes: list[str] | None = None, top: int = 25) -> dict[str, Any]:
    """Fetch ChIP-Atlas hg38 target genes (MACS2 avg score) for a TF from public TSV."""
    from biomni_ui.core import http_cache

    tf = str(tf_gene or "").strip().upper()
    dist = int(distance_kb) if int(distance_kb) in (1, 5, 10) else 5
    url = f"https://chip-atlas.dbcls.jp/data/hg38/target/{tf}.{dist}.tsv"
    try:
        _, _, raw = http_cache.fetch(url, ttl_seconds=7 * 86400, timeout_s=18.0, max_bytes=10 * 1024 * 1024)
    except Exception as e:
        return {"source": "chip_atlas", "tf": tf, "distance_kb": dist, "found": False, "error": str(e)[:160]}
    lines = raw.decode("utf-8", errors="replace").splitlines()
    if len(lines) < 2:
        return {"source": "chip_atlas", "tf": tf, "distance_kb": dist, "found": False, "top_targets": []}
    wanted = {str(g).strip().upper() for g in (check_genes or []) if str(g).strip()}
    parsed: list[tuple[str, float]] = []
    checked: dict[str, float] = {}
    for line in lines[1:]:
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        gene = parts[0].strip()
        try:
            avg_score = float(parts[1])
        except ValueError:
            continue
        parsed.append((gene, avg_score))
        if wanted and gene.upper() in wanted:
            checked[gene] = round(avg_score, 3)
    parsed.sort(key=lambda x: x[1], reverse=True)
    out: dict[str, Any] = {
        "source": "chip_atlas",
        "tf": tf,
        "distance_kb": dist,
        "found": True,
        "total_targets": len(parsed),
        "top_targets": [{"gene": g, "avg_score": round(s, 3)} for g, s in parsed[: max(1, min(int(top), 50))]],
    }
    if wanted:
        out["checked_genes"] = {g: checked.get(g, checked.get(g.upper(), 0.0)) for g in (check_genes or [])}
        out["present_in_targets"] = [g for g in (check_genes or []) if g.upper() in {k.upper() for k in checked}]
    return out


chip_atlas_target_genes = chip_atlas_targets


def seq_digest(seq: str, enzyme: str, circular: bool = False) -> dict[str, Any]:
    """Compact BioPython restriction digest returning exact cut positions & sorted fragment lengths."""
    clean = "".join(ch for ch in str(seq or "").upper() if ch in "ACGTN")
    enz_name = str(enzyme or "").strip()
    try:
        from Bio import Restriction
        from Bio.Seq import Seq

        enz_cls = getattr(Restriction, enz_name, None)
        if enz_cls is None:
            return {"error": f"Unknown restriction enzyme: {enz_name}"}
        s = Seq(clean)
        cuts = sorted(enz_cls.search(s, linear=not circular))
        if not cuts:
            return {"enzyme": enz_name, "length": len(clean), "circular": circular, "cut_positions_1based": [], "fragment_lengths": [len(clean)]}
        if circular:
            frags = [cuts[i + 1] - cuts[i] for i in range(len(cuts) - 1)] + [(len(clean) - cuts[-1]) + cuts[0]]
        else:
            frags = [cuts[0] - 1] + [cuts[i + 1] - cuts[i] for i in range(len(cuts) - 1)] + [len(clean) - (cuts[-1] - 1)]
            frags = [f for f in frags if f > 0]
        return {
            "enzyme": enz_name,
            "length": len(clean),
            "circular": circular,
            "num_cuts": len(cuts),
            "cut_positions_1based": cuts,
            "fragment_lengths": sorted(frags, reverse=True),
        }
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}


def crispr_screen_search(
    context_keywords: str = "",
    candidate_genes: list[str] | str | None = None,
    max_workers: int = 6,
    *,
    context: str | None = None,
    keywords: str | None = None,
    query: str | None = None,
    genes: list[str] | str | None = None,
    gene: str | None = None,
) -> dict[str, Any]:
    """Rank candidate genes for a CRISPR perturbation / screen context using Europe PMC (no API key, zero DepMap 500s)."""
    from biomni_ui.core import http_cache

    ctx = str(context_keywords or context or keywords or query or "").strip()
    raw_genes = candidate_genes if candidate_genes is not None else (genes if genes is not None else gene)
    if raw_genes is None and ctx and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{1,19}", ctx):
        # Single-gene positional usage inside mpb.parallel({g: lambda g=g: mpb.crispr_screen_search(g, context=...)})
        raw_genes, ctx = [ctx], str(context or keywords or query or "").strip()
    if isinstance(raw_genes, str):
        raw_genes = [s.strip() for s in re.split(r"[,;]+|\s+", raw_genes) if s.strip()]
    cands = [str(g).strip() for g in (raw_genes or []) if str(g).strip()][:25]
    if not cands:
        return {"source": "europepmc", "context": ctx, "ranked": []}

    def _query_one(gene: str) -> dict[str, Any]:
        q = f'"{gene}" AND ({ctx})' if ctx else f'"{gene}" AND (CRISPR OR screen OR knockout OR resistance)'
        try:
            d = http_cache.fetch_json(
                "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
                params={"query": q, "format": "json", "resultType": "lite", "pageSize": 3},
                ttl_seconds=86400,
                timeout_s=12.0,
            )
            hit_count = int(d.get("hitCount") or 0)
            items = ((d.get("resultList") or {}).get("result")) or []
            return {
                "gene": gene,
                "hit_count": hit_count,
                "pmids": [str(x.get("pmid") or "") for x in items[:3] if x.get("pmid")],
                "top_titles": [str(x.get("title") or "")[:120] for x in items[:2]],
            }
        except Exception as e:
            return {"gene": gene, "hit_count": 0, "error": str(e)[:120], "pmids": [], "top_titles": []}

    res = parallel({g: (lambda g=g: _query_one(g)) for g in cands}, max_workers=max_workers)
    ranked = [v for v in res.values() if isinstance(v, dict)]
    ranked.sort(key=lambda r: int(r.get("hit_count") or 0), reverse=True)
    return {"source": "europepmc", "context": ctx, "ranked": ranked}


def seq_orfs(seq: str, min_aa: int = 26) -> dict[str, Any]:
    """Compact 6-frame ORF finder returning both NCBI ORFfinder (longest ATG per stop) and all-ATG counts."""
    clean = "".join(ch for ch in str(seq or "").upper() if ch in "ACGT")
    comp = str.maketrans("ACGT", "TGCA")
    rev = clean.translate(comp)[::-1]
    codon_stops = {"TAA", "TAG", "TGA"}
    all_orfs: list[dict[str, Any]] = []
    ncbi_orfs: list[dict[str, Any]] = []
    for strand, s in (("+", clean), ("-", rev)):
        n = len(s)
        for frame in range(3):
            stop_to_best: dict[int, dict[str, Any]] = {}
            i = frame
            while i + 3 <= n:
                if s[i:i + 3] == "ATG":
                    j = i + 3
                    while j + 3 <= n:
                        if s[j:j + 3] in codon_stops:
                            aa_len = (j - i) // 3
                            if aa_len >= int(min_aa):
                                rec = {"strand": strand, "frame": frame, "start": i, "end": j + 3, "aa_len": aa_len}
                                all_orfs.append(rec)
                                prev = stop_to_best.get(j)
                                if prev is None or aa_len > prev["aa_len"]:
                                    stop_to_best[j] = rec
                            break
                        j += 3
                i += 3
            ncbi_orfs.extend(stop_to_best.values())
    ncbi_orfs.sort(key=lambda x: x["aa_len"], reverse=True)
    all_orfs.sort(key=lambda x: x["aa_len"], reverse=True)
    return {
        "length_bp": len(clean),
        "min_aa": int(min_aa),
        "ncbi_total_orfs": len(ncbi_orfs),
        "ncbi_forward_orfs": sum(1 for o in ncbi_orfs if o["strand"] == "+"),
        "ncbi_reverse_orfs": sum(1 for o in ncbi_orfs if o["strand"] == "-"),
        "all_atg_total_orfs": len(all_orfs),
        "total_orfs": len(ncbi_orfs),
        "orfs": ncbi_orfs[:20],
    }


SDK_BRIEF = (
    "Code Mode (`mpb` is pre-loaded in `python`, and `import mpb` also works): for 2+ database/literature lookups or batch filtering, "
    "run ONE `python` step with `mpb.parallel({'k1': lambda: mpb.pubmed(...), 'k2': lambda: mpb.fda_label(...), ...})` "
    "(give each ID its own key — never put a list comprehension inside a single lambda). "
    "Available `mpb` helpers: pubmed, paper_abstracts, openalex, open_targets, tractability, clinical_trials, trial_details, "
    "chembl, gnomad, clinvar, uniprot, pdb, alphafold, gtex, hpa, reactome, string_ppi, fda_label, fda_ae, pubchem, geo, "
    "mygene, my_gene, ensembl_gene, msigdb_geneset, chip_atlas_targets, hpo_term, hpo_match_genes(hpo_ids=[...], candidate_genes=[...]), "
    "rare_disease_diagnose(hpo_ids=[...], candidate_genes=[...]), crispr_screen_search(context_keywords=..., candidate_genes=[...]), "
    "seq_digest, seq_orfs, web_search, "
    "cbioportal, interpro, enrichr, dgidb, gwas_associations, gwas_variant, gwas_gene, variant_phenotypes, cellosaurus_search. "
    "For open-access paper figures use `mpb.paper_figures(pmid_or_pmcid)` (downloads original PMC PNGs + captions; never `import fitz` on Windows, use `pdfplumber` or `PyPDF2` if reading local PDFs). "
    "For Office deliverables use `mpb.make_deck` (.pptx), `mpb.make_docx` (.docx), `mpb.make_xlsx` (.xlsx), `mpb.make_pdf` (.pdf), `mpb.read_office`."
)


def help() -> str:  # noqa: A001
    return SDK_BRIEF
