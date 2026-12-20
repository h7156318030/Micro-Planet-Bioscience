"""Modular paper library, PDFs, collections, citations, Zotero, and institutional access routes."""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Body, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

router = APIRouter(tags=["papers"])


def _srv() -> Any:
    import biomni_ui.server as srv

    return srv


def _paper_scope(level: str, ref_id: str) -> tuple[str | None, str | None]:
    if level in ("project", "conversation") and ref_id:
        return level, ref_id
    return None, None


class RefItem(BaseModel):
    kind: str
    id: str = Field(max_length=500)


class RefRequest(BaseModel):
    items: list[RefItem] = Field(max_length=60)


class PaperIn(BaseModel):
    identifier: str = Field(min_length=1, max_length=400)
    conversation_id: str = Field(default="", max_length=80)
    project_id: str = Field(default="", max_length=80)


class PaperBatchIn(BaseModel):
    text: str = Field(min_length=1, max_length=20000)  # one identifier per line, or separated by commas or spaces
    conversation_id: str = Field(default="", max_length=80)
    project_id: str = Field(default="", max_length=80)


class PaperPatch(BaseModel):
    status: str | None = Field(default=None, max_length=20)
    tags: str | None = Field(default=None, max_length=400)
    note: str | None = Field(default=None, max_length=4000)
    rating: int | None = Field(default=None, ge=0, le=5)
    fields: dict[str, str] | None = None  # title, authors, journal, year, doi, abstract, volume, issue, pages


class PaperLinkIn(BaseModel):
    level: str = Field(max_length=20)
    ref_id: str = Field(min_length=1, max_length=80)


class PaperConfigIn(BaseModel):
    unpaywall_email: str | None = Field(default=None, max_length=200)
    auto_fulltext: bool | None = None  # look for the full text of a paper when it is saved
    zotero: dict | None = None
    paperqa: dict | None = None  # enabled, base_url, model, api_key: see papers_qa.py


class PdfUrlIn(BaseModel):
    url: str = Field(min_length=8, max_length=1000)


class PdfScanIn(BaseModel):
    folder: str = Field(default="", max_length=600)
    create: bool = False  # also add the papers that a PDF with a DOI belongs to but the library does not have


class PdfLinksIn(BaseModel):
    text: str = Field(min_length=8, max_length=20000)  # addresses, one per line (anything around them is ignored)
    create: bool = True


class PaperImportIn(BaseModel):
    format: str = Field(..., max_length=20)
    text: str = Field(..., max_length=8 * 1024 * 1024)
    label: str = Field("", max_length=120)
    project_id: str = Field("", max_length=80)
    conversation_id: str = Field("", max_length=80)


class PaperMergeIn(BaseModel):
    keep: str = Field(..., max_length=80)
    drop: str = Field(..., max_length=80)


class CollectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    rule: dict | None = None  # a smart collection: tags, status, year_from, year_to, journal, words, doc_type, min_rating, has_pdf


