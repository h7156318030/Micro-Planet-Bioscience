"""Declarative Fast Scientific Connectors + Exa AI-Native MCP Web Search + Citation Graph & Retraction Audit.

Selectively adopts Open-Science's highest-ROI tool-calling patterns directly into Micro-Planet Bioscience:
1. Declarative `ConnectorSpec` (`id`, `domain`, `scheduling='parallel'`, `ttl_seconds`, `required`, `use_when`, `run`)
   eliminating Python code-generation round-trips for the top 30+ biomedical APIs (<1s compact JSON output).
2. Exa AI-native anonymous Streamable-HTTP MCP semantic web search (`https://mcp.exa.ai/mcp`) with freshness
   windows (`day|week|month|year`), domain allowlist, and automatic fallback.
3. Progressive literature funnel primitives:
   - Compact metadata search (PubMed, EuropePMC, OpenAlex, CrossRef, arXiv, bioRxiv) with ~120B/paper output
   - `expand_citations(doi)`: 1-call backward (references) + forward (cited-by) citation graph walk via OpenAlex
   - `verify_dois(dois)`: batch CrossRef verification + `updated-by` / `update-to` retraction detection!
"""

from __future__ import annotations

import json
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Any, Callable

import threading
from biomni_ui.core import http_cache

EXA_MCP_ENDPOINT = "https://mcp.exa.ai/mcp?tools=web_search_advanced_exa"
FRESHNESS_DAYS = {"day": 1, "week": 7, "month": 30, "year": 365}


@dataclass(frozen=True)
class ConnectorSpec:
    id: str
    domain: str
    description: str
    use_when: str
    required: tuple[str, ...] = ()
    params: dict[str, str] = field(default_factory=dict)
    scheduling: str = "parallel"  # "parallel" | "serial"
    ttl_seconds: int = 3600
    run: Callable[[dict[str, Any]], Any] = lambda args: {}


REGISTRY: dict[str, ConnectorSpec] = {}


def register(spec: ConnectorSpec) -> ConnectorSpec:
    REGISTRY[spec.id] = spec
    return spec


def _clean_doi(doi: str) -> str:
    d = (doi or "").strip()
    d = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", d, flags=re.I)
    d = re.sub(r"^doi:\s*", "", d, flags=re.I)
    return d.strip().rstrip(".,;)")


def _short_authors(names: list[str]) -> str:
    clean = [n.strip() for n in names if n and n.strip()]
    if not clean:
        return ""
    if len(clean) == 1:
        return clean[0]
    if len(clean) == 2:
        return f"{clean[0]}, {clean[1]}"
    return f"{clean[0]} et al."


# ======================================================================================
# 1. Exa AI-Native Semantic Web Search (Free Anonymous Streamable-HTTP MCP)
# ======================================================================================

_EXA_COOLDOWN_UNTIL: float = 0.0


def _exa_web_search(args: dict[str, Any]) -> dict[str, Any]:
    global _EXA_COOLDOWN_UNTIL
    query = str(args.get("query") or "").strip()
    limit = max(1, min(int(args.get("limit") or 8), 15))
    freshness = str(args.get("freshness") or "").strip().lower()
    domains = args.get("domains") or []
    if isinstance(domains, str):
        domains = [d.strip() for d in domains.split(",") if d.strip()]

    tool_args: dict[str, Any] = {
        "query": query,
        "numResults": limit,
        "type": "auto",
    }
    if domains:
        tool_args["includeDomains"] = list(domains)[:10]
    if freshness in FRESHNESS_DAYS:
        start_ts = time.time() - FRESHNESS_DAYS[freshness] * 86400
        tool_args["startPublishedDate"] = time.strftime("%Y-%m-%d", time.gmtime(start_ts))

    rpc_payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "web_search_advanced_exa",
            "arguments": tool_args,
        },
    }
    if time.time() < _EXA_COOLDOWN_UNTIL:
        exa_err = "exa_429_cooldown_active"
    else:
        try:
            _, ctype, raw = http_cache.fetch(
                EXA_MCP_ENDPOINT,
                method="POST",
                headers={"Accept": "application/json, text/event-stream", "Content-Type": "application/json"},
                json_body=rpc_payload,
                ttl_seconds=1800,
                timeout_s=8.0,
                total_deadline_s=10.0,
                retries=0,
                max_bytes=512 * 1024,
            )
            text = raw.decode("utf-8", errors="replace")
            # Streamable-HTTP MCP may return SSE (`data: {...}`) or direct JSON
            parsed = None
            if "text/event-stream" in ctype or text.lstrip().startswith("event:") or text.lstrip().startswith("data:"):
                for line in text.splitlines():
                    if line.startswith("data:"):
                        cand = line[5:].strip()
                        if cand.startswith("{"):
                            try:
                                parsed = json.loads(cand)
                            except Exception:
                                pass
            else:
                parsed = json.loads(text)

            if isinstance(parsed, dict) and parsed.get("result"):
                blocks = parsed["result"].get("content") or []
                combined = "\n".join(str(b.get("text") or "") for b in blocks if isinstance(b, dict))
                results = _parse_exa_blocks(combined, limit)
                if results:
                    return {"provider": "exa_mcp", "query": query, "count": len(results), "results": results}
                if combined.strip():
                    return {"provider": "exa_mcp", "query": query, "raw_excerpt": combined[:4000]}
        except Exception as e:
            exa_err = str(e)
            if "429" in exa_err or "rate limit" in exa_err.lower():
                _EXA_COOLDOWN_UNTIL = time.time() + 600.0
        else:
            exa_err = "empty_exa_response"

    # Transparent fallback to existing web search if Exa is unreachable in a restricted network
    try:
        from biomni_ui import web as legacy_web

        fallback = legacy_web.web_search(query, max_results=limit)
        return {"provider": "fallback_web", "exa_note": exa_err, "query": query, "text": str(fallback)[:4000]}
    except Exception as e2:
        return {"provider": "none", "query": query, "error": f"Exa: {exa_err}; fallback: {e2}"}


def _parse_exa_blocks(text: str, limit: int) -> list[dict[str, Any]]:
    """Parse Exa MCP structured text or JSON results into compact citation-ready entries."""
    stripped = text.strip()
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            obj = json.loads(stripped)
            rows = obj.get("results", obj) if isinstance(obj, dict) else obj
            if isinstance(rows, list):
                out = []
                for r in rows[:limit]:
                    if not isinstance(r, dict):
                        continue
                    out.append({
                        "title": str(r.get("title") or "")[:180],
                        "url": str(r.get("url") or ""),
                        "published": str(r.get("publishedDate") or r.get("published_date") or "")[:10],
                        "snippet": str(r.get("text") or r.get("snippet") or r.get("highlights") or "")[:360],
                    })
                if out:
                    return out
        except Exception:
            pass
    # Parse Exa markdown/kv text blocks (`Title: ...`, `URL: ...`, `Text: ...`)
    out = []
    cur: dict[str, Any] = {}
    for ln in text.splitlines():
        s = ln.strip()
        if s.startswith("Title:"):
            if cur.get("url"):
                out.append(cur)
                if len(out) >= limit:
                    break
            cur = {"title": s[6:].strip()[:180], "url": "", "published": "", "snippet": ""}
        elif s.startswith("URL:") and cur:
            cur["url"] = s[4:].strip()
        elif s.startswith("Published Date:") and cur:
            cur["published"] = s[15:].strip()[:10]
        elif s.startswith("Text:") and cur:
            cur["snippet"] = s[5:].strip()[:360]
    if cur.get("url") and len(out) < limit:
        out.append(cur)
    return out


# ======================================================================================
# 2. Progressive Literature Funnel: Compact Search + Citation Graph + Batch DOI/Retraction
# ======================================================================================

def _pubmed_compact(args: dict[str, Any]) -> dict[str, Any]:
    q = str(args["query"]).strip()
    limit = max(1, min(int(args.get("limit") or 10), 40))
    es = http_cache.fetch_json(
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
        params={"db": "pubmed", "term": q, "retmax": limit, "retmode": "json", "sort": str(args.get("sort") or "relevance")},
        ttl_seconds=3600,
    )
    ids = (es.get("esearchresult") or {}).get("idlist") or []
    total = int((es.get("esearchresult") or {}).get("count") or 0)
    if not ids:
        return {"source": "pubmed", "total": total, "items": []}
    sm = http_cache.fetch_json(
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi",
        params={"db": "pubmed", "id": ",".join(ids), "retmode": "json"},
        ttl_seconds=86400,
    )
    res = sm.get("result") or {}
    items = []
    for pmid in ids:
        rec = res.get(pmid) or {}
        if not isinstance(rec, dict):
            continue
        doi = ""
        for aid in rec.get("articleids") or []:
            if isinstance(aid, dict) and aid.get("idtype") == "doi":
                doi = str(aid.get("value") or "")
                break
        authors = [a.get("name", "") for a in (rec.get("authors") or []) if isinstance(a, dict)]
        items.append({
            "pmid": pmid,
            "doi": doi,
            "year": str(rec.get("pubdate") or "")[:4],
            "journal": str(rec.get("source") or ""),
            "authors": _short_authors(authors),
            "title": str(rec.get("title") or "").rstrip("."),
        })
    return {"source": "pubmed", "total": total, "count": len(items), "items": items}


