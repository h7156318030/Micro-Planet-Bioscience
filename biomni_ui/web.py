"""Web search and page reading for the agent. The search is Exa's hosted search (anonymous: no API key, no account). When Exa cannot answer,
the search says so; no other engine stands in. Pages are read with plain fetching (read_webpage, read_pdf).
Results are printed in a fixed layout (number, title, site, link, snippet) so the answer can cite them.
"""

from __future__ import annotations

import re
import time
from typing import Any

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


UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
      "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"}
TIMEOUT = 14
HTML_WALL_SECONDS = 14
MAX_HTML_BYTES = 4 * 1024 * 1024
_CACHE: dict[str, tuple[float, Any]] = {}
CACHE_SECONDS = 15 * 60
_PAYWALL_HOSTS = ("nejm.org", "thelancet.com", "jamanetwork.com", "ascopubs.org", "nature.com", "sciencedirect.com")


class _BufferedResponse:
    """Lightweight response wrapper carrying streamed bytes bounded by wall-clock & byte limits."""

    def __init__(self, status_code: int, headers: Any, content: bytes, url: str) -> None:
        self.status_code = status_code
        self.headers = headers
        self.content = content
        self.url = url

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            import httpx

            raise httpx.HTTPStatusError(
                f"Client/server error '{self.status_code}' for url '{self.url}'",
                request=httpx.Request("GET", self.url),
                response=httpx.Response(self.status_code, headers=self.headers, request=httpx.Request("GET", self.url)),
            )


def _fetch(url: str) -> Any:
    hit = _CACHE.get(url)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    deadline = time.monotonic() + HTML_WALL_SECONDS
    r = requests.get(url, headers=UA, timeout=(8, 10), stream=True)
    try:
        r.raise_for_status()
        if hasattr(r, "iter_content"):
            chunks: list[bytes] = []
            total = 0
            for chunk in r.iter_content(64 * 1024):
                if time.monotonic() > deadline:
                    raise TimeoutError(f"Page fetch exceeded {HTML_WALL_SECONDS}s wall-clock limit")
                if not chunk:
                    continue
                total += len(chunk)
                if total > MAX_HTML_BYTES:
                    chunks.append(chunk[: max(0, MAX_HTML_BYTES - (total - len(chunk)))])
                    break
                chunks.append(chunk)
            resp: Any = _BufferedResponse(getattr(r, "status_code", 200), r.headers, b"".join(chunks), str(getattr(r, "url", url)))
        else:
            resp = r
    finally:
        if hasattr(r, "close"):
            try:
                r.close()
            except Exception:
                pass
    if len(_CACHE) > 100:
        _CACHE.clear()
    _CACHE[url] = (time.time(), resp)
    return resp



def search_rows(query: str, max_results: int = 8) -> tuple[list[dict[str, str]], list[str], list[str]]:
    """The results of one search through Exa: (rows, the engines used, errors). Exa searches every language. When Exa is unreachable or
    refuses, there are no rows and the error says why."""
    try:
        return exa_search(query, max_results), ["exa"], []
    except Exception as e:  # unreachable, refused or rate-limited: reported, never replaced by another engine
        return [], [], [f"exa: {type(e).__name__}"]


def format_results(query: str, rows: list[dict[str, str]], used: list[str], errors: list[str], number=None) -> str:
    """The numbered text view of search results (title, site, link, snippet). With `number` (url, title -> int) every result carries the task-wide source number [@N]."""
    if not rows:
        return f"Web search returned no results (possibly rate-limited). Query: {query}" + (f"; errors: {', '.join(errors)}" if errors else "")
    lines = [f"Web search: {query} ({'+'.join(used)}, {len(rows)} results in all; summaries are not page text, so use read_webpage on a link for details)"]
    for i, r in enumerate(rows, 1):
        tag = f"[@{number(r['url'], r['title'])}]" if number else f"[{i}]"
        lines.append(f"{tag} {r['title']} | {r['site']}\n    {r['url']}\n    {r['snippet'][:240]}")
    return "\n".join(lines)

