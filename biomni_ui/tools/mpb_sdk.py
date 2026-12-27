"""Code-Mode Biomedical SDK (`mpb`) — pre-injected into every Python kernel step.

Enables Programmatic Tool Calling (Anthropic PTC / Cloudflare Code Mode style):
instead of making N sequential LLM round-trips to query databases one by one,
the model executes a single Python block that fans out concurrently via
`mpb.parallel({...})`, filters/aggregates raw records in code, and returns only
the concise, citation-grounded result.
"""

from __future__ import annotations

import ast
import importlib.util
import math
import os
import re
import types
from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable

from biomni_ui import dbtools, lit

CUSTOM_TOOLS_DIR = Path(__file__).resolve().parents[2] / "ui_data" / "custom_tools"
custom = types.SimpleNamespace()


def data_lake_dir() -> Path | None:
    """Locate an optional external Biomni data_lake directory without bundling it."""
    try:
        from biomni_ui.store import data_lake as _dl_store

        found = _dl_store.detect_existing_dir()
        if found is not None:
            return found
    except Exception:
        pass
    candidates: list[Path] = []
    env_dir = os.environ.get("BIOMNI_DATA_LAKE_DIR", "").strip()
    if env_dir:
        candidates.append(Path(env_dir))
    repo_root = Path(__file__).resolve().parents[2]
    candidates.extend([
        repo_root / "ui_data" / "data_lake",
        Path(r"F:\Biomni-Lite\data\biomni_data\data_lake"),
        repo_root.parent / "Biomni-Lite" / "data" / "biomni_data" / "data_lake",
        repo_root / "data" / "biomni_data" / "data_lake",
        Path.home() / "biomni_data" / "data_lake",
    ])
    for p in candidates:
        try:
            if p.is_dir() and any(p.iterdir()):
                return p
        except OSError:
            continue
    return None


class _LakePath(str):
    """String path supporting pathlib's `/` operator so both `os.path.join(DATA_LAKE_DIR, f)` and `DATA_LAKE_DIR / f` work."""

    def __truediv__(self, other: Any) -> Path:
        return Path(str(self)) / str(other)


DATA_LAKE_DIR: str = _LakePath(str(data_lake_dir() or ""))


def refresh_data_lake_cache() -> str:
    """Clear cached Data Lake maps and refresh DATA_LAKE_DIR after mounting or downloading files."""
    global DATA_LAKE_DIR
    _local_gene_info_maps.cache_clear()
    _local_hp_parents.cache_clear()
    _local_hp_ancestors_and_ic.cache_clear()
    _local_gwas_df.cache_clear()
    DATA_LAKE_DIR = _LakePath(str(data_lake_dir() or ""))
    return str(DATA_LAKE_DIR)


def data_lake_files(pattern: str = "") -> list[str]:
    """List files available in the optional local Biomni data_lake directory."""
    dl = data_lake_dir()
    if dl is None:
        return []
    pat = str(pattern or "").strip().lower()
    try:
        names = sorted(p.name for p in dl.iterdir() if p.is_file())
    except OSError:
        return []
    return [n for n in names if not pat or pat in n.lower()]


def _parse_gene_list(val: Any) -> list[str]:
    if isinstance(val, (list, tuple, set)):
        return [str(x).strip() for x in val if str(x).strip()]
    s = str(val or "").strip()
    if not s or s == "nan":
        return []
    if s.startswith("["):
        try:
            parsed = ast.literal_eval(s)
            if isinstance(parsed, (list, tuple, set)):
                return [str(x).strip() for x in parsed if str(x).strip()]
        except Exception:
            pass
    return [x.strip() for x in re.split(r"[,;\s]+", s) if x.strip()]


@lru_cache(maxsize=1)
def _local_gene_info_maps() -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    dl = data_lake_dir()
    if dl is None:
        return {}, {}
    p = dl / "gene_info.parquet"
    if not p.is_file():
        return {}, {}
    try:
        import pandas as pd

        df = pd.read_parquet(p, columns=["gene_id", "transcript_id", "chr", "gene_start", "gene_end", "strand", "gene_name", "gene_type"])
        by_id: dict[str, dict[str, Any]] = {}
        by_name: dict[str, dict[str, Any]] = {}
        for row in df.itertuples(index=False):
            gid = str(row.gene_id or "").strip().upper()
            gname = str(row.gene_name or "").strip()
            rec = {
                "gene_id": gid,
                "gene_name": "" if gname.lower() == "none" or gname == "nan" else gname,
                "transcript_id": str(row.transcript_id or ""),
                "chr": str(row.chr or ""),
                "start": row.gene_start,
                "end": row.gene_end,
                "strand": "+" if str(row.strand) in ("1", "+1", "+") else "-",
                "gene_type": str(row.gene_type or ""),
            }
            if gid and gid not in by_id:
                by_id[gid] = rec
            if rec["gene_name"] and rec["gene_name"].upper() not in by_name:
                by_name[rec["gene_name"].upper()] = rec
        return by_id, by_name
    except Exception:
        return {}, {}


@lru_cache(maxsize=1)
def _local_hp_parents() -> dict[str, set[str]]:
    dl = data_lake_dir()
    if dl is None:
        return {}
    p = dl / "hp.obo"
    if not p.is_file():
        return {}
    parents: dict[str, set[str]] = {}
    cur = ""
    try:
        with p.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if line == "[Term]":
                    cur = ""
                elif line.startswith("id: HP:"):
                    cur = line[4:].strip().upper()
                elif cur and line.startswith("is_a: HP:"):
                    pid = line[6:].split("!", 1)[0].strip().upper()
                    parents.setdefault(cur, set()).add(pid)
    except Exception:
        return {}
    return parents


