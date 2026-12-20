"""Modular knowledge base, library folders, categories, templates, trash, CSL styles, and Notion routes."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

router = APIRouter(tags=["library"])


def _srv() -> Any:
    import biomni_ui.server as srv

    return srv


_INLINE_TYPES = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp",
                 ".txt": "text/plain; charset=utf-8", ".md": "text/plain; charset=utf-8", ".csv": "text/plain; charset=utf-8", ".tsv": "text/plain; charset=utf-8",
                 ".json": "text/plain; charset=utf-8", ".html": "text/plain; charset=utf-8", ".htm": "text/plain; charset=utf-8", ".xml": "text/plain; charset=utf-8"}


def _kb_scope(level: str, ref_id: str) -> tuple[str | None, str | None]:
    if level in ("project", "conversation") and ref_id:
        return level, ref_id
    return None, None


class LibraryTemplateIn(BaseModel):
    title: str = Field(max_length=200)
    group: str = Field(max_length=20)
    prompt: str = Field(max_length=8000)
    yields: str = Field(default="", max_length=400)


class KbLinkIn(BaseModel):
    id: str = Field(min_length=3, max_length=600)
    level: str = Field(max_length=20)
    ref_id: str = Field(min_length=1, max_length=80)


class NotionTokenIn(BaseModel):
    token: str = Field(default="", max_length=300)


class CslStyleIn(BaseModel):
    xml: str = Field(min_length=20, max_length=1024 * 1024)


class LibraryIn(BaseModel):
    path: str = Field(min_length=1, max_length=500)  # a full path of a folder; with `create`, also just the name of a new folder
    name: str = Field(default="", max_length=80)
    category: str = Field(default="other", min_length=1, max_length=40)
    create: bool = False  # make the folder when it does not exist (a plain name becomes a new folder in the category's own folder)


class LibraryNameIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class LibraryCategoryIn(BaseModel):
    name: str = Field(default="", max_length=40)


class LibraryMoveIn(BaseModel):
    category: str = Field(min_length=1, max_length=40)


class CategoryTopIn(BaseModel):
    top: bool


class LibraryMetaIn(BaseModel):
    rel: str = Field(min_length=1, max_length=500)
    starred: bool | None = None
    note: str | None = Field(default=None, max_length=2000)


class LibraryPathsIn(BaseModel):
    root: str | None = Field(default=None, max_length=600)  # the main library folder ("" goes back to the default)
    category: str | None = Field(default=None, max_length=60)  # a sub-library, with the folder for its imported files in `path` ("" goes back to the default)
    extra: str | None = Field(default=None, max_length=30)  # "sites" or "research_templates": the folder of the websites or of the research templates, in `path`
    path: str = Field(default="", max_length=600)


class PickFolderIn(BaseModel):
    start: str = Field(default="", max_length=600)
    title: str = Field(default="Choose a folder", max_length=120)


class LibraryImportIn(BaseModel):
    category: str = Field(min_length=1, max_length=60)
    source: str = Field(min_length=1, max_length=600)
    name: str = Field(default="", max_length=200)


class SaveUrlIn(BaseModel):
    url: str = Field(min_length=8, max_length=2000)
    category: str = Field(default="", max_length=60)  # empty: regulations for a regulator's site, else other materials
    title: str = Field(default="", max_length=200)
    note: str = Field(default="", max_length=1000)
    attachments: bool = True  # also save the documents attached to a page


class CategoryOrderIn(BaseModel):
    ids: list[str] = Field(max_length=200)


class ProjectLinkIn(BaseModel):
    kind: str = Field(max_length=20)  # "library" (a folder of a category) or "site"
    ref: str = Field(min_length=1, max_length=80)
    project: str = Field(min_length=1, max_length=80)
    on: bool = True


@router.get("/api/library/templates")
def list_library_templates():
    """The templates the user saved in the library (the built-in ones are in the web app)."""
    from biomni_ui.papers import library_templates as ui_templates

    return {"templates": ui_templates.list_templates()}


@router.post("/api/library/templates")
def create_library_template(body: LibraryTemplateIn):
    from biomni_ui.papers import library_templates as ui_templates

    try:
        return ui_templates.create(body.title, body.group, body.prompt, body.yields)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.put("/api/library/templates/{template_id}")
def update_library_template(template_id: str, body: LibraryTemplateIn):
    from biomni_ui.papers import library_templates as ui_templates

    try:
        out = ui_templates.update(template_id, body.title, body.group, body.prompt, body.yields)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if out is None:
        raise HTTPException(status_code=404, detail="Template not found")
    return out


@router.delete("/api/library/templates/{template_id}")
def delete_library_template(template_id: str):
    from biomni_ui.papers import library_templates as ui_templates
    from biomni_ui.store import trash

    found = next((t for t in ui_templates.list_templates() if t["id"] == template_id), None)
    if found is None or not ui_templates.delete(template_id):
        raise HTTPException(status_code=404, detail="Template not found")
    trash.put("template", found["title"], found.get("yields", ""), {k: found[k] for k in ("title", "group", "prompt", "yields")})
    return {"ok": True}


@router.get("/api/library/trash")
def get_library_trash():
    """回收站: everything deleted from the library (papers, folders, files, websites, templates, collections), newest first."""
    from biomni_ui.store import trash

    return {"items": trash.listing()}


@router.delete("/api/library/trash")
def empty_library_trash():
    """Deletes everything in the trash for good."""
    from biomni_ui.store import trash

    return {"deleted": trash.empty()}


@router.post("/api/library/trash/{tid}/restore")
def restore_from_library_trash(tid: str):
    from biomni_ui.store import trash

    try:
        return trash.restore(tid)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e


@router.delete("/api/library/trash/{tid}")
def purge_from_library_trash(tid: str):
    """Deletes one thing in the trash for good."""
    from biomni_ui.store import trash

    if not trash.purge(tid):
        raise HTTPException(status_code=404, detail="That is not in the trash.")
    return {"ok": True}


@router.get("/api/kb/search")
def kb_search(q: str = "", kind: str = "", level: str = "", ref_id: str = "", limit: int = 30):
    srv = _srv()
    from biomni_ui.store import kb

    lv, rid = _kb_scope(level, ref_id)
    return {"results": kb.search(q, kind=kind, level=lv, ref_id=rid, limit=max(1, min(limit, 100)))}


@router.get("/api/kb/items")
def kb_items(kind: str = "", level: str = "", ref_id: str = "", limit: int = 200):
    srv = _srv()
    from biomni_ui.store import kb

    lv, rid = _kb_scope(level, ref_id)
    return kb.items(kind=kind, level=lv, ref_id=rid, limit=max(1, min(limit, 500)))


@router.get("/api/kb/item")
def kb_item(id: str):
    from biomni_ui.store import kb

    try:
        row = kb.get(id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if row is None:
        raise HTTPException(status_code=404, detail="No such item")
    return {**row, "links": kb.links_of(id)}


@router.get("/api/kb/text")
def kb_text(id: str):
    from fastapi.responses import PlainTextResponse

    from biomni_ui.store import kb

    try:
        body = kb.text(id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return PlainTextResponse(body[:200000])


@router.post("/api/kb/links")
def kb_link(body: KbLinkIn):
    from biomni_ui.store import kb

    try:
        ok = kb.link(body.id, body.level, body.ref_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if not ok:
        raise HTTPException(status_code=404, detail="No such item")
    return {"links": kb.links_of(body.id)}


@router.delete("/api/kb/links")
def kb_unlink(id: str, level: str, ref_id: str):
    from biomni_ui.store import kb

    try:
        kb.unlink(id, level, ref_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"links": kb.links_of(id)}


@router.post("/api/kb/rebuild")
def kb_rebuild():
    """Rebuild the index from the papers, the folders and the Notion pages (nothing is removed from them)."""
    from biomni_ui.store import kb

    return kb.rebuild()


@router.get("/api/notion")
def notion_status():
    from biomni_ui.store import notion

    return notion.status()


@router.put("/api/notion/token")
def notion_connect(body: NotionTokenIn):
    """Checks the integration token with Notion and keeps it on this computer. The token is never sent back."""
    from biomni_ui.store import notion

    try:
        return notion.connect(body.token)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/api/notion/sync")
def notion_sync():
    """Starts reading the shared pages in the background. The page polls GET /api/notion for the progress."""
    from biomni_ui.store import notion

    try:
        return notion.start_sync()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.delete("/api/notion")
def notion_disconnect():
    """Forgets the token and the local copies of the pages. Nothing in Notion changes."""
    from biomni_ui.store import notion

    try:
        return notion.disconnect()
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e


@router.get("/api/library/csl-styles")
def list_csl_styles(q: str = "", limit: int = 40):
    """The citation styles: the ones researchers ask for most, the user's own, and a search over all ~10,000 (APA, Nature, GB/T 7714, a journal's own…)."""
    from biomni_ui.papers import csl_render

    if not csl_render.available():
        return {"available": False, "common": [], "mine": [], "results": [], "total": 0}
    return {"available": True, "common": csl_render.common(), "mine": csl_render.mine(), "results": csl_render.search(q, max(1, min(limit, 200))),
            "total": len(csl_render.catalog())}


@router.post("/api/library/csl-styles")
def add_csl_style(body: CslStyleIn):
    """Keep a .csl style file of the user's own (a journal's style that is not in the package). It is checked on a sample paper first."""
    from biomni_ui.papers import csl_render

    try:
        return csl_render.add_style(body.xml)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.delete("/api/library/csl-styles/{style_id}")
def delete_csl_style(style_id: str):
    from biomni_ui.papers import csl_render

    if not csl_render.remove_style(style_id):
        raise HTTPException(status_code=404, detail="No such style of your own")
    return {"ok": True}


@router.get("/api/library/categories")
def get_library_categories():
    from biomni_ui.store import libraries

    return {"categories": libraries.categories()}


@router.post("/api/library/categories")
def add_library_category(body: LibraryCategoryIn):
    from biomni_ui.store import libraries

    try:
        return {"category": libraries.add_category(body.name), "categories": libraries.categories()}
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@router.put("/api/library/categories/{cid}")
def rename_library_category(cid: str, body: LibraryCategoryIn):
    from biomni_ui.store import libraries

    try:
        if not libraries.rename_category(cid, body.name):
            raise HTTPException(status_code=404, detail="No such category")
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return {"categories": libraries.categories()}


@router.put("/api/library/categories/{cid}/top")
def set_library_category_top(cid: str, body: CategoryTopIn):
    """Lift a category to the library's top level (beside the paper library) or put it back under Other materials."""
    from biomni_ui.store import libraries

    if not libraries.set_category_top(cid, body.top):
        raise HTTPException(status_code=404, detail="No such category")
    return {"categories": libraries.categories()}


