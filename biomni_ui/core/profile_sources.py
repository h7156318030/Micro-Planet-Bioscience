"""Where the profile can be filled from besides a CV. Each gives a proposal shaped like a CV's, which the page shows and only saves when the user
presses Save: the person's public ORCID record (the iD is typed by the user), a web page the user gives, and a web search by name and
institution (its results are clues to check, because another person may share the name)."""

from __future__ import annotations

import re
from typing import Any

import httpx

ORCID_ID = re.compile(r"^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$")
ORCID_API = "https://pub.orcid.org/v3.0"
MOST_WORKS = 300


def clean_orcid(value: str) -> str:
    """The bare iD from what the user typed (the iD, or its full link). ValueError when it does not look like an ORCID iD."""
    s = (value or "").strip().rstrip("/")
    if "/" in s:
        s = s.rsplit("/", 1)[-1]
    s = s.upper()
    if not ORCID_ID.match(s):
        raise ValueError("An ORCID iD looks like 0000-0002-1825-0097.")
    return s


def clean_url(value: str) -> str:
    """A web address the user gave, for http or https only."""
    s = (value or "").strip()
    if not re.match(r"^https?://[^\s/]+", s, re.IGNORECASE):
        raise ValueError("Give a web address that starts with http:// or https://.")
    return s


def _text(d: Any, *path: str) -> str:
    cur = d
    for key in path:
        if not isinstance(cur, dict):
            return ""
        cur = cur.get(key)
    return str(cur).strip() if isinstance(cur, (str, int)) else ""


def parse_orcid(person: dict[str, Any], employments: dict[str, Any], works: dict[str, Any], orcid: str) -> dict[str, Any]:
    """The profile fields from the three public ORCID records. Pure: the records are fetched elsewhere, so this can be tested without network."""
    given = _text(person, "name", "given-names", "value")
    family = _text(person, "name", "family-name", "value")
    name = _text(person, "name", "credit-name", "value") or " ".join(x for x in (given, family) if x)

    position = institution = ""
    for group in employments.get("affiliation-group") or []:
        for summary in group.get("summaries") or []:
            job = summary.get("employment-summary") or {}
            if not job.get("end-date"):  # no end date: the current job
                institution = _text(job, "organization", "name")
                position = _text(job, "role-title")
                break
        if institution:
            break

    website = ""
    for link in (person.get("researcher-urls") or {}).get("researcher-url") or []:
        website = _text(link, "url", "value")
        if website:
            break

    publications: list[str] = []
    seen: set[str] = set()
    for group in works.get("group") or []:
        for work in (group.get("work-summary") or [])[:1]:  # one work per group: the others are the same work from other sources
            title = _text(work, "title", "title", "value")
            if not title or title.lower() in seen:
                continue
            seen.add(title.lower())
            year = _text(work, "publication-date", "year", "value")
            journal = _text(work, "journal-title", "value")
            doi = ""
            for ext in (work.get("external-ids") or {}).get("external-id") or []:
                if str(ext.get("external-id-type", "")).lower() == "doi":
                    doi = str(ext.get("external-id-value") or "").strip()
                    break
            line = title + (f". {journal}" if journal else "") + (f", {year}" if year else "") + "." + (f" doi:{doi}" if doi else "")
            publications.append(line[:600])
            if len(publications) >= MOST_WORKS:
                break

    return {
        "name": name[:120], "first_name": given[:80], "last_name": family[:80],
        "position": position[:80], "institution": institution[:120], "languages": "",
        "scholar": "", "orcid": orcid, "website": website[:200],
        "interests": [], "projects": [], "skills": [], "background": [], "publications": publications,
        "source": "orcid",
    }


def fetch_orcid(orcid: str) -> dict[str, Any]:
    """Reads the public person, employment and work records of an ORCID iD. The request carries only the iD."""
    headers = {"Accept": "application/json", "User-Agent": "biomni-profile"}

    def get(part: str) -> dict[str, Any]:
        r = httpx.get(f"{ORCID_API}/{orcid}/{part}", headers=headers, timeout=httpx.Timeout(20, connect=10), follow_redirects=True)
        if r.status_code == 404:
            raise ValueError("ORCID has no public record with this iD.")
        r.raise_for_status()
        return r.json()

    return parse_orcid(get("person"), get("employments"), get("works"), orcid)