def _europepmc_compact(args: dict[str, Any]) -> dict[str, Any]:
    q = str(args["query"]).strip()
    limit = max(1, min(int(args.get("limit") or 10), 40))
    data = http_cache.fetch_json(
        "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
        params={"query": q, "format": "json", "pageSize": limit, "resultType": "lite"},
        ttl_seconds=3600,
    )
    rows = ((data.get("resultList") or {}).get("result")) or []
    items = []
    for r in rows[:limit]:
        items.append({
            "pmid": str(r.get("pmid") or ""),
            "pmcid": str(r.get("pmcid") or ""),
            "doi": str(r.get("doi") or ""),
            "year": str(r.get("pubYear") or ""),
            "journal": str(r.get("journalTitle") or ""),
            "cited_by": int(r.get("citedByCount") or 0),
            "oa": str(r.get("isOpenAccess") or "") == "Y",
            "title": str(r.get("title") or "").rstrip("."),
        })
    return {"source": "europepmc", "total": int(data.get("hitCount") or 0), "count": len(items), "items": items}


def _openalex_search(args: dict[str, Any]) -> dict[str, Any]:
    q = str(args["query"]).strip()
    limit = max(1, min(int(args.get("limit") or 10), 30))
    params: dict[str, Any] = {
        "search": q,
        "per-page": limit,
        "select": "id,doi,title,publication_year,cited_by_count,primary_location,authorships,is_retracted",
    }
    if args.get("filters"):
        params["filter"] = str(args["filters"])
    data = http_cache.fetch_json("https://api.openalex.org/works", params=params, ttl_seconds=3600)
    items = []
    for w in (data.get("results") or [])[:limit]:
        authors = [((a.get("author") or {}).get("display_name") or "") for a in (w.get("authorships") or [])[:5]]
        journal = (((w.get("primary_location") or {}).get("source") or {}).get("display_name")) or ""
        items.append({
            "openalex_id": str(w.get("id") or "").rsplit("/", 1)[-1],
            "doi": _clean_doi(str(w.get("doi") or "")),
            "year": w.get("publication_year"),
            "cited_by": int(w.get("cited_by_count") or 0),
            "retracted": bool(w.get("is_retracted")),
            "journal": journal,
            "authors": _short_authors(authors),
            "title": str(w.get("title") or ""),
        })
    return {"source": "openalex", "total": int(((data.get("meta") or {}).get("count")) or 0), "count": len(items), "items": items}


def expand_citations(doi: str, n_backward: int = 20, n_forward: int = 15) -> dict[str, Any]:
    """One-call bidirectional citation graph walk via OpenAlex: backward (seminal refs) + forward (recent citing works)."""
    clean = _clean_doi(doi)
    if not clean:
        raise ValueError("A valid DOI is required for expand_citations.")
    encoded = urllib.parse.quote(f"https://doi.org/{clean}", safe="")
    seed = http_cache.fetch_json(
        f"https://api.openalex.org/works/{encoded}",
        params={"select": "id,doi,title,publication_year,cited_by_count,referenced_works,is_retracted"},
        ttl_seconds=86400,
    )
    oa_id = str(seed.get("id") or "").rsplit("/", 1)[-1]
    ref_ids = [str(x).rsplit("/", 1)[-1] for x in (seed.get("referenced_works") or [])[: max(1, min(n_backward, 50))]]

    def _pack(w: dict[str, Any]) -> dict[str, Any]:
        authors = [((a.get("author") or {}).get("display_name") or "") for a in (w.get("authorships") or [])[:4]]
        return {
            "doi": _clean_doi(str(w.get("doi") or "")),
            "year": w.get("publication_year"),
            "cited_by": int(w.get("cited_by_count") or 0),
            "retracted": bool(w.get("is_retracted")),
            "authors": _short_authors(authors),
            "title": str(w.get("title") or ""),
        }

    backward: list[dict[str, Any]] = []
    if ref_ids:
        bw = http_cache.fetch_json(
            "https://api.openalex.org/works",
            params={
                "filter": f"openalex:{'|'.join(ref_ids[:25])}",
                "per-page": min(25, len(ref_ids)),
                "sort": "cited_by_count:desc",
                "select": "id,doi,title,publication_year,cited_by_count,authorships,is_retracted",
            },
            ttl_seconds=86400,
        )
        backward = [_pack(w) for w in (bw.get("results") or [])]

    forward: list[dict[str, Any]] = []
    if oa_id and n_forward > 0:
        fw = http_cache.fetch_json(
            "https://api.openalex.org/works",
            params={
                "filter": f"cites:{oa_id}",
                "per-page": max(1, min(n_forward, 25)),
                "sort": "cited_by_count:desc",
                "select": "id,doi,title,publication_year,cited_by_count,authorships,is_retracted",
            },
            ttl_seconds=86400,
        )
        forward = [_pack(w) for w in (fw.get("results") or [])]

    return {
        "seed": {
            "doi": clean,
            "openalex_id": oa_id,
            "title": seed.get("title"),
            "year": seed.get("publication_year"),
            "cited_by": seed.get("cited_by_count"),
            "retracted": bool(seed.get("is_retracted")),
        },
        "backward_references": backward,
        "forward_cited_by": forward,
    }


def verify_dois(dois: list[str]) -> dict[str, dict[str, Any]]:
    """Batch DOI verification & retraction detection via CrossRef (`updated-by` / `update-to` + title check)."""
    results: dict[str, dict[str, Any]] = {}
    for raw in dois[:25]:
        clean = _clean_doi(raw)
        if not clean:
            continue
        try:
            data = http_cache.fetch_json(
                f"https://api.crossref.org/works/{urllib.parse.quote(clean, safe='')}",
                ttl_seconds=7 * 86400,
                timeout_s=12.0,
            )
            msg = data.get("message") or {}
            title = ((msg.get("title") or [""])[0] or "").strip()
            updated_by = msg.get("updated-by") or []
            update_to = msg.get("update-to") or []
            retract_notices = [
                u for u in [*updated_by, *update_to]
                if isinstance(u, dict) and "retract" in str(u.get("type") or u.get("label") or "").lower()
            ]
            retracted = bool(retract_notices) or "retracted:" in title.lower() or "retraction:" in title.lower()
            year = None
            for k in ("published-print", "published-online", "issued", "created"):
                parts = ((msg.get(k) or {}).get("date-parts") or [[]])[0]
                if parts:
                    year = parts[0]
                    break
            authors = [
                f"{a.get('family', '')} {a.get('given', '')}".strip()
                for a in (msg.get("author") or [])[:4]
                if isinstance(a, dict)
            ]
            results[clean] = {
                "exists": True,
                "title": title,
                "year": year,
                "journal": ((msg.get("container-title") or [""])[0] or ""),
                "authors": _short_authors(authors),
                "retracted": retracted,
                "retraction_notices": [
                    {"type": u.get("type"), "doi": u.get("DOI"), "label": u.get("label")} for u in retract_notices
                ],
                "is_referenced_by_count": msg.get("is-referenced-by-count"),
            }
        except Exception as e:
            results[clean] = {"exists": False, "retracted": False, "error": str(e)[:160]}
    return results


def _crossref_lookup(args: dict[str, Any]) -> dict[str, Any]:
    q = str(args["query"]).strip()
    limit = max(1, min(int(args.get("limit") or 5), 15))
    data = http_cache.fetch_json(
        "https://api.crossref.org/works",
        params={"query.bibliographic": q, "rows": limit, "select": "DOI,title,author,issued,container-title,is-referenced-by-count"},
        ttl_seconds=86400,
    )
    items = []
    for m in ((data.get("message") or {}).get("items") or [])[:limit]:
        yr = (((m.get("issued") or {}).get("date-parts") or [[None]])[0] or [None])[0]
        items.append({
            "doi": m.get("DOI", ""),
            "year": yr,
            "journal": ((m.get("container-title") or [""])[0] or ""),
            "cited_by": m.get("is-referenced-by-count", 0),
            "title": ((m.get("title") or [""])[0] or ""),
        })
    return {"source": "crossref", "count": len(items), "items": items}


def _arxiv_search(args: dict[str, Any]) -> dict[str, Any]:
    q = str(args["query"]).strip()
    limit = max(1, min(int(args.get("limit") or 8), 25))
    xml_txt = http_cache.fetch_text(
        "https://export.arxiv.org/api/query",
        params={"search_query": f"all:{q}", "start": 0, "max_results": limit},
        ttl_seconds=3600,
    )
    root = ET.fromstring(xml_txt)
    ns = {"a": "http://www.w3.org/2005/Atom"}
    items = []
    for ent in root.findall("a:entry", ns)[:limit]:
        aid = (ent.findtext("a:id", "", ns) or "").rsplit("/", 1)[-1]
        title = " ".join((ent.findtext("a:title", "", ns) or "").split())
        pub = (ent.findtext("a:published", "", ns) or "")[:10]
        authors = [a.findtext("a:name", "", ns) or "" for a in ent.findall("a:author", ns)]
        items.append({"arxiv_id": aid, "published": pub, "authors": _short_authors(authors), "title": title})
    return {"source": "arxiv", "count": len(items), "items": items}