@router.delete("/api/library/categories/{cid}")
def delete_library_category(cid: str):
    from biomni_ui.store import libraries

    try:
        if not libraries.delete_category(cid):
            raise HTTPException(status_code=404, detail="No such category")
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return {"categories": libraries.categories(), "libraries": libraries.libraries()}


@router.put("/api/libraries/{lib_id}")
def move_library(lib_id: str, body: LibraryMoveIn):
    """Moves a folder to another category."""
    from biomni_ui.store import libraries

    try:
        if not libraries.set_category(lib_id, body.category):
            raise HTTPException(status_code=404, detail="No such library")
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return {"libraries": libraries.libraries()}


@router.post("/api/system/pick-folder")
def pick_folder(body: PickFolderIn, request: Request):
    """Opens the system folder dialog on this computer and returns the folder chosen ("" when it was closed). Only for the page on this computer: the dialog would open on a desktop
    nobody at the other device can see."""
    from biomni_ui.core import folder_picker

    if not request.client or request.client.host not in ("127.0.0.1", "::1", "localhost"):
        raise HTTPException(status_code=403, detail="The folder dialog opens on the computer that runs the app. Type the path instead.")
    try:
        return {"path": folder_picker.pick(body.start, body.title)}
    except RuntimeError as e:
        raise HTTPException(status_code=501, detail=str(e)) from e


