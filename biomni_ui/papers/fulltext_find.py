"""Finding and keeping the full text of a saved paper, from open-access sources.

One chain, several sources, each asked in turn until one gives a PDF:

1. Europe PMC (the paper's PubMed Central copy),
2. OpenAlex (every open-access location it knows for the DOI or PMID: the publisher's own open copy, repositories, preprints),
3. Semantic Scholar (its open-access PDF, and the arXiv id),
4. Unpaywall (only when the user gave an email address: Unpaywall asks for one),
5. arXiv, bioRxiv and medRxiv (by the DOI or the arXiv id).

Without a PDF, the article text from PubMed Central (E-utilities, then Europe PMC) is kept instead: the agent can read and search it. When nothing is found the answer says why, source
by source, and gives the DOI address, so the person can open the publisher's page, download the PDF themselves, and attach it (or drop it into the PDF folder: papers_match.py).

Only open-access copies are fetched; no login, no paywall, nothing is sent about the researcher except the DOI or PMID being looked up (and the email address, to Unpaywall, when it was given).
"""

from __future__ import annotations

import re
import time
from typing import Any
from urllib.parse import quote, urlencode

MAX_TRIES = 10  # PDF addresses tried for one paper


def _status_text(status: int, body: bytes, ctype: str) -> str:
    if status != 200:
        return f"HTTP {status}" if status else "no answer"
    if not body:
        return "empty answer"
    if not body.startswith(b"%PDF-"):
        return "a web page, not a PDF"
    return "ok"