@lru_cache(maxsize=1)
def _local_hp_ancestors_and_ic() -> tuple[dict[str, set[str]], dict[str, float]]:
    """Build full HPO transitive ancestor map and structural Information Content (IC) from local hp.obo."""
    parents = _local_hp_parents()
    if not parents:
        return {}, {}
    children: dict[str, list[str]] = {}
    all_nodes: set[str] = set(parents.keys())
    for child, pars in parents.items():
        all_nodes.update(pars)
        for p in pars:
            children.setdefault(p, []).append(child)
    ancestors: dict[str, set[str]] = {}
    for node in all_nodes:
        seen: set[str] = {node}
        stack = [node]
        while stack:
            cur = stack.pop()
            for par in parents.get(cur, ()):
                if par not in seen:
                    seen.add(par)
                    stack.append(par)
        ancestors[node] = seen
    desc_counts: dict[str, int] = {n: 0 for n in all_nodes}
    for node, ancs in ancestors.items():
        for a in ancs:
            desc_counts[a] = desc_counts.get(a, 0) + 1
    total = max(1, len(all_nodes))
    ic = {n: math.log((total + 1.0) / (desc_counts.get(n, 1) + 1.0)) for n in all_nodes}
    return ancestors, ic


def _hpo_bma_score(query_hpos: set[str], target_hpos: set[str]) -> tuple[float, int]:
    """Compute Resnik/BMA IC semantic similarity (and exact match count) between query and target HPO sets."""
    if not query_hpos or not target_hpos:
        return 0.0, 0
    exact = len(query_hpos & target_hpos)
    ancestors, ic = _local_hp_ancestors_and_ic()
    if not ancestors:
        return round(exact / math.log2(max(2, len(target_hpos) + 1)), 4), exact
    t_anc_union: set[str] = set()
    for t in target_hpos:
        t_anc_union.update(ancestors.get(t, (t,)))
    best_sum = 0.0
    for q in query_hpos:
        shared = ancestors.get(q, (q,)) & t_anc_union
        if shared:
            best_sum += max(ic.get(a, 0.0) for a in shared)
    bma = best_sum / len(query_hpos)
    # Mildly penalize overly broad background genes/diseases (e.g. 150-200 generic HPOs)
    penalty = 1.0 / (1.0 + 0.002 * len(target_hpos))
    return round(bma * penalty, 4), exact


@lru_cache(maxsize=1)
def _local_gwas_df():
    dl = data_lake_dir()
    if dl is None:
        return None
    p = dl / "gwas_catalog.pkl"
    if not p.is_file():
        return None
    try:
        import pandas as pd

        df = pd.read_pickle(p)
        keep = [c for c in ["SNPS", "DISEASE/TRAIT", "REPORTED GENE(S)", "MAPPED_GENE", "P-VALUE", "PVALUE_MLOG", "PUBMEDID"] if c in df.columns]
        return df[keep].copy()
    except Exception:
        return None


def gwas_local(
    query: str = "",
    *,
    rsids: list[str] | str | None = None,
    genes: list[str] | str | None = None,
    trait: str = "",
    top: int = 25,
) -> dict[str, Any]:
    """Fast local query against data_lake gwas_catalog.pkl (622k associations) by rsID, gene, and/or trait."""
    df = _local_gwas_df()
    if df is None:
        return {"source": "gwas_catalog_local", "found": False, "error": "gwas_catalog.pkl not available locally"}
    try:
        import pandas as pd

        sub = df
        q = str(query or "").strip()
        rs_list = _parse_gene_list(rsids) if rsids else []
        gene_list = [g.upper() for g in _parse_gene_list(genes)] if genes else []
        trait_q = str(trait or "").strip()
        if q and not rs_list and not gene_list and not trait_q:
            found_rs = re.findall(r"\brs\d{2,15}\b", q, re.I)
            if found_rs:
                rs_list = found_rs
            elif re.fullmatch(r"[A-Z][A-Z0-9-]{1,14}", q):
                gene_list = [q.upper()]
            else:
                trait_q = q
        if rs_list:
            rset = {r.lower() for r in rs_list}
            sub = sub[sub["SNPS"].astype(str).str.lower().isin(rset)]
        if gene_list:
            gset = set(gene_list)
            def _gene_match(val: Any) -> bool:
                s = str(val or "").upper()
                if not s or s == "NAN":
                    return False
                return bool(gset.intersection(re.split(r"[,;\s\-]+", s)))
            mask_g = sub["MAPPED_GENE"].map(_gene_match) | sub["REPORTED GENE(S)"].map(_gene_match)
            sub = sub[mask_g]
        if trait_q:
            t_low = trait_q.lower()
            sub_t = sub[sub["DISEASE/TRAIT"].astype(str).str.lower().str.contains(t_low, na=False, regex=False)]
            if sub_t.empty and "-" in t_low:
                sub_t = sub[sub["DISEASE/TRAIT"].astype(str).str.lower().str.contains(t_low.replace("-", " "), na=False, regex=False)]
            sub = sub_t
        if sub.empty:
            return {"source": "gwas_catalog_local", "found": False, "count": 0, "results": []}
        if "PVALUE_MLOG" in sub.columns:
            sub = sub.sort_values("PVALUE_MLOG", ascending=False)
        lim = max(1, min(int(top), 60))
        rows = []
        for _, r in sub.head(lim).iterrows():
            rows.append({
                "snp": str(r.get("SNPS") or ""),
                "trait": str(r.get("DISEASE/TRAIT") or ""),
                "reported_gene": str(r.get("REPORTED GENE(S)") or ""),
                "mapped_gene": str(r.get("MAPPED_GENE") or ""),
                "p_value": str(r.get("P-VALUE") or ""),
                "mlog10p": round(float(r["PVALUE_MLOG"]), 2) if pd.notna(r.get("PVALUE_MLOG")) else None,
                "pmid": str(r.get("PUBMEDID") or "").replace(".0", ""),
            })
        return {"source": "gwas_catalog_local", "found": True, "total_matches": int(len(sub)), "count": len(rows), "results": rows}
    except Exception as e:
        return {"source": "gwas_catalog_local", "found": False, "error": str(e)[:160]}


