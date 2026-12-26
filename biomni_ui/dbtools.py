"""Fast database tools for the agent: one call, one compact answer, 1-3 seconds each.

They back the data-centred official skills (clinical trials, targets, drugs, safety, expression, constraint, datasets,
interactions). The stock `biomni.tool.database` functions go through an LLM to build each query and are slow; these
call the public REST/GraphQL interfaces directly and print a fixed layout that the answer can cite.
"""

from __future__ import annotations

import re
from typing import Any

from biomni_ui import lit
from biomni_ui.core import http_cache


class _RequestsCompat:
    """Patch-friendly shim routing HTTP calls through the pooled httpx client."""

    @property
    def RequestException(self) -> tuple[type[BaseException], ...]:
        import httpx

        return (httpx.HTTPError, http_cache.ResearchHttpError, OSError)

    @staticmethod
    def get(url: str, **kwargs: Any) -> Any:
        return http_cache.pooled_get(url, **kwargs)

    @staticmethod
    def post(url: str, **kwargs: Any) -> Any:
        return http_cache.pooled_post(url, **kwargs)


requests = _RequestsCompat()

TIMEOUT = 25


def _post(url: str, body: dict[str, Any]) -> dict[str, Any]:
    r = http_cache.pooled_post(url, json=body, headers={**lit.UA, "Accept": "application/json"}, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


def _fail(what: str, e: Exception) -> str:
    return f"{what.strip()} query failed: {type(e).__name__}: {str(e)[:160]}"


# ---- ClinicalTrials.gov -----------------------------------------------------------------------------------------

def clinical_trials(condition: str, intervention: str = "", status: str = "", max_results: int = 15) -> str:
    """Registered trials from ClinicalTrials.gov: NCT id | title | phase | status | sponsor | start | enrollment."""
    params: dict[str, Any] = {"query.cond": condition, "pageSize": max_results, "format": "json", "countTotal": "true"}
    if intervention:
        params["query.intr"] = intervention
    if status:
        params["filter.overallStatus"] = status.upper().replace(" ", "_")
    try:
        data = lit._json("https://clinicaltrials.gov/api/v2/studies", params=params)
    except Exception as e:
        return _fail("ClinicalTrials.gov ", e)
    rows = []
    for s in data.get("studies", []):
        p = s.get("protocolSection", {})
        ident, st, des = p.get("identificationModule", {}), p.get("statusModule", {}), p.get("designModule", {})
        sponsor = (p.get("sponsorCollaboratorsModule", {}).get("leadSponsor") or {}).get("name", "")
        rows.append(f"{ident.get('nctId')} | {(ident.get('briefTitle') or '')[:110]} | {'/'.join(des.get('phases') or []) or '—'} | {st.get('overallStatus', '')} | {sponsor[:40]} | "
                    f"{(st.get('startDateStruct') or {}).get('date', '—')} | enrolled {(des.get('enrollmentInfo') or {}).get('count', '—')}")
    if not rows:
        return f"ClinicalTrials.gov found nothing: condition={condition} intervention={intervention}"
    return f"ClinicalTrials.gov: {data.get('totalCount', len(rows))} studies in all, first {len(rows)} listed (condition: {condition}; intervention: {intervention or 'any'}):\n" + "\n".join(rows)


# ---- openFDA adverse events -------------------------------------------------------------------------------------

def fda_adverse_events(drug: str, top: int = 15) -> str:
    """Most reported adverse reactions for a drug in FDA FAERS (openFDA), with counts. Reports are spontaneous: they show
    what is reported, not incidence or causality."""
    try:
        data = lit._json("https://api.fda.gov/drug/event.json", params={"search": f'patient.drug.medicinalproduct:"{drug}"', "count": "patient.reaction.reactionmeddrapt.exact", "limit": top})
        total = lit._json("https://api.fda.gov/drug/event.json", params={"search": f'patient.drug.medicinalproduct:"{drug}"', "limit": 1}).get("meta", {}).get("results", {}).get("total")
    except Exception as e:
        return _fail("openFDA ", e)
    rows = [f"{r['term']} | {r['count']}" for r in data.get("results", [])]
    if not rows:
        return f"openFDA has no adverse event reports for {drug} (the name must match the FAERS registered name; try the English generic name in capitals)."
    return f"openFDA FAERS: {drug}, {total} reports in all; most frequent reactions (MedDRA term | reports). These are spontaneous reports and do not establish incidence or causation:\n" + "\n".join(rows)


# ---- ChEMBL -----------------------------------------------------------------------------------------------------

def chembl_target_compounds(target: str, max_results: int = 15, standard_type: str = "IC50") -> str:
    """Most potent measured compounds for a target in ChEMBL (human single-protein targets): molecule | value nM | assay type | SMILES."""
    try:
        found = lit._json("https://www.ebi.ac.uk/chembl/api/data/target/search.json", params={"q": target, "limit": 10}, timeout=18).get("targets", [])
        pick = next((t for t in found if t.get("target_type") == "SINGLE PROTEIN" and t.get("organism") == "Homo sapiens"), None)
        if not pick:
            return f"ChEMBL has no human single-protein target for {target}. Candidates: " + "; ".join(f"{t.get('pref_name')}({t.get('target_chembl_id')},{t.get('organism')})" for t in found[:5])
        tid = pick["target_chembl_id"]
        acts = lit._json("https://www.ebi.ac.uk/chembl/api/data/activity.json", params={"target_chembl_id": tid, "standard_type": standard_type, "standard_units": "nM",
                                                                                          "standard_relation": "=", "limit": 200, "order_by": "standard_value"}, timeout=18).get("activities", [])
    except Exception as e:
        return _fail("ChEMBL ", e)
    seen, rows = set(), []
    for a in acts:
        mid = a.get("molecule_chembl_id")
        if not mid or mid in seen or a.get("standard_value") is None or float(a["standard_value"]) < 0.01:  # < 0.01 nM is almost always a unit error in the source
            continue
        seen.add(mid)
        rows.append(f"{a.get('molecule_pref_name') or mid} ({mid}) | {standard_type} {float(a['standard_value']):.3g} nM | {a.get('assay_type')} | {(a.get('canonical_smiles') or '')[:90]}")
        if len(rows) >= max_results:
            break
    return f"ChEMBL target {pick['pref_name']} ({tid}): compounds ranked by {standard_type}, strongest first (de-duplicated, exact values only, unit nM):\n" + "\n".join(rows)


# ---- Open Targets -----------------------------------------------------------------------------------------------

OT = "https://api.platform.opentargets.org/api/v4/graphql"


def open_targets(query: str, kind: str = "disease", top: int = 15) -> str:
    """Open Targets associations. kind='disease': the targets most associated with that disease; kind='target': the
    diseases most associated with that gene. Scores are 0-1 overall association scores."""
    try:
        hit = _post(OT, {"query": "query($q:String!,$e:[String!]){search(queryString:$q,entityNames:$e,page:{index:0,size:1}){hits{id name entity}}}",
                         "variables": {"q": query, "e": ["disease" if kind == "disease" else "target"]}})["data"]["search"]["hits"]
        if not hit:
            return f"Open Targets found no {kind}: {query}"
        h = hit[0]
        if kind == "disease":
            q = "query($id:String!,$n:Int!){disease(efoId:$id){name associatedTargets(page:{index:0,size:$n}){count rows{score target{approvedSymbol approvedName}}}}}"
            d = _post(OT, {"query": q, "variables": {"id": h["id"], "n": top}})["data"]["disease"]
            rows = [f"{r['target']['approvedSymbol']} | {r['target']['approvedName'][:60]} | {r['score']:.3f}" for r in d["associatedTargets"]["rows"]]
            return f"Open Targets: disease {d['name']} ({h['id']}) has {d['associatedTargets']['count']} associated targets; first {len(rows)} (gene | name | overall score):\n" + "\n".join(rows)
        q = "query($id:String!,$n:Int!){target(ensemblId:$id){approvedSymbol approvedName associatedDiseases(page:{index:0,size:$n}){count rows{score disease{name}}}}}"
        d = _post(OT, {"query": q, "variables": {"id": h["id"], "n": top}})["data"]["target"]
        rows = [f"{r['disease']['name'][:70]} | {r['score']:.3f}" for r in d["associatedDiseases"]["rows"]]
        return f"Open Targets: target {d['approvedSymbol']} ({d['approvedName']}, {h['id']}) has {d['associatedDiseases']['count']} associated diseases; first {len(rows)} (disease | overall score):\n" + "\n".join(rows)
    except Exception as e:
        return _fail("Open Targets ", e)


def target_tractability(gene: str) -> str:
    """Open Targets tractability flags for a human gene (small molecule / antibody / PROTAC / other), plus known-drug count."""
    try:
        hit = _post(OT, {"query": 'query($q:String!){search(queryString:$q,entityNames:["target"],page:{index:0,size:1}){hits{id name}}}', "variables": {"q": gene}})["data"]["search"]["hits"]
        if not hit:
            return f"Open Targets found no target {gene}"
        q = "query($id:String!){target(ensemblId:$id){approvedSymbol approvedName tractability{label modality value} drugAndClinicalCandidates{count}}}"
        d = _post(OT, {"query": q, "variables": {"id": hit[0]["id"]}})["data"]["target"]
    except Exception as e:
        return _fail("Open Targets ", e)
    by: dict[str, list[str]] = {}
    for t in d.get("tractability") or []:
        if t["value"]:
            by.setdefault(t["modality"], []).append(t["label"])
    lines = [f"Target {d['approvedSymbol']} ({d['approvedName']}): known drugs/clinical candidates {((d.get('drugAndClinicalCandidates') or {}).get('count'))}"]
    names = {"SM": "small molecule", "AB": "antibody", "PR": "PROTAC", "OC": "other modality"}
    for m, labels in by.items():
        lines.append(f"{names.get(m, m)}: {'; '.join(labels)}")
    if len(lines) == 1:
        lines.append("No modality is marked as druggable (evidence is insufficient, which is not the same as undruggable).")
    return "\n".join(lines)


# ---- UniProt ----------------------------------------------------------------------------------------------------

def uniprot_lookup(query: str, max_results: int = 5) -> str:
    """UniProtKB (reviewed human entries first): accession | gene | protein | length | function."""
    try:
        q = query.strip()
        # a gene symbol must match the gene name exactly: a loose text match ranked paralogs such as TP53TG5 above TP53
        acc = re.fullmatch(r"[OPQ][0-9][A-Z0-9]{3}[0-9]|[A-NR-Z][0-9]([A-Z][A-Z0-9]{2}[0-9]){1,2}", q.upper())
        if acc:
            term = f"accession:{q.upper()}"
        elif re.fullmatch(r"[A-Za-z][A-Za-z0-9-]{1,14}", q):
            term = f"gene_exact:{q}"
        else:
            term = f"({q})"
        data = lit._json("https://rest.uniprot.org/uniprotkb/search", params={"query": f"{term} AND reviewed:true AND organism_id:9606", "format": "json", "size": max_results,
                                                                                "fields": "accession,gene_names,protein_name,length,cc_function"})
    except Exception as e:
        return _fail("UniProt ", e)
    rows = []
    for r in data.get("results", []):
        gene = ((r.get("genes") or [{}])[0].get("geneName") or {}).get("value", "")
        name = (((r.get("proteinDescription") or {}).get("recommendedName") or {}).get("fullName") or {}).get("value", "")
        fn = next((t["value"] for c in r.get("comments", []) if c.get("commentType") == "FUNCTION" for t in c.get("texts", [])), "")
        rows.append(f"{r['primaryAccession']} | {gene} | {name} | {r.get('sequence', {}).get('length')} aa | {fn[:240]}")
    return "\n".join(rows) or f"UniProt found no reviewed human entry: {query}"


# ---- GTEx -------------------------------------------------------------------------------------------------------

def gtex_expression(gene: str, top: int = 12) -> str:
    """Median expression (TPM) of a human gene across GTEx tissues, highest first, with a tissue-specificity hint."""
    try:
        info = lit._json("https://gtexportal.org/api/v2/reference/gene", params={"geneId": gene, "gencodeVersion": "v39", "genomeBuild": "GRCh38/hg38"}).get("data", [])
        if not info:
            return f"GTEx found no gene {gene}"
        gid = info[0]["gencodeId"]
        rows = lit._json("https://gtexportal.org/api/v2/expression/medianGeneExpression", params={"gencodeId": gid, "datasetId": "gtex_v10", "itemsPerPage": 100}).get("data", [])
    except Exception as e:
        return _fail("GTEx ", e)
    rows = sorted(rows, key=lambda r: -r["median"])
    if not rows:
        return f"GTEx has no expression data for {gene} ({gid})."
    total = sum(r["median"] for r in rows) or 1
    share = rows[0]["median"] / total
    hint = f"the highest tissue accounts for {share:.0%} of the sum of tissue medians" + (", expression is highly concentrated, strongly tissue-specific" if share > 0.4 else ", broadly distributed")
    return f"GTEx v10: {info[0]['geneSymbol']} ({gid}) median TPM by tissue, top {top}; {hint}:\n" + "\n".join(f"{r['tissueSiteDetailId']} | {r['median']:.2f}" for r in rows[:top])


# ---- gnomAD -----------------------------------------------------------------------------------------------------

def gnomad_constraint(gene: str) -> str:
    """gnomAD v4 loss-of-function constraint: pLI, LOEUF (oe_lof_upper) and missense z. LOEUF < 0.35 means strongly constrained."""
    try:
        d = _post("https://gnomad.broadinstitute.org/api", {"query": 'query($g:String!){gene(gene_symbol:$g, reference_genome:GRCh38){symbol gnomad_constraint{pli oe_lof oe_lof_upper mis_z lof_z exp_lof obs_lof}}}',
                                                           "variables": {"g": gene}})["data"]["gene"]
    except Exception as e:
        return _fail("gnomAD ", e)
    if not d or not d.get("gnomad_constraint"):
        return f"gnomAD has no constraint data for {gene}"
    c = d["gnomad_constraint"]
    verdict = "strong constraint (loss-of-function variants are barely tolerated; inhibiting this target calls for safety caution)" if c["oe_lof_upper"] < 0.35 else ("moderate constraint" if c["oe_lof_upper"] < 0.6 else "weak constraint (loss-of-function variants are common in the population; inhibition is more likely to be tolerated)")
    return (f"gnomAD: {d['symbol']} pLI={c['pli']:.3f}, LOEUF={c['oe_lof_upper']:.3f} (expected LoF {c['exp_lof']:.1f}, observed {c['obs_lof']}), "
            f"missense z={c['mis_z']:.2f}, LoF z={c['lof_z']:.2f}. Reading: {verdict}.")


# ---- GEO --------------------------------------------------------------------------------------------------------

def geo_search(query: str, max_results: int = 10, entry_type: str = "gse") -> str:
    """Search GEO DataSets (NCBI gds): accession | title | organism | samples | type | date."""
    try:
        res = lit._json(lit.EUTILS + "esearch.fcgi", params={"db": "gds", "term": f"({query}) AND {entry_type}[Entry Type]", "retmax": max_results, "retmode": "json", "sort": "relevance"})["esearchresult"]
        found = res.get("idlist") or []
        if not found:
            err = res.get("ERROR")
            return f"GEO found nothing: {query}" + (f" (NCBI returned: {err})" if err else "")
        total = res.get("count", len(found))  # the esearch count is the number of records in all; idlist holds only the first max_results
        summ = lit._json(lit.EUTILS + "esummary.fcgi", params={"db": "gds", "id": ",".join(found), "retmode": "json"})["result"]
    except Exception as e:
        return _fail("GEO ", e)
    rows = []
    for uid in found:
        s = summ.get(uid, {})
        rows.append(f"{s.get('accession')} | {(s.get('title') or '')[:100]} | {s.get('taxon')} | {s.get('n_samples')} samples | {s.get('gdstype')} | {s.get('pdat')}")
    return f"GEO: {total} records in all, first {len(rows)} ({query}):\n" + "\n".join(rows)


# ---- STRING / Reactome ------------------------------------------------------------------------------------------

def string_interactions(gene: str, limit: int = 15, species: int = 9606) -> str:
    """STRING protein interaction partners with combined confidence score (0-1)."""
    try:
        data = lit._json("https://string-db.org/api/json/interaction_partners", params={"identifiers": gene, "species": species, "limit": limit})
    except Exception as e:
        return _fail("STRING ", e)
    rows = [f"{d['preferredName_B']} | {d['score']:.3f}" for d in data]
    return f"STRING: interacting proteins of {gene} (combined score ≥ default threshold), first {len(rows)}:\n" + "\n".join(rows) if rows else f"STRING found no interactions for {gene}"


def reactome_pathways(gene_or_term: str, max_results: int = 10) -> str:
    """Reactome pathways that contain a gene/protein, or match a term: stable id | name."""
    try:
        data = lit._json("https://reactome.org/ContentService/search/query", params={"query": gene_or_term, "species": "Homo sapiens", "types": "Pathway", "cluster": "true", "pageSize": max_results})
    except Exception as e:
        return _fail("Reactome ", e)
    rows = []
    for grp in data.get("results", []):
        for e in grp.get("entries", []):
            rows.append(f"{e['stId']} | {re.sub('<[^>]+>', '', e['name'])}")
    return "\n".join(rows[:max_results]) or f"Reactome found nothing: {gene_or_term}"


# ---- Ensembl, PDB, AlphaFold DB, PubChem, OpenAlex (added in version 2026.11.06) -------------------------------

def ensembl_gene(gene: str) -> str:
    """Human gene in Ensembl (GRCh38): Ensembl ID, symbol, biotype, position, canonical transcript and description."""
    q = gene.strip()
    try:
        if re.match(r"^ENS[A-Z]*[0-9]{6,}", q, re.I):
            d = lit._json(f"https://rest.ensembl.org/lookup/id/{q.upper()}", params={"content-type": "application/json"})
        else:
            d = lit._json(f"https://rest.ensembl.org/lookup/symbol/homo_sapiens/{q}", params={"content-type": "application/json"})
    except Exception as e:
        return _fail("Ensembl ", e)
    strand = "+" if d.get("strand") == 1 else "-"
    return (f"{d.get('id')} | {d.get('display_name')} | {d.get('biotype')} | chr{d.get('seq_region_name')}:{d.get('start')}-{d.get('end')} ({strand}) "
            f"| canonical {d.get('canonical_transcript')} | {d.get('description', '')}")


_UNIPROT_ACCESSION = re.compile(r"^([OPQ][0-9][A-Z0-9]{3}[0-9]|[A-NR-Z][0-9]([A-Z][A-Z0-9]{2}[0-9]){1,2})$")


def pdb_structures(query: str, max_results: int = 5) -> str:
    """Experimental PDB structures of a human gene (symbol, e.g. TP53) or of one UniProt accession (e.g. P04637), not a loose text match:
    PDB ID | title | method | resolution (A), with the total count."""
    q = query.strip()
    text = lambda attr, value: {"type": "terminal", "service": "text", "parameters": {"attribute": attr, "operator": "exact_match", "value": value}}
    if _UNIPROT_ACCESSION.match(q.upper()):
        node = text("rcsb_polymer_entity_container_identifiers.reference_sequence_identifiers.database_accession", q.upper())
        label = f"UniProt {q.upper()}"
    else:
        node = {"type": "group", "logical_operator": "and", "nodes": [
            text("rcsb_entity_source_organism.rcsb_gene_name.value", q),
            text("rcsb_entity_source_organism.ncbi_scientific_name", "Homo sapiens")]}
        label = f"{q} (human)"
    body = {"query": node, "return_type": "entry", "request_options": {"paginate": {"start": 0, "rows": max_results}}}
    try:
        data = _post("https://search.rcsb.org/rcsbsearch/v2/query", body)
    except Exception as e:
        if "404" in str(e) or "JSONDecode" in type(e).__name__ or "Expecting value" in str(e):  # an empty reply means no match
            return f"PDB found no structure for {label}"
        return _fail("PDB ", e)
    rows = []
    for hit in data.get("result_set", [])[:max_results]:
        pid = hit.get("identifier")
        try:
            e = lit._json(f"https://data.rcsb.org/rest/v1/core/entry/{pid}")
        except Exception:
            rows.append(f"{pid} | (details unavailable)")
            continue
        title = (e.get("struct") or {}).get("title", "")
        method = ((e.get("exptl") or [{}])[0]).get("method", "")
        res = ((e.get("rcsb_entry_info") or {}).get("resolution_combined") or [None])[0]
        rows.append(f"{pid} | {title} | {method} | {res if res is not None else 'n/a'}")
    if not rows:
        return f"PDB found no structure for {label}"
    return f"{data.get('total_count', len(rows))} PDB entries for {label}; the first {len(rows)}:\n" + "\n".join(rows)


def alphafold_structure(uniprot: str) -> str:
    """AlphaFold DB prediction for one UniProt accession: model ID, mean pLDDT (confidence, 0-100), created date and the structure file."""
    try:
        data = lit._json(f"https://alphafold.ebi.ac.uk/api/prediction/{uniprot.strip()}")
    except Exception as e:
        if "404" in str(e):
            return f"AlphaFold DB has no prediction for {uniprot}"
        return _fail("AlphaFold ", e)
    if not data:
        return f"AlphaFold DB has no prediction for {uniprot}"
    row = data[0]
    return (f"{row.get('modelEntityId')} | mean pLDDT {row.get('globalMetricValue')} | created {str(row.get('modelCreatedDate', ''))[:10]} "
            f"| {row.get('pdbUrl')}")


def pubchem_compound(name: str) -> str:
    """PubChem compound by English name: CID | molecular formula | molecular weight | IUPAC name | SMILES."""
    from urllib.parse import quote

    url = (f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/{quote(name.strip())}"
           "/property/MolecularFormula,MolecularWeight,IUPACName,ConnectivitySMILES/JSON")
    try:
        props = lit._json(url)["PropertyTable"]["Properties"]
    except Exception as e:
        if "404" in str(e):
            return f"PubChem found no compound named: {name}"
        return _fail("PubChem ", e)
    rows = [f"{p.get('CID')} | {p.get('MolecularFormula')} | {p.get('MolecularWeight')} | {p.get('IUPACName', '')} | {p.get('ConnectivitySMILES', '')}"
            for p in props[:3]]
    return "\n".join(rows) or f"PubChem found no compound named: {name}"


def dgidb_interactions(gene: str, max_results: int = 15) -> str:
    """Drugs that target a gene (DGIdb): drug | approved | interaction type | score (higher = better supported) | sources. Human gene symbols."""
    query = {"query": '{ genes(names: ["%s"]) { nodes { name interactions { drug { name approved } interactionTypes { type } '
                      'interactionScore sources { sourceDbName } } } } }' % gene.strip().replace('"', "")}
    try:
        data = _post("https://dgidb.org/api/graphql", query)
    except Exception as e:
        return _fail("DGIdb ", e)
    nodes = ((data.get("data") or {}).get("genes") or {}).get("nodes") or []
    rows = []
    for n in nodes:
        for it in sorted(n.get("interactions") or [], key=lambda x: -(x.get("interactionScore") or 0))[:max_results]:
            drug = (it.get("drug") or {}).get("name", "")
            approved = "approved" if (it.get("drug") or {}).get("approved") else "investigational"
            types = ", ".join(t.get("type", "") for t in it.get("interactionTypes") or []) or "type not given"
            src = ", ".join(sorted({s.get("sourceDbName", "") for s in it.get("sources") or []}))
            rows.append(f"{drug} | {approved} | {types} | {it.get('interactionScore', 0):.3f} | {src}")
    if not rows:
        return f"DGIdb found no drug interaction for {gene}"
    return f"{len(rows)} drug interactions for {gene} (DGIdb), best supported first:\n" + "\n".join(rows[:max_results])


def openalex_works(query: str, max_results: int = 8) -> str:
    """OpenAlex scholarly works (broad coverage beyond PubMed, including preprints): year | title | DOI | venue."""
    import os

    params: dict[str, Any] = {"search": query, "per-page": max(1, min(int(max_results), 25)),
                              "select": "display_name,publication_year,doi,primary_location"}
    key = os.environ.get("BIOMNI_OPENALEX_KEY", "").strip()  # optional: a personal key has its own daily budget
    if key:
        params["api_key"] = key
    try:
        data = lit._json("https://api.openalex.org/works", params=params)
    except Exception as e:
        return _fail("OpenAlex ", e)
    rows = []
    for w in data.get("results", []):
        venue = (((w.get("primary_location") or {}).get("source")) or {}).get("display_name", "")
        rows.append(f"{w.get('publication_year')} | {w.get('display_name', '')} | {w.get('doi') or 'no DOI'} | {venue}")
    return "\n".join(rows) or f"OpenAlex found no works for: {query}"


# ---- Enrichr: gene-set enrichment ---------------------------------------------------------------------------------------------
# The gene list is sent to Enrichr (maayanlab.cloud). Only the symbols are sent, nothing about the user.

ENRICHR = "https://maayanlab.cloud/Enrichr/"
ENRICHR_LIBRARIES = ("GO_Biological_Process_2023", "KEGG_2021_Human", "Reactome_2022", "WikiPathway_2023_Human", "MSigDB_Hallmark_2020")


def enrichr_enrichment(genes: str, library: str = "GO_Biological_Process_2023", max_results: int = 15) -> str:
    """Enrichment of a human gene list in known terms (Enrichr): genes are symbols separated by commas or spaces (3 to 500). library: GO_Biological_Process_2023, KEGG_2021_Human, Reactome_2022, WikiPathway_2023_Human or MSigDB_Hallmark_2020. Returns term | adjusted p | combined score | the genes that hit."""
    symbols = list(dict.fromkeys(s for s in re.split(r"[\s,;]+", genes or "") if s))
    if len(symbols) < 3:
        return "Enrichr needs at least 3 gene symbols."
    if len(symbols) > 500:
        return f"Enrichr takes at most 500 genes per call (this list has {len(symbols)}); send the top ones."
    if library not in ENRICHR_LIBRARIES:
        return f"Unknown Enrichr library {library}. Use one of: {', '.join(ENRICHR_LIBRARIES)}."
    try:
        added = requests.post(
            ENRICHR + "addList",
            files={"list": (None, "\n".join(symbols)), "description": (None, "biomni")},
            headers=lit.UA,
            timeout=TIMEOUT,
        )
        added.raise_for_status()
        list_id = added.json()["userListId"]
        r = requests.get(
            ENRICHR + "enrich",
            params={"userListId": list_id, "backgroundType": library},
            headers=lit.UA,
            timeout=TIMEOUT,
        )
        r.raise_for_status()
        data = r.json().get(library) or []
    except Exception as e:
        return _fail("Enrichr ", e)
    # each row: rank, term, p, z-score, combined score, genes, adjusted p, ...
    rows = [f"{row[1]} | adj p {float(row[6]):.2g} | combined {float(row[4]):.1f} | {', '.join(row[5][:12])}"
            for row in sorted(data, key=lambda x: float(x[6]))[:max_results]]
    if not rows:
        return f"Enrichr found no enriched term in {library} for these {len(symbols)} genes."
    return f"Enrichr, {library}, {len(symbols)} genes (best adjusted p first):\n" + "\n".join(rows)


# ---- Ontology terms, Monarch and gene identifiers --------------------------------------------------------------------------

def rare_disease_diagnose(*args: Any, **kwargs: Any) -> dict[str, Any]:
    """Re-export of `mpb_sdk.rare_disease_diagnose` for convenience imports."""
    from biomni_ui.tools import mpb_sdk

    return mpb_sdk.rare_disease_diagnose(*args, **kwargs)


def hpo_match_genes(*args: Any, **kwargs: Any) -> dict[str, Any]:
    """Re-export of `mpb_sdk.hpo_match_genes` for convenience imports."""
    from biomni_ui.tools import mpb_sdk

    return mpb_sdk.hpo_match_genes(*args, **kwargs)


def hpo_term(*args: Any, **kwargs: Any) -> dict[str, Any]:
    """Re-export of `mpb_sdk.hpo_term` for convenience imports."""
    from biomni_ui.tools import mpb_sdk

    return mpb_sdk.hpo_term(*args, **kwargs)


def crispr_screen_search(*args: Any, **kwargs: Any) -> dict[str, Any]:
    """Re-export of `mpb_sdk.crispr_screen_search` for convenience imports."""
    from biomni_ui.tools import mpb_sdk

    return mpb_sdk.crispr_screen_search(*args, **kwargs)


def _multi_hpo_resolve(query: str) -> str | None:
    ids = list(dict.fromkeys(re.findall(r"\bHP:\d{7}\b", query.upper())))
    if len(ids) < 2:
        return None
    from biomni_ui.tools import mpb_sdk

    res = mpb_sdk.parallel({hid: (lambda h=hid: mpb_sdk.hpo_term(h)) for hid in ids[:25]}, max_workers=6)
    lines = []
    for hid in ids[:25]:
        it = res.get(hid) if isinstance(res.get(hid), dict) else {}
        lines.append(f"{hid} | {it.get('name') or 'unknown'} | {str(it.get('definition') or '')[:140]}")
    return "\n".join(lines)


def ols_search(query: str, ontology: str = "", max_results: int = 10) -> str:
    """Standard ontology terms (EBI Ontology Lookup Service): obo id | label | ontology | short definition. Use it to find the standard id of a disease, phenotype, cell type, anatomy part or biological process. ontology is optional: hp, mondo, cl, uberon, go, efo."""
    batch = _multi_hpo_resolve(query)
    if batch is not None:
        return batch
    params: dict[str, Any] = {"q": query, "rows": max(1, min(int(max_results), 25)), "type": "class"}
    if ontology:
        params["ontology"] = ontology.strip().lower()
    try:
        data = lit._json("https://www.ebi.ac.uk/ols4/api/search", params=params)
    except Exception as e:
        return _fail("Ontology Lookup Service ", e)
    rows = []
    for d in (data.get("response") or {}).get("docs") or []:
        desc = d.get("description")
        desc = (desc[0] if isinstance(desc, list) and desc else desc) or ""
        rows.append(f"{d.get('obo_id') or d.get('short_form', '')} | {d.get('label', '')} | {d.get('ontology_name', '')} | {' '.join(str(desc).split())[:140]}")
    return "\n".join(rows) or f"No ontology term found for: {query}"


def monarch_search(query: str, category: str = "", max_results: int = 10) -> str:
    """Genes, diseases and phenotypes with their ids in the Monarch knowledge graph (MONDO, HP, HGNC and more): id | category | name | short description. category is optional: biolink:Gene, biolink:Disease or biolink:PhenotypicFeature."""
    batch = _multi_hpo_resolve(query)
    if batch is not None:
        return batch
    params: dict[str, Any] = {"q": query, "limit": max(1, min(int(max_results), 25))}
    if category:
        params["category"] = category
    try:
        data = lit._json("https://api.monarchinitiative.org/v3/api/search", params=params)
    except Exception as e:
        return _fail("Monarch ", e)
    rows = []
    for it in data.get("items") or []:
        cat = it.get("category")
        cat = (cat[0] if isinstance(cat, list) and cat else cat) or ""
        rows.append(f"{it.get('id', '')} | {cat} | {it.get('name', '')} | {' '.join(str(it.get('description') or '').split())[:120]}")
    return "\n".join(rows) or f"Monarch found nothing for: {query}"


def mygene_lookup(query: str, max_results: int = 5) -> str:
    """Human gene identifiers (MyGene.info): a symbol, a name, an alias or an Entrez id → symbol | Entrez id | Ensembl gene id | name. Use it to convert identifiers before another database call."""
    params = {"q": query, "species": "human", "size": max(1, min(int(max_results), 10)), "fields": "symbol,name,entrezgene,ensembl.gene"}
    try:
        data = lit._json("https://mygene.info/v3/query", params=params)
    except Exception as e:
        return _fail("MyGene.info ", e)
    rows = []
    for h in data.get("hits") or []:
        ens = h.get("ensembl")
        ens = (ens[0] if isinstance(ens, list) and ens else ens) or {}
        rows.append(f"{h.get('symbol', '—')} | {h.get('entrezgene', '—')} | {ens.get('gene', '—') if isinstance(ens, dict) else '—'} | {str(h.get('name', ''))[:100]}")
    return "\n".join(rows) or f"MyGene.info found no human gene for: {query}"


# ---- Tissue expression and cancer cohorts ----------------------------------------------------------------------------------

def hpa_expression(gene: str) -> str:
    """Where a human gene's RNA is highest, from the Human Protein Atlas: the tissue specificity class, then tissue | normalised TPM for the top tissues. Human gene symbol, e.g. 'TP53'."""
    sym = (gene or "").strip().upper()
    if not re.match(r"^[A-Z0-9][A-Z0-9.\-]{1,30}$", sym):
        return "Give one human gene symbol, e.g. TP53."
    try:
        r = requests.get(
            "https://www.proteinatlas.org/api/search_download.php",
            params={"search": sym, "format": "json", "columns": "g,eg,rnats,rnatsm", "compress": "no"},
            headers=lit.UA,
            timeout=TIMEOUT,
        )
        r.raise_for_status()
        rows = r.json()
    except Exception as e:
        return _fail("Human Protein Atlas ", e)
    hit = next((x for x in rows if str(x.get("Gene", "")).upper() == sym), None)
    if hit is None:
        return f"The Human Protein Atlas has no gene named {sym}."
    spec = hit.get("RNA tissue specificity") or "not given"
    tissues = hit.get("RNA tissue specific nTPM") or {}
    if not tissues:  # the atlas gives tissue levels only for genes enriched in some tissue
        return (f"Human Protein Atlas, {sym} ({hit.get('Ensembl')}): RNA tissue specificity “{spec}”. The atlas lists tissue levels only for genes "
                "enriched in some tissue, so there is no tissue ranking for this gene.")
    top = sorted(tissues.items(), key=lambda kv: -float(kv[1]))[:10]
    return (f"Human Protein Atlas, {sym} ({hit.get('Ensembl')}): RNA tissue specificity “{spec}”. Top tissues by normalised TPM:\n"
            + "\n".join(f"{t} | {v} nTPM" for t, v in top))


def cbioportal_studies(keyword: str, max_results: int = 15) -> str:
    """Cancer genomics studies in cBioPortal (TCGA and other cohorts): study id | name | cancer type | samples. keyword: a cancer type or a word from the study name, e.g. 'breast', 'glioma', 'lung'."""
    params = {"keyword": keyword, "pageSize": max(1, min(int(max_results), 50)), "projection": "SUMMARY"}
    try:
        data = lit._json("https://www.cbioportal.org/api/studies", params=params)
    except Exception as e:
        return _fail("cBioPortal ", e)
    rows = [f"{s.get('studyId', '')} | {str(s.get('name', ''))[:110]} | {s.get('cancerTypeId', '')} | {s.get('allSampleCount', '—')} samples"
            for s in (data or [])[:max_results]]
    return f"{len(rows)} cBioPortal studies for “{keyword}”:\n" + "\n".join(rows) if rows else f"cBioPortal has no study for “{keyword}”."


def encode_experiments(query: str, max_results: int = 10) -> str:
    """ENCODE functional-genomics experiments (ChIP-seq, ATAC-seq, RNA-seq and more): accession | assay | target | biosample. query: a target protein, a cell line or tissue, or an assay, e.g. 'CTCF', 'HepG2', 'ATAC-seq'."""
    params = {"type": "Experiment", "searchTerm": query, "limit": max(1, min(int(max_results), 50)), "format": "json"}
    try:
        data = lit._json("https://www.encodeproject.org/search/", params=params)
    except Exception as e:
        return _fail("ENCODE ", e)
    rows = []
    for e in (data.get("@graph") or [])[:max_results]:
        t = e.get("target")
        target = (t.get("label") if isinstance(t, dict) else str(t or "").rstrip("/").split("/")[-1]) or "—"
        rows.append(f"{e.get('accession', '')} | {e.get('assay_title', '—')} | {target} | {str(e.get('biosample_summary') or '—')[:90]}")
    return "\n".join(rows) or f"ENCODE found no experiment for “{query}”."


# ---- Protein domains, ClinVar variants and transcription-factor profiles (round 3) ---------------------------------------------

def interpro_domains(uniprot: str, max_results: int = 25) -> str:
    """Domains and families of a protein (InterPro): IPR id | type | name | residue positions. Give a UniProt accession, e.g. P04637."""
    acc = (uniprot or "").strip().upper()
    if not _UNIPROT_ACCESSION.match(acc):
        return "Give one UniProt accession, e.g. P04637."
    try:
        data = lit._json(f"https://www.ebi.ac.uk/interpro/api/entry/interpro/protein/uniprot/{acc}/")
    except Exception as e:
        return _fail("InterPro ", e)
    rows = []
    for item in data.get("results") or []:
        meta = item.get("metadata") or {}
        spans = [f"{fr.get('start')}-{fr.get('end')}"
                 for prot in item.get("proteins") or []
                 for loc in prot.get("entry_protein_locations") or []
                 for fr in loc.get("fragments") or []]
        rows.append(f"{meta.get('accession', '')} | {meta.get('type', '')} | {meta.get('name', '')} | {', '.join(spans[:3]) or '—'}")
    rows = rows[:max(1, min(int(max_results), 50))]
    if not rows:
        return f"InterPro lists no domain for {acc}."
    return f"InterPro, {acc}: {len(rows)} entries (residue positions as InterPro gives them):\n" + "\n".join(rows)


def clinvar_variants(gene: str, max_results: int = 10) -> str:
    """Variants recorded in ClinVar for a human gene (NCBI): VCV id | variant | germline classification | review status. Gene symbol, e.g. TP53."""
    sym = (gene or "").strip().upper()
    if not re.match(r"^[A-Z0-9][A-Z0-9.\-]{1,30}$", sym):
        return "Give one human gene symbol, e.g. TP53."
    base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
    n = max(1, min(int(max_results), 20))
    try:
        found = lit._json(base + "esearch.fcgi", params={"db": "clinvar", "term": f"{sym}[gene]", "retmax": n, "retmode": "json"})
        es = found.get("esearchresult") or {}
        ids = es.get("idlist") or []
        total = es.get("count", "0")
        if not ids:
            return f"ClinVar has no variant recorded for {sym}."
        summary = lit._json(base + "esummary.fcgi", params={"db": "clinvar", "id": ",".join(ids), "retmode": "json"})
    except Exception as e:
        return _fail("ClinVar ", e)
    result = summary.get("result") or {}
    rows = []
    for uid in result.get("uids") or ids:
        v = result.get(uid) or {}
        germ = v.get("germline_classification") or {}
        rows.append(f"{v.get('accession', uid)} | {str(v.get('title', ''))[:90]} | {germ.get('description') or 'not classified'} | "
                    f"{germ.get('review_status') or '—'}")
    return f"ClinVar: {total} variants are recorded for {sym}; the first {len(rows)}:\n" + "\n".join(rows)


def jaspar_matrices(tf: str, max_results: int = 10) -> str:
    """Transcription-factor binding profiles (JASPAR): matrix id | name | collection | base id. Give a factor name, e.g. TP53 or CTCF."""
    name = (tf or "").strip()
    if not name or len(name) > 40 or not re.match(r"^[A-Za-z0-9_.\-]+$", name):
        return "Give one transcription factor name, e.g. TP53 or CTCF."
    try:
        data = lit._json("https://jaspar.elixir.no/api/v1/matrix/", params={"name": name, "format": "json",
                                                                         "page_size": max(1, min(int(max_results), 50))})
    except Exception as e:
        return _fail("JASPAR ", e)
    rows = [f"{m.get('matrix_id', '')} | {m.get('name', '')} | {m.get('collection', '')} | {m.get('base_id', '')}"
            for m in (data.get("results") or [])]
    if not rows:
        return f"JASPAR has no binding profile named {name}."
    return f"JASPAR binding profiles named {name} ({data.get('count', len(rows))} in all):\n" + "\n".join(rows)


def lens_patent_search(query: str, max_results: int = 10) -> str:
    """Patents from Lens.org for search words (e.g. 'tLNP mRNA delivery'): lens id | number | date | title | applicant. Needs the user's Lens.org token (Settings → Connections)."""
    from biomni_ui.papers import patents

    return patents.lens_search(query, max_results)


# ---- a short cache for the database tools: the same gene or accession is often looked up again in the same work ----------------
# Only successful answers are kept (a failure is tried again next time), for 30 minutes, at most 500 entries. The connector switch
# (guard below) still runs on every call, so a switched-off database is never answered from the cache.
import functools as _functools
import time as _time

CACHE_SECONDS = 1800
CACHE_MAX = 500
_cache_store: dict[tuple, tuple[float, str]] = {}


def _cached(fn):
    @_functools.wraps(fn)
    def inner(*args, **kw):
        key = (fn.__name__, args, tuple(sorted(kw.items())))
        hit = _cache_store.get(key)
        if hit and _time.time() - hit[0] < CACHE_SECONDS:
            return hit[1]
        out = fn(*args, **kw)
        if isinstance(out, str) and " failed:" not in out[:200] and "not found" not in out[:200].lower():
            if len(_cache_store) >= CACHE_MAX:
                _cache_store.pop(next(iter(_cache_store)))
            _cache_store[key] = (_time.time(), out)
        return out
    return inner


from biomni_ui.skills import plugins as _plugins  # the cached tools are marked in plugins/<id>/plugin.json
_CACHED_TOOLS = _plugins.cached_names()
for _name in _CACHED_TOOLS:
    globals()[_name] = _cached(globals()[_name])


def clear_cache() -> int:
    """Forget every cached answer (for tests and for a user who wants fresh data now). Returns how many were kept."""
    n = len(_cache_store)
    _cache_store.clear()
    return n


from biomni_ui.store import connectors as _connectors  # noqa: E402
_connectors.guard(globals())  # the switch of each database connector is checked on every call