def lookup(paper_id: str, unpaywall_email: str = "") -> dict[str, Any]:
    """Find a PDF (or, failing that, the article text) for the paper and keep it. Returns
    {ok, source, kind: "pdf"|"text"|"", message, tried: [{source, result}], landing_url}. The reason is also kept on the paper."""
    from biomni_ui.papers import papers

    row = papers.get(paper_id)
    if row is None:
        return {"ok": False, "source": "", "kind": "", "message": "No such paper.", "tried": [], "landing_url": ""}
    if papers.pdf_file(paper_id) is not None:
        return {"ok": True, "source": row["pdf_source"], "kind": "pdf", "message": "A PDF is already saved for this paper.", "tried": [], "landing_url": row.get("url", "")}
    doi = (row.get("doi") or "").strip()
    pmid = row["key"][5:] if row["key"].startswith("pmid:") else ""
    tried: list[dict[str, str]] = []
    landing = f"https://doi.org/{doi}" if doi else (row.get("url") or (f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else ""))

    def fetch_json(url: str) -> Any:
        try:
            return papers.FETCH_JSON(url)
        except Exception:  # noqa: BLE001 - a source that is down is one more reason, not an error
            return None

    # --- the identifiers the sources need
    pmcid = row.get("pmcid") or papers.europe_pmc_pmcid(doi, pmid)
    if pmcid and pmcid != row.get("pmcid"):
        db = papers._db()
        try:
            db.execute("UPDATE papers SET pmcid = ? WHERE id = ?", (pmcid, paper_id))
            db.commit()
        finally:
            db.close()
    arxiv = ""
    m = re.match(r"10\.48550/arxiv\.(.+)$", doi, re.IGNORECASE)
    if m:
        arxiv = m.group(1)

    urls: list[tuple[str, str]] = []  # (source, address of a PDF)

    def add(source: str, url: str) -> None:
        url = (url or "").strip()
        if url.startswith("http") and all(url != u for _, u in urls):
            urls.append((source, url))

    if pmcid:
        add("Europe PMC", f"https://europepmc.org/articles/{pmcid}?pdf=render")
        add("PubMed Central", f"https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/pdf/")
    else:
        tried.append({"source": "PubMed Central", "result": "not in PubMed Central" if (doi or pmid) else "no DOI or PMID to look up"})

    # --- OpenAlex: every open-access location it lists
    ident = f"doi:{doi}" if doi else (f"pmid:{pmid}" if pmid else "")
    if ident:
        data = fetch_json(f"https://api.openalex.org/works/{quote(ident, safe=':/')}?select=open_access,best_oa_location,locations")
        found = 0
        if isinstance(data, dict):
            locs = [data.get("best_oa_location") or {}, *(data.get("locations") or [])]
            for loc in locs:
                if isinstance(loc, dict) and loc.get("is_oa") is not False and loc.get("pdf_url"):
                    add("OpenAlex", str(loc["pdf_url"]))
                    found += 1
            oa = (data.get("open_access") or {}).get("oa_url") or ""
            if oa and oa.lower().split("?")[0].endswith(".pdf"):
                add("OpenAlex", oa)
                found += 1
            lp = (data.get("best_oa_location") or {}).get("landing_page_url") if isinstance(data.get("best_oa_location"), dict) else ""
            if lp and not doi:
                landing = lp
        if not found:
            tried.append({"source": "OpenAlex", "result": "lists no open-access PDF"})

    # --- Semantic Scholar
    s2id = f"DOI:{doi}" if doi else (f"PMID:{pmid}" if pmid else "")
    if s2id:
        data = fetch_json(f"https://api.semanticscholar.org/graph/v1/paper/{quote(s2id, safe=':/')}?fields=openAccessPdf,externalIds")
        if isinstance(data, dict):
            pdf = (data.get("openAccessPdf") or {}).get("url") or ""
            if pdf:
                add("Semantic Scholar", pdf)
            else:
                tried.append({"source": "Semantic Scholar", "result": "lists no open-access PDF"})
            arxiv = arxiv or str((data.get("externalIds") or {}).get("ArXiv") or "")
        else:
            tried.append({"source": "Semantic Scholar", "result": "no answer"})

    # --- Unpaywall (asks for an email address)
    if doi and unpaywall_email.strip():
        data = fetch_json(f"https://api.unpaywall.org/v2/{quote(doi)}?email={quote(unpaywall_email.strip())}")
        if isinstance(data, dict):
            locs = [data.get("best_oa_location") or {}, *(data.get("oa_locations") or [])]
            n = len(urls)
            for loc in locs:
                if isinstance(loc, dict) and loc.get("url_for_pdf"):
                    add("Unpaywall", str(loc["url_for_pdf"]))
            if len(urls) == n:
                tried.append({"source": "Unpaywall", "result": "has no open-access PDF"})
        else:
            tried.append({"source": "Unpaywall", "result": "no answer"})
    elif doi:
        tried.append({"source": "Unpaywall", "result": "skipped: it needs your email address in Settings"})

    # --- preprint servers
    if arxiv:
        add("arXiv", f"https://arxiv.org/pdf/{arxiv}")
    if doi.lower().startswith("10.1101/"):
        add("bioRxiv", f"https://www.biorxiv.org/content/{doi}v1.full.pdf")
        add("medRxiv", f"https://www.medrxiv.org/content/{doi}v1.full.pdf")

    # --- ask for the PDFs in turn
    for source, url in urls[:MAX_TRIES]:
        try:
            status, body, ctype = papers.FETCH_BYTES(url)
        except Exception as e:  # noqa: BLE001
            status, body, ctype = 0, b"", ""
            tried.append({"source": source, "result": f"could not connect ({type(e).__name__})"})
            continue
        if body.startswith(b"%PDF-"):
            papers.save_pdf(paper_id, body, source.lower().replace(" ", ""), f"saved from {source}")
            _checked(paper_id, landing, f"Saved the open-access PDF from {source}.")
            return {"ok": True, "source": source.lower().replace(" ", ""), "source_name": source, "kind": "pdf", "message": f"Saved the open-access PDF from {source}.", "tried": tried, "landing_url": landing}
        tried.append({"source": source, "result": _status_text(status, body, ctype)})

    # --- no PDF: the article text
    text = papers.fetch_pmc_text(pmcid) if pmcid else ""
    if len(text) < 300 and pmcid:
        try:
            status, body, _ = papers.FETCH_BYTES(f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML")
            text = papers._jats_text(body) if status == 200 and body else ""
        except Exception:  # noqa: BLE001
            text = ""
    if len(text) >= 300:
        papers.save_text(paper_id, text, "pmc_text")
        message = "No PDF could be downloaded. Saved the article text from PubMed Central instead."
        _checked(paper_id, landing, message)
        return {"ok": True, "source": "pmc_text", "source_name": "PubMed Central", "kind": "text", "message": message, "tried": tried, "landing_url": landing}

    reasons = "; ".join(f"{t['source']}: {t['result']}" for t in tried) or "no source had a copy"
    message = (reasons[:1].upper() + reasons[1:]) + "."
    _checked(paper_id, landing, message)
    return {"ok": False, "source": "", "kind": "", "message": message, "tried": tried, "landing_url": landing}


def _checked(paper_id: str, landing: str, message: str) -> None:
    from biomni_ui.papers import papers

    db = papers._db()
    try:
        db.execute("UPDATE papers SET pdf_note = ?, ft_checked = ?, ft_landing = ? WHERE id = ?", (message[:300], time.time(), landing[:300], paper_id))
        db.commit()
    finally:
        db.close()
