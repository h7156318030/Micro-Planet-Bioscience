"""Deterministic Scientific Recipes Engine.

Encapsulates high-frequency, multi-step biomedical and manuscript workflows as
typed, parameterized recipes with preflight optional-package checks. Passing a
recipe prompt instructs the agent to execute a single structured, verified
pipeline instead of ad-hoc trial-and-error steps, cutting latency and token
usage significantly.
"""

from __future__ import annotations

from typing import Any

from biomni_ui.store import optional_packages

RECIPES: list[dict[str, Any]] = [
    {
        "id": "literature_curation",
        "title": "Literature Batch Search & Structured Synthesis",
        "description": "Search PubMed & Europe PMC, deduplicate by PMID/DOI, screen for relevance, and output a citation-grounded synthesis table ready for the library.",
        "category": "Literature",
        "required_packs": [],
        "params": [
            {"name": "topic", "label": "Research topic or query", "placeholder": "e.g., KRAS G12D inhibitor resistance in PDAC", "default": "", "required": True},
            {"name": "year_from", "label": "Start year", "placeholder": "2022", "default": "2022", "required": False},
            {"name": "max_papers", "label": "Max papers to screen", "placeholder": "25", "default": "25", "required": False},
        ],
    },
    {
        "id": "bulk_rnaseq",
        "title": "Bulk RNA-seq Differential Expression & Pathway Report",
        "description": "Run standardized PyDESeq2 differential expression, volcano plot, heatmap, and GSEApy pathway enrichment with reproducible scripts and publication-ready figures.",
        "category": "Genomics",
        "required_packs": ["analysis", "genomics"],
        "params": [
            {"name": "counts_file", "label": "Counts matrix file path", "placeholder": "e.g., counts.csv", "default": "", "required": True},
            {"name": "metadata_file", "label": "Sample metadata file path", "placeholder": "e.g., metadata.csv", "default": "", "required": True},
            {"name": "contrast", "label": "Contrast (condition vs reference)", "placeholder": "e.g., treated vs control", "default": "treated vs control", "required": True},
            {"name": "fdr_cutoff", "label": "Adjusted p-value (FDR) cutoff", "placeholder": "0.05", "default": "0.05", "required": False},
        ],
    },
    {
        "id": "single_cell_qc",
        "title": "Single-Cell RNA-seq QC, Clustering & Marker Atlas",
        "description": "Execute a deterministic Scanpy workflow: mitochondrial/gene QC filtering, HVG selection, PCA/UMAP clustering, top marker gene discovery, and SVG/PNG figures.",
        "category": "Single-cell",
        "required_packs": ["analysis", "genomics"],
        "params": [
            {"name": "input_file", "label": "AnnData (.h5ad) or 10x folder path", "placeholder": "e.g., sample.h5ad", "default": "", "required": True},
            {"name": "species", "label": "Species (human / mouse)", "placeholder": "human", "default": "human", "required": False},
            {"name": "max_mt_pct", "label": "Max mitochondrial %", "placeholder": "15", "default": "15", "required": False},
            {"name": "resolution", "label": "Leiden clustering resolution", "placeholder": "0.6", "default": "0.6", "required": False},
        ],
    },
    {
        "id": "manuscript_review",
        "title": "Manuscript / Grant Word Review & Citation Audit",
        "description": "Audit a Word manuscript or grant draft for factual/statistical consistency, verify every cited PMID/DOI, and add non-destructive review comments with an automatic backup.",
        "category": "Office",
        "required_packs": ["office-extra"],
        "params": [
            {"name": "doc_path", "label": "Word (.docx) file path", "placeholder": "e.g., manuscript_draft.docx", "default": "", "required": True},
            {"name": "focus", "label": "Review focus", "placeholder": "e.g., methods rigor, citation accuracy, clarity", "default": "methods rigor, citation accuracy, statistical reporting", "required": False},
        ],
    },
]

_RECIPE_MAP = {r["id"]: r for r in RECIPES}


def _pack_status_map() -> dict[str, dict[str, Any]]:
    status = {}
    for p in optional_packages.PACKS:
        installed = [pkg for pkg in p["packages"] if optional_packages.installed_version(pkg)]
        missing = [pkg for pkg in p["packages"] if pkg not in installed]
        status[p["id"]] = {
            "id": p["id"],
            "title": p["title"],
            "download_mb": p["download_mb"],
            "installed": len(missing) == 0,
            "missing_packages": missing,
        }
    return status


def list_recipes() -> list[dict[str, Any]]:
    """Return all curated recipes annotated with live extension-pack readiness."""
    packs = _pack_status_map()
    out: list[dict[str, Any]] = []
    for r in RECIPES:
        missing_packs = [packs[pid] for pid in r["required_packs"] if pid in packs and not packs[pid]["installed"]]
        out.append(
            {
                **r,
                "ready": len(missing_packs) == 0,
                "missing_packs": missing_packs,
            }
        )
    return out