class CollectionPatch(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    paper_ids: list[str] | None = Field(default=None, max_length=2000)
    rule: dict | None = None


class PaperPreviewIn(BaseModel):
    text: str = Field(min_length=1, max_length=20000)


class PaperIdsIn(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=200)


class PatentKeyIn(BaseModel):
    lens_token: str | None = Field(None, max_length=300)


class ZoteroPushIn(BaseModel):
    paper_ids: list[str] = Field(default_factory=list, max_length=200)
    level: str = Field(default="", max_length=20)  # or every paper of a project or conversation
    ref_id: str = Field(default="", max_length=80)


class ZoteroPullIn(BaseModel):
    with_pdfs: bool = False
    limit: int = Field(default=200, ge=1, le=1000)
    project_id: str = Field(default="", max_length=80)


class InstitutionalIn(BaseModel):
    institution_name: str = Field(default="", max_length=160)
    ezproxy_prefix: str = Field(default="", max_length=400)
    openurl_base: str = Field(default="", max_length=400)


class ExpandCitationsIn(BaseModel):
    doi: str
    n_backward: int = 15
    n_forward: int = 10


class VerifyDoisIn(BaseModel):
    dois: list[str] = Field(default_factory=list)


class ScreenPapersIn(BaseModel):
    papers: list[dict[str, Any]] = Field(default_factory=list)
    criterion: str
    max_workers: int = 4


@router.post("/api/refs/resolve")
def resolve_refs(body: RefRequest):
    """Turn PMIDs / DOIs / URLs cited in an answer into title, authors, journal and year (cached)."""
    srv = _srv()
    return srv.resolver.resolve([i.model_dump() for i in body.items])


@router.get("/api/papers/project-counts")
def paper_counts_by_project():
    """How many papers each project uses ({project id: n}), for the project list in the library's column. Papers that are in the trash are not counted."""
    srv = _srv()
    from biomni_ui.papers import papers as ui_papers

    return {p["id"]: ui_papers.counts("project", p["id"])["all"] for p in srv.store.list_projects() if p["id"] not in ("quick", "all")}


@router.get("/api/papers")
def list_saved_papers(status: str | None = None, q: str = "", level: str = "", ref_id: str = "", fulltext: bool = False):
    """`fulltext=true` searches the abstract, the note and the saved article text too (the knowledge base's SQLite FTS5 index)."""
    srv = _srv()
    from biomni_ui.papers import papers as ui_papers

    lv, rid = _paper_scope(level, ref_id)
    return {"papers": ui_papers.list_papers(status, q, level=lv, ref_id=rid, fulltext=fulltext), "counts": ui_papers.counts(lv, rid)}


@router.post("/api/papers")
def save_paper(body: PaperIn):
    srv = _srv()
    from biomni_ui.papers import papers as ui_papers

    try:
        return ui_papers.add(srv.resolver, body.identifier, body.conversation_id, body.project_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/api/papers/batch")
def save_papers_batch(body: PaperBatchIn):
    srv = _srv()
    from biomni_ui.papers import papers as ui_papers

    items = ui_papers.split_identifiers(body.text)
    if not items:
        raise HTTPException(status_code=400, detail="Give at least one PMID, DOI or link.")
    results = ui_papers.add_many(srv.resolver, items, body.conversation_id, body.project_id)
    return {"results": results, "added": sum(r["status"] == "added" for r in results), "counts": ui_papers.counts()}


@router.put("/api/papers/{paper_id}")
def update_saved_paper(paper_id: str, body: PaperPatch):
    from biomni_ui.papers import papers as ui_papers

    try:
        paper = ui_papers.update(paper_id, body.status, body.tags, body.note, fields=body.fields, rating=body.rating)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if paper is None:
        raise HTTPException(status_code=404, detail="No such paper")
    return paper


@router.delete("/api/papers/{paper_id}")
def delete_saved_paper(paper_id: str):
    """Move a paper to the trash. It can be restored from the trash; nothing is deleted yet."""
    from biomni_ui.papers import papers as ui_papers

    if not ui_papers.trash(paper_id):
        raise HTTPException(status_code=404, detail="No such paper")
    return {"ok": True}


@router.get("/api/papers/trash")
def list_trashed_papers():
    """回收站: the papers in the trash, newest first."""
    from biomni_ui.papers import papers as ui_papers

    return {"papers": ui_papers.list_trash()}


@router.post("/api/papers/{paper_id}/restore")
def restore_saved_paper(paper_id: str):
    from biomni_ui.papers import papers as ui_papers

    if not ui_papers.restore(paper_id):
        raise HTTPException(status_code=404, detail="No such paper in the trash")
    return {"ok": True}


@router.delete("/api/papers/{paper_id}/forever")
def purge_saved_paper(paper_id: str):
    """Delete a paper for good: its record, its links and its PDF and text files. This cannot be undone."""
    from biomni_ui.papers import papers as ui_papers

    if not ui_papers.remove(paper_id):
        raise HTTPException(status_code=404, detail="No such paper")
    return {"ok": True}


@router.post("/api/papers/{paper_id}/links")
def link_saved_paper(paper_id: str, body: PaperLinkIn):
    from biomni_ui.papers import papers as ui_papers

    try:
        ok = ui_papers.link(paper_id, body.level, body.ref_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if not ok:
        raise HTTPException(status_code=404, detail="No such paper")
    return {"links": ui_papers.links_of(paper_id)}


@router.delete("/api/papers/{paper_id}/links")
def unlink_saved_paper(paper_id: str, level: str, ref_id: str):
    from biomni_ui.papers import papers as ui_papers

    ui_papers.unlink(paper_id, level, ref_id)
    return {"links": ui_papers.links_of(paper_id)}


@router.post("/api/papers/{paper_id}/pdf/fetch")
def fetch_saved_paper_pdf(paper_id: str):
    """Look for an open-access PDF for this paper now (Europe PMC, then Unpaywall when an email is set in the paper settings)."""
    from biomni_ui.papers import papers as ui_papers

    email = ui_papers.load_config()["unpaywall_email"]
    result = ui_papers.fetch_pdf(paper_id, unpaywall_email=email)
    return {**result, "paper": ui_papers.get(paper_id)}


@router.post("/api/papers/{paper_id}/pdf/url")
def attach_saved_paper_pdf_from_url(paper_id: str, body: PdfUrlIn):
    """The person found the PDF's address on the publisher's page: download it and keep it for the paper."""
    from biomni_ui.papers import papers as ui_papers

    try:
        paper = ui_papers.attach_from_url(paper_id, body.url)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if paper is None:
        raise HTTPException(status_code=404, detail="No such paper")
    return paper


@router.post("/api/papers/fulltext/batch")
def start_fulltext_batch():
    """Look for the full text of every saved paper that has none, in the background (one after another)."""
    from biomni_ui.papers import papers as ui_papers

    return ui_papers.start_batch()


@router.get("/api/papers/fulltext/batch")
def fulltext_batch_progress():
    from biomni_ui.papers import papers as ui_papers

    return {**ui_papers.BATCH, "missing": len(ui_papers.missing_fulltext())}


@router.post("/api/papers/pdfs/scan")
def scan_pdf_folder(body: PdfScanIn):
    """Match the PDFs of a folder (the PDF folder when none is given) to the papers of the library."""
    from biomni_ui.papers import papers as ui_papers
    from biomni_ui.papers import papers_match

    try:
        return papers_match.scan_folder(body.folder or str(ui_papers.pdf_dir()), create=body.create)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/api/papers/pdfs/drop")
async def drop_pdf_into_library(file: UploadFile = File(...), create: bool = Query(True)):
    """A PDF dragged onto the paper library: attached to its paper, or (with a DOI in it) the paper is added first."""
    from biomni_ui.papers import papers_match

    data = await file.read()
    if len(data) > 60 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="The PDF is larger than 60 MB")
    res = papers_match.import_pdf(file.filename or "paper.pdf", data, create=create)
    return {k: res.get(k) for k in ("status", "paper", "by", "doi", "title", "error")}


@router.post("/api/papers/pdfs/links")
def import_pdf_links(body: PdfLinksIn):
    """Full-text addresses the person pasted: each is downloaded (a PDF, or an article page that points to one) and attached to its paper by the DOI in it, or the paper is added."""
    from biomni_ui.papers import papers_match

    results = papers_match.import_links(body.text, create=body.create)
    if not results:
        raise HTTPException(status_code=400, detail="No address (starting with http:// or https://) was found in the text.")
    return {"results": results}


@router.post("/api/papers/{paper_id}/pdf")
async def upload_saved_paper_pdf(paper_id: str, request: Request):
    """The user's own PDF, sent as the request body (application/pdf)."""
    from biomni_ui.papers import papers as ui_papers

    data = await request.body()
    try:
        paper = ui_papers.save_pdf(paper_id, data, "upload")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if paper is None:
        raise HTTPException(status_code=404, detail="No such paper")
    return paper


@router.get("/api/papers/{paper_id}/pdf")
def get_saved_paper_pdf(paper_id: str, download: bool = False):
    """The paper's PDF, shown in place (the page reads it in its own viewer); `download=1` saves it instead."""
    from biomni_ui.papers import papers as ui_papers

    path = ui_papers.pdf_file(paper_id)
    if path is None:
        raise HTTPException(status_code=404, detail="No PDF saved for this paper")
    from biomni_ui.store import capabilities as _use, kb as _kb

    _use.record_user_open(_kb.paper_item(paper_id))  # the user opened it
    if download:
        return FileResponse(path, media_type="application/pdf", filename=path.name)
    return FileResponse(path, media_type="application/pdf", content_disposition_type="inline", filename=path.name)  # saved from the viewer, it keeps its name


@router.get("/api/paper-files/naming")
def paper_file_naming():
    """The rule the library's PDF files are named by, and the files that do not follow it yet."""
    from biomni_ui.papers import papers as ui_papers
    from biomni_ui.papers import pdf_names

    return {"rule": pdf_names.RULE, "folder": str(ui_papers.pdf_dir()), "index": pdf_names.INDEX_NAME, "renames": ui_papers.pdf_renames()}


@router.post("/api/paper-files/rename")
def rename_paper_files():
    """Rename the library's PDFs to the rule and rewrite the list beside them. Nothing is deleted."""
    from biomni_ui.papers import papers as ui_papers

    return ui_papers.rename_pdfs()


@router.get("/api/papers/{paper_id}/text")
def get_saved_paper_text(paper_id: str):
    from fastapi.responses import PlainTextResponse

    from biomni_ui.papers import papers as ui_papers

    path = ui_papers.text_file(paper_id)
    if path is None:
        raise HTTPException(status_code=404, detail="No article text saved for this paper")
    return PlainTextResponse(path.read_text(encoding="utf-8"))


@router.post("/api/papers/import")
def import_saved_papers(body: PaperImportIn):
    """Bring in a library from RIS, BibTeX or EndNote XML text (the user's own file). Papers the library already has are not saved twice."""
    from biomni_ui.papers import paper_import

    try:
        records = paper_import.parse(body.format.strip().lower(), body.text)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if not records:
        raise HTTPException(status_code=400, detail="No record with a title or a DOI was found in the file.")
    return paper_import.import_records(records, label=body.label, project_id=body.project_id, conversation_id=body.conversation_id)


@router.get("/api/papers/duplicates")
def saved_paper_duplicates():
    from biomni_ui.papers import papers as ui_papers

    return {"groups": ui_papers.duplicate_groups()}


@router.get("/api/collections")
def list_collections_endpoint():
    """合集: the library's collections, with how many papers each holds."""
    from biomni_ui.papers import collections as ui_collections

    return {"collections": ui_collections.list_collections()}


@router.post("/api/collections")
def create_collection_endpoint(body: CollectionIn):
    from biomni_ui.papers import collections as ui_collections

    try:
        return ui_collections.create(body.name, rule=body.rule)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.patch("/api/collections/{collection_id}")
def update_collection_endpoint(collection_id: str, body: CollectionPatch):
    from biomni_ui.papers import collections as ui_collections

    try:
        out = ui_collections.update(collection_id, name=body.name, paper_ids=body.paper_ids, rule=body.rule)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if out is None:
        raise HTTPException(status_code=404, detail="Collection not found")
    return out


@router.delete("/api/collections/{collection_id}")
def delete_collection_endpoint(collection_id: str):
    """Deletes the collection only. Its papers stay in the library."""
    from biomni_ui.papers import collections as ui_collections
    from biomni_ui.store import trash

    found = next((c for c in ui_collections.list_collections() if c["id"] == collection_id), None)
    if found is None or not ui_collections.delete(collection_id):
        raise HTTPException(status_code=404, detail="Collection not found")
    trash.put("collection", found["name"], f"{found['count']} papers", {"name": found["name"], "rule": found.get("rule"), "paper_ids": [] if found.get("rule") else found["paper_ids"]})
    return {"ok": True}


@router.get("/api/collections/{collection_id}/papers")
def collection_papers_endpoint(collection_id: str):
    from biomni_ui.papers import collections as ui_collections
    from biomni_ui.papers import papers as ui_papers

    found = [c for c in ui_collections.list_collections() if c["id"] == collection_id]
    if not found:
        raise HTTPException(status_code=404, detail="Collection not found")
    wanted = set(found[0]["paper_ids"])
    rows = [p for p in ui_papers.list_papers(limit=5000) if str(p.get("id")) in wanted]
    return {"collection": found[0], "papers": rows}


@router.post("/api/papers/preview")
def preview_papers_to_save(body: PaperPreviewIn):
    """What saving these PMIDs, DOIs or links would add, with the ones the library already has marked. Nothing is saved."""
    srv = _srv()
    from biomni_ui.papers import checks

    return {"items": checks.preview(body.text, srv.resolver)}


@router.post("/api/papers/check-retractions")
def check_papers_for_retractions(body: PaperIdsIn):
    """Ask Crossref whether the papers (by their DOI) were retracted, corrected or put under an expression of concern. Started by the user."""
    from biomni_ui.papers import checks

    return {"results": checks.check_retractions(body.ids)}


@router.post("/api/papers/complete-details")
def complete_paper_details(body: PaperIdsIn):
    """Fill in the abstract, volume, issue, pages and publisher a saved paper is missing, from its DOI or PMID. Nothing already there is changed."""
    srv = _srv()
    from biomni_ui.papers import checks

    return {"results": checks.complete_details(body.ids, srv.resolver)}


@router.post("/api/papers/verify-authors")
def verify_paper_authors(body: PaperIdsIn):
    """Replace the guessed author names of these papers by the names their DOI or PMID gives, when the two lists describe the same authors."""
    srv = _srv()
    from biomni_ui.papers import checks

    return {"results": checks.verify_all(body.ids, srv.resolver)}


@router.post("/api/papers/merge")
def merge_saved_papers(body: PaperMergeIn):
    from biomni_ui.papers import papers as ui_papers

    try:
        paper = ui_papers.merge(body.keep, body.drop)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if paper is None:
        raise HTTPException(status_code=404, detail="One of the two papers does not exist")
    return {"paper": paper}


@router.get("/api/patent-keys")
def get_patent_keys():
    """Which patent sources have a token (only a short hint of it is shown)."""
    from biomni_ui.papers import patents

    return patents.status()


@router.put("/api/patent-keys")
def put_patent_keys(body: PatentKeyIn):
    from biomni_ui.papers import patents

    try:
        return patents.set_token("lens", body.lens_token)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/api/papers/{paper_id}/card")
def get_paper_card(paper_id: str):
    from biomni_ui.papers import paper_cards

    return {"card": paper_cards.get(paper_id)}


@router.post("/api/papers/{paper_id}/card")
def make_paper_card(paper_id: str):
    """Write the key-facts card from the paper's saved full text (the model reads it once; the user can then correct it)."""
    srv = _srv()
    from biomni_ui.papers import paper_cards

    llm = srv._helper_llm()
    if llm is None:
        raise HTTPException(status_code=400, detail="Connect a model first (Settings → Models); the card is written by it.")
    try:
        return {"card": paper_cards.make(paper_id, llm)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.put("/api/papers/{paper_id}/card")
def edit_paper_card(paper_id: str, body: dict = Body(...)):
    from biomni_ui.papers import paper_cards, papers as ui_papers

    card = paper_cards.edit(paper_id, body)
    if card is None:
        raise HTTPException(status_code=404, detail="No card for this paper yet. Make one first.")
    ui_papers._index(paper_id)
    return {"card": card}


@router.delete("/api/papers/{paper_id}/card")
def delete_paper_card(paper_id: str):
    from biomni_ui.papers import paper_cards, papers as ui_papers

    if not paper_cards.delete(paper_id):
        raise HTTPException(status_code=404, detail="No card for this paper")
    ui_papers._index(paper_id)
    return {"ok": True}


@router.get("/api/paper-settings")
def get_papers_config():
    from biomni_ui.papers import papers as ui_papers

    return ui_papers.public_config()


@router.put("/api/paper-settings")
def put_papers_config(body: PaperConfigIn):
    from biomni_ui.papers import papers as ui_papers

    try:
        return ui_papers.save_config(body.model_dump(exclude_unset=True))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/api/papers/zotero/test")
def test_zotero():
    from biomni_ui.papers import zotero_sync

    try:
        return zotero_sync.test_connection()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/api/papers/cite")
def cite_saved_papers(ids: str, style: str = "apa"):
    """The references of the chosen papers in a citation style, as plain text and as HTML (italics kept, for pasting into Word)."""
    from biomni_ui.papers import csl_render
    from biomni_ui.papers import papers as ui_papers

    chosen = [i for i in ids.split(",") if i.strip()][:2000]
    if not chosen:
        raise HTTPException(status_code=400, detail="Choose at least one paper.")
    rows = ui_papers.list_papers(limit=5000, ids=chosen)
    order = {pid: i for i, pid in enumerate(chosen)}
    rows.sort(key=lambda r: order.get(r["id"], 0))
    try:
        text = csl_render.render(rows, style)
        html = csl_render.render(rows, style, html=True)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"style": style, "count": len(rows), "text": "\n".join(text), "html": "<br>\n".join(html)}


@router.post("/api/papers/zotero/pull")
def pull_from_zotero(body: ZoteroPullIn):
    """Bring the newest items of the user's Zotero library into the paper library. Papers already in the library are not saved twice."""
    from biomni_ui.papers import zotero_sync

    try:
        return zotero_sync.pull(body.limit, body.project_id, with_pdfs=body.with_pdfs)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/api/papers/zotero/push")
def push_to_zotero(body: ZoteroPushIn):
    """Copy papers to the user's Zotero library: the ones listed, or all of a project or conversation."""
    srv = _srv()
    from biomni_ui.papers import papers as ui_papers
    from biomni_ui.papers import zotero_sync

    ids = list(body.paper_ids)
    lv, rid = _paper_scope(body.level, body.ref_id)
    if not ids and lv:
        ids = [p["id"] for p in ui_papers.list_papers(level=lv, ref_id=rid, limit=200)]
    if not ids:
        raise HTTPException(status_code=400, detail="Choose the papers to push.")
    try:
        results = zotero_sync.push(ids)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"results": results, "pushed": sum(r["status"] == "pushed" for r in results)}


@router.get("/api/papers/{paper_id}/structure")
def paper_structure(paper_id: str, format: str = "json"):
    """P2-3: the structure of a saved paper's PDF: sections, tables with their captions, figure captions, and the text in reading order.
    `format=markdown` gives just the text (headings, body and tables as Markdown)."""
    from fastapi.responses import PlainTextResponse

    from biomni_ui.core import pdf_structure
    from biomni_ui.papers import papers as ui_papers

    pdf = ui_papers.pdf_file(paper_id)
    if pdf is None:
        raise HTTPException(status_code=404, detail="This paper has no saved PDF.")
    try:
        result = pdf_structure.extract(str(pdf))
    except Exception as e:  # a damaged or protected file
        raise HTTPException(status_code=422, detail=f"The PDF could not be read ({type(e).__name__}).") from e
    if format == "markdown":
        return PlainTextResponse(result["text"], media_type="text/markdown; charset=utf-8")
    return result


@router.get("/api/papers/graph")
def paper_citation_graph(id: str, limit: int = 15):
    """P1-6: what a paper cites and what cites it (OpenAlex), one hop each way. `id` is a DOI, a PMID or an OpenAlex id; ask again with
    another node's id to make it the centre."""
    from biomni_ui.papers import citation_graph

    try:
        return citation_graph.graph(id, limit)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:  # OpenAlex unreachable or slow: say so, the library itself is unaffected
        raise HTTPException(status_code=502, detail=f"OpenAlex could not be reached ({type(e).__name__}).") from e


@router.get("/api/papers/export")
def export_saved_papers(format: str = "bibtex", status: str | None = None, level: str = "", ref_id: str = "", ids: str = "", inline: bool = False):
    """The library (or one status, one project or conversation, or the papers in `ids`, comma separated) as BibTeX, RIS, CSL-JSON, GB/T 7714, APA,
    IEEE, Vancouver or Harvard. `inline=true` shows it in the page (to copy citations) instead of downloading a file."""
    srv = _srv()
    from fastapi.responses import Response

    from biomni_ui.papers import papers as ui_papers

    fmt = {"bibtex": "bibtex", "bib": "bibtex", "ris": "ris", "csl": "csl", "csl-json": "csl", "gbt": "gbt", "gb/t": "gbt", "gb/t7714": "gbt"}.get(format.lower(), format.lower())
    lv, rid = _paper_scope(level, ref_id)
    chosen = [i for i in ids.split(",") if i.strip()][:2000] if ids.strip() else None
    try:
        text, media, ext = ui_papers.export(fmt, status, lv, rid, ids=chosen)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    disposition = "inline" if inline else f'attachment; filename="papers.{ext}"'
    return Response(content=text, media_type=media, headers={"Content-Disposition": disposition})


@router.get("/api/institutional-access")
def get_institutional_access():
    from biomni_ui.papers import institutional

    return institutional.load()


@router.put("/api/institutional-access")
def put_institutional_access(body: InstitutionalIn):
    from biomni_ui.papers import institutional

    try:
        return institutional.save(body.model_dump())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/api/institutional-access/resolve")
def resolve_institutional_access(doi: str = "", pmid: str = "", url: str = ""):
    from biomni_ui.papers import institutional

    return institutional.resolve_links(doi=doi, pmid=pmid, url=url)


@router.post("/api/literature/expand-citations")
def expand_citations_api(body: ExpandCitationsIn):
    from biomni_ui.tools import fast_connectors

    t0 = time.perf_counter()
    res = fast_connectors.call_connector(
        "expand_citations",
        {"doi": body.doi, "n_backward": body.n_backward, "n_forward": body.n_forward},
    )
    return {"elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1), **(res if isinstance(res, dict) else {"result": res})}


@router.post("/api/literature/verify-dois")
def verify_dois_api(body: VerifyDoisIn):
    from biomni_ui.tools import fast_connectors

    t0 = time.perf_counter()
    res = fast_connectors.call_connector("verify_dois", {"dois": body.dois})
    return {"elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1), **(res if isinstance(res, dict) else {"result": res})}


@router.post("/api/literature/screen")
def screen_papers_api(body: ScreenPapersIn):
    from biomni_ui.papers import screening

    t0 = time.perf_counter()
    res = screening.screen_papers(body.papers, body.criterion, max_workers=max(1, min(body.max_workers, 8)))
    return {"elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1), **res}
