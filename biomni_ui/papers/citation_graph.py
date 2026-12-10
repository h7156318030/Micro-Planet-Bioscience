"""P1-6: the citation graph of one paper, one hop each way: what it cites (references) and what cites it (cited by).

Data comes from OpenAlex (no key). Any node can become the centre: call graph() again with that node's id. Nothing is stored; the
researcher decides which nodes to save (POST /api/papers with the DOI or PMID).

A paper that OpenAlex does not know gives an empty graph with a clear message, not an error: new papers and preprints can lag behind.
The counts say how many references and citing papers exist in total, because only the most cited `limit` of each are listed.
"""

from __future__ import annotations

import re
from typing import Any

from biomni_ui import lit

API = lit.OPENALEX
SELECT = "id,doi,title,display_name,publication_year,cited_by_count,authorships,primary_location,referenced_works,ids"
_DOI = re.compile(r"(?:doi:?\s*|https?://(?:dx\.)?doi\.org/)?(10\.\d{4,9}/\S+)", re.IGNORECASE)
_PMID = re.compile(r"^(?:pmid:?\s*)?(\d{4,9})$", re.IGNORECASE)
_WORK = re.compile(r"(?:^|openalex\.org/)(W\d{4,})$", re.IGNORECASE)
MAX_LIMIT = 50


def _work_path(identifier: str) -> str | None:
    """The OpenAlex address of a work for an OpenAlex id, a DOI or a PMID; None when the text is none of these."""
    text = (identifier or "").strip()
    if m := _WORK.search(text):
        return "works/" + m.group(1).upper()
    if m := _DOI.search(text):
        return "works/doi:" + m.group(1).rstrip(".,;)")
    if m := _PMID.match(text):
        return "works/pmid:" + m.group(1)
    return None


def _short_id(openalex_id: str) -> str:
    return (openalex_id or "").rstrip("/").split("/")[-1]


def brief(work: dict[str, Any]) -> dict[str, Any]:
    """The few fields a graph node needs."""
    names = [(a.get("author") or {}).get("display_name", "") for a in work.get("authorships") or []]
    names = [n for n in names if n]
    venue = (((work.get("primary_location") or {}).get("source")) or {}).get("display_name", "")
    doi = re.sub(r"^https?://doi\.org/", "", work.get("doi") or "")
    return {
        "id": _short_id(work.get("id", "")),
        "title": work.get("title") or work.get("display_name") or "",
        "year": work.get("publication_year") or "",
        "doi": doi,
        "pmid": _short_id((work.get("ids") or {}).get("pmid", "")),
        "cited_by": int(work.get("cited_by_count") or 0),
        "authors": ", ".join(names[:3]) + (" et al." if len(names) > 3 else ""),
        "venue": venue,
    }


def _get(path: str, **params: Any) -> dict[str, Any]:
    return lit._get(API + path, params=params, headers={"Accept": "application/json"}).json()


def fetch_work(identifier: str) -> dict[str, Any] | None:
    """The OpenAlex record, or None when OpenAlex does not have the paper. ValueError when the text is not an identifier."""
    path = _work_path(identifier)
    if path is None:
        raise ValueError("Give a DOI, a PMID or an OpenAlex work id (W...).")
    try:
        return _get(path, select=SELECT)
    except lit.requests.HTTPError as e:
        if e.response is not None and e.response.status_code == 404:
            return None
        raise


def _works(filter_: str, limit: int) -> list[dict[str, Any]]:
    data = _get("works", filter=filter_, select=SELECT, sort="cited_by_count:desc", **{"per-page": limit})
    return data.get("results") or []


def graph(identifier: str, limit: int = 15) -> dict[str, Any]:
    """{"center", "references", "cited_by", "edges", "counts", "message"}; an edge points from the citing paper to the cited one."""
    limit = max(1, min(int(limit), MAX_LIMIT))
    center_raw = fetch_work(identifier)
    if center_raw is None:
        return {"center": None, "references": [], "cited_by": [], "edges": [], "counts": {"references": 0, "cited_by": 0},
                "message": "OpenAlex does not know this paper (a new paper or preprint may not be there yet)."}
    center = brief(center_raw)
    ref_ids = [_short_id(r) for r in center_raw.get("referenced_works") or []]
    # The most cited first: they matter most for the field. The counts below say how many there are in all.
    references = [brief(w) for w in _works("openalex_id:" + "|".join(ref_ids[:100]), limit)] if ref_ids else []
    cited_by = [brief(w) for w in _works(f"cites:{center['id']}", limit)] if center["cited_by"] else []
    edges = [{"from": center["id"], "to": r["id"]} for r in references] + [{"from": c["id"], "to": center["id"]} for c in cited_by]
    for node in (center, *references, *cited_by):
        node["in_library"] = _in_library(node)
    return {"center": center, "references": references, "cited_by": cited_by, "edges": edges,
            "counts": {"references": len(ref_ids), "cited_by": center["cited_by"]}, "message": ""}


def _in_library(node: dict[str, Any]) -> bool:
    """True when the library already holds this paper (matched on DOI, else title and year). Never fails the graph."""
    try:
        from biomni_ui.papers import papers

        return papers.find_duplicate(node.get("doi", ""), node.get("title", ""), str(node.get("year", ""))) is not None
    except Exception:
        return False
