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