def _biorxiv_recent(args: dict[str, Any]) -> dict[str, Any]:
    server = str(args.get("server") or "biorxiv").strip().lower()
    if server not in ("biorxiv", "medrxiv"):
        server = "biorxiv"
    days = max(1, min(int(args.get("days") or 7), 30))
    kw = str(args.get("query") or "").strip().lower()
    data = http_cache.fetch_json(f"https://api.biorxiv.org/details/{server}/{days}d/0", ttl_seconds=3600)
    rows = data.get("collection") or []
    items = []
    for r in rows:
        title = str(r.get("title") or "")
        abst = str(r.get("abstract") or "")
        if kw and kw not in title.lower() and kw not in abst.lower():
            continue
        items.append({
            "doi": r.get("doi", ""),
            "date": r.get("date", ""),
            "category": r.get("category", ""),
            "authors": str(r.get("authors") or "")[:90],
            "title": title,
        })
        if len(items) >= int(args.get("limit") or 12):
            break
    return {"source": server, "count": len(items), "items": items}


# ======================================================================================
# 3. High-Frequency Biomedical Databases (Zero Code-Gen, Field-Trimmed, Cached)
# ======================================================================================

def _uniprot_search(args: dict[str, Any]) -> dict[str, Any]:
    q = str(args["query"]).strip()
    limit = max(1, min(int(args.get("limit") or 5), 15))
    data = http_cache.fetch_json(
        "https://rest.uniprot.org/uniprotkb/search",
        params={"query": q, "format": "json", "size": limit, "fields": "accession,id,protein_name,gene_names,organism_name,length,reviewed"},
        ttl_seconds=86400,
    )
    items = []
    for r in (data.get("results") or [])[:limit]:
        pname = (((r.get("proteinDescription") or {}).get("recommendedName") or {}).get("fullName") or {}).get("value", "")
        genes = [((g.get("geneName") or {}).get("value") or "") for g in (r.get("genes") or [])]
        items.append({
            "accession": r.get("primaryAccession"),
            "entry": r.get("uniProtkbId"),
            "reviewed": r.get("entryType") == "UniProtKB reviewed (Swiss-Prot)",
            "genes": [g for g in genes if g],
            "organism": (r.get("organism") or {}).get("scientificName"),
            "length": (r.get("sequence") or {}).get("length"),
            "protein_name": pname,
        })
    return {"source": "uniprot", "count": len(items), "items": items}


def _uniprot_entry(args: dict[str, Any]) -> dict[str, Any]:
    acc = str(args["accession"]).strip().upper()
    r = http_cache.fetch_json(f"https://rest.uniprot.org/uniprotkb/{urllib.parse.quote(acc)}.json", ttl_seconds=7 * 86400)
    funcs = [
        ((c.get("texts") or [{}])[0]).get("value", "")
        for c in (r.get("comments") or [])
        if c.get("commentType") == "FUNCTION"
    ]
    subcell = [
        ((loc.get("location") or {}).get("value") or "")
        for c in (r.get("comments") or [])
        if c.get("commentType") == "SUBCELLULAR LOCATION"
        for loc in (c.get("subcellularLocations") or [])
    ]
    return {
        "accession": r.get("primaryAccession"),
        "entry": r.get("uniProtkbId"),
        "organism": (r.get("organism") or {}).get("scientificName"),
        "length": (r.get("sequence") or {}).get("length"),
        "function": " ".join(funcs)[:800],
        "subcellular_location": [s for s in subcell if s][:8],
    }


def _pdb_entry(args: dict[str, Any]) -> dict[str, Any]:
    pdb_id = str(args["pdb_id"]).strip().upper()
    r = http_cache.fetch_json(f"https://data.rcsb.org/rest/v1/core/entry/{urllib.parse.quote(pdb_id)}", ttl_seconds=7 * 86400)
    return {
        "pdb_id": pdb_id,
        "title": (r.get("struct") or {}).get("title"),
        "method": ((r.get("exptl") or [{}])[0]).get("method"),
        "resolution_A": ((r.get("rcsb_entry_info") or {}).get("resolution_combined") or [None])[0],
        "release_date": (r.get("rcsb_accession_info") or {}).get("initial_release_date"),
        "polymer_entity_count": (r.get("rcsb_entry_info") or {}).get("polymer_entity_count"),
        "nonpolymer_entity_count": (r.get("rcsb_entry_info") or {}).get("nonpolymer_entity_count"),
    }


def _alphafold_prediction(args: dict[str, Any]) -> dict[str, Any]:
    acc = str(args["uniprot_id"]).strip().upper()
    rows = http_cache.fetch_json(f"https://alphafold.ebi.ac.uk/api/prediction/{urllib.parse.quote(acc)}", ttl_seconds=7 * 86400)
    if not isinstance(rows, list) or not rows:
        return {"uniprot_id": acc, "found": False}
    top = rows[0]
    return {
        "found": True,
        "uniprot_id": acc,
        "entry_id": top.get("entryId"),
        "gene": top.get("gene"),
        "organism": top.get("organismScientificName"),
        "mean_plddt": top.get("globalMetricValue"),
        "cif_url": top.get("cifUrl"),
        "pdb_url": top.get("pdbUrl"),
        "pae_image_url": top.get("paeImageUrl"),
    }


def _ensembl_gene(args: dict[str, Any]) -> dict[str, Any]:
    import re as _re

    symbol = str(args["symbol"]).strip()
    species = str(args.get("species") or "homo_sapiens").strip().lower()
    if _re.match(r"^ENS[A-Z]*[0-9]{6,}", symbol, _re.I):
        url = f"https://rest.ensembl.org/lookup/id/{urllib.parse.quote(symbol.upper())}"
    else:
        url = f"https://rest.ensembl.org/lookup/symbol/{urllib.parse.quote(species)}/{urllib.parse.quote(symbol)}"
    r = http_cache.fetch_json(
        url,
        headers={"Accept": "application/json"},
        ttl_seconds=7 * 86400,
    )
    return {
        "ensembl_id": r.get("id"),
        "symbol": r.get("display_name"),
        "species": r.get("species"),
        "biotype": r.get("biotype"),
        "assembly": r.get("assembly_name"),
        "location": f"chr{r.get('seq_region_name')}:{r.get('start')}-{r.get('end')} ({'+' if r.get('strand') == 1 else '-'})",
        "description": r.get("description"),
    }


def _ensembl_vep(args: dict[str, Any]) -> dict[str, Any]:
    hgvs = str(args["hgvs"]).strip()
    species = str(args.get("species") or "homo_sapiens").strip().lower()
    rows = http_cache.fetch_json(
        f"https://rest.ensembl.org/vep/{urllib.parse.quote(species)}/hgvs/{urllib.parse.quote(hgvs, safe='')}",
        headers={"Accept": "application/json"},
        ttl_seconds=7 * 86400,
    )
    if not isinstance(rows, list) or not rows:
        return {"hgvs": hgvs, "found": False}
    top = rows[0]
    tcs = [
        {
            "gene": tc.get("gene_symbol"),
            "transcript": tc.get("transcript_id"),
            "impact": tc.get("impact"),
            "consequences": tc.get("consequence_terms"),
            "sift": tc.get("sift_prediction"),
            "polyphen": tc.get("polyphen_prediction"),
        }
        for tc in (top.get("transcript_consequences") or [])[:6]
    ]
    return {
        "hgvs": hgvs,
        "most_severe_consequence": top.get("most_severe_consequence"),
        "location": f"chr{top.get('seq_region_name')}:{top.get('start')}-{top.get('end')}",
        "transcript_consequences": tcs,
    }


def _hgnc_gene(args: dict[str, Any]) -> dict[str, Any]:
    symbol = str(args["symbol"]).strip().upper()
    endpoint = "ensembl_gene_id" if symbol.startswith("ENSG") else "symbol"
    r = http_cache.fetch_json(
        f"https://rest.genenames.org/fetch/{endpoint}/{urllib.parse.quote(symbol)}",
        headers={"Accept": "application/json"},
        ttl_seconds=7 * 86400,
    )
    docs = (r.get("response") or {}).get("docs") or []
    if not docs:
        return {"symbol": symbol, "found": False}
    d = docs[0]
    return {
        "found": True,
        "hgnc_id": d.get("hgnc_id"),
        "symbol": d.get("symbol"),
        "name": d.get("name"),
        "location": d.get("location"),
        "ensembl_id": d.get("ensembl_gene_id"),
        "entrez_id": d.get("entrez_id"),
        "uniprot_ids": d.get("uniprot_ids"),
        "alias_symbol": d.get("alias_symbol"),
    }


def _chembl_target(args: dict[str, Any]) -> dict[str, Any]:
    q = str(args["query"]).strip()
    limit = max(1, min(int(args.get("limit") or 5), 15))
    r = http_cache.fetch_json(
        "https://www.ebi.ac.uk/chembl/api/data/target/search.json",
        params={"q": q, "limit": limit},
        ttl_seconds=86400,
    )
    items = [
        {
            "target_chembl_id": t.get("target_chembl_id"),
            "pref_name": t.get("pref_name"),
            "organism": t.get("organism"),
            "target_type": t.get("target_type"),
        }
        for t in (r.get("targets") or [])[:limit]
    ]
    return {"source": "chembl", "count": len(items), "items": items}


