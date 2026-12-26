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
TIMEOUT = 20
_CACHE: dict[str, tuple[float, Any]] = {}
CACHE_SECONDS = 15 * 60


def _fetch(url: str) -> Any:
    hit = _CACHE.get(url)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    r = requests.get(url, headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    if len(_CACHE) > 100:
        _CACHE.clear()
    _CACHE[url] = (time.time(), r)
    return r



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


def read_webpage(url: str, max_chars: int = 30000) -> str:
    """Download a web page and return its title and main text (scripts/menus removed), truncated to max_chars."""
    from bs4 import BeautifulSoup

    if url.lower().split("?")[0].endswith(".pdf"):
        return read_pdf(url, "", max_chars)
    try:
        r = _fetch(url)
    except requests.RequestException as e:
        return f"Could not read the web page: {type(e).__name__}: {e}"
    ctype = r.headers.get("content-type", "")
    if "pdf" in ctype:
        # Cache already-downloaded PDF bytes so read_pdf never downloads the same PDF twice.
        if r.content and r.content.lstrip()[:5].startswith(b"%PDF") and len(r.content) <= MAX_PDF_BYTES:
            if len(_PDF_CACHE) >= 3:
                _PDF_CACHE.pop(next(iter(_PDF_CACHE)))
            _PDF_CACHE[url] = r.content
        return read_pdf(url, "", max_chars)
    if "html" not in ctype and "text" not in ctype:
        return f"This link is not a web page ({ctype}); use read_pdf or download the file instead."
    from biomni_ui.agent.refs import decode_page

    soup = BeautifulSoup(decode_page(r.content, ctype), "html.parser")
    from urllib.parse import urljoin

    pdf_links = list(dict.fromkeys(urljoin(url, a["href"]) for a in soup.find_all("a", href=True) if a["href"].lower().split("?")[0].endswith(".pdf")))[:5]
    for tag in soup(["script", "style", "nav", "header", "footer", "aside", "form", "noscript", "svg"]):
        tag.decompose()
    title = " ".join((soup.title.get_text() if soup.title else "").split())
    node = soup.find("article") or soup.find("main") or soup.body or soup
    text = re.sub(r"\n\s*\n+", "\n\n", "\n".join(ln.strip() for ln in node.get_text("\n").splitlines() if ln.strip()))
    more = len(text) - max_chars
    tail = (f"\n\n…({more} more characters not shown)" if more > 0 else "") + ("\n\nPDF links on the page (read them with read_pdf):\n" + "\n".join(pdf_links) if pdf_links else "")
    return f"Title: {title}\nLink: {url}\n\n{text[:max_chars]}" + tail


# ---- PDFs ---------------------------------------------------------------------------------------------------------

_PDF_CACHE: dict[str, bytes] = {}
MAX_PDF_BYTES = 18 * 1024 * 1024
PDF_DOWNLOAD_SECONDS = 20
PDF_SECONDS = 15


def _download_pdf(url: str) -> bytes:
    if url in _PDF_CACHE:
        return _PDF_CACHE[url]
    deadline = time.monotonic() + PDF_DOWNLOAD_SECONDS
    r = requests.get(url, headers=UA, timeout=(10, 12), stream=True)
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
