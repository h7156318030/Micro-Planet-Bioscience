"""Keep a web page, a regulation or a PDF from the web in the library, with where it came from.

- A PDF (or a Word or Excel file) is saved as the file it is. A web page is saved as a Markdown copy of its text (searchable by library_search) with its
  address and the date it was taken, and the documents attached to it (a regulation's PDF or Word files) are saved beside it.
- A page that refuses to be read by a program is kept as a link record, so the address is not lost; the user can add the file by hand.
- File names: Issuer_Date_Title (NMPA_2026-03-12_...; the date the page states, else the day it was saved, marked "saved").
- Each category folder has a list of what came from where (SOURCES_NAME).
Only public web addresses are fetched.
"""

from __future__ import annotations

import csv
import io
import ipaddress
import re
import socket
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urljoin, urlparse

import requests

SOURCES_NAME = "_来源清单_sources.csv"
MAX_BYTES = 60 * 1024 * 1024
TIMEOUT = 40
MAX_REDIRECTS = 6
MAX_ATTACHMENTS = 10
SUBDIR = "网页保存"
AGENT_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
DOCUMENT_EXTS = (".pdf", ".docx", ".doc", ".xlsx", ".xls", ".zip", ".rar", ".wps")
_TYPES = {"application/pdf": ".pdf", "application/msword": ".doc", "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
          "application/vnd.ms-excel": ".xls", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx"}
# Issuers known by their host (the end of the host name). The first match wins, so the more specific come first.
ISSUERS = (("cde.org.cn", "CDE"), ("nifdc.org.cn", "中检院"), ("chp.org.cn", "药典委"), ("nmpa.gov.cn", "NMPA"), ("nhc.gov.cn", "卫健委"), ("samr.gov.cn", "市场监管总局"),
           ("most.gov.cn", "科技部"), ("www.gov.cn", "国务院"), ("fda.gov", "FDA"), ("ema.europa.eu", "EMA"), ("ich.org", "ICH"), ("who.int", "WHO"), ("pmda.go.jp", "PMDA"),
           ("mhra.gov.uk", "MHRA"), ("europa.eu", "EU"), ("ecfr.gov", "eCFR"), ("federalregister.gov", "FederalRegister"), ("nih.gov", "NIH"))
REGULATORS = {"CDE", "中检院", "药典委", "NMPA", "卫健委", "市场监管总局", "科技部", "国务院", "FDA", "EMA", "ICH", "WHO", "PMDA", "MHRA", "EU", "eCFR", "FederalRegister"}


class SaveError(ValueError):
    """The address cannot be saved; the message says why."""


def _public(url: str) -> str:
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise SaveError("Give a web address that starts with http:// or https://.")
    host = parts.hostname.lower()
    if host == "localhost" or host.endswith((".local", ".localhost", ".internal")):
        raise SaveError("Only public web addresses can be saved.")
    try:
        found = {a[4][0] for a in socket.getaddrinfo(host, None)}
    except OSError as e:
        raise SaveError(f"The address could not be looked up: {host}") from e
    for text in found:
        ip = ipaddress.ip_address(text.split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if ip.version == 4 and ip in ipaddress.ip_network("198.18.0.0/15"):  # the addresses a proxy in "fake IP" mode hands out for public sites
            continue
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
            raise SaveError("Only public web addresses can be saved.")
    return url


def _download(url: str) -> tuple[str, str, bytes, str]:
    """(final address, content type, bytes, the file name the server names). Every address on the way must be public."""
    session = requests.Session()
    for _ in range(MAX_REDIRECTS + 1):
        _public(url)
        with session.get(url, headers={"User-Agent": AGENT_UA, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"}, timeout=TIMEOUT, stream=True, allow_redirects=False) as r:
            if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                url = urljoin(url, r.headers["location"])
                continue
            if r.status_code != 200:
                raise requests.HTTPError(f"HTTP {r.status_code}")
            data = bytearray()
            for chunk in r.iter_content(65536):
                data.extend(chunk)
                if len(data) > MAX_BYTES:
                    raise SaveError("The file is larger than 60 MB.")
            named = ""
            m = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)", r.headers.get("content-disposition", ""), re.I)
            if m:
                named = unquote(m.group(1))
                try:
                    named = named.encode("latin-1").decode("utf-8")
                except (UnicodeError, ValueError):
                    pass
            return url, r.headers.get("content-type", "").split(";")[0].strip().lower(), bytes(data), named
    raise requests.TooManyRedirects("too many redirects")


def issuer_of(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    for end, name in ISSUERS:
        if host == end or host.endswith("." + end):
            return name
    labels = [x for x in host.split(".") if x not in ("www", "com", "cn", "org", "net", "gov", "edu", "co", "uk")]
    return labels[-1] if labels else host or "web"


def _clean(text: str, limit: int) -> str:
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", re.sub(r"\s+", " ", str(text or ""))).strip(" ._-")[:limit].rstrip(" ._-")


def page_date(text: str) -> str:
    """The date a page says it was published or effective, as YYYY-MM-DD; "" when it states none."""
    head = text[:6000]
    for pattern in (r"(?:发布日期|发布时间|公布日期|印发日期|成文日期|发文日期|日期|Published|Publication date|Issued|Date)\s*[:：]?\s*(20\d\d|19\d\d)[-年./](\d{1,2})[-月./](\d{1,2})",
                    r"(20\d\d)[-年./](\d{1,2})[-月./](\d{1,2})日?"):
        m = re.search(pattern, head, re.I)
        if m:
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if 1 <= mo <= 12 and 1 <= d <= 31:
                return f"{y:04d}-{mo:02d}-{d:02d}"
    return ""


def file_name(issuer: str, date: str, title: str, ext: str) -> str:
    day = date or time.strftime("saved%Y-%m-%d")
    return "_".join(x for x in (_clean(issuer, 20), day, _clean(title, 70) or "document") if x) + ext


def parse_page(content: bytes, ctype: str, url: str) -> dict[str, Any]:
    """{title, text, attachments: [{url, name}]} of an HTML page."""
    from bs4 import BeautifulSoup

    from biomni_ui.agent.refs import decode_page

    soup = BeautifulSoup(decode_page(content, ctype), "html.parser")
    attachments: dict[str, str] = {}
    for a in soup.find_all("a", href=True):
        link = urljoin(url, a["href"].strip())
        path = unquote(urlparse(link).path).lower()
        label = " ".join(a.get_text(" ").split())
        if link.startswith(("http://", "https://")) and (path.endswith(DOCUMENT_EXTS) or re.search(r"\.(pdf|docx?|xlsx?)\s*$", label, re.I)):
            attachments.setdefault(link, label or Path(path).name)
    for tag in soup(["script", "style", "nav", "header", "footer", "aside", "form", "noscript", "svg"]):
        tag.decompose()
    title = " ".join((soup.title.get_text() if soup.title else "").split())
    heading = soup.find(["h1"])
    heading_text = " ".join(heading.get_text(" ").split()) if heading else ""
    if len(heading_text) >= 6:
        title = heading_text
    else:
        title = re.split(r"\s*(?:\||_| - | – | — )\s*", title)[0] if title else ""
    node = soup.find("article") or soup.find("main") or soup.body or soup
    text = re.sub(r"\n\s*\n+", "\n\n", "\n".join(ln.strip() for ln in node.get_text("\n").splitlines() if ln.strip()))
    return {"title": title, "text": text, "attachments": [{"url": u, "name": n[:200]} for u, n in list(attachments.items())[:40]]}


def _rows(folder: Path) -> list[dict[str, str]]:
    try:
        text = (folder / SOURCES_NAME).read_text(encoding="utf-8-sig")
    except OSError:
        return []
    return [r for r in csv.DictReader(io.StringIO(text)) if r.get("url")]


def _note_source(folder: Path, row: dict[str, str]) -> None:
    rows = [r for r in _rows(folder) if not (r["url"] == row["url"] and r.get("file") == row["file"])] + [row]
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=["file", "title", "url", "issuer", "date", "saved"], extrasaction="ignore", lineterminator="\r\n")
    writer.writeheader()
    for r in rows:
        writer.writerow({k: (f"'{v}" if str(v).startswith(("=", "+", "-", "@")) else v) for k, v in r.items()})
    try:
        (folder / SOURCES_NAME).write_text("﻿" + out.getvalue(), encoding="utf-8", newline="")
    except OSError:  # the list is open in Excel: the file itself is saved
        pass


def _keep(category: str, data: bytes, name: str, row: dict[str, str]) -> dict[str, Any]:
    from biomni_ui.store import libraries

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        source = Path(tmp) / "download.bin"
        source.write_bytes(data)
        made = libraries.import_file(category, str(source), name=name, subdir=SUBDIR)
    path = Path(made["path"])
    _note_source(path.parent, {**row, "file": path.name})
    return {"name": path.name, "path": str(path), "rel": made["rel"], "library": made["library"], "category": made["category"], "existing": made["existing"]}


def _already(category: str, url: str) -> list[dict[str, Any]]:
    from biomni_ui.store import libraries

    out = []
    for lib in libraries.libraries():
        if lib.get("category") != category:
            continue
        folder = Path(lib["path"]) / SUBDIR
        for r in _rows(folder):
            path = folder / r.get("file", "")
            if r["url"] == url and path.is_file():
                out.append({"name": path.name, "path": str(path), "rel": f"{SUBDIR}/{path.name}", "library": lib["id"], "category": category, "existing": True})
    return out


def _document_ext(ctype: str, data: bytes, url: str, named: str) -> str:
    if data[:5] == b"%PDF-":
        return ".pdf"
    if ctype in _TYPES:
        return _TYPES[ctype]
    for text in (named, unquote(urlparse(url).path)):
        ext = Path(text).suffix.lower()
        if ext in DOCUMENT_EXTS and not (ctype.startswith("text/html")):
            return ext
    return ""


def save_url(url: str, category: str = "", title: str = "", note: str = "", attachments: bool = True) -> dict[str, Any]:
    """Save the page or document at `url`. Returns {status: saved | existing | link_only, category, title, files, attachments, message}. Raises SaveError."""
    url = str(url or "").strip()
    _public(url)
    issuer = issuer_of(url)
    category = (category or "").strip() or ("regulations" if issuer in REGULATORS else "other")
    from biomni_ui.store import libraries

    cid = next((c["id"] for c in libraries.categories() if category.lower() in (c["id"].lower(), c["name"].lower())), None)
    if cid is None:
        raise SaveError(f"No library category called “{category}”.")
    saved = time.strftime("%Y-%m-%d %H:%M")
    earlier = _already(cid, url)
    if earlier:
        return {"status": "existing", "category": cid, "title": title, "files": earlier, "attachments": [], "message": "This address is already in the library."}
    base = {"url": url, "issuer": issuer, "saved": saved}
    try:
        final, ctype, data, named = _download(url)
    except SaveError:
        raise
    except (requests.RequestException, OSError) as e:
        heading = _clean(title, 70) or _clean(unquote(Path(urlparse(url).path).stem), 70) or issuer
        body = (f"# {heading}\n\n- 来源 Source: {url}\n- 记录时间 Saved: {saved}\n" + (f"- 备注 Note: {note}\n" if note else "")
                + f"\n页面内容未能自动读取（{type(e).__name__}: {str(e)[:120]}）。请在浏览器打开上面的链接，把文件另存后上传到资料库。\n"
                  "The page could not be read by a program. Open the address in a browser and add the file to the library.\n")
        kept = _keep(cid, body.encode("utf-8"), file_name(issuer, "", f"链接_{heading}", ".md"), {**base, "title": heading, "date": ""})
        return {"status": "link_only", "category": cid, "title": heading, "files": [kept], "attachments": [], "message": f"The page refused or failed ({str(e)[:100]}). The address is kept as a link record."}
    ext = _document_ext(ctype, data, final, named)
    if ext:
        heading = title or _clean(Path(named).stem, 70) or _clean(unquote(Path(urlparse(final).path).stem), 70)
        kept = _keep(cid, data, file_name(issuer, "", heading, ext), {**base, "title": heading, "date": ""})
        return {"status": "saved", "category": cid, "title": heading, "files": [kept], "attachments": [], "message": "Saved."}
    if not (ctype.startswith("text/") or "html" in ctype or not ctype):
        raise SaveError(f"This address is not a page or a document that can be kept ({ctype}).")
    page = parse_page(data, ctype, final)
    heading = title or page["title"] or issuer
    date = page_date(page["text"])
    listed = "".join(f"- [{a['name']}]({a['url']})\n" for a in page["attachments"])
    body = (f"# {heading}\n\n- 来源 Source: {url}\n- 发布日期 Published: {date or '页面未注明 not stated'}\n- 保存时间 Saved: {saved}\n- 发布方 Issuer: {issuer}\n"
            + (f"- 备注 Note: {note}\n" if note else "") + (f"\n## 附件 Attachments\n\n{listed}" if listed else "") + f"\n## 正文 Text\n\n{page['text']}\n")
    files = [_keep(cid, body.encode("utf-8"), file_name(issuer, date, heading, ".md"), {**base, "title": heading, "date": date})]
    failed = []
    for item in page["attachments"][:MAX_ATTACHMENTS] if attachments else []:
        try:
            link, kind, blob, server_name = _download(item["url"])
            suffix = _document_ext(kind, blob, link, server_name)
            if not suffix:
                failed.append(item["name"])
                continue
            label = re.sub(r"\.(pdf|docx?|xlsx?|zip|rar|wps)\s*$", "", item["name"], flags=re.I)
            files.append(_keep(cid, blob, file_name(issuer, date, label, suffix), {**base, "url": item["url"], "title": label, "date": date}))
        except (SaveError, requests.RequestException, OSError):
            failed.append(item["name"])
    message = f"Saved the page and {len(files) - 1} attached file(s)." if page["attachments"] else "Saved the page."
    if failed:
        message += f" Could not save: {', '.join(failed[:5])}."
    return {"status": "saved", "category": cid, "title": heading, "files": files, "attachments": page["attachments"], "message": message}


def agent_text(result: dict[str, Any]) -> str:
    """What the agent is told after saving an address."""
    where = "\n".join(f"- {f['path']}" for f in result["files"])
    return f"{result['message']} Library category “{result['category']}”:\n{where}\nFind it again with library_search."
