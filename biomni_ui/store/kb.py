"""The knowledge base: the papers the user saved, the files in the folders the user added, and the Notion pages the user shared,
searched, read and scoped together.

Each paper, file and Notion page is one item of the knowledge base. The papers keep their own table (papers.py), the folders keep theirs
(libraries.py) and the Notion pages keep theirs (notion.py); the knowledge base is one searchable index over all of them, kept up to date
by those modules when something changes, and rebuilt from them whenever it is missing. So nothing is lost if the index is deleted, and
the existing pages keep working.

Search uses SQLite's FTS5 with the trigram tokenizer, so Chinese and English words of three or more characters are found inside text.
Shorter words are matched by a plain substring scan. Scope is the same for every item: the whole knowledge base, one project, or one
conversation (kb_links).
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

from biomni_ui.store import notes

KINDS = ("paper", "file", "page", "site")
LEVELS = ("project", "conversation")
BODY_CHARS = 60000  # text kept per item for search (the same limit the files already use)
DOC_SUFFIXES = (".pdf", ".txt", ".md")  # what the answer tool can read directly


def _db():
    return notes._connect()


# ---- item ids ---------------------------------------------------------------------------------------------------------------

def paper_item(paper_id: str) -> str:
    return f"paper:{paper_id}"


def file_item(library_id: str, rel: str) -> str:
    return f"file:{library_id}:{rel}"


def page_item(page_id: str) -> str:
    return f"page:{page_id}"


def site_item(site_id: str) -> str:
    return f"site:{site_id}"


def parse_item(item_id: str) -> tuple[str, str, str]:
    """(kind, id, rel): ('paper', paper id, ''), ('page', Notion page id, '') or ('file', library id, path inside the library).
    Raises ValueError otherwise."""
    kind, _, rest = (item_id or "").partition(":")
    if kind in ("paper", "page", "site") and rest:
        return kind, rest, ""
    if kind == "file":
        lib, _, rel = rest.partition(":")
        if lib and rel:
            return "file", lib, rel
    raise ValueError("Not a knowledge base item id.")


# ---- writing the index --------------------------------------------------------------------------------------------------------

def _put(db, item_id: str, kind: str, title: str, subtitle: str, body: str, ref: str, source: str) -> None:
    db.execute(
        "INSERT INTO kb_items (id, kind, title, subtitle, body, ref, source, updated) VALUES (?,?,?,?,?,?,?,?) "
        "ON CONFLICT(id) DO UPDATE SET kind=excluded.kind, title=excluded.title, subtitle=excluded.subtitle, body=excluded.body, "
        "ref=excluded.ref, source=excluded.source, updated=excluded.updated",
        (item_id, kind, title[:400], subtitle[:400], body[:BODY_CHARS], ref[:400], source, time.time()),
    )
    db.execute("DELETE FROM kb_fts WHERE item_id = ?", (item_id,))
    db.execute("INSERT INTO kb_fts (item_id, title, body) VALUES (?,?,?)", (item_id, title[:400], body[:BODY_CHARS]))


def _drop(db, item_id: str) -> None:
    db.execute("DELETE FROM kb_items WHERE id = ?", (item_id,))
    db.execute("DELETE FROM kb_fts WHERE item_id = ?", (item_id,))
    db.execute("DELETE FROM kb_links WHERE item_id = ?", (item_id,))


def _paper_text(paper_id: str) -> str:
    from biomni_ui.papers import papers

    path = papers.text_file(paper_id)
    if path is not None:
        return path.read_text(encoding="utf-8", errors="replace")
    pdf = papers.pdf_file(paper_id)
    if pdf is not None:
        from biomni_ui.store import libraries

        return libraries._text_of(pdf, "pdf")
    return ""


def _write_paper(db, paper_id: str) -> None:
    from biomni_ui.papers import papers

    row = db.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
    item = paper_item(paper_id)
    if row is None:
        _drop(db, item)
        return
    who = papers.authors_of(row["authors"] or "")
    names = ", ".join(who[:3]) + (" et al." if len(who) > 3 else "")
    subtitle = " · ".join(x for x in (names, row["journal"] or "", row["year"] or "") if x)
    tags = (row["tags"] or "").replace(",", " ")
    from biomni_ui.papers import paper_cards

    body = "\n".join(x for x in (row["note"] or "", row["abstract"] or "", tags, paper_cards.card_text(paper_id), _paper_text(paper_id)) if x)
    _put(db, item, "paper", row["title"] or row["url"] or paper_id, subtitle, body, row["doi"] or row["url"] or "", "papers")
    db.execute("DELETE FROM kb_links WHERE item_id = ?", (item,))
    for link in db.execute("SELECT level, ref_id FROM paper_links WHERE paper_id = ?", (paper_id,)).fetchall():
        db.execute("INSERT OR IGNORE INTO kb_links (item_id, level, ref_id, added) VALUES (?,?,?,?)", (item, link["level"], link["ref_id"], time.time()))


def upsert_site(site_id: str) -> None:
    """Index one site of the directory: its title, address, note, tags and the question that found it."""
    from biomni_ui.store import sites

    s = sites.get(site_id)
    db = _db()
    try:
        if s is None:
            _drop(db, site_item(site_id))
        else:
            body = "\n".join(x for x in (s["note"], " ".join(s["tags"]), s["kind"], s["source_prompt"], s["host"]) if x)
            _put(db, site_item(site_id), "site", s["title"] or s["host"], s["url"], body, s["url"], "sites")
        db.commit()
    finally:
        db.close()


def remove_site(site_id: str) -> None:
    db = _db()
    try:
        _drop(db, site_item(site_id))
        db.commit()
    finally:
        db.close()


def upsert_paper(paper_id: str) -> None:
    db = _db()
    try:
        _write_paper(db, paper_id)
        db.commit()
    finally:
        db.close()


def remove_paper(paper_id: str) -> None:
    db = _db()
    try:
        _drop(db, paper_item(paper_id))
        db.commit()
    finally:
        db.close()


def write_notion_page(db, page_id: str) -> None:
    """Index one Notion page from its stored row and its text file (called by notion.py, inside its own transaction)."""
    from biomni_ui.store import notion

    row = db.execute("SELECT * FROM notion_pages WHERE id = ?", (page_id,)).fetchone()  # read through the caller's connection
    item = page_item(page_id)
    if row is None:
        _drop(db, item)
        return
    path = notion.file_of(dict(row))
    body = path.read_text(encoding="utf-8", errors="replace") if path is not None and path.is_file() else ""
    where = "database row" if row["parent"] == "database" else "page"
    subtitle = " · ".join(x for x in ("Notion", where, f"edited {row['edited'][:10]}" if row["edited"] else "") if x)
    _put(db, item, "page", row["title"] or "Untitled", subtitle, body, row["url"] or "", "notion")


def drop_notion_page(db, page_id: str) -> None:
    _drop(db, page_item(page_id))


def _library_row(db, library_id: str):
    return db.execute("SELECT id, name, path FROM libraries WHERE id = ?", (library_id,)).fetchone()


def _write_library(db, library_id: str) -> int:
    lib = _library_row(db, library_id)
    if lib is None:
        db.execute("DELETE FROM kb_items WHERE kind = 'file' AND source = ?", (library_id,))
        return 0
    rows = db.execute("SELECT rel, text FROM library_files WHERE library_id = ?", (library_id,)).fetchall()
    keep = set()
    for r in rows:
        item = file_item(library_id, r["rel"])
        keep.add(item)
        _put(db, item, "file", Path(r["rel"]).name, f"{lib['name']} · {r['rel']}", r["text"] or "", r["rel"], library_id)
    for stale in db.execute("SELECT id FROM kb_items WHERE kind = 'file' AND source = ?", (library_id,)).fetchall():
        if stale["id"] not in keep:
            _drop(db, stale["id"])
    return len(keep)


def sync_library(library_id: str) -> int:
    """Called after a folder is read again. Returns how many files the knowledge base holds for it."""
    db = _db()
    try:
        n = _write_library(db, library_id)
        db.commit()
    finally:
        db.close()
    return n


def remove_library(library_id: str) -> None:
    db = _db()
    try:
        for row in db.execute("SELECT id FROM kb_items WHERE kind = 'file' AND source = ?", (library_id,)).fetchall():
            _drop(db, row["id"])
        db.commit()
    finally:
        db.close()


def rebuild() -> dict[str, int]:
    """Rebuild the whole index from the papers, the folders and the Notion pages. Safe to call at any time.

    The scope links of files and Notion pages are kept (they are the user's choices, not part of the index); a paper's links are
    rebuilt from its own table, and links whose item no longer exists are dropped."""
    db = _db()
    try:
        db.execute("DELETE FROM kb_items")
        db.execute("DELETE FROM kb_fts")
        papers_n = 0
        for row in db.execute("SELECT id FROM papers WHERE trashed = 0").fetchall():
            _write_paper(db, row["id"])
            papers_n += 1
        files_n = 0
        for lib in db.execute("SELECT id FROM libraries").fetchall():
            files_n += _write_library(db, lib["id"])
        pages_n = 0
        for row in db.execute("SELECT id FROM notion_pages").fetchall():
            write_notion_page(db, row["id"])
            pages_n += 1
        sites_n = 0
        for s in db.execute("SELECT * FROM sites").fetchall():
            tags = (s["tags"] or "").replace(",", " ")
            body = "\n".join(x for x in (s["note"], tags, s["kind"], s["source_prompt"], s["host"]) if x)
            _put(db, site_item(s["id"]), "site", s["title"] or s["host"], s["url"], body, s["url"], "sites")
            sites_n += 1
        db.execute("DELETE FROM kb_links WHERE item_id NOT IN (SELECT id FROM kb_items)")
        db.execute("INSERT OR REPLACE INTO kb_meta (key, value) VALUES ('built', ?)", (str(time.time()),))
        db.commit()
    finally:
        db.close()
    return {"papers": papers_n, "files": files_n, "pages": pages_n, "sites": sites_n}


def _ensure() -> None:
    db = _db()
    try:
        built = db.execute("SELECT 1 FROM kb_meta WHERE key = 'built'").fetchone()
    finally:
        db.close()
    if built is None:
        rebuild()


# ---- reading ----------------------------------------------------------------------------------------------------------------

def _words(q: str) -> list[str]:
    seen: list[str] = []
    for w in re.findall(r"[\w一-鿿]+", (q or "").lower()):
        if w not in seen:
            seen.append(w)
    return seen[:8]


def _quote(word: str) -> str:
    return '"' + word.replace('"', '""') + '"'


def _on_clause(kind: str) -> tuple[list[str], list[Any]]:
    """Only the sources whose knowledge plugin is switched on (plugins.py): a switched-off source is not searched or listed."""
    from biomni_ui.skills import plugins

    allowed = list(plugins.knowledge_kinds()) + ["site"]  # the directory of websites has no switch of its own: it is part of the library
    if kind in KINDS:
        return (["kind = ?"], [kind]) if kind in allowed else (["0"], [])
    if not allowed:
        return (["0"], [])
    return ([f"kind IN ({','.join('?' * len(allowed))})"], allowed)


def _scope_clause(level: str | None, ref_id: str | None) -> tuple[str, list[Any]]:
    if level in LEVELS and ref_id:
        return "id IN (SELECT item_id FROM kb_links WHERE level = ? AND ref_id = ?)", [level, ref_id]
    return "", []


def _snippet(text: str, words: list[str]) -> str:
    low = text.lower()
    pos = min((low.find(w) for w in words if low.find(w) >= 0), default=-1)
    if pos < 0:
        return ""
    start = max(0, pos - SNIPPET_BEFORE)
    return " ".join(text[start:pos + SNIPPET_AFTER].split())


SNIPPET_BEFORE = 80
SNIPPET_AFTER = 120


def _use_boost(item_id: str) -> int:
    try:
        from biomni_ui.store import capabilities

        return capabilities.file_boost(item_id)
    except Exception:  # noqa: BLE001 - a ranking aid never stops a search
        return 0


def search(query: str, kind: str = "", level: str | None = None, ref_id: str | None = None, limit: int = 10) -> list[dict[str, Any]]:
    """Items that contain every word of the query, best first. Each has its id, kind, title, subtitle and a snippet."""
    _ensure()
    words = _words(query)
    if not words:
        return []
    db = _db()
    try:
        candidates: set[str] | None = None
        for w in [w for w in words if len(w) >= 3]:
            hits = {r[0] for r in db.execute("SELECT item_id FROM kb_fts WHERE kb_fts MATCH ?", (_quote(w),)).fetchall()}
            candidates = hits if candidates is None else candidates & hits
            if not candidates:
                return []
        where, args = [], []
        clause, cargs = _on_clause(kind)
        where += clause
        args += cargs
        scope, scope_args = _scope_clause(level, ref_id)
        if scope:
            where.append(scope)
            args.extend(scope_args)
        sql = "SELECT id, kind, title, subtitle, body FROM kb_items" + (" WHERE " + " AND ".join(where) if where else "")
        rows = db.execute(sql, args).fetchall()
    finally:
        db.close()
    out = []
    for r in rows:
        if candidates is not None and r["id"] not in candidates:
            continue
        title, subtitle, body = r["title"] or "", r["subtitle"] or "", r["body"] or ""
        whole = f"{title}\n{subtitle}\n{body}".lower()
        if not all(w in whole for w in words):
            continue
        score = sum(whole.count(w) for w in words) + 5 * sum(w in title.lower() for w in words) + _use_boost(r["id"])  # what is read often ranks higher
        out.append({"id": r["id"], "kind": r["kind"], "title": title, "subtitle": subtitle,
                    "snippet": _snippet(body, words) or _snippet(title + " " + subtitle, words), "score": score})
    out.sort(key=lambda x: -x["score"])
    return out[:limit]


def items(kind: str = "", level: str | None = None, ref_id: str | None = None, limit: int = 200) -> dict[str, Any]:
    """The items without a search: newest first, with the counts by kind."""
    _ensure()
    db = _db()
    try:
        where, args = [], []
        clause, cargs = _on_clause(kind)
        where += clause
        args += cargs
        scope, scope_args = _scope_clause(level, ref_id)
        if scope:
            where.append(scope)
            args.extend(scope_args)
        rows = db.execute("SELECT id, kind, title, subtitle, ref, source, updated FROM kb_items"
                          + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY updated DESC LIMIT ?", (*args, int(limit))).fetchall()
        counts = {k: 0 for k in KINDS}
        for r in db.execute("SELECT kind, COUNT(*) AS n FROM kb_items GROUP BY kind"):
            counts[r["kind"]] = int(r["n"])
    finally:
        db.close()
    return {"items": [dict(r) for r in rows], "counts": {**counts, "all": sum(counts.values())}}


def agent_search(query: str, limit: int = 10) -> str:
    """library_search for the agent: the matching items, each with its id and a snippet."""
    rows = search(query, limit=limit)
    seen = {r["id"] for r in rows}
    if len(rows) < limit:
        try:
            from biomni_ui.store import hybrid_memory

            hybrid_hits = hybrid_memory.hybrid_search(
                query,
                note_items=[],
                include_superseded=False,
                limit=limit,
            )
            for h in hybrid_hits:
                if h.get("source") != "kb":
                    continue
                hid = str(h.get("id") or "")
                if not hid or hid in seen:
                    continue
                raw = h.get("raw") or {}
                rows.append({
                    "id": hid,
                    "kind": str(raw.get("kind") or h.get("kind") or "file"),
                    "title": str(raw.get("title") or h.get("title") or ""),
                    "subtitle": str(raw.get("subtitle") or ""),
                    "snippet": str(raw.get("snippet") or h.get("snippet") or ""),
                })
                seen.add(hid)
                if len(rows) >= limit:
                    break
        except Exception:  # noqa: BLE001 - fallback to exact search results
            pass
    if not rows:
        return f"Nothing in the knowledge base matches {query!r}."
    lines = [f"Items in the knowledge base matching {query!r}:"]
    for r in rows[:limit]:
        where = {"paper": "paper", "file": "file", "page": "Notion page"}.get(r["kind"], r["kind"])
        snip = f" — …{r['snippet']}…" if r["snippet"] else ""
        lines.append(f"- [{r['id']}] ({where}) {r['title']} — {r['subtitle']}{snip}")
    return "\n".join(lines)


def has_items() -> bool:
    _ensure()
    db = _db()
    try:
        return db.execute("SELECT 1 FROM kb_items LIMIT 1").fetchone() is not None
    finally:
        db.close()


def get(item_id: str) -> dict[str, Any] | None:
    _ensure()
    db = _db()
    try:
        r = db.execute("SELECT id, kind, title, subtitle, ref, source, updated FROM kb_items WHERE id = ?", (item_id,)).fetchone()
    finally:
        db.close()
    return dict(r) if r else None


def text(item_id: str) -> str:
    """The text of an item: a paper's text (or its note and tags), a Notion page's text, or a file's text as the folder reads it."""
    kind, ident, rel = parse_item(item_id)
    if kind == "paper":
        from biomni_ui.papers import papers

        row = papers.get(ident)
        if row is None:
            return "No such paper in the knowledge base."
        from biomni_ui.papers import paper_cards

        body = _paper_text(ident)
        card = paper_cards.card_text(ident)
        head = f"{row['title']}\n{row.get('authors', '')}\n{row.get('journal', '')} {row.get('year', '')}\n{row.get('doi') or row.get('url', '')}"
        if card:
            head += "\n\n" + card
        return (head + ("\n\n" + body if body else "\n\n(No full text saved for this paper yet.)") + (f"\n\nNote: {row['note']}" if row.get("note") else "")).strip()
    if kind == "site":
        from biomni_ui.store import sites

        return sites.text(ident)
    if kind == "page":
        from biomni_ui.store import notion

        row = notion.get_page(ident)
        if row is None:
            return "No such Notion page in the knowledge base."
        path = notion.file_of(row)
        if path is None or not path.is_file():
            return "(The text of this Notion page is not on this computer. Sync Notion again.)"
        return path.read_text(encoding="utf-8", errors="replace")
    from biomni_ui.store import libraries

    return libraries.read(ident, rel)


def documents(level: str | None = None, ref_id: str | None = None, limit: int = 500) -> list[dict[str, Any]]:
    """The items in a scope that the answer tool can read as a file, with the path and a citation: papers with text or PDF, Notion pages
    with their text, and files of a readable kind."""
    from biomni_ui.store import libraries, notion
    from biomni_ui.papers import papers

    out: list[dict[str, Any]] = []
    for row in items(level=level, ref_id=ref_id, limit=limit)["items"]:
        kind, ident, rel = parse_item(row["id"])
        if kind == "paper":
            p = papers.get(ident)
            path = papers.text_file(ident) or papers.pdf_file(ident)
            if p is None or path is None:
                continue
            cite = _citation(p)
        elif kind == "page":
            n = notion.get_page(ident)
            path = notion.file_of(n) if n else None
            if n is None or path is None or not path.is_file():
                continue
            edited = f", last edited {n['edited'][:10]}" if n.get("edited") else ""
            cite = f"{n['title']}. Notion page{edited}. {n.get('url') or ''}".strip()
        else:
            lib = next((x for x in libraries.libraries() if x["id"] == ident), None)
            if lib is None or not rel.lower().endswith(DOC_SUFFIXES):
                continue
            path = (Path(lib["path"]) / rel)
            if not path.is_file():
                continue
            cite = f"{row['title']}, in {lib['name']} ({rel})"
        out.append({"item_id": row["id"], "path": str(path), "citation": cite, "title": row["title"] or row["id"]})
    return out


def _citation(p: dict[str, Any]) -> str:
    from biomni_ui.papers import papers

    who = papers.authors_of(p.get("authors", ""))
    names = ", ".join(who[:3]) + (" et al." if len(who) > 3 else "")
    journal = f". {p['journal']}" if p.get("journal") else ""
    doi = f" doi:{p['doi']}" if p.get("doi") else ""
    return f"{names or 'Unknown authors'} ({p.get('year') or 'n.d.'}). {p.get('title') or p.get('url')}{journal}.{doi}".strip()


# ---- scope ----------------------------------------------------------------------------------------------------------------

def link(item_id: str, level: str, ref_id: str) -> bool:
    if level not in LEVELS or not (ref_id or "").strip():
        raise ValueError("An item can be linked to a project or a conversation only.")
    kind, ident, _ = parse_item(item_id)
    if get(item_id) is None:
        return False
    if kind == "paper":
        from biomni_ui.papers import papers

        if not papers.link(ident, level, ref_id):
            return False
    db = _db()
    try:
        db.execute("INSERT OR IGNORE INTO kb_links (item_id, level, ref_id, added) VALUES (?,?,?,?)", (item_id, level, ref_id.strip()[:80], time.time()))
        db.commit()
    finally:
        db.close()
    return True


def unlink(item_id: str, level: str, ref_id: str) -> bool:
    kind, ident, _ = parse_item(item_id)
    if kind == "paper":
        from biomni_ui.papers import papers

        papers.unlink(ident, level, ref_id)
    db = _db()
    try:
        cur = db.execute("DELETE FROM kb_links WHERE item_id = ? AND level = ? AND ref_id = ?", (item_id, level, ref_id))
        db.commit()
        return cur.rowcount > 0
    finally:
        db.close()


def links_of(item_id: str) -> list[dict[str, str]]:
    _ensure()
    db = _db()
    try:
        return [{"level": r["level"], "ref_id": r["ref_id"]} for r in db.execute("SELECT level, ref_id FROM kb_links WHERE item_id = ? ORDER BY added", (item_id,))]
    finally:
        db.close()