@router.get("/api/library/paths")
def get_library_paths():
    """The main library folder, and the folder of each sub-library: what Library home shows and the agent is told."""
    from biomni_ui.store import libraries

    libraries.ensure_extras()
    return libraries.paths()


@router.put("/api/library/paths")
def put_library_paths(body: LibraryPathsIn):
    from biomni_ui.store import libraries

    try:
        if body.root is not None:
            libraries.set_root(body.root)
        if body.extra:
            libraries.set_extra_path(body.extra, body.path)
        if body.category:
            return libraries.set_category_path(body.category, body.path)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return libraries.paths()


@router.get("/api/library-import-targets")
def library_import_targets():
    """For each category of the library: the folder that receives the files imported into it, and the folder that would be made when it has none."""
    from biomni_ui.store import libraries

    out = []
    for c in libraries.categories():
        target = libraries.import_target(c["id"], create=False)
        out.append({"category": c["id"], "name": c["name"], "target": target, "default_path": str(libraries.default_import_path(c["id"]))})
    return {"targets": out}


@router.put("/api/libraries/{lib_id}/import-target")
def set_library_import_target(lib_id: str):
    """Make this folder the one that receives the files imported into its category."""
    from biomni_ui.store import libraries

    if not libraries.set_import_target(lib_id):
        raise HTTPException(status_code=404, detail="No such library folder")
    return {"ok": True}


