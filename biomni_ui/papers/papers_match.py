"""PDFs the person already has, matched to the papers of the library.

A PDF is recognised by what it says about itself: a DOI in its first pages, a PubMed id in its file name, or its title. It is attached to the paper it belongs to (a copy is kept in the
PDF folder under a readable name). A PDF that matches no paper but carries a DOI can be added to the library as a new paper (the DOI is looked up like any other), so a folder of
downloaded PDFs becomes a library in one step. Nothing leaves this computer except that DOI lookup.
"""

from __future__ import annotations

import difflib
import re
from pathlib import Path
from typing import Any

MAX_FILES = 1500
_DOI = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>\]\)]+)", re.IGNORECASE)
_PMID_NAME = re.compile(r"pmid[\s_:=-]*(\d{5,9})", re.IGNORECASE)
TITLE_MATCH = 0.86


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9一-鿿]+", " ", (text or "").lower()).strip()


def clean_doi(raw: str) -> str:
    return re.sub(r"[.,;:)\]]+$", "", raw.strip()).lower()


def read_pdf(data: bytes, name: str = "") -> dict[str, Any]:
    """What a PDF says about itself: {doi, pmid, title}. The DOI comes from the first two pages (or the metadata), the PubMed id from the file name, the title from the metadata
    or the first line of the first page."""
    doi = ""
    title = ""
    try:
        import fitz  # PyMuPDF

        with fitz.open(stream=data, filetype="pdf") as doc:
            meta = doc.metadata or {}
            title = str(meta.get("title") or "").strip()
            text = "\n".join(doc[i].get_text() for i in range(min(2, doc.page_count)))[:12000]
            m = _DOI.search(str(meta.get("subject") or "") + " " + str(meta.get("keywords") or "")) or _DOI.search(text)
            doi = clean_doi(m.group(1)) if m else ""
            if len(title) < 12:
                lines = [ln.strip() for ln in text.splitlines() if len(ln.strip()) > 25]
                title = lines[0] if lines else ""
    except Exception:  # noqa: BLE001 - a PDF that cannot be read is matched by its name
        pass
    pm = _PMID_NAME.search(name or "")
    return {"doi": doi, "pmid": pm.group(1) if pm else "", "title": title}


def _find(info: dict[str, Any], name: str, rows: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, str]:
    """The paper a PDF belongs to and how it was told: ("doi" | "pmid" | "title" | "name"), or (None, "")."""
    if info["doi"]:
        for r in rows:
            if (r.get("doi") or "").lower() == info["doi"]:
                return r, "doi"
    if info["pmid"]:
        for r in rows:
            if r["key"] == f"pmid:{info['pmid']}":
                return r, "pmid"
    best: tuple[float, dict[str, Any] | None, str] = (0.0, None, "")
    stem = Path(name).stem
    for guess, how in ((info["title"], "title"), (stem, "name")):
        g = _norm(guess)
        if len(g) < 15:
            continue
        for r in rows:
            t = _norm(r.get("title", ""))
            if not t:
                continue
            ratio = difflib.SequenceMatcher(None, g[:200], t[:200]).ratio()
            if t[:60] in g or g[:60] in t:  # the file name or the first line holds the start of the title
                ratio = max(ratio, 0.95)
            if ratio > best[0]:
                best = (ratio, r, how)
    return (best[1], best[2]) if best[0] >= TITLE_MATCH else (None, "")


def import_links(text: str, create: bool = True) -> list[dict[str, Any]]:
    """Full-text addresses the person pasted (one per line, or separated by spaces): each is downloaded (a PDF, or an article page that points to one) and matched to its paper by the DOI in it, as a
    dropped file is. Returns one result per address: {url, status: attached | created | has_pdf | unmatched | error, paper, error}."""
    from urllib.parse import urlparse

    from biomni_ui.papers import papers

    urls = list(dict.fromkeys(re.findall(r"https?://[^\s<>\"']+", text or "")))[:30]
    out: list[dict[str, Any]] = []
    for url in urls:
        try:
            data = papers.download_pdf(url)
        except ValueError as e:
            out.append({"url": url, "status": "error", "paper": None, "error": str(e)})
            continue
        name = Path(urlparse(url).path).name or "article.pdf"
        res = import_pdf(name if name.lower().endswith(".pdf") else name + ".pdf", data, create)
        out.append({"url": url, "status": res["status"], "paper": res.get("paper"), "error": str(res.get("error") or "")})
    return out