def web_search(query: str, max_results: int = 8) -> str:
    """Search the web through Exa. Returns numbered results: title, site, link and snippet. Follow up with read_webpage on a link."""
    rows, used, errors = search_rows(query, max_results)
    if errors and not rows:
        return f"Web search is unavailable right now ({'; '.join(errors)}). Say so to the researcher; do not answer the search from memory."
    return format_results(query, rows, used, errors)



EXA_MCP_URL = "https://mcp.exa.ai/mcp"
_MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


def _mcp_result(response: Any) -> dict[str, Any]:
    """The JSON-RPC result of a Streamable HTTP reply (plain JSON or one server-sent event)."""
    import json

    if "text/event-stream" in response.headers.get("content-type", ""):
        # The body is UTF-8 whatever the headers say (requests would read it as Latin-1 without a charset). Split on \n only:
        # str.splitlines would also cut a JSON string at a raw U+2028 character.
        body = response.content.decode("utf-8")
        found = [json.loads(line[5:]) for line in body.split("\n") if line.startswith("data:") and line[5:].strip()]
    else:
        found = [json.loads(response.content.decode("utf-8"))]
    for msg in found:
        if "error" in msg:
            raise RuntimeError(f"search service error: {str(msg['error'])[:200]}")
        if "result" in msg:
            return msg["result"]
    raise RuntimeError("search service sent no result")