@router.post("/api/libraries/import")
def import_into_library(body: LibraryImportIn):
    """Copy a file into a category of the library (its import folder) and index it."""
    from biomni_ui.store import libraries

    try:
        return libraries.import_file(body.category, body.source, body.name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/api/libraries/save-url")
def save_url_into_library(body: SaveUrlIn):
    """Keep a web page, a regulation or a document from the web in the library, with its address and date (web_save.py). Public addresses only."""
    from biomni_ui.store import web_save

    try:
        return web_save.save_url(body.url, body.category, body.title, body.note, body.attachments)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/api/libraries/upload")
async def upload_into_library(category: str = Query(min_length=1, max_length=60), subdir: str = Query("", max_length=400), file: UploadFile = File(...)):
    """A file dragged onto the library (or chosen with Add file): saved into the category's import folder, under `subdir` when a whole folder was dropped, and indexed."""
    srv = _srv()
    import tempfile

    from biomni_ui.store import libraries

    try:
        name = srv.files.safe_upload_name(file.filename or "")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / name
        size = 0
        with src.open("wb") as f:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > srv.files.MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="File is larger than 100 MB")
                f.write(chunk)
        try:
            return libraries.import_file(category, str(src), name, subdir=subdir)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e


@router.put("/api/library/categories-order")
def order_library_categories(body: CategoryOrderIn):
    """The order of the categories, as dragged in the library's left column."""
    from biomni_ui.store import libraries

    return {"categories": libraries.reorder_categories(body.ids)}


@router.get("/api/libraries/{lib_id}/file")
def library_file(lib_id: str, rel: str = Query(min_length=1, max_length=500), download: bool = False):
    """One file of a library folder, to open or download. Only files inside the folder the user added; a page (HTML) is sent as plain text so
    nothing in it can run."""
    srv = _srv()
    from biomni_ui.store import libraries

    target = libraries.file_path(lib_id, rel)
    if target is None:
        raise HTTPException(status_code=404, detail="That file is not in this library")
    from biomni_ui.store import capabilities as _use, kb as _kb

    _use.record_user_open(_kb.file_item(lib_id, rel))  # the user opened it
    media = _INLINE_TYPES.get(target.suffix.lower())
    if download or media is None:
        return FileResponse(target, filename=target.name, headers={"X-Content-Type-Options": "nosniff"})
    return FileResponse(target, media_type=media, headers={"X-Content-Type-Options": "nosniff", "Content-Disposition": "inline"})