def search_text(name: str, institution: str, rows: list[dict[str, str]]) -> str:
    """The web search results about a person as text for the extraction: title, site, link and summary of each. The text says it may be
    someone else with the same name."""
    head = f"Web search results about {name}" + (f" ({institution})" if institution else "") + ". They may describe another person with the same name."
    lines = [head]
    for r in rows:
        lines.append(f"- {r.get('title', '')} ({r.get('site', '')}) {r.get('url', '')}\n  {r.get('snippet', '')}")
    return "\n".join(lines)


def _match_institution(inst_query: str, text: str) -> bool:
    if not inst_query:
        return True
    toks = [t for t in re.split(r"[\s,.;:/()]+", inst_query.lower()) if len(t) >= 2]
    low = (text or "").lower()
    return any(t in low for t in toks)


def _search_openalex(name: str, institution: str) -> dict[str, Any]:
    """Query OpenAlex Authors + recent works (zero-key public API)."""
    out: dict[str, Any] = {"publications": [], "interests": [], "sources": []}
    with httpx.Client(timeout=httpx.Timeout(12, connect=6), follow_redirects=True, headers={"User-Agent": "Micro-Planet-Bioscience/0.2"}) as client:
        r = client.get("https://api.openalex.org/authors", params={"search": name, "per-page": 5})
        if r.status_code != 200:
            return out
        results = r.json().get("results") or []
        best = None
        for cand in results:
            insts = " ".join(str(i.get("display_name") or "") for i in (cand.get("last_known_institutions") or []))
            if _match_institution(institution, insts):
                best = cand
                break
        if best is None and results and not institution:
            best = results[0]
        if best is None:
            return out
        out["sources"].append("openalex")
        out["name"] = str(best.get("display_name") or "").strip()[:120]
        raw_orcid = str(best.get("orcid") or "").strip()
        if raw_orcid:
            out["orcid"] = raw_orcid.rstrip("/").rsplit("/", 1)[-1].upper()
        inst_list = best.get("last_known_institutions") or []
        if inst_list:
            out["institution"] = str(inst_list[0].get("display_name") or "").strip()[:120]
        topics = [str(t.get("display_name") or "").strip() for t in (best.get("topics") or [])[:8] if t.get("display_name")]
        out["interests"] = list(dict.fromkeys(topics))
        aid = str(best.get("id") or "").rstrip("/").rsplit("/", 1)[-1]
        if aid.startswith("A"):
            rw = client.get("https://api.openalex.org/works", params={"filter": f"author.id:{aid}", "sort": "publication_year:desc", "per-page": 20})
            if rw.status_code == 200:
                pubs: list[str] = []
                for w in rw.json().get("results") or []:
                    title = str(w.get("title") or "").strip()
                    if not title:
                        continue
                    year = str(w.get("publication_year") or "").strip()
                    journal = str(((w.get("primary_location") or {}).get("source") or {}).get("display_name") or "").strip()
                    doi = str(w.get("doi") or "").replace("https://doi.org/", "").strip()
                    line = title + (f". {journal}" if journal else "") + (f", {year}" if year else "") + "." + (f" doi:{doi}" if doi else "")
                    pubs.append(line[:600])
                out["publications"] = pubs
    return out