def _chembl_molecule(args: dict[str, Any]) -> dict[str, Any]:
    q = str(args["query"]).strip()
    limit = max(1, min(int(args.get("limit") or 5), 15))
    r = http_cache.fetch_json(
        "https://www.ebi.ac.uk/chembl/api/data/molecule/search.json",
        params={"q": q, "limit": limit},
        ttl_seconds=86400,
    )
    items = []
    for m in (r.get("molecules") or [])[:limit]:
        props = m.get("molecule_properties") or {}
        items.append({
            "molecule_chembl_id": m.get("molecule_chembl_id"),
            "pref_name": m.get("pref_name"),
            "max_phase": m.get("max_phase"),
            "molecule_type": m.get("molecule_type"),
            "mw": props.get("full_mwt"),
            "alogp": props.get("alogp"),
            "smiles": (m.get("molecule_structures") or {}).get("canonical_smiles"),
        })
    return {"source": "chembl", "count": len(items), "items": items}


def _pubchem_compound(args: dict[str, Any]) -> dict[str, Any]:
    name = str(args["name"]).strip()
    r = http_cache.fetch_json(
        f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/{urllib.parse.quote(name)}/property/MolecularFormula,MolecularWeight,CanonicalSMILES,InChIKey,XLogP,TPSA/JSON",
        ttl_seconds=7 * 86400,
    )
    props = (r.get("PropertyTable") or {}).get("Properties") or []
    return {"source": "pubchem", "found": bool(props), "compound": props[0] if props else None}


def _clinvar_search(args: dict[str, Any]) -> dict[str, Any]:
    q = str(args["query"]).strip()
    limit = max(1, min(int(args.get("limit") or 10), 30))
    es = http_cache.fetch_json(
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
        params={"db": "clinvar", "term": q, "retmax": limit, "retmode": "json"},
        ttl_seconds=86400,
    )
    ids = (es.get("esearchresult") or {}).get("idlist") or []
    total = int((es.get("esearchresult") or {}).get("count") or 0)
    if not ids:
        return {"source": "clinvar", "total": total, "items": []}
    sm = http_cache.fetch_json(
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi",
        params={"db": "clinvar", "id": ",".join(ids), "retmode": "json"},
        ttl_seconds=86400,
    )
    res = sm.get("result") or {}
    items = []
    for cid in ids:
        rec = res.get(cid) or {}
        if not isinstance(rec, dict):
            continue
        gc = rec.get("germline_classification") or rec.get("clinical_significance") or {}
        items.append({
            "clinvar_id": cid,
            "title": rec.get("title"),
            "significance": gc.get("description") if isinstance(gc, dict) else str(gc),
            "review_status": gc.get("review_status") if isinstance(gc, dict) else "",
        })
    return {"source": "clinvar", "total": total, "count": len(items), "items": items}


def _clinicaltrials_search(args: dict[str, Any]) -> dict[str, Any]:
    q = str(args["query"]).strip()
    limit = max(1, min(int(args.get("limit") or 10), 25))
    params: dict[str, Any] = {"query.term": q, "pageSize": limit, "countTotal": "true"}
    if args.get("status"):
        params["filter.overallStatus"] = str(args["status"])
    data = http_cache.fetch_json("https://clinicaltrials.gov/api/v2/studies", params=params, ttl_seconds=3600)
    items = []
    for st in (data.get("studies") or [])[:limit]:
        ps = st.get("protocolSection") or {}
        idm = ps.get("identificationModule") or {}
        stm = ps.get("statusModule") or {}
        dsm = ps.get("designModule") or {}
        spm = ps.get("sponsorCollaboratorsModule") or {}
        items.append({
            "nct_id": idm.get("nctId"),
            "title": idm.get("briefTitle"),
            "status": stm.get("overallStatus"),
            "phases": dsm.get("phases"),
            "enrollment": (dsm.get("enrollmentInfo") or {}).get("count"),
            "sponsor": (spm.get("leadSponsor") or {}).get("name"),
        })
    return {"source": "clinicaltrials", "total": int(data.get("totalCount") or len(items)), "count": len(items), "items": items}


def _clinicaltrials_study(args: dict[str, Any]) -> dict[str, Any]:
    nct = str(args["nct_id"]).strip().upper()
    st = http_cache.fetch_json(f"https://clinicaltrials.gov/api/v2/studies/{urllib.parse.quote(nct)}", ttl_seconds=86400)
    ps = st.get("protocolSection") or {}
    return {
        "nct_id": nct,
        "title": (ps.get("identificationModule") or {}).get("officialTitle") or (ps.get("identificationModule") or {}).get("briefTitle"),
        "status": (ps.get("statusModule") or {}).get("overallStatus"),
        "phases": (ps.get("designModule") or {}).get("phases"),
        "conditions": (ps.get("conditionsModule") or {}).get("conditions"),
        "interventions": [i.get("name") for i in ((ps.get("armsInterventionsModule") or {}).get("interventions") or [])][:10],
        "primary_outcomes": [o.get("measure") for o in ((ps.get("outcomesModule") or {}).get("primaryOutcomes") or [])][:5],
        "eligibility": str((ps.get("eligibilityModule") or {}).get("eligibilityCriteria") or "")[:800],
    }


def _reactome_pathways(args: dict[str, Any]) -> dict[str, Any]:
    q = str(args["query"]).strip()
    limit = max(1, min(int(args.get("limit") or 10), 25))
    r = http_cache.fetch_json(
        "https://reactome.org/ContentService/search/query",
        params={"query": q, "species": str(args.get("species") or "Homo sapiens"), "types": "Pathway", "cluster": "true"},
        ttl_seconds=86400,
    )
    items = []
    for grp in (r.get("results") or []):
        for ent in (grp.get("entries") or []):
            items.append({
                "stId": ent.get("stId"),
                "name": re.sub(r"<[^>]+>", "", str(ent.get("name") or "")),
                "species": ent.get("species"),
            })
            if len(items) >= limit:
                break
        if len(items) >= limit:
            break
    return {"source": "reactome", "count": len(items), "items": items}


def _opentargets_target(args: dict[str, Any]) -> dict[str, Any]:
    ensembl_id = str(args["ensembl_id"]).strip().upper()
    gql = {
        "query": """
        query($id: String!) {
          target(ensemblId: $id) {
            id approvedSymbol approvedName biotype
            associatedDiseases(page: {index: 0, size: 10}) {
              count
              rows { score disease { id name } }
            }
            drugAndClinicalCandidates {
              count
              rows { maxClinicalStage drug { id name } }
            }
          }
        }
        """,
        "variables": {"id": ensembl_id},
    }
    r = http_cache.fetch_json("https://api.platform.opentargets.org/api/v4/graphql", method="POST", json_body=gql, ttl_seconds=86400)
    t = (r.get("data") or {}).get("target")
    if not t:
        return {"source": "opentargets", "ensembl_id": ensembl_id, "found": False}
    return {
        "source": "opentargets",
        "found": True,
        "symbol": t.get("approvedSymbol"),
        "name": t.get("approvedName"),
        "top_diseases": [
            {"id": (x.get("disease") or {}).get("id"), "name": (x.get("disease") or {}).get("name"), "score": round(float(x.get("score") or 0), 3)}
            for x in ((t.get("associatedDiseases") or {}).get("rows") or [])
        ],
        "known_drugs_count": (t.get("drugAndClinicalCandidates") or {}).get("count", 0),
        "known_drugs": [
            {"name": (x.get("drug") or {}).get("name"), "phase": x.get("maxClinicalStage"), "drug_id": (x.get("drug") or {}).get("id")}
            for x in ((t.get("drugAndClinicalCandidates") or {}).get("rows") or [])[:10]
        ],
    }


def _cbioportal_studies(args: dict[str, Any]) -> dict[str, Any]:
    q = str(args["query"]).strip()
    limit = max(1, min(int(args.get("limit") or 10), 25))
    rows = http_cache.fetch_json(
        "https://www.cbioportal.org/api/studies",
        params={"keyword": q, "pageSize": limit, "projection": "SUMMARY"},
        ttl_seconds=86400,
    )
    items = [
        {
            "study_id": s.get("studyId"),
            "name": s.get("name"),
            "cancer_type": s.get("cancerTypeId"),
            "samples": s.get("allSampleCount"),
            "pmid": s.get("pmid"),
        }
        for s in (rows if isinstance(rows, list) else [])[:limit]
    ]
    return {"source": "cbioportal", "count": len(items), "items": items}


_EBI_GWAS_SEM = threading.BoundedSemaphore(4)


