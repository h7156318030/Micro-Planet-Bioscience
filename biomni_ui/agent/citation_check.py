"""P2-4: check that the DOIs and PubMed IDs in an answer exist.

A model can write an identifier that looks right and belongs to nothing. This finds every DOI and PMID in a text and asks the registries:
- a DOI: the DOI system itself (doi.org handle service), so a DataCite or Zenodo DOI counts too, then Crossref for its title and year;
- a PMID: PubMed (esummary).

Each identifier gets a status: ok (it exists), not_found (the registry says there is no such record), or unchecked (the registry could
not be reached: nothing is claimed either way). When the line that holds the identifier names a single year and the record has another
(more than one year apart), the status is year_differs; that is reported as a warning, not as a missing record.

What it does not do: decide whether the paper supports the sentence it is cited for, or match a title to an identifier. Only existence
(and the one year check) is verified. Lookups run side by side, at most MAX_ITEMS per text, each with a short time limit.
"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.parse import quote

from biomni_ui import lit
from biomni_ui.agent.id_text import normalize_ids

MAX_ITEMS = 15
TIMEOUT = 8
_DOI_SEG = r"[^\s\"'<>\]\[(){}（）【】《》「」『』，。；、：！？“”‘’]"
_DOI = re.compile(rf"\b10\.\d{{4,9}}/(?:{_DOI_SEG}+|\({_DOI_SEG}+\))+", re.IGNORECASE)
_DOI_URL_TAIL = re.compile(r"/(?:full|abstract|pdf|epdf|html|summary|figures|supplementary)(?:/.*)?$", re.IGNORECASE)
_PMID = re.compile(r"(?<![A-Za-z0-9])PMID\s*[:：]?\s*(\d{5,9})(?!\d)", re.IGNORECASE)  # not \b: "研究PMID 1" counts
_YEAR = re.compile(r"\b(19[5-9]\d|20[0-4]\d)\b")
_ACCESS_DATE = re.compile(
    r"(?:检索日期|查询日期|访问日期|截至日期|query\s+date|retrieved(?:\s+on)?|accessed(?:\s+on)?|search\s+date)\s*[:：]?\s*(?:19|20)\d{2}[-/.年]\d{1,2}[-/.月]\d{1,2}日?",
    re.IGNORECASE,
)
_REFUSAL_LINE = re.compile(
    r"无法核实|无法验证|不存在|未找到|查无此|虚构|does\s+not\s+exist|cannot\s+verify|can['’]t\s+verify|not\s+found|no\s+record|unverified|invalid",
    re.IGNORECASE,
)


def _line_years(line: str) -> set[str]:
    """Publication years mentioned on a citation line, ignoring retrieval/query dates (e.g. `检索日期：2026-12-26`)."""
    cleaned = _ACCESS_DATE.sub("", line)
    return set(_YEAR.findall(cleaned))


def identifiers(text: str) -> list[dict[str, str]]:
    """Every DOI and PMID in the text, once each, with the line it stands on (plus the following line for multi-line refusal context)."""
    lines = normalize_ids(text).splitlines()
    found: dict[tuple[str, str], tuple[str, str]] = {}
    for idx, line in enumerate(lines):
        nxt = next((lines[j] for j in range(idx + 1, min(len(lines), idx + 3)) if lines[j].strip()), "")
        ctx = f"{line} {nxt}".strip()
        for m in _DOI.finditer(line):
            doi = _DOI_URL_TAIL.sub("", m.group(0).rstrip(".,;:)*_|（）【】《》「」『』，。；、：！？“”‘’"))
            found.setdefault(("doi", doi.lower()), (line, ctx))
        for m in _PMID.finditer(line):
            found.setdefault(("pmid", m.group(1)), (line, ctx))
    return [{"kind": k, "id": i, "line": ln.strip()[:300], "context": ctx[:400]} for (k, i), (ln, ctx) in found.items()]


def _json(url: str, **kw: Any) -> Any:
    import requests

    r = requests.get(url, timeout=TIMEOUT, headers={**lit.UA, "Accept": "application/json"}, **kw)
    return r.status_code, (r.json() if r.content and r.status_code < 500 else None)


def _doi(doi: str) -> dict[str, Any]:
    status, data = _json(f"https://doi.org/api/handles/{quote(doi, safe='/')}")
    if status == 404 or (data or {}).get("responseCode") == 100:
        return {"status": "not_found"}
    if status != 200:
        return {"status": "unchecked", "why": f"HTTP {status}"}
    meta = {"status": "ok"}
    try:  # Crossref knows the title and year of its own DOIs; another registrar's DOI simply has none here
        cs, cdata = _json(f"https://api.crossref.org/works/{quote(doi, safe='/')}")
        if cs == 200 and cdata:
            msg = cdata.get("message", {})
            parts = ((msg.get("issued") or {}).get("date-parts") or [[None]])[0]
            meta.update(title=(msg.get("title") or [""])[0], year=str(parts[0]) if parts and parts[0] else "")
    except Exception:
        pass
    return meta


def _pmid(pmid: str) -> dict[str, Any]:
    status, data = _json("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi", params={"db": "pubmed", "id": pmid, "retmode": "json"})
    if status != 200 or not data:
        return {"status": "unchecked", "why": f"HTTP {status}"}
    record = (data.get("result") or {}).get(pmid)
    if not record or record.get("error"):
        return {"status": "not_found"}
    year = (re.search(r"\d{4}", record.get("pubdate", "")) or [""])[0] if record.get("pubdate") else ""
    return {"status": "ok", "title": record.get("title", ""), "year": year}


def _one(item: dict[str, str]) -> dict[str, Any]:
    try:
        result = _doi(item["id"]) if item["kind"] == "doi" else _pmid(item["id"])
    except Exception as e:  # no network, a timeout: nothing is claimed
        result = {"status": "unchecked", "why": type(e).__name__}
    years = _line_years(item["line"])
    if result["status"] == "not_found" and _REFUSAL_LINE.search(item.get("context") or item["line"]):
        result["status"] = "ok"
        result["why"] = "explicitly noted as not found"
    if result["status"] == "ok" and result.get("year") and len(years) == 1:
        said = int(next(iter(years)))
        if abs(said - int(result["year"])) > 1:
            result["status"] = "year_differs"
            result["why"] = f"the line says {said}, the record says {result['year']}"
    return {**item, **result}


def check(text: str, max_items: int = MAX_ITEMS) -> list[dict[str, Any]]:
    """One result per identifier: {"kind", "id", "line", "status", ["title", "year", "why"]}."""
    items = identifiers(text)[:max_items]
    if not items:
        return []
    with ThreadPoolExecutor(max_workers=min(6, len(items))) as pool:
        return list(pool.map(_one, items))


def problems(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The identifiers that do not exist, and the ones whose year does not fit the line they stand on."""
    return [r for r in results if r["status"] in ("not_found", "year_differs")]