def rank_causal_genes(trait: str, candidate_genes: list[str] | str) -> dict[str, Any]:
    """Rank candidate causal genes for a GWAS trait combining local GWAS Catalog, DisGeNET, and Open Targets."""
    cands = _parse_gene_list(candidate_genes)[:30]
    if not cands:
        return {"trait": trait, "ranked": []}
    gwas_hits = gwas_local(genes=cands, trait=trait, top=60)
    dg_hits = disgenet(trait, check_genes=cands, top=15)
    ot_text = ""
    try:
        ot_text = open_targets(trait, kind="disease", top=25)
    except Exception:
        pass
    scores: dict[str, dict[str, Any]] = {g: {"gene": g, "gwas_hits": 0, "max_mlog10p": 0.0, "disgenet_hit": False, "opentargets_top25": False, "score": 0.0} for g in cands}
    for row in (gwas_hits.get("results") or []):
        blob = f"{row.get('mapped_gene', '')} {row.get('reported_gene', '')}".upper()
        tokens = set(re.split(r"[,;\s]+", blob))
        mlog = float(row.get("mlog10p") or 0.0)
        for g in cands:
            if g.upper() in tokens:
                scores[g]["gwas_hits"] += 1
                scores[g]["max_mlog10p"] = max(scores[g]["max_mlog10p"], mlog)
    for res in (dg_hits.get("results") or []):
        for mg in (res.get("matches") or []):
            for g in cands:
                if g.upper() == str(mg).upper():
                    scores[g]["disgenet_hit"] = True
    ot_up = ot_text.upper()
    for g in cands:
        if re.search(rf"\b{re.escape(g.upper())}\b", ot_up):
            scores[g]["opentargets_top25"] = True
    for g, s in scores.items():
        s["score"] = round(
            (min(s["max_mlog10p"], 100.0) / 10.0)
            + (1.5 if s["gwas_hits"] > 0 else 0.0)
            + (2.5 if s["disgenet_hit"] else 0.0)
            + (3.0 if s["opentargets_top25"] else 0.0),
            3,
        )
    ranked = sorted(scores.values(), key=lambda x: (x["score"], x["max_mlog10p"], x["gwas_hits"]), reverse=True)
    return {"trait": trait, "ranked": ranked, "gwas_total_matches": gwas_hits.get("total_matches", 0), "disgenet_sets": dg_hits.get("count", 0)}


