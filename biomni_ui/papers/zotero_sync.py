"""Send saved papers to the user's own Zotero library, through Zotero's Web API (the pyzotero client).

Zotero is the reference manager most researchers already use: once a paper is there, its PDF, tags and citation styles work in Zotero and in
the Word and LibreOffice plug-ins. Here the paper library stays the place where papers are saved; this module only copies them across.

The user creates an API key at zotero.org (with write access to the library) and enters it, with the library id, in Settings. The key is
kept in ui_data/papers_config.json and is never sent back to the page. Each paper is pushed once: its Zotero item key is kept, so a second
push does not make a duplicate. A saved PDF is attached to the item.

Nothing here is pushed unless the user asks for it.
"""

from __future__ import annotations

import re
from typing import Any, Callable

from biomni_ui.papers import papers

from biomni_ui.papers import doctype

ITEM_TYPE = "journalArticle"


def _client(cfg: dict[str, Any]) -> Any:
    from pyzotero import zotero

    return zotero.Zotero(cfg["library_id"], cfg["library_type"], cfg["api_key"])


def _configured(cfg: dict[str, Any]) -> dict[str, Any]:
    z = cfg.get("zotero") or {}
    if not z.get("library_id") or not z.get("api_key"):
        raise ValueError("Set your Zotero library id and API key in the paper settings first.")
    return z


def test_connection(factory: Callable[[dict[str, Any]], Any] | None = None) -> dict[str, Any]:
    """Check the key and the library. Returns what Zotero says about the key, or raises ValueError with the reason."""
    z = _configured(papers.load_config())
    try:
        zot = factory(z) if factory else _client(z)
        info = zot.key_info()
    except Exception as e:  # the client's own error text says whether the key or the id is wrong
        raise ValueError(f"Zotero did not accept the key: {type(e).__name__}: {str(e)[:200]}") from e
    return {"ok": True, "info": info if isinstance(info, dict) else {}}


def item_for(paper: dict[str, Any], zot: Any) -> dict[str, Any]:
    """A Zotero journal article for a saved paper: title, authors, journal, year, DOI, link and tags."""
    item = zot.item_template(doctype.to_zotero(paper.get("doc_type", "")))
    item["title"] = paper.get("title", "")
    creators = []
    for a in papers.struct_of(paper):
        if a["literal"]:
            creators.append({"creatorType": "author", "name": a["literal"]})
        else:  # Zotero keeps the particle with the last name
            creators.append({"creatorType": "author", "firstName": a["given"], "lastName": papers.AU.surname(a)})
    item["creators"] = creators
    kind = doctype.normal(paper.get("doc_type", ""))
    # the field that holds the container's name depends on the item type
    container = {"article-journal": "publicationTitle", "paper-conference": "proceedingsTitle", "chapter": "bookTitle", "thesis": "university",
                 "report": "institution", "webpage": "websiteTitle", "article": "repository", "dataset": "repository", "book": "series"}.get(kind)
    if container and (container in item or paper.get("journal")):
        item[container] = paper.get("journal", "")
    if paper.get("publisher") and "publisher" in item:
        item["publisher"] = paper["publisher"]
    for src, dst in (("volume", "volume"), ("issue", "issue"), ("pages", "pages")):
        if paper.get(src) and dst in item:
            item[dst] = paper[src]
    if paper.get("abstract") and "abstractNote" in item:
        item["abstractNote"] = paper["abstract"]
    item["date"] = paper.get("year", "")
    item["DOI"] = paper.get("doi", "")
    item["url"] = paper.get("url", "")
    item["tags"] = [{"tag": t} for t in paper.get("tags", [])]
    return item


def push(paper_ids: list[str], factory: Callable[[dict[str, Any]], Any] | None = None) -> list[dict[str, Any]]:
    """Copy the papers to Zotero, one result per paper: pushed, exists (already there) or failed, with the reason."""
    z = _configured(papers.load_config())
    zot = factory(z) if factory else _client(z)
    out: list[dict[str, Any]] = []
    for pid in paper_ids[: papers.MAX_BATCH]:
        paper = papers.get(pid)
        if paper is None:
            out.append({"id": pid, "status": "failed", "message": "No such paper."})
            continue
        if paper.get("zotero_key"):
            out.append({"id": pid, "status": "exists", "message": "Already in your Zotero library."})
            continue
        try:
            resp = zot.create_items([item_for(paper, zot)]) or {}
        except Exception as e:
            out.append({"id": pid, "status": "failed", "message": f"{type(e).__name__}: {str(e)[:200]}"})
            continue
        created = list((resp.get("successful") or {}).values())
        if not created:
            failure = list((resp.get("failed") or {}).values())
            msg = (failure[0].get("message") if failure and isinstance(failure[0], dict) else "") or "Zotero did not create the item."
            out.append({"id": pid, "status": "failed", "message": str(msg)[:200]})
            continue
        key = str(created[0].get("key") or created[0].get("data", {}).get("key") or "")
        papers.set_zotero_key(pid, key)
        message = "Added to your Zotero library."
        pdf = papers.pdf_file(pid)
        if pdf is not None and key:
            try:
                zot.attachment_simple([str(pdf)], key)
                message += " Its PDF is attached."
            except Exception as e:
                message += f" The PDF could not be attached ({type(e).__name__})."
        out.append({"id": pid, "status": "pushed", "key": key, "message": message})
    return out


