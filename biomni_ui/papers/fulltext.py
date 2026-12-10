"""Open-access full text for a paper (PLAN.md P4-2): PubMed ID -> PubMed Central ID (NCBI's ID converter), then the article text.

The article text itself comes from papers.fetch_pmc_text, the same reader that saves full text into the paper library; this module only
adds the lookup from a PubMed ID, for an article the researcher has not saved. No key is needed, and the request sends the article ID and
this tool's name, nothing about the researcher.
"""

from __future__ import annotations

import re
from typing import Any

import httpx

IDCONV = "https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/"
TOOL = "biomni-desk"
TRANSPORT: httpx.BaseTransport | None = None  # tests replace the network of the ID lookup
MAX_CHARS = 200_000  # a whole article is kept up to this length


def pmcid_for(pmid: str) -> str | None:
    """The PubMed Central ID of a PubMed ID, or None when PubMed Central does not hold the article."""
    if not re.fullmatch(r"\d{1,9}", pmid or ""):
        raise ValueError("A PubMed ID is digits only.")
    with httpx.Client(timeout=30, transport=TRANSPORT, headers={"User-Agent": TOOL}) as client:
        resp = client.get(IDCONV, params={"ids": pmid, "format": "json", "tool": TOOL})
    if resp.status_code != 200:
        raise RuntimeError(f"PubMed Central lookup failed (HTTP {resp.status_code}).")
    records = resp.json().get("records") or []
    pmcid = str(records[0].get("pmcid") or "") if records else ""
    return pmcid or None


def body_text(pmcid: str) -> str:
    """The article's text (title, abstract, paragraphs and captions), from the paper library's own reader. Empty when unavailable."""
    from biomni_ui.papers import papers

    return papers.fetch_pmc_text(pmcid)[:MAX_CHARS]


def fetch(pmid: str) -> dict[str, Any]:
    """{pmid, pmcid, text, chars} for an open-access article, or {pmid, pmcid: None, text: '', chars: 0, note} when it has none here."""
    pmcid = pmcid_for(pmid)
    if pmcid is None:
        return {"pmid": pmid, "pmcid": None, "text": "", "chars": 0, "note": "No full text in PubMed Central (not open access, or not deposited)."}
    text = body_text(pmcid)
    note = "" if text else "PubMed Central holds the article, but no text could be read from it."
    return {"pmid": pmid, "pmcid": pmcid, "text": text, "chars": len(text), "note": note}