def _search_orcid_expanded(name: str, institution: str) -> dict[str, Any]:
    """Query ORCID public expanded-search API (zero-key)."""
    q_parts = [f'"{name}"']
    if institution:
        q_parts.append(f'affiliation-org-name:"{institution}"')
    out: dict[str, Any] = {"sources": []}
    with httpx.Client(timeout=httpx.Timeout(12, connect=6), follow_redirects=True, headers={"Accept": "application/json", "User-Agent": "Micro-Planet-Bioscience/0.2"}) as client:
        r = client.get(f"{ORCID_API}/expanded-search/", params={"q": " AND ".join(q_parts), "rows": 3})
        if r.status_code != 200:
            return out
        hits = r.json().get("expanded-result") or []
        if not hits:
            return out
        h = hits[0]
        oid = str(h.get("orcid-id") or "").strip().upper()
        if not oid:
            return out
        out["sources"].append("orcid")
        out["orcid"] = oid
        given = str(h.get("given-names") or "").strip()[:80]
        family = str(h.get("family-names") or "").strip()[:80]
        if given or family:
            out["first_name"] = given
            out["last_name"] = family
            out["name"] = " ".join(x for x in (given, family) if x)[:120]
        insts = h.get("institution-name") or []
        if isinstance(insts, list) and insts:
            out["institution"] = str(insts[0]).strip()[:120]
    return out


def _search_pubmed_author(name: str, institution: str) -> dict[str, Any]:
    """Query NCBI PubMed E-utilities for recent publications by author (zero-key)."""
    out: dict[str, Any] = {"publications": [], "sources": []}
    term = f'"{name}"[Author]' + (f' AND "{institution}"[Affiliation]' if institution else "")
    with httpx.Client(timeout=httpx.Timeout(12, connect=6), follow_redirects=True) as client:
        rs = client.get("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi", params={"db": "pubmed", "term": term, "retmode": "json", "retmax": 12, "sort": "pub_date"})
        if rs.status_code != 200:
            return out
        ids = ((rs.json().get("esearchresult") or {}).get("idlist")) or []
        if not ids:
            return out
        rd = client.get("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi", params={"db": "pubmed", "id": ",".join(ids), "retmode": "json"})
        if rd.status_code != 200:
            return out
        result = rd.json().get("result") or {}
        pubs: list[str] = []
        for pmid in ids:
            rec = result.get(str(pmid)) or {}
            title = str(rec.get("title") or "").strip().rstrip(".")
            if not title:
                continue
            journal = str(rec.get("source") or "").strip()
            pubdate = str(rec.get("pubdate") or "").strip()
            year = pubdate[:4] if len(pubdate) >= 4 and pubdate[:4].isdigit() else ""
            pubs.append((title + (f". {journal}" if journal else "") + (f", {year}" if year else "") + f". PMID:{pmid}")[:600])
        if pubs:
            out["sources"].append("pubmed")
            out["publications"] = pubs
    return out


def smart_search_person(name: str, institution: str = "") -> dict[str, Any]:
    """Multi-source academic smart search (OpenAlex + ORCID + PubMed). Works completely offline from any LLM."""
    from biomni_ui.core import profile as _profile

    clean_name = (name or "").strip()
    clean_inst = (institution or "").strip()
    merged: dict[str, Any] = {
        "name": clean_name[:120], "first_name": "", "last_name": "",
        "position": "", "institution": clean_inst[:120], "languages": "",
        "scholar": "", "orcid": "", "website": "",
        "interests": [], "projects": [], "skills": [], "background": [], "publications": [],
        "source": "search", "sources_used": [],
    }
    first, last = _profile._split_name(clean_name)
    merged["first_name"] = first[:80]
    merged["last_name"] = last[:80]

    for fn in (_search_openalex, _search_orcid_expanded, _search_pubmed_author):
        try:
            part = fn(clean_name, clean_inst)
        except Exception:
            continue
        for s in part.get("sources") or []:
            if s not in merged["sources_used"]:
                merged["sources_used"].append(s)
        for k in ("name", "first_name", "last_name", "position", "institution", "orcid", "website", "scholar"):
            val = str(part.get(k) or "").strip()
            if val and (not merged.get(k) or k in ("orcid", "institution")):
                merged[k] = val
        for lk in ("interests", "publications", "skills", "projects", "background"):
            existing_low = {x.lower() for x in merged[lk]}
            for item in part.get(lk) or []:
                it = str(item or "").strip()
                if it and it.lower() not in existing_low:
                    merged[lk].append(it)
                    existing_low.add(it.lower())

    merged["publications"] = merged["publications"][:100]
    return merged