def _record_of(item: dict[str, Any]) -> dict[str, Any] | None:
    """A library record from a Zotero item (journal articles and other top-level items; attachments and notes are skipped)."""
    data = item.get("data") or {}
    if data.get("itemType") in ("attachment", "note", "annotation") or not (data.get("title") or data.get("DOI")):
        return None
    people = []
    for c in data.get("creators") or []:
        if c.get("creatorType", "author") not in ("author", "contributor", "editor"):
            continue
        if c.get("name"):
            people.append(papers.AU.make(literal=c["name"]))
        elif c.get("lastName") or c.get("firstName"):
            people.append(papers.AU.make(c.get("lastName", ""), c.get("firstName", "")))
    year = re.search(r"(19|20)\d{2}", str(data.get("date", "")))
    container = next((data.get(k) for k in ("publicationTitle", "proceedingsTitle", "bookTitle", "university", "institution", "websiteTitle", "repository", "series") if data.get(k)), "")
    return {"title": data.get("title", ""), "authors": [papers.AU.display(a) for a in people], "author_structs": people, "journal": container,
            "doc_type": doctype.from_zotero(data.get("itemType", "")), "publisher": data.get("publisher", "") or data.get("place", ""),
            "year": year.group(0) if year else "", "doi": data.get("DOI", ""), "url": data.get("url", ""), "pmid": "",
            "abstract": data.get("abstractNote", ""), "volume": data.get("volume", ""), "issue": data.get("issue", ""), "pages": data.get("pages", ""),
            "tags": [t.get("tag", "") for t in data.get("tags") or []], "zotero_key": str(item.get("key") or data.get("key") or "")}


def _pdf_attachments(zot: Any, limit: int = 1000) -> dict[str, str]:
    """{parent item key: key of its PDF attachment} for the PDFs Zotero stores itself (a linked file on the user's disk cannot be read through the Web API)."""
    out: dict[str, str] = {}
    start = 0
    while start < limit:
        batch = zot.items(itemType="attachment", limit=100, start=start) or []
        for a in batch:
            data = a.get("data") or {}
            if data.get("contentType") == "application/pdf" and data.get("linkMode") in ("imported_file", "imported_url") and data.get("parentItem"):
                out.setdefault(str(data["parentItem"]), str(a.get("key") or data.get("key") or ""))
        start += len(batch)
        if len(batch) < 100:
            break
    return out


def _attach_pdfs(zot: Any, keys: list[str]) -> dict[str, int]:
    """Download the PDFs of the pulled items that have one in Zotero and the library lacks. Returns {saved, failed}."""
    saved = failed = 0
    wanted = set(keys)
    try:
        attachments = _pdf_attachments(zot)
    except Exception:
        return {"saved": 0, "failed": len(wanted)}
    for parent, att in attachments.items():
        if parent not in wanted or not att:
            continue
        db = papers._db()
        try:
            row = db.execute("SELECT id, pdf_path FROM papers WHERE zotero_key = ?", (parent,)).fetchone()
        finally:
            db.close()
        if row is None or row["pdf_path"]:
            continue
        try:
            papers.save_pdf(row["id"], bytes(zot.file(att)), "zotero")
            saved += 1
        except Exception:  # not a PDF, too large, or Zotero refused the download: the paper is kept without it
            failed += 1
    return {"saved": saved, "failed": failed}


def pull(limit: int = 200, project_id: str = "", factory: Callable[[dict[str, Any]], Any] | None = None, with_pdfs: bool = False) -> dict[str, Any]:
    """Bring the newest items of the user's Zotero library into the paper library (a paper the library already has is not saved twice; its Zotero
    key is kept so a later push does not copy it back). With `with_pdfs`, the PDFs Zotero stores for those items come too. Returns the import counts."""
    from biomni_ui.papers import paper_import

    z = _configured(papers.load_config())
    zot = factory(z) if factory else _client(z)
    limit = max(1, min(int(limit), 1000))
    records: list[dict[str, Any]] = []
    start = 0
    try:
        while start < limit:
            batch = zot.top(limit=min(100, limit - start), start=start, sort="dateAdded", direction="desc") or []
            if not batch:
                break
            records += [r for r in (_record_of(i) for i in batch) if r]
            start += len(batch)
            if len(batch) < 100:
                break
    except Exception as e:
        raise ValueError(f"Zotero could not be read: {type(e).__name__}: {str(e)[:200]}") from e
    result = paper_import.import_records(records, label="Zotero", project_id=project_id)
    if with_pdfs:
        result["pdfs"] = _attach_pdfs(zot, [r["zotero_key"] for r in records if r.get("zotero_key")])
    return result