@router.get("/api/libraries/{lib_id}/text")
def library_file_text(lib_id: str, rel: str = Query(min_length=1, max_length=500), chars: int = Query(default=20000, ge=1000, le=60000)):
    """The start of a file's text, for the preview."""
    from biomni_ui.store import libraries

    try:
        return libraries.excerpt(lib_id, rel, chars)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.put("/api/libraries/{lib_id}/meta")
def library_file_meta(lib_id: str, body: LibraryMetaIn):
    """Star a file or write a note on it."""
    from biomni_ui.store import libraries

    try:
        return libraries.set_meta(lib_id, body.rel, body.starred, body.note)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.get("/api/libraries/{lib_id}/files")
def list_library_files(lib_id: str):
    from biomni_ui.store import libraries

    if not any(x["id"] == lib_id for x in libraries.libraries()):
        raise HTTPException(status_code=404, detail="No such library")
    return {"files": libraries.files(lib_id)}


@router.get("/api/project-links")
def get_project_links(project: str = Query(min_length=1, max_length=80)):
    """What a project uses of the master library (level 1 of the library): the ids of its folders and websites. Its papers are kept with the papers."""
    from biomni_ui.store import project_links

    return project_links.of_project(project)


@router.put("/api/project-links")
def put_project_link(body: ProjectLinkIn):
    from biomni_ui.store import project_links

    try:
        return project_links.set_link(body.kind, body.ref, body.project, body.on)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/api/libraries")
def get_libraries():
    from biomni_ui.store import libraries

    return {"libraries": libraries.libraries()}


@router.post("/api/libraries")
def add_library(body: LibraryIn):
    """Add a folder on this computer as a file library and index it."""
    from biomni_ui.store import libraries

    try:
        return libraries.add(body.path, body.name, body.category, body.create)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@router.put("/api/libraries/{lib_id}/name")
def rename_library(lib_id: str, body: LibraryNameIn):
    """Gives a folder another name in the app (the folder on disk keeps its name)."""
    from biomni_ui.store import libraries

    try:
        if not libraries.rename(lib_id, body.name):
            raise HTTPException(status_code=404, detail="No such library")
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return {"libraries": libraries.libraries()}


@router.post("/api/libraries/sync")
def sync_libraries():
    """Reads every folder of the library again (new and changed files are indexed, removed ones dropped), so the library home shows what is on disk now."""
    from biomni_ui.store import libraries

    for lib in libraries.libraries():
        try:
            libraries.reindex(lib["id"])
        except (ValueError, OSError):
            continue  # a folder that is gone is left in the list, so that the person can see it and decide
    return {"libraries": libraries.libraries(), "categories": libraries.categories()}


@router.delete("/api/libraries/{lib_id}/file")
def delete_library_file(lib_id: str, rel: str = Query(min_length=1, max_length=500)):
    """Deletes a file of a library folder: it goes to the library's trash and can be brought back."""
    from biomni_ui.store import libraries

    try:
        return libraries.delete_file(lib_id, rel)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.post("/api/libraries/{lib_id}/reindex")
def reindex_library(lib_id: str):
    from biomni_ui.store import libraries

    try:
        counts = libraries.reindex(lib_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    return {"counts": counts, "libraries": libraries.libraries()}


@router.delete("/api/libraries/{lib_id}")
def delete_library(lib_id: str):
    from biomni_ui.store import libraries, trash

    lib = next((x for x in libraries.libraries() if x["id"] == lib_id), None)
    if lib is None or not libraries.remove(lib_id):
        raise HTTPException(status_code=404, detail="No such library")
    trash.put("folder", lib["name"], lib["path"], {"name": lib["name"], "path": lib["path"], "category": lib["category"], "files": lib.get("files", 0)})
    from biomni_ui.store import project_links

    project_links.forget("library", lib_id)
    return {"libraries": libraries.libraries()}


@router.get("/api/libraries/search")
def search_libraries(q: str = Query(default="", max_length=200), limit: int = Query(default=10, ge=1, le=30), category: str = Query(default="", max_length=40),
                     library_id: str = Query(default="", max_length=40)):
    from biomni_ui.store import libraries

    return {"results": libraries.search(q, limit, category, library_id)}