def exa_search(query: str, max_results: int = 8) -> list[dict[str, str]]:
    """Web search through Exa's hosted MCP endpoint, anonymous (no key, no account). Returns rows {title, site, url, snippet}."""
    from urllib.parse import urlparse

    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "biomni-lite", "version": "0.1"}}}
    r = requests.post(EXA_MCP_URL, headers=_MCP_HEADERS, json=init, timeout=TIMEOUT)
    r.raise_for_status()
    headers = dict(_MCP_HEADERS)
    if r.headers.get("mcp-session-id"):
        headers["Mcp-Session-Id"] = r.headers["mcp-session-id"]
    requests.post(EXA_MCP_URL, headers=headers, json={"jsonrpc": "2.0", "method": "notifications/initialized"}, timeout=TIMEOUT)
    call = {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": "web_search_exa", "arguments": {"query": query, "numResults": max(1, min(max_results, 10))}}}
    result = _mcp_result(requests.post(EXA_MCP_URL, headers=headers, json=call, timeout=TIMEOUT))
    if result.get("isError"):
        raise RuntimeError("search service reported an error")
    text = "\n".join(part.get("text", "") for part in result.get("content", []) if part.get("type") == "text")
    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    # Each result starts with "Title:", "URL:", "Published:", "Author:" lines; its text follows "Highlights:" or "Text:".
    heads = list(re.finditer(r"(?:^|\n\n---\n\n)Title: ([^\n]*)\nURL: ([^\n]+)\nPublished: [^\n]*\nAuthor: [^\n]*", text))
    for i, h in enumerate(heads):
        url = h.group(2).strip()
        if not url.startswith("http") or url in seen:
            continue
        seen.add(url)
        body = text[h.end(): heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        body = re.sub(r"^\s*(Highlights|Text):\s*", "", body.strip())
        rows.append({"title": h.group(1).strip() or url, "site": urlparse(url).netloc, "url": url,
                     "snippet": " ".join(body.split())[:240]})
        if len(rows) >= max_results:
            break
    return rows


def _compact_ct_study(nct_id: str) -> str:
    """Fetch ClinicalTrials.gov v2 JSON API for an NCT ID instead of scraping the JS SPA page."""
    try:
        r = requests.get(f"https://clinicaltrials.gov/api/v2/studies/{nct_id}", headers=UA, timeout=(8, 10))
        r.raise_for_status()
        data = r.json()
    except Exception as e:
        return f"Could not read ClinicalTrials.gov API for {nct_id}: {type(e).__name__}: {e}"
    ps = (data.get("protocolSection") or {})
    ident = ps.get("identificationModule") or {}
    st = ps.get("statusModule") or {}
    des = ps.get("designModule") or {}
    out = ps.get("outcomesModule") or {}
    lines = [
        f"Title: {ident.get('briefTitle') or nct_id} ({nct_id})",
        f"Link: https://clinicaltrials.gov/study/{nct_id}",
        f"Status: {st.get('overallStatus') or '—'} | Phase: {', '.join(des.get('phases') or []) or '—'} | Enrollment: {(des.get('enrollmentInfo') or {}).get('count') or '—'}",
    ]
    prim = out.get("primaryOutcomes") or []
    if prim:
        lines.append("Primary Outcomes: " + "; ".join(f"{o.get('measure', '')} ({o.get('timeFrame', '')})" for o in prim[:4]))
    rs = data.get("resultsSection") or {}
    if rs:
        ae = rs.get("adverseEventsModule") or {}
        if ae:
            lines.append(f"Adverse Events Reported: serious={len(ae.get('seriousEvents') or [])}, other={len(ae.get('otherEvents') or [])}")
    elif data.get("hasResults") is False:
        lines.append("Results posted on ClinicalTrials.gov: No")
    return "\n".join(lines)


def read_webpage(url: str, max_chars: int = 14000) -> str:
    """Download a web page (with smart routing for PubMed, DailyMed, ClinicalTrials.gov, XML, PDF) and return clean text."""
    from bs4 import BeautifulSoup
    from urllib.parse import urljoin, urlparse

    raw_url = str(url or "").strip()
    # 1. PubMed interceptor: never hit the cookie wall; use NCBI efetch API directly.
    pm = re.match(r"^https?://(?:www\.)?pubmed\.ncbi\.nlm\.nih\.gov/(\d{5,9})/?", raw_url, re.I)
    if pm:
        from biomni_ui import lit

        return f"Title: PubMed {pm.group(1)}\nLink: https://pubmed.ncbi.nlm.nih.gov/{pm.group(1)}/\n\n" + lit.paper_abstracts([pm.group(1)])

    # 2. ClinicalTrials.gov SPA interceptor: use structured v2 API directly.
    ct = re.match(r"^https?://(?:www\.)?clinicaltrials\.gov/study/(NCT\d{8})", raw_url, re.I)
    if ct:
        return _compact_ct_study(ct.group(1).upper())

    # 2b. PMC full-text interceptor: prefer Europe PMC open-access fullTextXML to avoid PMC reCAPTCHA walls.
    pmc = re.search(r"ncbi\.nlm\.nih\.gov/(?:pmc/)?articles/(PMC\d+)", raw_url, re.I)
    if pmc:
        pmcid = pmc.group(1).upper()
        try:
            epmc_r = requests.get(
                f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML",
                headers=UA,
                timeout=(6, 10),
            )
            if epmc_r.status_code == 200:
                xml_body = epmc_r.text or ""
                if "<article" in xml_body or "<body" in xml_body:
                    clean_text = re.sub(r"<[^>]+>", " ", xml_body)
                    clean_text = re.sub(r"\s+", " ", clean_text).strip()
                    if clean_text:
                        more = len(clean_text) - max_chars
                        tail = f"\n\n…({more} more characters not shown)" if more > 0 else ""
                        return f"Title: {pmcid} (Europe PMC Open-Access Full Text)\nLink: {raw_url}\n\n{clean_text[:max_chars]}" + tail
        except Exception:
            pass

    # 3. DailyMed JS-shell rewriter: route drugInfo.cfm -> full FDA prescribing info HTML (fdaDrugXsl.cfm).
    dm = re.search(r"dailymed\.nlm\.nih\.gov/dailymed/drugInfo\.cfm\?[^#]*\bsetid=([0-9a-f-]{8,})", raw_url, re.I)
    if dm:
        raw_url = f"https://dailymed.nlm.nih.gov/dailymed/fda/fdaDrugXsl.cfm?setid={dm.group(1)}"

    if raw_url.lower().split("?")[0].endswith(".pdf"):
        out = read_pdf(raw_url, "", max_chars)
        if "accessdata.fda.gov/drugsatfda_docs/label/" in raw_url.lower() and out.startswith("Could not read the PDF:"):
            return (
                out
                + " Do NOT retry accessdata.fda.gov label PDFs — call `fda_drug_label(drug)` / `mpb.fda_label(drug)` or open the DailyMed `fdaDrugXsl.cfm?setid=...` URL returned by it."
            )
        return out
    try:
        r = _fetch(raw_url)
    except TimeoutError as e:
        return f"Could not read the web page: {e}. Switch to PubMed, PMC, ClinicalTrials.gov API, or fda_drug_label."
    except requests.RequestException as e:
        status = getattr(getattr(e, "response", None), "status_code", None)
        host = urlparse(raw_url).netloc.lower()
        if status in (401, 403) and any(h in host for h in _PAYWALL_HOSTS):
            return (
                f"Access blocked (HTTP {status}) on {host} (paywall/anti-bot). "
                "Do not retry this URL; use paper_abstracts(pmids), pubmed_search, pmc.ncbi.nlm.nih.gov, or fda_drug_label instead."
            )
        return f"Could not read the web page: {type(e).__name__}: {e}"
    ctype = (r.headers.get("content-type") or "").lower()
    if "pdf" in ctype:
        # Cache already-downloaded PDF bytes so read_pdf never downloads the same PDF twice.
        if r.content and r.content.lstrip()[:5].startswith(b"%PDF") and len(r.content) <= MAX_PDF_BYTES:
            if len(_PDF_CACHE) >= 3:
                _PDF_CACHE.pop(next(iter(_PDF_CACHE)))
            _PDF_CACHE[raw_url] = r.content
        return read_pdf(raw_url, "", max_chars)
    is_xml = "xml" in ctype
    if "html" not in ctype and "text" not in ctype and not is_xml:
        return f"This link is not a web page ({ctype}); use read_pdf or download the file instead."
    from biomni_ui.agent.refs import decode_page

    decoded = decode_page(r.content, ctype)
    if is_xml:
        soup = BeautifulSoup(decoded, "html.parser")
        title_el = soup.find("title")
        title = " ".join((title_el.get_text() if title_el else "XML Document").split())
        text = re.sub(r"\n\s*\n+", "\n\n", "\n".join(ln.strip() for ln in soup.get_text("\n").splitlines() if ln.strip()))
        more = len(text) - max_chars
        return f"Title: {title}\nLink: {raw_url}\n\n{text[:max_chars]}" + (f"\n\n…({more} more characters not shown)" if more > 0 else "")

    soup = BeautifulSoup(decoded, "html.parser")
    pdf_links = list(dict.fromkeys(urljoin(raw_url, a["href"]) for a in soup.find_all("a", href=True) if a["href"].lower().split("?")[0].endswith(".pdf")))[:5]
    for tag in soup(["script", "style", "nav", "header", "footer", "aside", "form", "noscript", "svg"]):
        tag.decompose()
    title = " ".join((soup.title.get_text() if soup.title else "").split())
    node = soup.find("article") or soup.find("main") or soup.body or soup
    text = re.sub(r"\n\s*\n+", "\n\n", "\n".join(ln.strip() for ln in node.get_text("\n").splitlines() if ln.strip()))
    more = len(text) - max_chars
    tail = (f"\n\n…({more} more characters not shown)" if more > 0 else "") + ("\n\nPDF links on the page (read them with read_pdf):\n" + "\n".join(pdf_links) if pdf_links else "")
    return f"Title: {title}\nLink: {raw_url}\n\n{text[:max_chars]}" + tail


# ---- PDFs ---------------------------------------------------------------------------------------------------------

_PDF_CACHE: dict[str, bytes] = {}
MAX_PDF_BYTES = 18 * 1024 * 1024
PDF_DOWNLOAD_SECONDS = 12
PDF_SECONDS = 12


def _download_pdf(url: str) -> bytes:
    if url in _PDF_CACHE:
        return _PDF_CACHE[url]
    deadline = time.monotonic() + PDF_DOWNLOAD_SECONDS
    r = requests.get(url, headers=UA, timeout=(8, 10), stream=True)
    r.raise_for_status()
    data, size = [], 0
    for chunk in r.iter_content(256 * 1024):
        if time.monotonic() > deadline:
            r.close()
            raise TimeoutError(f"PDF download exceeded {PDF_DOWNLOAD_SECONDS}s wall-clock limit; switch to PubMed/ClinicalTrials or another source")
        size += len(chunk)
        if size > MAX_PDF_BYTES:
            r.close()
            raise ValueError(f"The PDF is larger than {MAX_PDF_BYTES // 1048576} MB; not downloaded")
        data.append(chunk)
    blob = b"".join(data)
    if not blob.lstrip()[:5].startswith(b"%PDF"):
        raise ValueError("The download is not a PDF (the site may have blocked it, or it may need a login)")
    if len(_PDF_CACHE) >= 3:
        _PDF_CACHE.pop(next(iter(_PDF_CACHE)))
    _PDF_CACHE[url] = blob
    return blob


def _terms(query: str) -> list[str]:
    stop = {"最近", "有什么", "有没有", "什么", "情况", "进展", "公司", "报告", "详细", "图文", "分析", "近两年", "关于", "请问", "帮我", "给我"}
    found = re.findall(r"[一-鿿A-Za-z0-9.%]{2,}", query or "")
    return [t for t in dict.fromkeys(found) if t not in stop]


def pdf_pages(blob: bytes, deadline: float) -> list[str]:
    """Text of every page that could be read before `deadline` (a 500-page filing must not hold the task up)."""
    import io

    import PyPDF2

    reader = PyPDF2.PdfReader(io.BytesIO(blob))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception:
            return []
    pages = []
    for page in reader.pages:
        if time.time() > deadline:
            break
        try:
            pages.append(" ".join((page.extract_text() or "").split()))
        except Exception:
            pages.append("")
    return pages


def select_pages(pages: list[str], query: str, max_chars: int) -> list[int]:
    """Page numbers (0-based, in reading order) that best match the query words; the first pages when there is no query."""
    terms = _terms(query)
    if not terms:
        picked, used = [], 0
        for i, t in enumerate(pages):
            if used >= max_chars:
                break
            picked.append(i)
            used += len(t)
        return picked
    scored = sorted(((sum(t.lower().count(w.lower()) * (2 if len(w) > 3 else 1) for w in terms), i) for i, t in enumerate(pages)), reverse=True)
    picked, used = [], 0
    for score, i in scored:
        if score <= 0 or used >= max_chars:
            break
        picked.append(i)
        used += min(len(pages[i]), max_chars // 3)
    return sorted(picked)


def read_pdf(url: str, query: str = "", max_chars: int = 30000) -> str:
    """Download a PDF (prospectus, annual report, paper) and return the pages that best match `query`, with page numbers.

    Long filings are searched page by page for the query words (company names, 'net loss', 现金, redemption liabilities ...), so the
    numbers you need come back with their page; without a query the first pages are returned.
    """
    try:
        blob = _download_pdf(url)
        pages = pdf_pages(blob, time.time() + PDF_SECONDS)
    except Exception as e:
        return f"Could not read the PDF: {type(e).__name__}: {e}"
    if not pages or not any(pages):
        return "This PDF has no extractable text (it may be a scan, which needs OCR)."
    chosen = select_pages(pages, query, max_chars)
    if not chosen:
        return f"The PDF has {len(pages)} pages, but no page contains the search term {query!r}. Try another search term, or read the first few pages without one."
    per = max(600, max_chars // max(1, len(chosen)))
    body = "\n\n".join(f"[page {i + 1}]\n{pages[i][:per]}" for i in chosen)
    return f"PDF: {url}\n{len(pages)} pages in all; the pages most relevant to \"{query or 'the start'}\": {', '.join(str(i + 1) for i in chosen)}:\n\n{body}"[: max_chars + 400]