def prepare_recipe(recipe_id: str, params: dict[str, Any]) -> dict[str, Any]:
    """Validate parameters, check package readiness, and compile a deterministic execution prompt."""
    recipe = _RECIPE_MAP.get(recipe_id)
    if recipe is None:
        raise KeyError(f"Unknown recipe: {recipe_id}")

    cleaned: dict[str, str] = {}
    for spec in recipe["params"]:
        name = spec["name"]
        val = str(params.get(name) if params.get(name) is not None else spec.get("default", "")).strip()
        if spec.get("required") and not val:
            raise ValueError(f"Missing required parameter: {spec['label']}")
        cleaned[name] = val or str(spec.get("default", ""))

    packs = _pack_status_map()
    missing_packs = [packs[pid] for pid in recipe["required_packs"] if pid in packs and not packs[pid]["installed"]]

    if recipe_id == "literature_curation":
        prompt = (
            f"[Recipe: Literature Batch Curation]\n"
            f"Topic: {cleaned['topic']}\n"
            f"Year filter: >= {cleaned['year_from']} | Screen up to {cleaned['max_papers']} papers.\n\n"
            "Execute this deterministic 4-step pipeline concisely without unnecessary retries:\n"
            "1. Query PubMed and Europe PMC in parallel for the topic.\n"
            "2. Deduplicate records by PMID/DOI and retain the highest-relevance primary studies and key reviews.\n"
            "3. Produce a clean Markdown evidence table (PMID/DOI, Year, Model/Cohort, Main Finding, Limitations).\n"
            "4. Summarize 3–5 verified key findings with inline PMID/DOI citations and 2 open questions ready for the Project Research World Model."
        )
    elif recipe_id == "bulk_rnaseq":
        prompt = (
            f"[Recipe: Bulk RNA-seq PyDESeq2 & Pathway Enrichment]\n"
            f"Counts matrix: {cleaned['counts_file']}\n"
            f"Sample metadata: {cleaned['metadata_file']}\n"
            f"Contrast: {cleaned['contrast']} | FDR cutoff: {cleaned['fdr_cutoff']}\n\n"
            "Execute this deterministic pipeline in a single well-structured Python script (saving all outputs cleanly):\n"
            "1. Validate sample alignment between counts and metadata, filter low-count genes, and run PyDESeq2.\n"
            "2. Export `deseq2_results.csv` (gene, baseMean, log2FoldChange, pvalue, padj) and print exact DEG counts (up/down).\n"
            "3. Generate publication-ready `volcano_plot.png` (300 DPI) + `volcano_plot.svg` and top-30 DEG heatmap.\n"
            "4. Run GSEApy enrichment (GO Biological Process & KEGG/Reactome) on significant DEGs and export `enrichment_results.csv` + `enrichment_dotplot.png`.\n"
            "5. Report exact numbers, top genes, enriched pathways, and file paths."
        )
    elif recipe_id == "single_cell_qc":
        prompt = (
            f"[Recipe: Single-Cell RNA-seq Scanpy QC & Marker Atlas]\n"
            f"Input: {cleaned['input_file']} | Species: {cleaned['species']} | Max MT%: {cleaned['max_mt_pct']} | Leiden resolution: {cleaned['resolution']}\n\n"
            "Execute this deterministic Scanpy pipeline in one clean Python script:\n"
            "1. Load dataset, compute QC metrics (`MT-` for human, `mt-` for mouse), save pre/post-filter cell & gene counts and `qc_violin.png`.\n"
            "2. Normalize (`target_sum=1e4`), log1p, select top 2,000 HVGs, run PCA, neighbors, UMAP, and Leiden clustering.\n"
            "3. Run Wilcoxon `rank_genes_groups`, export `cluster_markers.csv`, and save publication-ready `umap_clusters.png` (300 DPI) + `marker_dotplot.png`.\n"
            "4. Save processed object `processed_qc.h5ad` and summarize cell counts, clusters, and putative cell types."
        )
    else:
        prompt = (
            f"[Recipe: Manuscript / Grant Review & Citation Audit]\n"
            f"Document: {cleaned['doc_path']}\n"
            f"Review focus: {cleaned['focus']}\n\n"
            "Execute this deterministic 3-step review:\n"
            "1. Read the full Word document structure, headings, statistical claims, and reference list.\n"
            "2. Cross-check cited PMIDs/DOIs against PubMed/CrossRef and flag any mismatched years, authors, or unsupported statistical claims.\n"
            "3. Produce a prioritized revision table (Section, Issue Severity, Exact Quote, Suggested Fix) and, if requested, write non-destructive Word review comments while preserving an automatic original backup."
        )

    return {
        "recipe_id": recipe_id,
        "title": recipe["title"],
        "params": cleaned,
        "ready": len(missing_packs) == 0,
        "missing_packs": missing_packs,
        "prompt": prompt,
    }