def _gwas_associations(args: dict[str, Any]) -> dict[str, Any]:
    """Query NHGRI-EBI GWAS Catalog REST API v2 by rsID, EFO/OBA ID, gene symbol, or EFO trait.

    Guards EBI against bursts via a 4-slot semaphore, supports compact output and
    optional `trait_filter` keyword matching so pleiotropic loci (total=40..700)
    do not silently lose target hits to page-1 truncation.
    """
    import re as _re

    q = str(args["query"]).strip()
    trait_filter = str(args.get("trait_filter") or "").strip().lower()
    raw_limit = int(args.get("limit") or (20 if _re.fullmatch(r"rs\d{2,15}", q, _re.I) else 15))
    limit = max(1, min(raw_limit, 30))
    compact = bool(args.get("compact", True))
    base = "https://www.ebi.ac.uk/gwas/rest/api/v2"

    def _fmt_assoc(a: dict[str, Any]) -> dict[str, Any]:
        mant = a.get("pvalue_mantissa")
        exp = a.get("pvalue_exponent")
        p_str = f"{mant}e{exp}" if (mant is not None and exp is not None) else None
        pval = a.get("p_value")
        if pval is None and p_str is not None:
            pval = p_str
        rsids: list[str] = []
        raw_rs = a.get("snp_effect_allele") or []
        if isinstance(raw_rs, list):
            for x in raw_rs:
                sx = str(x)
                for m_rs in _re.findall(r"\brs\d{2,15}\b", sx, _re.I):
                    low = m_rs.lower()
                    if low not in rsids:
                        rsids.append(low)
        if not rsids and a.get("rs_id"):
            rsids.append(str(a["rs_id"]).lower())
        if compact:
            item: dict[str, Any] = {
                "trait": (a.get("reported_trait") or [None])[0] if isinstance(a.get("reported_trait"), list) else a.get("reported_trait"),
                "efo": [t.get("efo_trait") for t in (a.get("efo_traits") or []) if isinstance(t, dict) and t.get("efo_trait")][:3],
                "genes": (a.get("mapped_genes") or [])[:4],
                "p": pval,
                "pmid": a.get("pubmed_id"),
            }
            if p_str:
                item["p_str"] = p_str
            if rsids:
                item["rsids"] = rsids[:6]
            return item
        return {
            "association_id": a.get("association_id"),
            "reported_trait": a.get("reported_trait"),
            "efo_traits": [t.get("efo_trait") for t in (a.get("efo_traits") or []) if isinstance(t, dict) and t.get("efo_trait")],
            "mapped_genes": a.get("mapped_genes") or [],
            "p_value": pval,
            "p_str": p_str,
            "rsids": rsids,
            "beta": a.get("beta"),
            "risk_allele": a.get("snp_effect_allele") or [],
            "locations": a.get("locations") or [],
            "pubmed_id": a.get("pubmed_id"),
            "study_accession": a.get("accession_id"),
        }

    def _filter_assocs(assocs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not trait_filter:
            return assocs
        terms = [t.strip() for t in _re.split(r"[/,;|]+", trait_filter) if t.strip()]
        out: list[dict[str, Any]] = []
        for a in assocs:
            blob = " ".join([
                " ".join(str(x) for x in (a.get("reported_trait") or [])) if isinstance(a.get("reported_trait"), list) else str(a.get("reported_trait") or ""),
                " ".join(str(t.get("efo_trait") or "") for t in (a.get("efo_traits") or []) if isinstance(t, dict)),
            ]).lower()
            if any(term in blob for term in terms):
                out.append(a)
        return out

    # 0. Multi-rsID string (e.g. "rs4690522 rs7343008 ...") -> fan out cleanly
    multi_rs = _re.findall(r"\brs\d{2,15}\b", q, _re.I)
    if len(multi_rs) >= 2 and not _re.fullmatch(r"rs\d{2,15}", q, _re.I):
        unique_rs = list(dict.fromkeys(x.lower() for x in multi_rs))[:15]
        batch_out: dict[str, Any] = {}
        for rsid in unique_rs:
            try:
                batch_out[rsid] = _gwas_associations({"query": rsid, "limit": min(limit, 15), "trait_filter": trait_filter, "compact": True})
            except Exception as e:
                batch_out[rsid] = {"error": str(e)[:120]}
        return {"source": "gwas_catalog_v2", "mode": "rsid_batch", "count": len(batch_out), "results": batch_out}

    # 1. rsID lookup via v2 /associations?rs_id=...
    if _re.fullmatch(r"rs\d{2,15}", q, _re.I):
        with _EBI_GWAS_SEM:
            r = http_cache.fetch_json(
                f"{base}/associations",
                params={"rs_id": q.lower(), "size": limit},
                ttl_seconds=86400,
                timeout_s=18.0,
            )
        assocs = ((r.get("_embedded") or {}).get("associations")) or []
        total = (r.get("page") or {}).get("totalElements", len(assocs))
        filtered = _filter_assocs(assocs)
        return {
            "source": "gwas_catalog_v2",
            "mode": "rsid",
            "query": q.lower(),
            "total": total,
            "fetched": len(assocs),
            "count": len(filtered),
            "truncated": total > len(assocs),
            "associations": [_fmt_assoc(a) for a in filtered[: (25 if not trait_filter else 50)]],
        }

    # 2. EFO / OBA / MONDO / HP ontology ID lookup via v2 /associations?efo_id=...
    if _re.fullmatch(r"(EFO|OBA|MONDO|HP|ORPHA|GO)_\d+", q, _re.I):
        with _EBI_GWAS_SEM:
            r = http_cache.fetch_json(
                f"{base}/associations",
                params={"efo_id": q.upper(), "size": min(limit, 50)},
                ttl_seconds=86400,
                timeout_s=18.0,
            )
        assocs = ((r.get("_embedded") or {}).get("associations")) or []
        total = (r.get("page") or {}).get("totalElements", len(assocs))
        filtered = _filter_assocs(assocs)
        cand_rs = args.get("candidate_rsids") or []
        if isinstance(cand_rs, str):
            cand_rs = _re.findall(r"\brs\d{2,15}\b", cand_rs, _re.I)
        wanted_rs = {str(x).strip().lower() for x in cand_rs if str(x).strip()}
        formatted = [_fmt_assoc(a) for a in filtered[: (50 if wanted_rs else 25)]]
        if wanted_rs:
            hits = [item for item in formatted if wanted_rs.intersection(item.get("rsids") or [])]
            return {
                "source": "gwas_catalog_v2",
                "mode": "efo_id",
                "query": q.upper(),
                "total": total,
                "fetched": len(assocs),
                "count": len(hits),
                "associations": hits,
                "all_count": len(formatted),
            }
        return {
            "source": "gwas_catalog_v2",
            "mode": "efo_id",
            "query": q.upper(),
            "total": total,
            "count": len(formatted),
            "associations": formatted,
        }

    # 3. Gene symbol lookup via v2 /associations?mapped_gene=...
    if _re.fullmatch(r"[A-Z][A-Z0-9-]{1,14}", q):
        with _EBI_GWAS_SEM:
            r = http_cache.fetch_json(
                f"{base}/associations",
                params={"mapped_gene": q, "size": min(limit, 50)},
                ttl_seconds=86400,
                timeout_s=18.0,
            )
        assocs = ((r.get("_embedded") or {}).get("associations")) or []
        if assocs:
            total = (r.get("page") or {}).get("totalElements", len(assocs))
            filtered = _filter_assocs(assocs)
            return {
                "source": "gwas_catalog_v2",
                "mode": "gene",
                "query": q,
                "total": total,
                "fetched": len(assocs),
                "count": len(filtered),
                "associations": [_fmt_assoc(a) for a in filtered[:25]],
            }

    # 4. Trait/phenotype search via v2 /efo-traits?efo_trait=... (auto-split slash alternatives + hyphen normalization)
    sub_queries = [s.strip() for s in _re.split(r"\s*/\s*", q) if s.strip()] or [q]
    seen_ids: set[str] = set()
    traits_out: list[dict[str, Any]] = []
    def _search_efo(term: str) -> None:
        with _EBI_GWAS_SEM:
            r = http_cache.fetch_json(
                f"{base}/efo-traits",
                params={"efo_trait": term, "size": min(limit, 20)},
                ttl_seconds=86400,
                timeout_s=18.0,
            )
        for t in ((r.get("_embedded") or {}).get("efo_traits")) or []:
            eid = str(t.get("efo_id") or "")
            if eid and eid not in seen_ids:
                seen_ids.add(eid)
                traits_out.append({"trait": t.get("efo_trait"), "efo_id": eid, "uri": t.get("uri")})

    for sq in sub_queries[:3]:
        _search_efo(sq)
        if not traits_out and "-" in sq:
            _search_efo(_re.sub(r"-+", " ", sq).strip())
    out_trait: dict[str, Any] = {
        "source": "gwas_catalog_v2",
        "mode": "trait",
        "query": q,
        "count": len(traits_out),
        "traits": traits_out[:limit],
    }
    if len(traits_out) == 1:
        eid = traits_out[0]["efo_id"]
        try:
            top_res = _gwas_associations({"query": eid, "limit": min(limit, 20), "compact": compact})
            out_trait["top_associations"] = top_res.get("associations") or []
            out_trait["total_associations"] = top_res.get("total")
        except Exception:
            pass
    elif traits_out:
        out_trait["hint"] = f"Call gwas_associations with an efo_id (e.g. '{traits_out[0]['efo_id']}') to fetch associations and rsids."
    return out_trait


def _cellosaurus_search(args: dict[str, Any]) -> dict[str, Any]:
    q = str(args["query"]).strip()
    limit = max(1, min(int(args.get("limit") or 8), 20))
    r = http_cache.fetch_json(
        "https://api.cellosaurus.org/search/cell-line",
        params={"q": q, "rows": limit, "format": "json"},
        ttl_seconds=7 * 86400,
    )
    rows = ((r.get("Cellosaurus") or {}).get("cell-line-list")) or []
    items = []
    for cl in rows[:limit]:
        ac = ((cl.get("accession-list") or [{}])[0]).get("value", "")
        name = ((cl.get("name-list") or [{}])[0]).get("value", "")
        items.append({"accession": ac, "name": name, "category": cl.get("category"), "sex": cl.get("sex")})
    return {"source": "cellosaurus", "count": len(items), "items": items}


def _ucsc_region(args: dict[str, Any]) -> dict[str, Any]:
    genome = str(args.get("genome") or "hg38").strip()
    chrom = str(args["chrom"]).strip()
    start = int(args["start"])
    end = int(args["end"])
    if end - start > 5000:
        end = start + 5000
    r = http_cache.fetch_json(
        "https://api.genome.ucsc.edu/getData/sequence",
        params={"genome": genome, "chrom": chrom, "start": start, "end": end},
        ttl_seconds=7 * 86400,
    )
    seq = str(r.get("dna") or "")
    return {"genome": genome, "chrom": chrom, "start": start, "end": end, "length": len(seq), "dna_preview": seq[:400]}


def _gnomad_gene(args: dict[str, Any]) -> dict[str, Any]:
    symbol = str(args["symbol"]).strip().upper()
    gql = {
        "query": """
        query($sym: String!) {
          gene(gene_symbol: $sym, reference_genome: GRCh38) {
            gene_id symbol chrom start stop
            gnomad_constraint { pLI oe_lof oe_lof_upper oe_mis z_mis }
          }
        }
        """,
        "variables": {"sym": symbol},
    }
    r = http_cache.fetch_json("https://gnomad.broadinstitute.org/api", method="POST", json_body=gql, ttl_seconds=7 * 86400)
    g = (r.get("data") or {}).get("gene")
    if not g:
        return {"source": "gnomad", "symbol": symbol, "found": False}
    return {"source": "gnomad", "found": True, **g}


def _enrichr_enrichment(args: dict[str, Any]) -> dict[str, Any]:
    genes = args["genes"]
    if isinstance(genes, str):
        genes = [g.strip() for g in re.split(r"[\s,;]+", genes) if g.strip()]
    lib = str(args.get("library") or "KEGG_2021_Human").strip()
    limit = max(1, min(int(args.get("limit") or 10), 25))
    import httpx

    with httpx.Client(timeout=20.0) as client:
        add = client.post(
            "https://maayanlab.cloud/Enrichr/addList",
            files={"list": (None, "\n".join(genes)), "description": (None, "mpb")},
        )
        add.raise_for_status()
        uid = add.json()["userListId"]
        enr = client.get("https://maayanlab.cloud/Enrichr/enrich", params={"userListId": uid, "backgroundType": lib})
        enr.raise_for_status()
        rows = enr.json().get(lib) or []
    items = [
        {"term": r[1], "p_value": r[2], "adj_p_value": r[6], "combined_score": round(float(r[4]), 2), "genes": r[5]}
        for r in rows[:limit]
    ]
    return {"source": "enrichr", "library": lib, "count": len(items), "items": items}


def _dgidb_interactions(args: dict[str, Any]) -> dict[str, Any]:
    gene = str(args["gene"]).strip().upper()
    gql = {
        "query": """
        query($genes: [String!]!) {
          genes(names: $genes) {
            nodes {
              name
              interactions {
                drug { name approved }
                interactionScore
                interactionTypes { type directionality }
              }
            }
          }
        }
        """,
        "variables": {"genes": [gene]},
    }
    r = http_cache.fetch_json("https://dgidb.org/api/graphql", method="POST", json_body=gql, ttl_seconds=86400)
    nodes = ((r.get("data") or {}).get("genes") or {}).get("nodes") or []
    if not nodes:
        return {"source": "dgidb", "gene": gene, "count": 0, "interactions": []}
    inters = sorted(nodes[0].get("interactions") or [], key=lambda x: float(x.get("interactionScore") or 0), reverse=True)[:15]
    return {
        "source": "dgidb",
        "gene": gene,
        "count": len(inters),
        "interactions": [
            {
                "drug": (i.get("drug") or {}).get("name"),
                "approved": (i.get("drug") or {}).get("approved"),
                "score": round(float(i.get("interactionScore") or 0), 3),
                "types": [t.get("type") for t in (i.get("interactionTypes") or [])],
            }
            for i in inters
        ],
    }


def _string_interactions(args: dict[str, Any]) -> dict[str, Any]:
    genes = args["genes"]
    if isinstance(genes, list):
        genes = "\r".join(str(g).strip() for g in genes if str(g).strip())
    species = int(args.get("species") or 9606)
    limit = max(1, min(int(args.get("limit") or 15), 30))
    rows = http_cache.fetch_json(
        "https://string-db.org/api/json/interaction_partners",
        params={"identifiers": str(genes), "species": species, "limit": limit},
        ttl_seconds=86400,
    )
    items = [
        {"protein_a": r.get("preferredName_A"), "protein_b": r.get("preferredName_B"), "score": r.get("score")}
        for r in (rows if isinstance(rows, list) else [])[:limit]
    ]
    return {"source": "string", "count": len(items), "items": items}


def _kegg_search(args: dict[str, Any]) -> dict[str, Any]:
    db = str(args.get("database") or "pathway").strip().lower()
    q = str(args["query"]).strip()
    txt = http_cache.fetch_text(f"https://rest.kegg.jp/find/{urllib.parse.quote(db)}/{urllib.parse.quote(q)}", ttl_seconds=86400)
    items = []
    for ln in txt.splitlines()[: int(args.get("limit") or 15)]:
        if "\t" in ln:
            k, v = ln.split("\t", 1)
            items.append({"id": k.strip(), "name": v.strip()})
    return {"source": "kegg", "database": db, "count": len(items), "items": items}


def _openfda_drug_label(args: dict[str, Any]) -> dict[str, Any]:
    drug = str(args["drug"]).strip()
    r: dict[str, Any] = {}
    for q in (
        f'openfda.generic_name:"{drug}" OR openfda.brand_name:"{drug}"',
        f'openfda.generic_name:{drug} OR openfda.brand_name:{drug}',
    ):
        try:
            r = http_cache.fetch_json(
                "https://api.fda.gov/drug/label.json",
                params={"search": q, "limit": 1},
                ttl_seconds=7 * 86400,
                timeout=12.0,
            )
            if r.get("results"):
                break
        except Exception:
            continue
    rows = r.get("results") or []
    if not rows:
        return {"source": "openfda", "drug": drug, "found": False}
    top = rows[0]
    of = top.get("openfda") or {}
    set_id = str(top.get("set_id") or "")
    def _sec(k: str, n: int) -> str:
        val = top.get(k)
        return (" ".join(str(x) for x in val) if isinstance(val, list) else str(val or "")).strip()[:n]
    return {
        "source": "openfda",
        "found": True,
        "brand_name": (of.get("brand_name") or [""])[0],
        "generic_name": (of.get("generic_name") or [""])[0],
        "set_id": set_id,
        "dailymed_url": f"https://dailymed.nlm.nih.gov/dailymed/fda/fdaDrugXsl.cfm?setid={set_id}" if set_id else "",
        "boxed_warning": _sec("boxed_warning", 700),
        "indications": _sec("indications_and_usage", 900),
        "description": _sec("description", 1200),
        "warnings_and_precautions": _sec("warnings_and_precautions", 1200),
        "adverse_reactions": _sec("adverse_reactions", 1000),
        "clinical_studies": _sec("clinical_studies", 1000),
    }


def fda_drug_label(drug: str) -> str:
    """Compact structured openFDA prescribing label lookup (supports ADC description, warnings, AEs, DailyMed link)."""
    res = _openfda_drug_label({"drug": drug})
    if not res.get("found"):
        return f"openFDA: no drug label found for '{drug}'."
    lines = [f"FDA Label: {res.get('brand_name') or drug} ({res.get('generic_name') or '—'})"]
    if res.get("dailymed_url"):
        lines.append(f"Source: {res['dailymed_url']}")
    else:
        lines.append("Source: https://api.fda.gov/drug/label.json")
    for label, key in (
        ("Boxed Warning", "boxed_warning"),
        ("Indications", "indications"),
        ("Description", "description"),
        ("Warnings & Precautions", "warnings_and_precautions"),
        ("Adverse Reactions", "adverse_reactions"),
        ("Clinical Studies", "clinical_studies"),
    ):
        val = res.get(key)
        if val:
            lines.append(f"{label}: {val}")
    return "\n\n".join(lines)[:6200]


def _ols_ontology(args: dict[str, Any]) -> dict[str, Any]:
    q = str(args["query"]).strip()
    hpo_ids = list(dict.fromkeys(re.findall(r"\bHP:\d{7}\b", q.upper())))
    if len(hpo_ids) >= 2:
        from biomni_ui.tools import mpb_sdk

        res = mpb_sdk.parallel({hid: (lambda h=hid: mpb_sdk.hpo_term(h)) for hid in hpo_ids[:25]}, max_workers=6)
        items = []
        for hid in hpo_ids[:25]:
            it = res.get(hid) if isinstance(res.get(hid), dict) else {}
            items.append({
                "obo_id": hid,
                "label": it.get("name") or "unknown",
                "ontology": "hp",
                "desc": str(it.get("definition") or "")[:200],
            })
        return {"source": "ols4_hpo_batch", "count": len(items), "items": items}
    limit = max(1, min(int(args.get("limit") or 8), 20))
    params: dict[str, Any] = {"q": q, "rows": limit}
    if args.get("ontology"):
        params["ontology"] = str(args["ontology"])
    r = http_cache.fetch_json("https://www.ebi.ac.uk/ols4/api/search", params=params, ttl_seconds=7 * 86400)
    docs = (r.get("response") or {}).get("docs") or []
    return {
        "source": "ols4",
        "count": len(docs),
        "items": [
            {"obo_id": d.get("obo_id"), "label": d.get("label"), "ontology": d.get("ontology_name"), "desc": ((d.get("description") or [""])[0] or "")[:200]}
            for d in docs[:limit]
        ],
    }


def _mygene_query(args: dict[str, Any]) -> dict[str, Any]:
    q = str(args["query"]).strip()
    limit = max(1, min(int(args.get("limit") or 6), 20))
    r = http_cache.fetch_json(
        "https://mygene.info/v3/query",
        params={"q": q, "species": str(args.get("species") or "human"), "size": limit, "fields": "symbol,name,entrezgene,ensembl.gene,type_of_gene,summary"},
        ttl_seconds=7 * 86400,
    )
    hits = r.get("hits") or []
    return {
        "source": "mygene",
        "count": len(hits),
        "items": [
            {"symbol": h.get("symbol"), "name": h.get("name"), "entrez": h.get("entrezgene"), "summary": str(h.get("summary") or "")[:300]}
            for h in hits[:limit]
        ],
    }


def _biomodels_search(args: dict[str, Any]) -> dict[str, Any]:
    q = str(args["query"]).strip()
    limit = max(1, min(int(args.get("limit") or 8), 20))
    r = http_cache.fetch_json(
        "https://www.ebi.ac.uk/biomodels/search",
        params={"query": q, "numResults": limit, "format": "json"},
        ttl_seconds=86400,
    )
    models = r.get("models") or []
    return {
        "source": "biomodels",
        "count": len(models),
        "items": [{"id": m.get("id"), "name": m.get("name"), "format": m.get("format"), "url": m.get("url")} for m in models[:limit]],
    }


def _geo_search(args: dict[str, Any]) -> dict[str, Any]:
    q = str(args["query"]).strip()
    limit = max(1, min(int(args.get("limit") or 10), 25))
    es = http_cache.fetch_json(
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
        params={"db": "gds", "term": q, "retmax": limit, "retmode": "json"},
        ttl_seconds=86400,
    )
    ids = (es.get("esearchresult") or {}).get("idlist") or []
    total = int((es.get("esearchresult") or {}).get("count") or 0)
    if not ids:
        return {"source": "geo", "total": total, "items": []}
    sm = http_cache.fetch_json(
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi",
        params={"db": "gds", "id": ",".join(ids), "retmode": "json"},
        ttl_seconds=86400,
    )
    res = sm.get("result") or {}
    items = []
    for gid in ids:
        rec = res.get(gid) or {}
        if isinstance(rec, dict):
            items.append({
                "accession": rec.get("accession"),
                "title": rec.get("title"),
                "taxon": rec.get("taxon"),
                "samples": rec.get("n_samples"),
                "type": rec.get("gdstype"),
            })
    return {"source": "geo", "total": total, "count": len(items), "items": items}


# Register all 32 fast declarative connectors
for _spec in [
    ConnectorSpec("exa_web_search", "web", "AI-native semantic web search via Exa MCP with freshness & domain filters.", "Searching the live web for recent news, biotech pipelines, docs, or non-database facts.", ("query",), {"query": "str", "limit": "int=8", "freshness": "day|week|month|year", "domains": "list[str]"}, "parallel", 1800, _exa_web_search),
    ConnectorSpec("pubmed_search", "literature", "Compact PubMed metadata search (PMID, DOI, year, journal, title).", "Finding peer-reviewed biomedical papers by topic, gene, disease, or author.", ("query",), {"query": "str", "limit": "int=10", "sort": "relevance|pub+date"}, "parallel", 3600, _pubmed_compact),
    ConnectorSpec("europepmc_search", "literature", "Compact Europe PMC search including preprints, PMCIDs, OA flags, and citation counts.", "Searching biomedical literature + preprints + open-access full text availability.", ("query",), {"query": "str", "limit": "int=10"}, "parallel", 3600, _europepmc_compact),
    ConnectorSpec("openalex_search", "literature", "OpenAlex scholarly search with citation counts and retraction flags.", "Finding highly cited papers, bibliometrics, or filtering by year/concept.", ("query",), {"query": "str", "limit": "int=10", "filters": "str"}, "parallel", 3600, _openalex_search),
    ConnectorSpec("expand_citations", "literature", "Bidirectional citation graph walk (backward seminal refs + forward recent citing works) in 1 call.", "Walking the citation graph from 2-3 top seed DOIs to find foundational & follow-up studies.", ("doi",), {"doi": "str", "n_backward": "int=20", "n_forward": "int=15"}, "parallel", 86400, lambda a: expand_citations(str(a["doi"]), int(a.get("n_backward") or 20), int(a.get("n_forward") or 15))),
    ConnectorSpec("verify_dois", "literature", "Batch DOI resolution & CrossRef retraction check (updated-by/update-to).", "Verifying real DOIs and detecting retracted papers before citing them.", ("dois",), {"dois": "list[str]"}, "parallel", 7 * 86400, lambda a: verify_dois(a["dois"] if isinstance(a["dois"], list) else [str(a["dois"])])),
    ConnectorSpec("crossref_lookup", "literature", "Resolve bibliographic citation strings to exact DOIs via CrossRef.", "Looking up the exact DOI for a title, author, or reference string.", ("query",), {"query": "str", "limit": "int=5"}, "parallel", 86400, _crossref_lookup),
    ConnectorSpec("arxiv_search", "literature", "Search arXiv preprints in quantitative biology, ML, and computational sciences.", "Finding recent ML/AI4Science or quantitative biology preprints on arXiv.", ("query",), {"query": "str", "limit": "int=8"}, "parallel", 3600, _arxiv_search),
    ConnectorSpec("biorxiv_recent", "literature", "Browse recent bioRxiv/medRxiv preprints by keyword and day window.", "Checking latest biology/clinical preprints on bioRxiv or medRxiv.", (), {"query": "str", "server": "biorxiv|medrxiv", "days": "int=7", "limit": "int=12"}, "parallel", 3600, _biorxiv_recent),
    ConnectorSpec("uniprot_search", "protein", "Search UniProtKB protein entries (accession, genes, organism, length, reviewed).", "Finding UniProt accessions and basic metadata for a protein or gene.", ("query",), {"query": "str", "limit": "int=5"}, "parallel", 86400, _uniprot_search),
    ConnectorSpec("uniprot_entry", "protein", "Retrieve concise UniProt function and subcellular localization by accession.", "Getting detailed protein function and localization for a UniProt accession.", ("accession",), {"accession": "str"}, "parallel", 7 * 86400, _uniprot_entry),
    ConnectorSpec("pdb_entry", "structure", "Fetch RCSB PDB experimental structure metadata (method, resolution, entities).", "Checking experimental 3D structure details for a PDB ID.", ("pdb_id",), {"pdb_id": "str"}, "parallel", 7 * 86400, _pdb_entry),
    ConnectorSpec("alphafold_prediction", "structure", "Fetch AlphaFold DB predicted structure pLDDT confidence & mmCIF/PDB links.", "Checking AlphaFold 3D prediction confidence and URLs for a UniProt ID.", ("uniprot_id",), {"uniprot_id": "str"}, "parallel", 7 * 86400, _alphafold_prediction),
    ConnectorSpec("ensembl_gene", "genomics", "Look up Ensembl gene ID, biotype, coordinates, and description by symbol.", "Resolving gene symbols to Ensembl IDs and GRCh38 coordinates.", ("symbol",), {"symbol": "str", "species": "homo_sapiens"}, "parallel", 7 * 86400, _ensembl_gene),
    ConnectorSpec("ensembl_vep", "genomics", "Variant Effect Predictor (VEP) consequence, SIFT, and PolyPhen annotations.", "Predicting functional impact of a human variant in HGVS notation.", ("hgvs",), {"hgvs": "str", "species": "homo_sapiens"}, "parallel", 7 * 86400, _ensembl_vep),
    ConnectorSpec("hgnc_gene", "genomics", "Official HGNC gene nomenclature, aliases, Ensembl/Entrez/UniProt IDs.", "Canonicalizing human gene symbols and resolving aliases.", ("symbol",), {"symbol": "str"}, "parallel", 7 * 86400, _hgnc_gene),
    ConnectorSpec("gnomad_gene", "genetics", "Query gnomAD GRCh38 gene constraint metrics (pLI, LOEUF, missense Z).", "Checking loss-of-function intolerance (pLI/LOEUF) for a human gene.", ("symbol",), {"symbol": "str"}, "parallel", 7 * 86400, _gnomad_gene),
    ConnectorSpec("clinvar_search", "genetics", "Search ClinVar human genetic variants and clinical significance classifications.", "Looking up pathogenic/benign ClinVar classifications for a gene or variant.", ("query",), {"query": "str", "limit": "int=10"}, "parallel", 86400, _clinvar_search),
    ConnectorSpec("gwas_associations", "genetics", "Search GWAS Catalog EFO traits and associations.", "Finding GWAS Catalog traits and genetic loci.", ("query",), {"query": "str", "limit": "int=10"}, "parallel", 86400, _gwas_associations),
    ConnectorSpec("ucsc_region", "genomics", "Retrieve reference genomic DNA sequence from UCSC Genome Browser.", "Fetching GRCh38/hg38 genomic DNA sequence for a coordinate interval.", ("chrom", "start", "end"), {"genome": "hg38", "chrom": "str", "start": "int", "end": "int"}, "parallel", 7 * 86400, _ucsc_region),
    ConnectorSpec("mygene_query", "genomics", "Fast MyGene.info gene summary and cross-database ID lookup.", "Quick gene summary and Entrez/Ensembl ID lookup.", ("query",), {"query": "str", "species": "human", "limit": "int=6"}, "parallel", 7 * 86400, _mygene_query),
    ConnectorSpec("chembl_target", "drug", "Search ChEMBL drug targets by name or gene.", "Finding ChEMBL target IDs for pharmacology and drug discovery.", ("query",), {"query": "str", "limit": "int=5"}, "parallel", 86400, _chembl_target),
    ConnectorSpec("chembl_molecule", "drug", "Search ChEMBL bioactive molecules (clinical phase, MW, ALogP, SMILES).", "Finding bioactive compounds, approved drugs, and chemical structures.", ("query",), {"query": "str", "limit": "int=5"}, "parallel", 86400, _chembl_molecule),
    ConnectorSpec("pubchem_compound", "drug", "Fetch PubChem molecular formula, MW, SMILES, InChIKey, XLogP, TPSA.", "Getting physicochemical properties and canonical SMILES for a compound.", ("name",), {"name": "str"}, "parallel", 7 * 86400, _pubchem_compound),
    ConnectorSpec("opentargets_target", "drug", "Query Open Targets Platform target-disease associations and known drugs.", "Assessing target-disease genetic evidence and clinical tractability.", ("ensembl_id",), {"ensembl_id": "str"}, "parallel", 86400, _opentargets_target),
    ConnectorSpec("dgidb_interactions", "drug", "Query DGIdb drug-gene interactions and FDA approval status.", "Finding druggability and drug-gene interaction scores for a gene.", ("gene",), {"gene": "str"}, "parallel", 86400, _dgidb_interactions),
    ConnectorSpec("openfda_drug_label", "clinical", "Query openFDA drug labeling indications and boxed warnings.", "Checking FDA-approved indications and safety warnings for a drug.", ("drug",), {"drug": "str"}, "parallel", 7 * 86400, _openfda_drug_label),
    ConnectorSpec("clinicaltrials_search", "clinical", "Search ClinicalTrials.gov v2 studies by condition, drug, or status.", "Finding clinical trials, phases, enrollment, and sponsors.", ("query",), {"query": "str", "status": "RECRUITING|COMPLETED", "limit": "int=10"}, "parallel", 3600, _clinicaltrials_search),
    ConnectorSpec("clinicaltrials_study", "clinical", "Fetch full ClinicalTrials.gov v2 details (interventions, endpoints, eligibility) by NCT ID.", "Inspecting protocol details for a specific NCT trial ID.", ("nct_id",), {"nct_id": "str"}, "parallel", 86400, _clinicaltrials_study),
    ConnectorSpec("reactome_pathways", "pathway", "Search Reactome human biological pathways.", "Mapping genes or biological processes to curated Reactome pathways.", ("query",), {"query": "str", "species": "Homo sapiens", "limit": "int=10"}, "parallel", 86400, _reactome_pathways),
    ConnectorSpec("enrichr_enrichment", "pathway", "Run Enrichr gene-set enrichment analysis (KEGG, GO, Reactome).", "Performing fast pathway/GO enrichment on a gene list.", ("genes",), {"genes": "list[str]", "library": "KEGG_2021_Human", "limit": "int=10"}, "parallel", 3600, _enrichr_enrichment),
    ConnectorSpec("kegg_search", "pathway", "Search KEGG pathways, genes, compounds, or diseases.", "Finding KEGG pathway or compound identifiers.", ("query",), {"database": "pathway|compound|disease", "query": "str", "limit": "int=15"}, "parallel", 86400, _kegg_search),
    ConnectorSpec("string_interactions", "pathway", "Query STRING protein-protein interaction partners with confidence scores.", "Finding high-confidence PPI partners for human proteins.", ("genes",), {"genes": "list[str]", "species": "int=9606", "limit": "int=15"}, "parallel", 86400, _string_interactions),
    ConnectorSpec("cbioportal_studies", "cancer", "Search cBioPortal cancer genomics studies by keyword.", "Finding TCGA/cancer cohort studies and sample counts.", ("query",), {"query": "str", "limit": "int=10"}, "parallel", 86400, _cbioportal_studies),
    ConnectorSpec("cellosaurus_search", "cell", "Search Cellosaurus cell line metadata, accessions, and origins.", "Verifying cell line identity, tissue origin, and RRIDs.", ("query",), {"query": "str", "limit": "int=8"}, "parallel", 7 * 86400, _cellosaurus_search),
    ConnectorSpec("ols_ontology", "ontology", "Query EMBL-EBI OLS4 biomedical ontology terms (GO, DOID, HP, UBERON, CL).", "Mapping free-text biomedical terms to standardized ontology IDs.", ("query",), {"query": "str", "ontology": "go|hp|uberon|cl", "limit": "int=8"}, "parallel", 7 * 86400, _ols_ontology),
    ConnectorSpec("geo_search", "omics", "Search NCBI GEO omics datasets (GSE accessions, taxon, sample counts).", "Finding public RNA-seq/scRNA-seq/microarray datasets in GEO.", ("query",), {"query": "str", "limit": "int=10"}, "parallel", 86400, _geo_search),
    ConnectorSpec("biomodels_search", "modeling", "Search EBI BioModels curated systems biology models.", "Finding curated SBML/systems biology models.", ("query",), {"query": "str", "limit": "int=8"}, "parallel", 86400, _biomodels_search),
]:
    register(_spec)


_ARG_ALIASES: dict[str, tuple[str, ...]] = {
    "drug": ("drug_name", "name", "compound", "query"),
    "nct_id": ("nct", "id", "study_id", "trial_id"),
    "pdb_id": ("pdb", "id", "entry_id"),
    "uniprot_id": ("uniprot", "accession", "id"),
    "accession": ("uniprot_id", "id"),
    "symbol": ("gene", "gene_symbol", "name", "query"),
    "gene": ("symbol", "gene_symbol", "name", "query"),
    "name": ("drug", "drug_name", "compound", "query"),
    "query": ("q", "term", "keyword", "drug", "gene", "name"),
    "doi": ("id", "paper_doi"),
    "ensembl_id": ("ensembl", "gene_id", "id"),
}


def call_connector(connector_id: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
    """Validate required args and execute a registered declarative connector with TTL caching."""
    spec = REGISTRY.get(connector_id)
    if spec is None:
        raise ValueError(f"Unknown connector '{connector_id}'. Available: {', '.join(sorted(REGISTRY)[:15])}...")
    payload = dict(args or {})
    for req_key in spec.required:
        if payload.get(req_key) in (None, ""):
            for alias in _ARG_ALIASES.get(req_key, ()):
                val = payload.get(alias)
                if val not in (None, ""):
                    payload[req_key] = val
                    break
    missing = [k for k in spec.required if payload.get(k) in (None, "")]
    if missing:
        raise ValueError(f"Connector '{connector_id}' missing required arg(s): {', '.join(missing)}")
    t0 = time.perf_counter()
    res = spec.run(payload)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    if isinstance(res, dict):
        return {**res, "_connector": connector_id, "_elapsed_ms": elapsed_ms}
    return {"data": res, "_connector": connector_id, "_elapsed_ms": elapsed_ms}


def list_connectors() -> list[dict[str, Any]]:
    return [
        {
            "id": s.id,
            "domain": s.domain,
            "description": s.description,
            "use_when": s.use_when,
            "required": list(s.required),
            "params": s.params,
            "scheduling": s.scheduling,
            "ttl_seconds": s.ttl_seconds,
        }
        for s in REGISTRY.values()
    ]


def render_connector_skill_doc(connector_ids: list[str]) -> str:
    """Progressive Code-Mode doc renderer: injects ONLY the 1-3 selected connectors to save 30k+ tokens."""
    lines = ["## Authorized Fast Biomedical Connectors (zero code-gen, TTL-cached)"]
    for cid in connector_ids:
        s = REGISTRY.get(cid)
        if not s:
            continue
        req = ", ".join(f"{k}: {s.params.get(k, 'str')}" for k in s.required)
        lines.append(f"- **`{s.id}`** [{s.domain}] — {s.description} Required: `({req})`. Call via `call_connector(id='{s.id}', args={{...}})` or batch multiple via `parallel_connectors([...])`.")
    return "\n".join(lines)