def identify_protein_sequence(seq: str, organism: str = "human") -> dict[str, Any]:
    """Identify a human protein (UniProt accession & gene symbol) from a raw amino-acid sequence via UniProt peptide search."""
    from biomni_ui.core import http_cache

    clean = re.sub(r"[^ACDEFGHIKLMNPQRSTVWY]", "", str(seq or "").upper())
    if len(clean) < 12:
        return {"found": False, "error": "sequence too short (need >=12 aa)"}
    # Try UniProt peptide query with informative 30-aa windows (start, middle, near-end)
    tax = "9606" if "human" in str(organism or "").lower() else ""
    windows = [clean[:30], clean[len(clean) // 2 : len(clean) // 2 + 30], clean[-35:-5] if len(clean) > 40 else clean]
    for win in windows:
        if len(win) < 12:
            continue
        try:
            url = "https://www.ebi.ac.uk/Tools/services/rest/dbfetch"  # unused placeholder guard
            _ = url
            d = http_cache.fetch_json(
                "https://rest.uniprot.org/uniprotkb/search",
                params={
                    "query": f'(length:[{max(1, len(clean) - 10)} TO {len(clean) + 10}]) AND (organism_id:{tax})' if tax else f"length:[{max(1, len(clean) - 10)} TO {len(clean) + 10}]",
                    "fields": "accession,id,gene_primary,protein_name,sequence,length",
                    "size": 25,
                    "format": "json",
                },
                ttl_seconds=86400,
                timeout_s=15.0,
            )
            for item in (d.get("results") or []):
                cand_seq = str(((item.get("sequence") or {}).get("value")) or "").upper()
                if cand_seq and (cand_seq == clean or win in cand_seq):
                    genes = [g.get("geneName", {}).get("value", "") for g in (item.get("genes") or []) if isinstance(g, dict)]
                    pname = (((item.get("proteinDescription") or {}).get("recommendedName") or {}).get("fullName") or {}).get("value", "")
                    return {
                        "found": True,
                        "source": "uniprot_exact_length",
                        "accession": str(item.get("primaryAccession") or ""),
                        "gene": genes[0] if genes else "",
                        "protein_name": pname,
                        "length": len(cand_seq),
                        "exact_match": cand_seq == clean,
                    }
        except Exception:
            continue
    return {"found": False, "length": len(clean), "note": "No exact match in UniProt top-25 length candidates; use mmseqs2/BLAST or ClinVar gene lookup."}


def disgenet(query: str, check_genes: list[str] | None = None, top: int = 20) -> dict[str, Any]:
    """Query local data_lake DisGeNET.parquet by disorder keyword or gene symbol."""
    dl = data_lake_dir()
    if dl is None or not (dl / "DisGeNET.parquet").is_file():
        return {"source": "disgenet_local", "found": False, "error": "DisGeNET.parquet not available locally"}
    try:
        import pandas as pd

        df = pd.read_parquet(dl / "DisGeNET.parquet")
        q = str(query or "").strip()
        ql = q.lower()
        hits = []
        wanted = {str(g).strip().upper() for g in (check_genes or []) if str(g).strip()}
        for row in df.itertuples(index=False):
            disorder = str(row.Disorder or "")
            genes = _parse_gene_list(row.Genes)
            gset = {g.upper() for g in genes}
            if ql in disorder.lower() or q.upper() in gset:
                rec: dict[str, Any] = {"disorder": disorder, "count": len(genes), "genes": genes[:40]}
                if wanted:
                    rec["matches"] = [g for g in (check_genes or []) if str(g).strip().upper() in gset]
                hits.append(rec)
                if len(hits) >= max(1, min(int(top), 50)):
                    break
        return {"source": "disgenet_local", "query": q, "found": bool(hits), "count": len(hits), "results": hits}
    except Exception as e:
        return {"source": "disgenet_local", "found": False, "error": str(e)[:160]}


def virus_host_ppi(query: str, check_genes: list[str] | None = None, top: int = 20) -> dict[str, Any]:
    """Query local data_lake Virus-Host_PPI_P-HIPSTER_2020.parquet by viral protein or host gene."""
    dl = data_lake_dir()
    if dl is None or not (dl / "Virus-Host_PPI_P-HIPSTER_2020.parquet").is_file():
        return {"source": "p_hipster_local", "found": False, "error": "Virus-Host_PPI_P-HIPSTER_2020.parquet not available locally"}
    try:
        import pandas as pd

        df = pd.read_parquet(dl / "Virus-Host_PPI_P-HIPSTER_2020.parquet")
        col_v = "Viral Protien" if "Viral Protien" in df.columns else df.columns[0]
        q = str(query or "").strip()
        ql = q.lower()
        wanted = {str(g).strip().upper() for g in (check_genes or []) if str(g).strip()}
        hits = []
        for _, row in df.iterrows():
            vname = str(row[col_v] or "")
            genes = _parse_gene_list(row["Genes"])
            gset = {g.upper() for g in genes}
            if ql in vname.lower() or q.upper() in gset:
                rec: dict[str, Any] = {"viral_protein": vname, "count": len(genes), "genes": genes[:50]}
                if wanted:
                    rec["matches"] = [g for g in (check_genes or []) if str(g).strip().upper() in gset]
                hits.append(rec)
                if len(hits) >= max(1, min(int(top), 50)):
                    break
        return {"source": "p_hipster_local", "query": q, "found": bool(hits), "count": len(hits), "results": hits}
    except Exception as e:
        return {"source": "p_hipster_local", "found": False, "error": str(e)[:160]}


def mirdb_targets(mirna_or_gene: str, check_genes: list[str] | None = None, top: int = 25) -> dict[str, Any]:
    """Query local data_lake miRDB_v6.0_results.parquet by miRNA name or target gene symbol."""
    dl = data_lake_dir()
    if dl is None or not (dl / "miRDB_v6.0_results.parquet").is_file():
        return {"source": "mirdb_local", "found": False, "error": "miRDB_v6.0_results.parquet not available locally"}
    try:
        import pyarrow.compute as pc
        import pyarrow.parquet as pq

        q = str(mirna_or_gene or "").strip()
        tbl = pq.read_table(dl / "miRDB_v6.0_results.parquet", columns=["miRNA", "target_symbol", "score"])
        if "mir" in q.lower() or "let-" in q.lower():
            mask = pc.match_substring(tbl["miRNA"], pattern=q, ignore_case=True)
        else:
            mask = pc.equal(pc.utf8_upper(tbl["target_symbol"]), q.upper())
        sub = tbl.filter(mask).to_pandas()
        if check_genes:
            wanted = {str(g).strip().upper() for g in check_genes if str(g).strip()}
            sub = sub[sub["target_symbol"].astype(str).str.upper().isin(wanted)]
        sub = sub.sort_values("score", ascending=False).head(max(1, min(int(top), 100)))
        rows = sub.to_dict(orient="records")
        return {"source": "mirdb_local", "query": q, "found": bool(rows), "count": len(rows), "results": rows}
    except Exception as e:
        return {"source": "mirdb_local", "found": False, "error": str(e)[:160]}


def depmap_scores(genes: list[str] | str, cell_line_keyword: str = "", top: int = 15) -> dict[str, Any]:
    """Fast column-selective lookup in local DepMap_CRISPRGeneEffect.csv + DepMap_Model.csv."""
    dl = data_lake_dir()
    eff_path = (dl / "DepMap_CRISPRGeneEffect.csv") if dl else None
    mod_path = (dl / "DepMap_Model.csv") if dl else None
    if not eff_path or not eff_path.is_file():
        return {"source": "depmap_local", "found": False, "error": "DepMap_CRISPRGeneEffect.csv not available locally"}
    try:
        import pandas as pd

        gene_list = [g.upper() for g in _parse_gene_list(genes)][:20]
        header = eff_path.open("r", encoding="utf-8", errors="replace").readline().strip().split(",")
        id_col = header[0] if header[0] else "Unnamed: 0"
        matched_cols = [c for c in header[1:] if c.split(" ", 1)[0].strip().upper() in set(gene_list)]
        if not matched_cols:
            return {"source": "depmap_local", "found": False, "genes": gene_list, "note": "no matching gene columns"}
        usecols = [0 if id_col == "Unnamed: 0" else id_col, *[header.index(c) for c in matched_cols]]
        df = pd.read_csv(eff_path, usecols=usecols)
        first_col = df.columns[0]
        kw = str(cell_line_keyword or "").strip().lower()
        if kw and mod_path and mod_path.is_file():
            mdf = pd.read_csv(mod_path, usecols=lambda c: c in ("ModelID", "CellLineName", "StrippedCellLineName", "OncotreeLineage", "OncotreePrimaryDisease"))
            m_mask = mdf.astype(str).apply(lambda col: col.str.lower().str.contains(kw, na=False)).any(axis=1)
            keep_ids = set(mdf.loc[m_mask, "ModelID"].astype(str))
            df = df[df[first_col].astype(str).isin(keep_ids)]
        summary = []
        for col in matched_cols:
            s = pd.to_numeric(df[col], errors="coerce").dropna()
            summary.append({
                "gene": col.split(" ", 1)[0],
                "n_lines": int(len(s)),
                "mean_effect": round(float(s.mean()), 4) if len(s) else None,
                "min_effect": round(float(s.min()), 4) if len(s) else None,
                "median_effect": round(float(s.median()), 4) if len(s) else None,
            })
        summary.sort(key=lambda r: r["mean_effect"] if r["mean_effect"] is not None else 0.0)
        return {"source": "depmap_local", "cell_line_filter": cell_line_keyword, "results": summary[: max(1, min(int(top), 50))]}
    except Exception as e:
        return {"source": "depmap_local", "found": False, "error": str(e)[:160]}


def omim_local(query: str, top: int = 15) -> dict[str, Any]:
    """Query local data_lake omim.parquet by gene symbol, Ensembl ID, MIM number, or phenotype keyword."""
    dl = data_lake_dir()
    if dl is None or not (dl / "omim.parquet").is_file():
        return {"source": "omim_local", "found": False, "error": "omim.parquet not available locally"}
    try:
        import pandas as pd

        df = pd.read_parquet(dl / "omim.parquet", columns=["MIM Number", "Approved Gene Symbol", "Ensembl Gene ID", "Gene Name", "Phenotypes"])
        q = str(query or "").strip()
        qu = q.upper()
        ql = q.lower()
        mask = (
            df["Approved Gene Symbol"].astype(str).str.upper().eq(qu)
            | df["Ensembl Gene ID"].astype(str).str.upper().eq(qu)
            | df["MIM Number"].astype(str).str.startswith(q)
            | df["Phenotypes"].astype(str).str.lower().str.contains(ql, na=False, regex=False)
            | df["Gene Name"].astype(str).str.lower().str.contains(ql, na=False, regex=False)
        )
        sub = df[mask].head(max(1, min(int(top), 50)))
        rows = [
            {
                "mim": str(r["MIM Number"]).replace(".0", ""),
                "symbol": str(r["Approved Gene Symbol"] or ""),
                "ensembl_id": str(r["Ensembl Gene ID"] or ""),
                "gene_name": str(r["Gene Name"] or "")[:120],
                "phenotypes": str(r["Phenotypes"] or "")[:300],
            }
            for _, r in sub.iterrows()
        ]
        return {"source": "omim_local", "query": q, "found": bool(rows), "count": len(rows), "results": rows}
    except Exception as e:
        return {"source": "omim_local", "found": False, "error": str(e)[:160]}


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


def string_ppi(gene: str | list[str] | tuple[str, ...], limit: int = 15, species: int = 9606) -> str:
    if isinstance(gene, (list, tuple, set)):
        gene = ",".join(str(g).strip() for g in gene if str(g).strip())
    return dbtools.string_interactions(str(gene), limit=limit, species=species)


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
    """Fetch exact MSigDB human gene-set membership (local data_lake parquet first, GSEA public JSON fallback)."""
    import urllib.parse as _up
    from biomni_ui.core import http_cache

    gs_name = str(name or "").strip().upper()
    dl = data_lake_dir()
    if dl is not None:
        try:
            import pandas as pd

            for fp in sorted(list(dl.glob("msigdb_human_*.parquet")) + list(dl.glob("mousemine_*.parquet"))):
                df = pd.read_parquet(fp, columns=["chromosome_id", "collection", "geneSymbols"])
                hit = df[df["chromosome_id"].astype(str).str.upper() == gs_name]
                if not hit.empty:
                    row = hit.iloc[0]
                    syms = _parse_gene_list(row["geneSymbols"])
                    out_local: dict[str, Any] = {
                        "source": f"data_lake:{fp.name}",
                        "name": gs_name,
                        "found": bool(syms),
                        "collection": str(row["collection"] or ""),
                        "count": len(syms),
                        "gene_symbols": syms if len(syms) <= 250 else syms[:250],
                    }
                    if check_genes:
                        sset = {g.upper() for g in syms}
                        out_local["matches"] = [g for g in check_genes if str(g).strip().upper() in sset]
                    return out_local
        except Exception:
            pass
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

def ensembl_gene(
    gene: str = "",
    *,
    symbol: str = "",
    ensembl_id: str = "",
    gene_id: str = "",
) -> str:
    """Resolve an Ensembl ID (ENSG*) or gene symbol (local data_lake gene_info.parquet first, Ensembl REST fallback)."""
    q = str(gene or symbol or ensembl_id or gene_id or "").strip()
    if not q:
        return "Empty gene identifier"
    by_id, by_name = _local_gene_info_maps()
    rec = by_id.get(q.upper()) if q.upper().startswith("ENSG") else by_name.get(q.upper())
    if rec:
        return (
            f"{rec['gene_id']} | {rec['gene_name'] or q} | {rec['gene_type']} | "
            f"chr{rec['chr']}:{rec['start']}-{rec['end']} ({rec['strand']}) | "
            f"canonical {rec['transcript_id']} [local data_lake]"
        )
    return dbtools.ensembl_gene(q)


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

    wanted_parents: set[str] = set()
    hp_parents = _local_hp_parents()
    if hp_parents:
        for hid in wanted_hpos:
            wanted_parents.update(hp_parents.get(hid, ()))

    def _score_one(g: str) -> dict[str, Any]:
        meta = _resolve_hgnc(g)
        hgnc = meta.get("hgnc_id") or ""
        if not hgnc:
            return {**meta, "matched_count": 0, "semantic_score": 0.0, "specificity_score": 0.0, "matched_hpos": [], "total_gene_hpos": 0, "top_diseases": []}
        try:
            gp = http_cache.fetch_json(
                "https://api-v3.monarchinitiative.org/v3/api/association",
                params={"subject": hgnc, "category": "biolink:GeneToPhenotypicFeatureAssociation", "limit": 200},
                ttl_seconds=7 * 86400,
                timeout_s=12.0,
            )
            items = gp.get("items") or []
            matched = []
            target_hpos: set[str] = set()
            seen_hp: set[str] = set()
            for it in items:
                oid = str(it.get("object") or "").upper()
                if oid.startswith("HP:"):
                    target_hpos.add(oid)
                if oid in wanted_hpos and oid not in seen_hp:
                    seen_hp.add(oid)
                    matched.append(f"{oid} ({it.get('object_label') or ''})")
        except Exception as e:
            return {**meta, "matched_count": 0, "semantic_score": 0.0, "specificity_score": 0.0, "matched_hpos": [], "error": str(e)[:120], "top_diseases": []}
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
        sem_score, _ = _hpo_bma_score(wanted_hpos, target_hpos)
        specificity = round(len(matched) / math.log2(max(2, len(items) + 1)), 4) if matched else 0.0
        return {
            **meta,
            "matched_count": len(matched),
            "semantic_score": sem_score,
            "specificity_score": specificity,
            "total_gene_hpos": len(items),
            "matched_hpos": matched,
            "top_diseases": diseases,
        }

    scored = list(parallel({g: (lambda g=g: _score_one(g)) for g in cands}, max_workers=max_workers).values())
    ok_rows = [r for r in scored if isinstance(r, dict)]
    ok_rows.sort(key=lambda r: (float(r.get("semantic_score") or 0.0), float(r.get("specificity_score") or 0.0), int(r.get("matched_count") or 0)), reverse=True)
    return {"source": "monarch_v3+hp_ic_bma", "query_hpo_count": len(wanted_hpos), "ranked": ok_rows}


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

    wanted_parents: set[str] = set()
    hp_parents = _local_hp_parents()
    if hp_parents:
        for hid in wanted_hpos:
            wanted_parents.update(hp_parents.get(hid, ()))

    def _score_dis(entry: dict[str, Any]) -> dict[str, Any]:
        did = entry["id"]
        matched: list[str] = []
        target_hpos: set[str] = set()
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
                if oid.startswith("HP:"):
                    target_hpos.add(oid)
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
        sem_score, _ = _hpo_bma_score(wanted_hpos, target_hpos)
        specificity = round(len(matched) / math.log2(max(2, total_d_hpos + 1)), 4) if matched else 0.0
        return {
            **entry,
            "OMIM_ID": omim_id,
            "matched_count": len(matched),
            "semantic_score": sem_score,
            "specificity_score": specificity,
            "total_disease_hpos": total_d_hpos,
            "matched_hpos": matched,
        }

    ranked = [r for r in parallel({k: (lambda v=v: _score_dis(v)) for k, v in list(dis_map.items())[:18]}, max_workers=6).values() if isinstance(r, dict)]
    ranked.sort(key=lambda r: (float(r.get("semantic_score") or 0.0), float(r.get("specificity_score") or 0.0), int(r.get("matched_count") or 0)), reverse=True)
    return {"source": "monarch_v3+hp_ic_bma", "query_hpo_count": len(wanted_hpos), "ranked_diseases": ranked[:12]}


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


def gtrd_targets(tf_gene: str, check_genes: list[str] | None = None) -> dict[str, Any]:
    """Query local MSigDB C3 GTRD TF-target gene sets by TF symbol (e.g. 'NFKB1' or 'ZNF134_TARGET_GENES')."""
    dl = data_lake_dir()
    fp = (dl / "msigdb_human_c3_subset_transcription_factor_targets_from_GTRD.parquet") if dl else None
    if not fp or not fp.is_file():
        return {"source": "gtrd_local", "found": False, "error": "GTRD parquet not available locally"}
    try:
        import pandas as pd

        df = pd.read_parquet(fp, columns=["chromosome_id", "geneSymbols"])
        q = str(tf_gene or "").strip().upper()
        hit = df[df["chromosome_id"].astype(str).str.upper() == q]
        if hit.empty:
            hit = df[df["chromosome_id"].astype(str).str.upper().str.startswith(q + "_")]
        if hit.empty:
            hit = df[df["chromosome_id"].astype(str).str.upper().str.contains(q, na=False, regex=False)]
        if hit.empty:
            return {"source": "gtrd_local", "query": q, "found": False, "gene_symbols": []}
        wanted = {str(g).strip().upper() for g in (check_genes or []) if str(g).strip()}
        sets = []
        for _, row in hit.head(5).iterrows():
            syms = _parse_gene_list(row["geneSymbols"])
            rec: dict[str, Any] = {"name": str(row["chromosome_id"]), "count": len(syms), "gene_symbols": syms[:250]}
            if wanted:
                sset = {g.upper() for g in syms}
                rec["matches"] = [g for g in (check_genes or []) if str(g).strip().upper() in sset]
            sets.append(rec)
        return {"source": "gtrd_local", "query": q, "found": True, "count": len(sets), "sets": sets}
    except Exception as e:
        return {"source": "gtrd_local", "found": False, "error": str(e)[:160]}


def seq_digest(
    seq: str,
    enzyme: str | list[str] = "",
    circular: bool = False,
    *,
    enzymes: str | list[str] | None = None,
    is_circular: bool | None = None,
) -> dict[str, Any]:
    """Compact BioPython restriction digest returning exact cut positions & sorted fragment lengths (linear default)."""
    if is_circular is not None:
        circular = bool(is_circular)
    enz_in = enzymes if enzymes is not None else enzyme
    if isinstance(enz_in, (list, tuple)):
        enz_names = [str(e).strip() for e in enz_in if str(e).strip()]
        if len(enz_names) > 1:
            return {"enzymes": enz_names, "circular": circular, "results": {e: seq_digest(seq, e, circular=circular) for e in enz_names}}
        enz_name = enz_names[0] if enz_names else ""
    else:
        enz_name = str(enz_in or "").strip()
    clean = "".join(ch for ch in str(seq or "").upper() if ch in "ACGTN")
    try:
        from Bio import Restriction
        from Bio.Seq import Seq

        enz_cls = getattr(Restriction, enz_name, None)
        if enz_cls is None:
            return {"error": f"Unknown restriction enzyme: {enz_name}"}
        s = Seq(clean)
        lin_cuts = sorted(enz_cls.search(s, linear=True))
        cir_cuts = sorted(enz_cls.search(s, linear=False))
        def _frags(cuts: list[int], is_cir: bool) -> list[int]:
            if not cuts:
                return [len(clean)]
            if is_cir:
                return sorted([cuts[i + 1] - cuts[i] for i in range(len(cuts) - 1)] + [(len(clean) - cuts[-1]) + cuts[0]], reverse=True)
            return sorted([f for f in ([cuts[0] - 1] + [cuts[i + 1] - cuts[i] for i in range(len(cuts) - 1)] + [len(clean) - (cuts[-1] - 1)]) if f > 0], reverse=True)
        cuts = cir_cuts if circular else lin_cuts
        frags = _frags(cuts, circular)
        return {
            "enzyme": enz_name,
            "length": len(clean),
            "circular": circular,
            "num_cuts": len(cuts),
            "cut_positions_1based": cuts,
            "fragment_lengths": frags,
            "linear_fragment_lengths": _frags(lin_cuts, False),
            "circular_fragment_lengths": _frags(cir_cuts, True),
        }
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}


def _clean_screen_context(ctx: str) -> str:
    """Strip dose/duration noise tokens that zero out Europe PMC CRISPR screen queries."""
    cleaned = re.sub(
        r"\b\d+(?:\.\d+)?\s*(?:nM|uM|µM|mM|ug/ml|µg/ml|mg/ml|days?|hrs?|hours?|weeks?|months?)\b",
        " ",
        ctx,
        flags=re.I,
    )
    cleaned = re.sub(r"\b(?:prolonged|continuous|chronic|acute|exposure|treatment)\b", " ", cleaned, flags=re.I)
    return re.sub(r"\s+", " ", cleaned).strip()


def biogrid_orcs_screen(query: str, candidate_genes: list[str] | str | None = None, max_results: int = 5) -> dict[str, Any]:
    """Search public BioGRID ORCS CRISPR screens by keyword/drug/cell-line and check candidate hits inside top screens."""
    import urllib.parse as _up
    from biomni_ui.core import http_cache

    q = _clean_screen_context(str(query or "").strip())
    if not q:
        return {"source": "biogrid_orcs", "query": "", "screens": []}
    url = f"https://orcs.thebiogrid.org/Search?search={_up.quote(q)}"
    try:
        _, _, raw = http_cache.fetch(url, ttl_seconds=86400, timeout_s=15.0, max_bytes=2 * 1024 * 1024)
        html = raw.decode("utf-8", errors="replace")
        screen_ids = list(dict.fromkeys(re.findall(r"/Screen/(\d+)", html)))[: max(1, min(int(max_results), 8))]
        pmids = list(dict.fromkeys(re.findall(r"pubmed\.ncbi\.nlm\.nih\.gov/(\d+)", html)))[:10]
        cands = [g.upper() for g in _parse_gene_list(candidate_genes)][:25] if candidate_genes else []
        screen_hits: list[dict[str, Any]] = []
        if cands and screen_ids:
            def _check_screen(sid: str) -> dict[str, Any]:
                s_url = f"https://orcs.thebiogrid.org/Screen/{sid}"
                try:
                    _, _, sraw = http_cache.fetch(s_url, ttl_seconds=86400, timeout_s=12.0, max_bytes=3 * 1024 * 1024)
                    shtml = sraw.decode("utf-8", errors="replace")
                    title_m = re.search(r"<title>(.*?)</title>", shtml, re.S | re.I)
                    title = re.sub(r"\s+", " ", title_m.group(1)).strip()[:120] if title_m else ""
                    matched = [g for g in cands if re.search(rf">\s*{re.escape(g)}\s*<", shtml, re.I)]
                    return {"screen_id": sid, "url": s_url, "title": title, "matched_candidates": matched}
                except Exception as exc:
                    return {"screen_id": sid, "url": s_url, "error": str(exc)[:100], "matched_candidates": []}
            screen_hits = [v for v in parallel({sid: (lambda sid=sid: _check_screen(sid)) for sid in screen_ids}, max_workers=4).values() if isinstance(v, dict)]
        return {
            "source": "biogrid_orcs",
            "query": q,
            "search_url": url,
            "screen_ids": screen_ids,
            "screen_urls": [f"https://orcs.thebiogrid.org/Screen/{sid}" for sid in screen_ids],
            "pmids": pmids,
            "screen_hits": screen_hits,
        }
    except Exception as e:
        return {"source": "biogrid_orcs", "query": q, "error": str(e)[:140], "screen_ids": []}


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
    """Rank candidate genes for a CRISPR perturbation / screen context using cleaned Europe PMC queries (conference abstracts excluded)."""
    from biomni_ui.core import http_cache

    ctx_raw = str(context_keywords or context or keywords or query or "").strip()
    raw_genes = candidate_genes if candidate_genes is not None else (genes if genes is not None else gene)
    if raw_genes is None and ctx_raw and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{1,19}", ctx_raw):
        raw_genes, ctx_raw = [ctx_raw], str(context or keywords or query or "").strip()
    if isinstance(raw_genes, str):
        raw_genes = [s.strip() for s in re.split(r"[,;]+|\s+", raw_genes) if s.strip()]
    cands = [str(g).strip() for g in (raw_genes or []) if str(g).strip()][:25]
    ctx = _clean_screen_context(ctx_raw)
    if not cands:
        return {"source": "europepmc", "context": ctx, "ranked": []}

    noise_filter = 'NOT (SRC:AGR OR TITLE:"Annual Meeting" OR TITLE:"Abstracts" OR TITLE:"ISEV" OR TITLE:"EACR" OR TITLE:"ESHG")'
    has_screen = bool(re.search(r"\b(crispr|sgrna|screen|knockout|depmap|orcs|resistance|sensitivity)\b", ctx, re.I))

    def _run_batch(q_ctx: str) -> list[dict[str, Any]]:
        def _query_one(g: str) -> dict[str, Any]:
            base = f'"{g}" AND ({q_ctx})' if q_ctx else f'"{g}" AND (CRISPR OR screen OR knockout OR resistance)'
            if q_ctx and not has_screen:
                base += " AND (CRISPR OR screen OR knockout OR sgRNA OR resistance)"
            full_q = f"{base} {noise_filter}"
            try:
                d = http_cache.fetch_json(
                    "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
                    params={"query": full_q, "format": "json", "resultType": "lite", "pageSize": 3},
                    ttl_seconds=86400,
                    timeout_s=12.0,
                )
                hit_count = int(d.get("hitCount") or 0)
                items = ((d.get("resultList") or {}).get("result")) or []
                return {
                    "gene": g,
                    "hit_count": hit_count,
                    "pmids": [str(x.get("pmid") or "") for x in items[:3] if x.get("pmid")],
                    "top_titles": [str(x.get("title") or "")[:120] for x in items[:2]],
                }
            except Exception as e:
                return {"gene": g, "hit_count": 0, "error": str(e)[:120], "pmids": [], "top_titles": []}

        res = parallel({g: (lambda g=g: _query_one(g)) for g in cands}, max_workers=max_workers)
        ranked = [v for v in res.values() if isinstance(v, dict)]
        ranked.sort(key=lambda r: int(r.get("hit_count") or 0), reverse=True)
        return ranked

    ranked = _run_batch(ctx)
    if ctx and all(int(r.get("hit_count") or 0) == 0 for r in ranked):
        core_tokens = [tok for tok in ctx.split() if len(tok) >= 4][:3]
        if core_tokens and " ".join(core_tokens) != ctx:
            ranked = _run_batch(" ".join(core_tokens))
            return {"source": "europepmc", "context": ctx, "fallback_context": " ".join(core_tokens), "ranked": ranked}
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
    "Code Mode (`mpb` is pre-loaded in `python`, and `import mpb` also works; always use `python` blocks instead of `bash` for Python code): "
    "for 2+ database/literature lookups or batch filtering, run ONE `python` step with `mpb.parallel({'k1': lambda: mpb.pubmed(...), 'k2': lambda: mpb.fda_label(...), ...})` "
    "(give each ID its own key — never put a list comprehension inside a single lambda). "
    "Local Biomni data_lake (optional, auto-detected as `mpb.DATA_LAKE_DIR`): check `mpb.data_lake_files()` and use fast offline helpers "
    "`mpb.msigdb_geneset`, `mpb.gtrd_targets`, `mpb.gwas_local`, `mpb.rank_causal_genes`, `mpb.disgenet`, `mpb.virus_host_ppi`, `mpb.mirdb_targets`, `mpb.depmap_scores`, `mpb.omim_local`, `mpb.ensembl_gene`, `mpb.identify_protein_sequence` "
    "(never assume `/mnt/data/`). "
    "Available `mpb` helpers: pubmed, paper_abstracts, openalex, open_targets, tractability, clinical_trials, trial_details, "
    "chembl, gnomad, clinvar, uniprot, pdb, alphafold, gtex, hpa, reactome, string_ppi, fda_label, fda_ae, pubchem, geo, "
    "mygene, my_gene, ensembl_gene, msigdb_geneset, disgenet, virus_host_ppi, mirdb_targets, depmap_scores, omim_local, data_lake_files, "
    "chip_atlas_targets, hpo_term, hpo_match_genes(hpo_ids=[...], candidate_genes=[...]), "
    "rare_disease_diagnose(hpo_ids=[...], candidate_genes=[...]) (always call `mpb.rare_disease_diagnose`, never import from `biomni.tool.database`), "
    "crispr_screen_search(context_keywords=..., candidate_genes=[...]), biogrid_orcs_screen(query), "
    "seq_digest (linear by default), seq_orfs, web_search, "
    "cbioportal, interpro, enrichr, dgidb, gwas_associations, gwas_variant, gwas_gene, variant_phenotypes, cellosaurus_search. "
    "For open-access paper figures use `mpb.paper_figures(pmid_or_pmcid)` (downloads original PMC PNGs + captions; never `import fitz` on Windows, use `pdfplumber` or `PyPDF2` if reading local PDFs). "
    "For Office deliverables use `mpb.make_deck` (.pptx), `mpb.make_docx` (.docx), `mpb.make_xlsx` (.xlsx), `mpb.make_pdf` (.pdf), `mpb.read_office`."
)


def help() -> str:  # noqa: A001
    return SDK_BRIEF