def import_pdf(name: str, data: bytes, create: bool = True) -> dict[str, Any]:
    """Attach one PDF to its paper, or (with `create`, and a DOI in it) add the paper first. Returns {status: attached | created | has_pdf | unmatched | error, paper, by, doi, title}."""
    from biomni_ui.papers import papers

    if not data.startswith(b"%PDF-"):
        return {"status": "error", "paper": None, "by": "", "doi": "", "title": "", "error": "Not a PDF."}
    info = read_pdf(data, name)
    rows = [dict(r) for r in _all_rows()]
    paper, by = _find(info, name, rows)
    if paper is not None:
        if paper.get("pdf_path") and papers.pdf_file(paper["id"]) is not None:
            return {"status": "has_pdf", "paper": papers.get(paper["id"]), "by": by, **info}
        saved = papers.save_pdf(paper["id"], data, "folder", f"matched by {by} from {Path(name).name}"[:300])
        return {"status": "attached", "paper": saved, "by": by, **info}
    if create and info["doi"]:
        try:
            res = papers.add(papers.default_resolver(), info["doi"])
        except ValueError as e:
            return {"status": "unmatched", "paper": None, "by": "", **info, "error": str(e)}
        pid = res["paper"]["id"]
        saved = papers.save_pdf(pid, data, "folder", f"added from {Path(name).name}"[:300])
        return {"status": "created" if not res["existed"] else "attached", "paper": saved, "by": "doi", **info}
    return {"status": "unmatched", "paper": None, "by": "", **info}


def _all_rows() -> list[Any]:
    from biomni_ui.papers import papers

    db = papers._db()
    try:
        return db.execute("SELECT id, key, title, doi, pdf_path FROM papers WHERE trashed = 0").fetchall()
    finally:
        db.close()


def scan_folder(folder: str, create: bool = False) -> dict[str, Any]:
    """Match every PDF of a folder (and its sub-folders) to the papers. Returns {matched, created, unmatched, kept, folder} with one entry per file."""
    from biomni_ui.papers import papers

    root = Path(str(folder or "").strip().strip('"')).expanduser()
    if not root.is_absolute() or not root.is_dir():
        raise ValueError("Give the full path of an existing folder.")
    keep = papers.pdf_dir()
    out: dict[str, Any] = {"folder": str(root), "matched": [], "created": [], "unmatched": [], "kept": 0}
    files = sorted(p for p in root.rglob("*.pdf") if p.is_file())[:MAX_FILES]
    for path in files:
        try:
            data = path.read_bytes()
        except OSError:
            continue
        res = import_pdf(path.name, data, create=create)
        entry = {"file": str(path), "name": path.name, "by": res["by"], "doi": res["doi"], "title": res["title"][:160],
                 "paper_id": (res["paper"] or {}).get("id", ""), "paper_title": (res["paper"] or {}).get("title", "")}
        if res["status"] == "attached":
            out["matched"].append(entry)
        elif res["status"] == "created":
            out["created"].append(entry)
        elif res["status"] == "has_pdf":
            out["kept"] += 1
        else:
            entry["error"] = res.get("error", "")
            out["unmatched"].append(entry)
        try:
            inside = path.resolve().parent == keep.resolve() or keep.resolve() in path.resolve().parents
            if inside and res["status"] in ("attached", "created") and res["paper"] and (keep / res["paper"]["pdf_path"]).resolve() != path.resolve():
                path.unlink()  # a PDF already in the PDF folder takes the paper's readable name; the copy under the old name goes
        except OSError:
            pass
    return out
