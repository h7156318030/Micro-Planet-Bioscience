"""The user's paper library: papers saved from a search, a reference list or a citation, with reading status, tags, a note, the full-text PDF
and the project and conversation each paper belongs to.

Three levels, one library. The whole library holds every saved paper. A paper saved while working in a project or a conversation is also
linked to it, so a project or a conversation can show (and the agent can search) only its own papers. Nothing is removed from the whole
library by linking.

A paper is added by an identifier: a PMID, a DOI, a PubMed link or another link. The title, authors, journal and year come from PubMed or
Crossref through refs.RefResolver, the lookup the answers use, so a saved paper and a cited one read the same.

The PDF is fetched from open-access sources only (fulltext_find.py: Europe PMC, OpenAlex, Semantic Scholar, Unpaywall with an email address, arXiv, bioRxiv). It can be fetched by
hand, for every paper that lacks one, or automatically when a paper is saved (a switch in the paper settings, on by default). A PDF can also be uploaded, attached from a link, or
found in a folder (papers_match.py). The files are kept in the PDF folder (ui_data/papers_pdf unless the person chose another on the library home), named after the paper.

Export writes BibTeX, RIS or CSL-JSON. Author names are split from the stored text: PubMed writes "Smith JA", Crossref writes "J Smith";
both are recognised, and a name that is not split cleanly is written as it is.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote, urlencode

from biomni_ui.store import notes
from biomni_ui.agent import refs
from biomni_ui.papers import authors as AU
from biomni_ui.papers import doctype as DT
from biomni_ui.papers import pdf_names

STATUSES = ("to_read", "reading", "done")
LEVELS = ("project", "conversation")
MAX_NOTE = 4000
MAX_TAGS = 300
MAX_BATCH = 200
MAX_PDF_BYTES = 60 * 1024 * 1024
ROOT = Path(__file__).resolve().parent.parent.parent
_DEFAULT_PDF_DIR = ROOT / "ui_data" / "papers_pdf"
PDF_DIR = _DEFAULT_PDF_DIR  # the default PDF folder; pdf_dir() is the one in use (the person can choose another on the library home)
TEXT_DIR = ROOT / "ui_data" / "papers_text"
CONFIG_FILE = ROOT / "ui_data" / "papers_config.json"
UA = {"User-Agent": "biomni-desk-papers/0.1 (local research use)"}
BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36 biomni-desk"  # many publishers refuse an unknown program but serve their open PDFs to a browser
_PMID = re.compile(r"^(?:pmid:?\s*)?(\d{4,9})$", re.IGNORECASE)
_PUBMED_URL = re.compile(r"pubmed\.ncbi\.nlm\.nih\.gov/(\d{4,9})", re.IGNORECASE)
_DOI = re.compile(r"(?:doi:?\s*|https?://(?:dx\.)?doi\.org/)?(10\.\d{4,9}/\S+)", re.IGNORECASE)
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_ctx = threading.local()
_MIGRATE_LOCK = threading.Lock()


def pdf_dir() -> Path:
    """The folder the PDFs are kept in: the one the person chose (library home, "Paper PDFs"), else ui_data/papers_pdf."""
    if PDF_DIR != _DEFAULT_PDF_DIR:  # a test (or a caller) pointed PDF_DIR somewhere: that stands
        return PDF_DIR
    try:
        from biomni_ui.store import libraries

        chosen = str(libraries._settings().get("paper_pdfs_path") or "").strip()
    except Exception:  # noqa: BLE001 - without the setting the default folder is used
        chosen = ""
    return Path(chosen).expanduser() if chosen else PDF_DIR


def _add_column_safe(db, name: str, kind: str) -> None:
    import sqlite3

    try:
        db.execute(f"ALTER TABLE papers ADD COLUMN {name} {kind}")
        db.commit()
    except sqlite3.OperationalError as e:
        if "duplicate column name" not in str(e).lower():
            raise


def _db():
    """The papers database. A trashed paper keeps its row, marked trashed = 1; older databases get the column when first opened."""
    db = notes._connect()
    with _MIGRATE_LOCK:
        cols = [r[1] for r in db.execute("PRAGMA table_info(papers)").fetchall()]
        if "trashed" not in cols:
            _add_column_safe(db, "trashed", "INTEGER NOT NULL DEFAULT 0")
        for name, kind in (("abstract", "TEXT NOT NULL DEFAULT ''"), ("volume", "TEXT NOT NULL DEFAULT ''"), ("issue", "TEXT NOT NULL DEFAULT ''"),
                           ("pages", "TEXT NOT NULL DEFAULT ''"), ("rating", "INTEGER NOT NULL DEFAULT 0"), ("doc_type", "TEXT NOT NULL DEFAULT 'article-journal'"),
                           ("publisher", "TEXT NOT NULL DEFAULT ''"), ("retraction", "TEXT NOT NULL DEFAULT ''"), ("retraction_checked", "REAL NOT NULL DEFAULT 0")):
            if name not in cols:  # fields a reference manager keeps: the abstract, volume, issue, pages and a star rating
                _add_column_safe(db, name, kind)
        for name, kind in (("ft_checked", "REAL NOT NULL DEFAULT 0"), ("ft_landing", "TEXT NOT NULL DEFAULT ''")):  # when the full text was last looked for, and the paper's own page
            if name not in cols:
                _add_column_safe(db, name, kind)
        if "authors_json" not in cols:
            # Authors become data: each paper's text is split once into family, particle, given and suffix. Names split from text are marked as
            # guesses so the detail pane can ask the user to confirm them.
            _add_column_safe(db, "authors_json", "TEXT NOT NULL DEFAULT ''")
            for r in db.execute("SELECT id, authors FROM papers").fetchall():
                db.execute("UPDATE papers SET authors_json = ? WHERE id = ?", (AU.dumps(AU.parse_list(r["authors"] or "")), r["id"]))
            db.commit()
    return db


def _index(paper_id: str) -> None:
    """Keep the knowledge base index in step with this paper. A failure here never fails the paper operation: the index is rebuilt on use."""
    try:
        from biomni_ui.store import kb

        kb.upsert_paper(paper_id)
    except Exception:
        pass


def _unindex(paper_id: str) -> None:
    try:
        from biomni_ui.store import kb

        kb.remove_paper(paper_id)
    except Exception:
        pass


_resolver: refs.RefResolver | None = None


def default_resolver() -> refs.RefResolver:
    """The same reference lookup and cache the answers use (ui_data/refs_cache.json)."""
    global _resolver
    if _resolver is None:
        _resolver = refs.RefResolver(ROOT / "ui_data" / "refs_cache.json")
    return _resolver


def set_context(conversation_id: str = "", project_id: str = "") -> None:
    """The conversation and project the current task runs in: the agent's saves are linked to them."""
    _ctx.conversation_id = conversation_id or ""
    _ctx.project_id = "" if project_id in ("", "quick") else project_id  # "quick" is the chats outside any project


def context() -> tuple[str, str]:
    return getattr(_ctx, "conversation_id", ""), getattr(_ctx, "project_id", "")


# ---- identifiers -------------------------------------------------------------------------------------------------------

def parse_identifier(text: str) -> tuple[str, str]:
    """('pmid', '12345') | ('doi', '10.x/y') | ('url', 'https://...'). Raises ValueError for anything else."""
    s = (text or "").strip()
    if not s:
        raise ValueError("Give a PMID, a DOI or a link.")
    m = _PMID.match(s)
    if m:
        return "pmid", m.group(1)
    m = _PUBMED_URL.search(s)
    if m:
        return "pmid", m.group(1)
    if s.lower().startswith(("http://", "https://")) and not _DOI.search(s):
        return "url", s
    m = _DOI.search(s)
    if m:
        return "doi", m.group(1).rstrip(".,;)").lower()
    raise ValueError("That is not a PMID, a DOI or a link.")


def split_identifiers(text: str) -> list[str]:
    """One identifier per line, comma, semicolon or space: a pasted list of PMIDs and DOIs becomes separate items."""
    parts = [p.strip() for p in re.split(r"[\n,;，；\s]+", text or "") if p.strip()]
    seen: list[str] = []
    for p in parts:
        if p not in seen:
            seen.append(p)
    return seen[:MAX_BATCH]


def identifiers_to_save(hits: list[dict[str, Any]]) -> str:
    """The identifier of each search hit for saving: its PMID when it has one, else its DOI. One per line, for save_batch."""
    out: list[str] = []
    for h in hits:
        ident = str(h.get("pmid") or "").strip()
        if not ident.isdigit():
            ident = str(h.get("doi") or "").strip()
        if ident and ident not in out:
            out.append(ident)
    return "\n".join(out)


# ---- rows ----------------------------------------------------------------------------------------------------------------

def struct_of(p: dict[str, Any]) -> list[dict[str, Any]]:
    """The authors of a paper record as data: what is stored, or (a record that has none, such as a test fixture) split from its text."""
    stored = p.get("author_list")
    if isinstance(stored, list) and stored and isinstance(stored[0], dict):
        return AU.clean_list(stored)
    stored = AU.loads(p.get("authors_json") or "")
    return stored or AU.parse_list(p.get("authors") or "")


def _row(r: Any) -> dict[str, Any]:
    d = dict(r)
    d["author_list"] = struct_of(d)
    d["authors_unsure"] = AU.guessed(d["author_list"])
    d.pop("authors_json", None)
    try:  # what the retraction check found: {"state": "retracted" | "concern" | "corrected", "notices": [...]}, or nothing
        d["retraction"] = json.loads(d.get("retraction") or "") or None
    except ValueError:
        d["retraction"] = None
    d["doc_type"] = DT.normal(d.get("doc_type", ""))
    d["tags"] = [t for t in (d.get("tags") or "").split(",") if t.strip()]
    d["has_pdf"] = bool(d.get("pdf_path")) and (pdf_dir() / d["pdf_path"]).is_file()
    d["has_text"] = bool(d.get("text_path")) and (TEXT_DIR / d["text_path"]).is_file()
    return d


def _scope_sql(level: str | None, ref_id: str | None) -> tuple[str, list[Any]]:
    if level in LEVELS and ref_id:
        return "id IN (SELECT paper_id FROM paper_links WHERE level = ? AND ref_id = ?)", [level, ref_id]
    return "", []


def _fulltext_ids(query: str) -> list[str]:
    """Ids of the papers whose title, abstract, note or saved article text contain every word (the knowledge base index, SQLite FTS5)."""
    try:
        from biomni_ui.store import kb

        hits = kb.search(query, kind="paper", limit=300)
    except Exception:
        return []
    return [h["id"].split(":", 1)[1] for h in hits if str(h.get("id", "")).startswith("paper:")]


def list_papers(status: str | None = None, query: str = "", limit: int = 500, level: str | None = None,
                ref_id: str | None = None, ids: list[str] | None = None, fulltext: bool = False) -> list[dict[str, Any]]:
    db = _db()
    try:
        where, args = ["trashed = 0"], []
        if ids is not None:
            where.append(("id IN (" + ",".join("?" * len(ids)) + ")") if ids else "0")
            args.extend(ids)
        if status in STATUSES:
            where.append("status = ?")
            args.append(status)
        scope, scope_args = _scope_sql(level, ref_id)
        if scope:
            where.append(scope)
            args.extend(scope_args)
        if fulltext and (query or "").strip():
            found = _fulltext_ids(query)
            where.append(("id IN (" + ",".join("?" * len(found)) + ")") if found else "0")
            args.extend(found)
        else:
            for word in [w for w in re.split(r"\s+", (query or "").strip()) if w][:6]:
                where.append("(title LIKE ? OR authors LIKE ? OR journal LIKE ? OR tags LIKE ? OR note LIKE ? OR abstract LIKE ? OR doi LIKE ? OR year = ?)")
                args.extend([f"%{word}%"] * 7 + [word])
        sql = "SELECT * FROM papers " + ("WHERE " + " AND ".join(where) + " " if where else "") + "ORDER BY added DESC LIMIT ?"
        rows = db.execute(sql, (*args, int(limit))).fetchall()
    finally:
        db.close()
    return [_row(r) for r in rows]


def match_rule(rule: dict[str, Any]) -> list[str]:
    """The ids of the papers a smart collection's rule matches: every condition given must hold (tags: any of them)."""
    words = [w for w in str(rule.get("words") or "").lower().split() if w]
    wanted_tags = {t.lower() for t in rule.get("tags") or []}
    journal = str(rule.get("journal") or "").lower()
    out = []
    for p in list_papers(limit=5000):
        if rule.get("status") and p["status"] != rule["status"]:
            continue
        if rule.get("doc_type") and DT.normal(p.get("doc_type", "")) != rule["doc_type"]:
            continue
        if rule.get("min_rating") and int(p.get("rating") or 0) < int(rule["min_rating"]):
            continue
        if rule.get("has_pdf") and not p.get("has_pdf"):
            continue
        year = str(p.get("year") or "")
        if rule.get("year_from") and (not year or year < rule["year_from"]):
            continue
        if rule.get("year_to") and (not year or year > rule["year_to"]):
            continue
        if journal and journal not in str(p.get("journal") or "").lower():
            continue
        if wanted_tags and not wanted_tags & {t.lower() for t in p.get("tags") or []}:
            continue
        hay = " ".join([p.get("title") or "", p.get("authors") or "", p.get("abstract") or "", p.get("journal") or ""]).lower()
        if words and not all(w in hay for w in words):
            continue
        out.append(p["id"])
    return out


def counts(level: str | None = None, ref_id: str | None = None) -> dict[str, int]:
    db = _db()
    try:
        scope, scope_args = _scope_sql(level, ref_id)
        sql = "SELECT status, COUNT(*) AS n FROM papers WHERE trashed = 0 " + (f"AND {scope} " if scope else "") + "GROUP BY status"
        out = {s: 0 for s in STATUSES}
        for r in db.execute(sql, scope_args):
            if r["status"] in out:
                out[r["status"]] = int(r["n"])
    finally:
        db.close()
    out["all"] = sum(out[s] for s in STATUSES)
    return out


def get(paper_id: str) -> dict[str, Any] | None:
    db = _db()
    try:
        r = db.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
    finally:
        db.close()
    return _row(r) if r else None


def links_of(paper_id: str) -> list[dict[str, str]]:
    db = _db()
    try:
        return [{"level": r["level"], "ref_id": r["ref_id"]} for r in db.execute(
            "SELECT level, ref_id FROM paper_links WHERE paper_id = ? ORDER BY added", (paper_id,))]
    finally:
        db.close()


def link(paper_id: str, level: str, ref_id: str) -> bool:
    if level not in LEVELS or not ref_id.strip():
        raise ValueError("A paper can be linked to a project or a conversation only.")
    db = _db()
    try:
        if not db.execute("SELECT 1 FROM papers WHERE id = ?", (paper_id,)).fetchone():
            return False
        db.execute("INSERT OR IGNORE INTO paper_links (paper_id, level, ref_id, added) VALUES (?,?,?,?)", (paper_id, level, ref_id.strip()[:80], time.time()))
        db.commit()
    finally:
        db.close()
    _index(paper_id)
    return True


def unlink(paper_id: str, level: str, ref_id: str) -> bool:
    db = _db()
    try:
        cur = db.execute("DELETE FROM paper_links WHERE paper_id = ? AND level = ? AND ref_id = ?", (paper_id, level, ref_id))
        db.commit()
        _index(paper_id)
        return cur.rowcount > 0
    finally:
        db.close()


def _link_context(paper_id: str, conversation_id: str, project_id: str) -> None:
    if project_id:
        link(paper_id, "project", project_id)
    if conversation_id:
        link(paper_id, "conversation", conversation_id)


# ---- adding ----------------------------------------------------------------------------------------------------------------

def add(resolver: refs.RefResolver, identifier: str, conversation_id: str = "", project_id: str = "") -> dict[str, Any]:
    """Look the identifier up and save it, linked to the conversation and project it came from. Returns the paper and whether it was
    already in the library. Raises ValueError with a reason when it cannot be saved."""
    kind, ident = parse_identifier(identifier)
    key = f"{kind}:{ident}"
    db = _db()
    try:
        row = db.execute("SELECT * FROM papers WHERE key = ?", (key,)).fetchone()
    finally:
        db.close()
    if row:
        _link_context(row["id"], conversation_id, project_id)
        return {"paper": get(row["id"]), "existed": True}
    rec = resolver.resolve([{"kind": kind, "id": ident}]).get(refs.key_of(kind, ident))
    if rec is None or (kind != "url" and not rec.get("title")):
        raise ValueError(f"Could not look up {identifier.strip()[:80]!r}. Check the number or the DOI, then try again.")
    doi = (rec.get("doi") or (ident if kind == "doi" else "")).lower()
    if doi:
        db = _db()
        try:
            same = db.execute("SELECT * FROM papers WHERE doi = ? AND doi != '' LIMIT 1", (doi,)).fetchone()
        finally:
            db.close()
        if same:
            _link_context(same["id"], conversation_id, project_id)
            return {"paper": get(same["id"]), "existed": True}
    url = {"pmid": f"https://pubmed.ncbi.nlm.nih.gov/{ident}/", "doi": f"https://doi.org/{ident}", "url": ident}[kind]
    title = rec.get("site", "") if kind == "url" and not rec.get("title") else rec.get("title", "")
    now = time.time()
    people = AU.clean_list(rec.get("authors_struct")) or AU.parse_list(", ".join(str(a) for a in rec.get("author_list") or []) or rec.get("authors", ""),
                                                                     "pubmed" if kind == "pmid" else "")
    # the text is what the lookup wrote (PubMed "Smith JA"); the split names are what exports and citations use
    all_authors = ", ".join(str(a) for a in rec.get("author_list") or []) or AU.text_of(people)
    paper = {
        "id": uuid.uuid4().hex[:12], "key": key, "title": title[:400], "authors": all_authors[:4000], "authors_json": AU.dumps(people),
        "journal": rec.get("journal", "")[:200], "year": str(rec.get("year", ""))[:4], "doi": doi, "url": url,
        "status": "to_read", "tags": "", "note": "", "added": now, "updated": now,
        "doc_type": DT.normal(rec.get("doc_type", "")), "publisher": str(rec.get("publisher", ""))[:200], "volume": str(rec.get("volume", ""))[:40],
        "abstract": str(rec.get("abstract", "")).strip()[:12000],
        "issue": str(rec.get("issue", ""))[:40], "pages": str(rec.get("pages", ""))[:40],
    }
    db = _db()
    try:
        db.execute(
            "INSERT INTO papers (id, key, title, authors, authors_json, journal, year, doi, url, status, tags, note, added, updated, doc_type, publisher, volume, issue, pages, abstract) "
            "VALUES (:id,:key,:title,:authors,:authors_json,:journal,:year,:doi,:url,:status,:tags,:note,:added,:updated,:doc_type,:publisher,:volume,:issue,:pages,:abstract)",
            paper,
        )
        db.commit()
    finally:
        db.close()
    _link_context(paper["id"], conversation_id, project_id)
    _index(paper["id"])
    auto_find(paper["id"])
    return {"paper": get(paper["id"]), "existed": False}


# ---- full text: automatic, and for every paper that lacks it ------------------------------------------------------------------

_auto_lock = threading.Lock()
BATCH: dict[str, Any] = {"running": False, "total": 0, "done": 0, "found": 0, "failed": 0, "current": "", "started": 0.0}


def auto_find(paper_id: str) -> bool:
    """When the switch is on, look for the paper's full text in the background (the paper is already saved; nothing waits for this). False when the switch is off or in tests."""
    if not load_config().get("auto_fulltext", True) or AUTO_DISABLED:
        return False

    def run() -> None:
        try:
            fetch_pdf(paper_id, load_config()["unpaywall_email"])
        except Exception:  # noqa: BLE001 - a background lookup never disturbs the person
            pass

    threading.Thread(target=run, daemon=True, name=f"fulltext-{paper_id}").start()
    return True


AUTO_DISABLED = True  # off until the server turns it on (server.py, at start-up): a test that saves a paper must not reach the network


def missing_fulltext(limit: int = 1000) -> list[str]:
    """The papers with neither a PDF nor article text."""
    db = _db()
    try:
        rows = db.execute("SELECT id FROM papers WHERE trashed = 0 AND pdf_path = '' AND text_path = '' ORDER BY added DESC LIMIT ?", (limit,)).fetchall()
    finally:
        db.close()
    return [r["id"] for r in rows]


def start_batch(ids: list[str] | None = None) -> dict[str, Any]:
    """Look for the full text of every paper that lacks it (or of the given papers), one after another in the background. Progress is in BATCH."""
    with _auto_lock:
        if BATCH["running"]:
            return dict(BATCH)
        todo = ids if ids is not None else missing_fulltext()
        BATCH.update(running=True, total=len(todo), done=0, found=0, failed=0, current="", started=time.time())
    email = load_config()["unpaywall_email"]

    def run() -> None:
        try:
            for pid in todo:
                row = get(pid)
                BATCH["current"] = (row or {}).get("title", "")[:80]
                try:
                    res = fetch_pdf(pid, email)
                    BATCH["found" if res["ok"] else "failed"] += 1
                except Exception:  # noqa: BLE001
                    BATCH["failed"] += 1
                BATCH["done"] += 1
        finally:
            BATCH["running"] = False
            BATCH["current"] = ""

    threading.Thread(target=run, daemon=True, name="fulltext-batch").start()
    return dict(BATCH)


_PDF_META = re.compile(r"""<meta[^>]+name=["']citation_pdf_url["'][^>]*content=["']([^"']+)["']|<meta[^>]+content=["']([^"']+)["'][^>]*name=["']citation_pdf_url["']""", re.I)
_PDF_HREF = re.compile(r"""href=["']([^"'#]+?\.pdf(?:\?[^"']*)?)["']""", re.I)


def find_pdf_link(html: str, base_url: str) -> str:
    """The address of the PDF that an article's web page points to: the `citation_pdf_url` the publishers put in the page for reference managers, else the first link to a .pdf. '' when none."""
    from urllib.parse import urljoin

    m = _PDF_META.search(html)
    if m:
        return urljoin(base_url, (m.group(1) or m.group(2)).strip())
    m = _PDF_HREF.search(html)
    return urljoin(base_url, m.group(1).strip()) if m else ""


def download_pdf(url: str) -> bytes:
    """The PDF behind an address the person gave: the address itself when it is a PDF, or, when it is the article's web page, the PDF that page points to. Raises ValueError with the reason
    (not reachable, a login or paywall page, no PDF on the page)."""
    url = url.strip()
    if not re.match(r"^https?://\S+$", url):
        raise ValueError("Give an address starting with http:// or https://.")
    try:
        status, body, _ = FETCH_BYTES(url)
    except Exception as e:  # noqa: BLE001
        raise ValueError(f"The address could not be reached ({type(e).__name__}).") from e
    if status != 200:
        raise ValueError(f"The address answered HTTP {status}" + (" (the publisher keeps it for subscribers or blocks downloads by programs: download it in your browser and drop the file on the library)." if status in (401, 403) else "."))
    if body.startswith(b"%PDF-"):
        return body
    link = find_pdf_link(body[:2_000_000].decode("utf-8", errors="replace"), url)
    if not link:
        raise ValueError("This is a web page with no PDF link in it (it may need a login). Open it in your browser, download the PDF and drop the file on the library.")
    try:
        status, body, _ = FETCH_BYTES(link)
    except Exception as e:  # noqa: BLE001
        raise ValueError(f"The PDF link on the page could not be reached ({type(e).__name__}).") from e
    if status != 200 or not body.startswith(b"%PDF-"):
        raise ValueError(f"The PDF link on the page did not give a PDF (HTTP {status}): it is probably for subscribers. Download it in your browser and drop the file on the library.")
    return body


def attach_from_url(paper_id: str, url: str) -> dict[str, Any] | None:
    """The person found the full text's address (the PDF, or the article's page): download it and keep it for the paper. Raises ValueError when no PDF comes of it."""
    return save_pdf(paper_id, download_pdf(url), "link", f"attached from {url.strip()[:120]}")


def add_many(resolver: refs.RefResolver, identifiers: list[str], conversation_id: str = "", project_id: str = "") -> list[dict[str, Any]]:
    """Save several identifiers. One result per identifier, in order: added, existed or error (with the reason). Never stops early."""
    out: list[dict[str, Any]] = []
    for ident in identifiers[:MAX_BATCH]:
        try:
            res = add(resolver, ident, conversation_id, project_id)
            out.append({"identifier": ident, "status": "existed" if res["existed"] else "added", "paper": res["paper"], "error": ""})
        except ValueError as e:
            out.append({"identifier": ident, "status": "error", "paper": None, "error": str(e)})
    return out


EDITABLE = {"title": 400, "authors": 4000, "journal": 200, "year": 4, "doi": 200, "abstract": 12000, "volume": 40, "issue": 40, "pages": 40,
            "publisher": 200, "doc_type": 40}


def update(paper_id: str, status: str | None = None, tags: str | None = None, note: str | None = None,
           fields: dict[str, Any] | None = None, rating: int | None = None) -> dict[str, Any] | None:
    """Change a paper. `fields` edits the record itself (title, authors, journal, year, doi, abstract, volume, issue, pages), as a reference
    manager lets you correct what an import got wrong; `rating` is 0 to 5 stars."""
    sets, args = [], []
    if rating is not None:
        if not isinstance(rating, int) or isinstance(rating, bool) or not 0 <= rating <= 5:
            raise ValueError("The rating must be a whole number from 0 to 5.")
        sets.append("rating = ?")
        args.append(rating)
    for name, value in (fields or {}).items():
        if name not in EDITABLE:
            raise ValueError(f"The field {name!r} cannot be edited.")
        if name == "doc_type":
            if str(value) not in DT.IDS:
                raise ValueError("The type must be one of: " + ", ".join(DT.IDS) + ".")
            sets.append("doc_type = ?")
            args.append(str(value))
            continue
        if name == "authors":
            # One author per line, "Family, Given" (a particle stays in front of the family name: "van den Bovenkamp, M"). What the user types
            # is what they mean, so these names are no longer guesses.
            people = [dict(a, guess=False) for a in AU.parse_list(str(value))]
            sets += ["authors = ?", "authors_json = ?"]
            args += [AU.text_of(people)[:EDITABLE["authors"]], AU.dumps(people)]
            continue
        text = " ".join(str(value).split()) if name != "abstract" else str(value).strip()
        if name == "doi":
            text = re.sub(r"^(?:doi:\s*|https?://(?:dx\.)?doi\.org/)", "", text, flags=re.IGNORECASE).lower()
        if name == "year" and text and not re.fullmatch(r"\d{4}", text):
            raise ValueError("The year must be four digits.")
        if name == "title" and not text:
            raise ValueError("A paper needs a title.")
        sets.append(f"{name} = ?")
        args.append(text[:EDITABLE[name]])
    if status is not None:
        if status not in STATUSES:
            raise ValueError("The status must be to_read, reading or done.")
        sets.append("status = ?")
        args.append(status)
    if tags is not None:
        clean = ",".join(dict.fromkeys(t.strip()[:40] for t in tags.split(",") if t.strip()))
        sets.append("tags = ?")
        args.append(clean[:MAX_TAGS])
    if note is not None:
        sets.append("note = ?")
        args.append(note[:MAX_NOTE])
    if not sets:
        return get(paper_id)
    sets.append("updated = ?")
    args.append(time.time())
    db = _db()
    try:
        cur = db.execute(f"UPDATE papers SET {', '.join(sets)} WHERE id = ?", (*args, paper_id))
        db.commit()
        changed = cur.rowcount
    finally:
        db.close()
    if changed:
        _index(paper_id)
    return get(paper_id) if changed else None


def trash(paper_id: str) -> bool:
    """Move a paper to the trash. Nothing is deleted; it leaves the library list and the agent's index until restored or emptied."""
    db = _db()
    try:
        cur = db.execute("UPDATE papers SET trashed = 1 WHERE id = ? AND trashed = 0", (paper_id,))
        db.commit()
        changed = cur.rowcount > 0
    finally:
        db.close()
    if changed:
        _unindex(paper_id)
    return changed


def restore(paper_id: str) -> bool:
    db = _db()
    try:
        cur = db.execute("UPDATE papers SET trashed = 0 WHERE id = ? AND trashed = 1", (paper_id,))
        db.commit()
        changed = cur.rowcount > 0
    finally:
        db.close()
    if changed:
        _index(paper_id)
    return changed


def list_trash() -> list[dict[str, Any]]:
    db = _db()
    try:
        rows = db.execute("SELECT * FROM papers WHERE trashed = 1 ORDER BY added DESC").fetchall()
    finally:
        db.close()
    return [_row(r) for r in rows]


def remove(paper_id: str) -> bool:
    row = get(paper_id)
    if row is None:
        return False
    pdf = pdf_file(paper_id)
    text = text_file(paper_id)
    db = _db()
    try:
        db.execute("DELETE FROM paper_links WHERE paper_id = ?", (paper_id,))
        db.execute("DELETE FROM paper_cards WHERE paper_id = ?", (paper_id,))
        cur = db.execute("DELETE FROM papers WHERE id = ?", (paper_id,))
        db.commit()
        removed = cur.rowcount > 0
    finally:
        db.close()
    if pdf is not None:
        pdf.unlink(missing_ok=True)
    if text is not None:
        text.unlink(missing_ok=True)
    _unindex(paper_id)
    return removed


# ---- duplicates --------------------------------------------------------------------------------------------------------

def norm_title(title: str) -> str:
    """A title with its case, spaces and punctuation removed, for comparing two records of the same paper."""
    return re.sub(r"[^a-z0-9]+", "", (title or "").lower())


def find_duplicate(doi: str, title: str, year: str = "") -> str | None:
    """The id of a paper that is the same as this record: the same DOI, or the same title (of at least 12 letters) in the same or no year."""
    doi = (doi or "").strip().lower()
    nt = norm_title(title)
    db = _db()
    try:
        if doi:
            row = db.execute("SELECT id FROM papers WHERE lower(doi) = ? LIMIT 1", (doi,)).fetchone()
            if row:
                return row["id"]
        if len(nt) >= 12:
            for row in db.execute("SELECT id, title, year FROM papers WHERE title != '' AND trashed = 0"):
                if norm_title(row["title"]) == nt and (not year or not row["year"] or str(row["year"]) == str(year)):
                    return row["id"]
    finally:
        db.close()
    return None


def duplicate_groups() -> list[list[dict[str, Any]]]:
    """Papers that look like the same paper (same DOI, or same title): groups of two or more, for the user to merge."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for p in list_papers(limit=100000):
        if p.get("doi"):
            groups.setdefault("doi:" + p["doi"].lower(), []).append(p)
        nt = norm_title(p.get("title", ""))
        if len(nt) >= 12:
            groups.setdefault("title:" + nt, []).append(p)
    seen: set[str] = set()
    out = []
    for members in groups.values():
        ids = {m["id"] for m in members}
        if len(members) < 2 or ids <= seen:
            continue
        seen |= ids
        out.append(sorted(members, key=lambda m: m.get("added", 0)))
    return out


_STATUS_RANK = {"to_read": 0, "reading": 1, "done": 2}


def merge(keep_id: str, drop_id: str) -> dict[str, Any] | None:
    """Make two records one: the kept paper takes the other's project and conversation links, tags, note, full text and card where it has
    none of its own, and the more advanced reading status. The other record is removed. Its files are removed only when they are not
    reused. Returns the kept paper, or None when one of them does not exist."""
    if keep_id == drop_id:
        raise ValueError("Choose two different papers to merge.")
    keep, drop = get(keep_id), get(drop_id)
    if keep is None or drop is None:
        return None
    moved_pdf = not keep.get("pdf_path") and bool(drop.get("pdf_path"))
    moved_text = not keep.get("text_path") and bool(drop.get("text_path"))
    tags = list(dict.fromkeys([*keep.get("tags", []), *drop.get("tags", [])]))
    note = "\n".join(x for x in dict.fromkeys([keep.get("note", ""), drop.get("note", "")]) if x)
    status = keep["status"] if _STATUS_RANK[keep["status"]] >= _STATUS_RANK[drop["status"]] else drop["status"]
    db = _db()
    try:
        for link_row in db.execute("SELECT level, ref_id, added FROM paper_links WHERE paper_id = ?", (drop_id,)).fetchall():
            db.execute("INSERT OR IGNORE INTO paper_links (paper_id, level, ref_id, added) VALUES (?,?,?,?)",
                       (keep_id, link_row["level"], link_row["ref_id"], link_row["added"]))
        if db.execute("SELECT 1 FROM paper_cards WHERE paper_id = ?", (keep_id,)).fetchone() is None:
            db.execute("UPDATE paper_cards SET paper_id = ? WHERE paper_id = ?", (keep_id, drop_id))
        db.execute(
            "UPDATE papers SET tags = ?, note = ?, status = ?, doi = CASE WHEN doi = '' THEN ? ELSE doi END, "
            "url = CASE WHEN url = '' THEN ? ELSE url END, "
            "pdf_path = CASE WHEN ? THEN ? ELSE pdf_path END, pdf_source = CASE WHEN ? THEN ? ELSE pdf_source END, "
            "text_path = CASE WHEN ? THEN ? ELSE text_path END, updated = ? WHERE id = ?",
            (",".join(tags), note, status, drop.get("doi", ""), drop.get("url", ""),
             1 if moved_pdf else 0, drop.get("pdf_path", ""), 1 if moved_pdf else 0, drop.get("pdf_source", ""),
             1 if moved_text else 0, drop.get("text_path", ""), time.time(), keep_id),
        )
        db.execute("DELETE FROM paper_links WHERE paper_id = ?", (drop_id,))
        db.execute("DELETE FROM paper_cards WHERE paper_id = ?", (drop_id,))
        db.execute("DELETE FROM papers WHERE id = ?", (drop_id,))
        db.commit()
    finally:
        db.close()
    # files the kept paper now uses stay; the others of the dropped record go
    if drop.get("pdf_path") and not moved_pdf and (pdf_dir() / drop["pdf_path"]).is_file() and drop["pdf_path"] != keep.get("pdf_path"):
        (pdf_dir() / drop["pdf_path"]).unlink(missing_ok=True)
    if drop.get("text_path") and not moved_text and (TEXT_DIR / drop["text_path"]).is_file() and drop["text_path"] != keep.get("text_path"):
        (TEXT_DIR / drop["text_path"]).unlink(missing_ok=True)
    _unindex(drop_id)
    _index(keep_id)
    return get(keep_id)


# ---- full text -----------------------------------------------------------------------------------------------------------

def _http_bytes(url: str) -> tuple[int, bytes, str]:
    import requests

    r = requests.get(url, headers={**UA, "User-Agent": BROWSER_UA, "Accept": "application/pdf,text/html;q=0.8,*/*;q=0.5"}, timeout=40, allow_redirects=True, stream=True)
    try:
        body = r.raw.read(MAX_PDF_BYTES + 1, decode_content=True) if r.ok else b""
        return r.status_code, body[:MAX_PDF_BYTES + 1], r.headers.get("content-type", "")
    finally:
        r.close()


def _http_json(url: str) -> Any:
    import requests

    r = requests.get(url, headers=UA, timeout=30)
    return json.loads(r.content) if r.ok else None  # bytes, so UTF-8 names are not garbled


# Replaced in tests; the real network calls are these two.
FETCH_BYTES: Callable[[str], tuple[int, bytes, str]] = _http_bytes
FETCH_JSON: Callable[[str], Any] = _http_json


def europe_pmc_pmcid(doi: str, pmid: str) -> str:
    """The PubMed Central id of a paper, from Europe PMC; '' when it is not in PMC (or the lookup fails)."""
    query = f'DOI:"{doi}"' if doi else (f"EXT_ID:{pmid} AND SRC:MED" if pmid else "")
    if not query:
        return ""
    url = "https://www.ebi.ac.uk/europepmc/webservices/rest/search?" + urlencode({"query": query, "format": "json", "pageSize": 3})
    try:
        data = FETCH_JSON(url) or {}
    except Exception:
        return ""
    for r in (data.get("resultList") or {}).get("result") or []:
        if r.get("pmcid"):
            return str(r["pmcid"])
    return ""


def pdf_name(row: dict[str, Any]) -> str:
    """The file name of a paper's PDF: the rule in pdf_names.py."""
    return pdf_names.pdf_name(row)


def _with_pdfs() -> list[dict[str, Any]]:
    db = _db()
    try:
        return [dict(r) for r in db.execute("SELECT * FROM papers WHERE pdf_path != '' AND trashed = 0").fetchall()]
    finally:
        db.close()


def write_pdf_index() -> Path | None:
    """The list of the PDF folder (file name, author, year, journal, title, PMID, DOI), rewritten after a change. A folder that cannot be written is left alone."""
    folder = pdf_dir()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / pdf_names.INDEX_NAME
        path.write_text(pdf_names.index_csv([r for r in _with_pdfs() if not Path(r["pdf_path"]).is_absolute()]), encoding="utf-8", newline="")
        return path
    except OSError:  # the list is open in Excel, or the folder is read-only
        return None


def pdf_renames() -> list[dict[str, str]]:
    """The PDFs in the library's folder whose names do not follow the rule, with the name each would get. Files kept where they were (a full path) are not touched."""
    folder = pdf_dir()
    out: list[dict[str, str]] = []
    taken: set[str] = set()
    for row in _with_pdfs():
        old = row["pdf_path"]
        if Path(old).is_absolute() or not (folder / old).is_file():
            continue
        wanted = pdf_names.pdf_name(row)
        new, n = pdf_names.free_name(folder, wanted, old), 1
        while new.lower() in taken:
            n += 1
            new = f"{wanted[:-4]}-{n}.pdf"
        taken.add(new.lower())
        if new != old:
            out.append({"id": row["id"], "title": row.get("title") or "", "old": old, "new": new})
    return out


def rename_pdfs() -> dict[str, Any]:
    """Give the PDFs that do not follow the rule their new names (nothing is deleted); a file that is open in another program is left and reported."""
    folder = pdf_dir()
    done: list[dict[str, str]] = []
    failed: list[dict[str, str]] = []
    for item in pdf_renames():
        try:
            if (folder / item["new"]).exists() and item["new"].lower() != item["old"].lower():
                raise FileExistsError(item["new"])
            (folder / item["old"]).rename(folder / item["new"])
        except OSError as e:
            failed.append({**item, "error": f"{type(e).__name__}: {str(e)[:160]}"})
            continue
        db = _db()
        try:
            db.execute("UPDATE papers SET pdf_path = ?, updated = ? WHERE id = ?", (item["new"], time.time(), item["id"]))
            db.commit()
        except Exception:
            (folder / item["new"]).rename(folder / item["old"])  # the record and the file keep the same name
            raise
        finally:
            db.close()
        done.append(item)
    index = write_pdf_index()
    return {"renamed": done, "failed": failed, "index": str(index) if index else ""}


def save_pdf(paper_id: str, data: bytes, source: str, note: str = "") -> dict[str, Any] | None:
    """Keep a PDF for a paper, in the PDF folder under a readable name. Raises ValueError when the bytes are not a PDF or are too large."""
    if not data.startswith(b"%PDF-"):
        raise ValueError("That file is not a PDF.")
    if len(data) > MAX_PDF_BYTES:
        raise ValueError("The PDF is larger than 60 MB.")
    row = get(paper_id)
    if row is None:
        return None
    folder = pdf_dir()
    folder.mkdir(parents=True, exist_ok=True)
    earlier = row.get("pdf_path") or ""
    name = pdf_names.free_name(folder, pdf_name(row), earlier)  # never over another paper's file
    if earlier and earlier != name and not Path(earlier).is_absolute() and (folder / earlier).is_file():
        (folder / earlier).unlink(missing_ok=True)  # the paper's earlier copy is replaced
    (folder / name).write_bytes(data)
    db = _db()
    try:
        db.execute("UPDATE papers SET pdf_path = ?, pdf_source = ?, pdf_note = ?, updated = ? WHERE id = ?",
                   (name, source, note[:300] or f"saved from {source}; sha256 {hashlib.sha256(data).hexdigest()[:16]}", time.time(), paper_id))
        db.commit()
    finally:
        db.close()
    _index(paper_id)
    write_pdf_index()
    return get(paper_id)


def pdf_file(paper_id: str) -> Path | None:
    row = get(paper_id)
    if not row or not row.get("pdf_path"):
        return None
    path = pdf_dir() / row["pdf_path"]  # a name in the PDF folder (an absolute path, for a file kept where it was, stands as it is)
    return path if path.is_file() else None


def _jats_text(xml_bytes: bytes) -> str:
    """The readable text of a PubMed Central article (JATS XML): title, abstract, paragraphs and captions."""
    import xml.etree.ElementTree as ET

    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return ""
    parts: list[str] = []
    for el in root.iter():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag in ("article-title", "abstract", "p", "title", "caption"):
            text = " ".join("".join(el.itertext()).split())
            if text and (tag != "p" or len(text) > 40):
                parts.append(text)
    seen: list[str] = []
    for part in parts:
        if part not in seen:
            seen.append(part)
    return "\n\n".join(seen)


def fetch_pmc_text(pmcid: str) -> str:
    """The article's text from NCBI's E-utilities (the official interface for this), or '' when it is not available."""
    url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?" + urlencode({"db": "pmc", "id": pmcid.replace("PMC", ""), "retmode": "xml"})
    try:
        status, body, _ = FETCH_BYTES(url)
    except Exception:
        return ""
    return _jats_text(body) if status == 200 and body else ""


def save_text(paper_id: str, text: str, source: str) -> dict[str, Any] | None:
    if get(paper_id) is None:
        return None
    TEXT_DIR.mkdir(parents=True, exist_ok=True)
    name = f"{paper_id}.txt"
    (TEXT_DIR / name).write_text(text, encoding="utf-8")
    db = _db()
    try:
        db.execute("UPDATE papers SET text_path = ?, pdf_source = CASE WHEN pdf_source = '' THEN ? ELSE pdf_source END, updated = ? WHERE id = ?",
                   (name, source, time.time(), paper_id))
        db.commit()
    finally:
        db.close()
    _index(paper_id)
    return get(paper_id)


def text_file(paper_id: str) -> Path | None:
    row = get(paper_id)
    if not row or not row.get("text_path"):
        return None
    path = TEXT_DIR / row["text_path"]
    return path if path.is_file() else None


def set_zotero_key(paper_id: str, key: str) -> None:
    db = _db()
    try:
        db.execute("UPDATE papers SET zotero_key = ?, updated = ? WHERE id = ?", (key[:40], time.time(), paper_id))
        db.commit()
    finally:
        db.close()


def _note(paper_id: str, text: str) -> None:
    db = _db()
    try:
        db.execute("UPDATE papers SET pdf_note = ? WHERE id = ?", (text[:300], paper_id))
        db.commit()
    finally:
        db.close()


def fetch_pdf(paper_id: str, unpaywall_email: str = "") -> dict[str, Any]:
    """Look for an open-access PDF (or the article text) and keep it. Returns {ok, source, kind, message, tried, landing_url}; the reason is also kept on the paper."""
    from biomni_ui.papers import fulltext_find

    return fulltext_find.lookup(paper_id, unpaywall_email)


# ---- configuration (kept apart from the settings file: it holds a Zotero key) ----------------------------------------------

DEFAULT_CONFIG: dict[str, Any] = {
    "unpaywall_email": "",
    "auto_fulltext": True,  # look for the full text of a paper when it is saved
    "zotero": {"library_id": "", "library_type": "user", "api_key": ""},
    # PaperQA2: off until the user switches it on; the endpoint is blank by default (then the app's .env endpoint is used)
    "paperqa": {"enabled": False, "base_url": "", "model": "", "api_key": ""},
}


def load_config() -> dict[str, Any]:
    try:
        raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    z = {**DEFAULT_CONFIG["zotero"], **(raw.get("zotero") or {})}
    q = {**DEFAULT_CONFIG["paperqa"], **(raw.get("paperqa") or {})}
    return {"unpaywall_email": str(raw.get("unpaywall_email") or ""), "auto_fulltext": bool(raw.get("auto_fulltext", True)), "zotero": z, "paperqa": q}


def public_config() -> dict[str, Any]:
    """The configuration for the page: the Zotero key is never sent back, only whether one is set."""
    c = load_config()
    z = dict(c["zotero"])
    key = z.pop("api_key", "")
    z["api_key_set"] = bool(key)
    z["api_key_hint"] = ("…" + key[-4:]) if key else ""
    q = dict(c["paperqa"])
    qkey = q.pop("api_key", "")
    q["api_key_set"] = bool(qkey)
    q["api_key_hint"] = ("…" + qkey[-4:]) if qkey else ""
    q["env_endpoint"] = bool(_env_endpoint_present())
    return {"unpaywall_email": c["unpaywall_email"], "auto_fulltext": c["auto_fulltext"], "pdf_dir": str(pdf_dir()), "zotero": z, "paperqa": q}


def _env_endpoint_present() -> bool:
    try:
        text = (ROOT / ".env").read_text(encoding="utf-8")
    except OSError:
        return False
    return "BIOMNI_CUSTOM_API_KEY=" in text and any(
        line.startswith("BIOMNI_CUSTOM_API_KEY=") and line.split("=", 1)[1].strip() for line in text.splitlines())


def save_config(changes: dict[str, Any]) -> dict[str, Any]:
    cur = load_config()
    if "unpaywall_email" in changes:
        email = str(changes.get("unpaywall_email") or "").strip()
        if email and not _EMAIL.match(email):
            raise ValueError("The email address does not look right.")
        cur["unpaywall_email"] = email
    if "auto_fulltext" in changes:
        cur["auto_fulltext"] = bool(changes["auto_fulltext"])
    if isinstance(changes.get("zotero"), dict):
        z = changes["zotero"]
        if "library_type" in z and z["library_type"] not in ("user", "group"):
            raise ValueError("The Zotero library type must be user or group.")
        if "library_id" in z:
            lib = str(z.get("library_id") or "").strip()
            if lib and not lib.isdigit():
                raise ValueError("The Zotero library id is a number.")
            cur["zotero"]["library_id"] = lib
        if "library_type" in z:
            cur["zotero"]["library_type"] = z["library_type"]
        if z.get("api_key"):  # an empty key keeps the one already saved
            cur["zotero"]["api_key"] = str(z["api_key"]).strip()[:100]
    if isinstance(changes.get("paperqa"), dict):
        q = changes["paperqa"]
        if "enabled" in q:
            cur["paperqa"]["enabled"] = bool(q["enabled"])
        if "base_url" in q:
            base = str(q.get("base_url") or "").strip()
            if base and not re.match(r"^https?://[^\s]+$", base):
                raise ValueError("The model endpoint must start with http:// or https://.")
            cur["paperqa"]["base_url"] = base.rstrip("/")
        if "model" in q:
            cur["paperqa"]["model"] = str(q.get("model") or "").strip()[:120]
        if q.get("api_key"):  # an empty key keeps the one already saved
            cur["paperqa"]["api_key"] = str(q["api_key"]).strip()[:200]
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
    return public_config()


# ---- export -----------------------------------------------------------------------------------------------------------------

def authors_of(text: str) -> list[str]:
    s = (text or "").replace(" and others", "").strip()
    return [a.strip() for a in s.split(", ") if a.strip()]


def family_given(name: str) -> tuple[str, str]:
    """'Smith JA' -> ('Smith', 'JA');  'J Smith' -> ('Smith', 'J');  'Consortium' -> ('Consortium', '')."""
    parts = name.split()
    if not parts:
        return "", ""
    if len(parts) == 1:
        return parts[0], ""
    if parts[-1].isupper() and len(parts[-1]) <= 3:  # PubMed style: surname, then initials
        return " ".join(parts[:-1]), parts[-1]
    return parts[-1], " ".join(parts[:-1])  # Crossref style: given names, then surname


def _bib_escape(s: str) -> str:
    s = (s or "").replace("{", "").replace("}", "")
    return re.sub(r"([&%$#_])", r"\\\1", s)


def _cite_key(p: dict[str, Any]) -> str:
    people = struct_of(p)
    family = (people[0]["family"] or people[0]["literal"]) if people else "paper"
    word = next((w for w in re.findall(r"[A-Za-z]{3,}", p.get("title", "")) if w.lower() not in ("the", "and", "for", "with")), "")
    raw = f"{family}{p.get('year', '')}{word.lower()}"
    return re.sub(r"[^A-Za-z0-9]", "", raw) or "paper"


def to_bibtex(papers: list[dict[str, Any]]) -> str:
    entries, used = [], set()
    for p in papers:
        key = _cite_key(p)
        base, n = key, 2
        while key in used:
            key, n = f"{base}{chr(96 + n) if n < 27 else n}", n + 1
        used.add(key)
        # BibTeX reads "von Family, Jr, Given"; a group name goes in double braces so it is not split
        names = [("{" + _bib_escape(a["literal"]) + "}") if a["literal"] else _bib_escape(AU.reversed_name(a)) for a in struct_of(p)]
        authors = " and ".join(names) or "Unknown"
        pages = str(p.get("pages", ""))
        if "-" in pages and "--" not in pages:
            pages = pages.replace("-", "--")
        kind = DT.to_bibtex(p.get("doc_type", ""))
        # the container of a paper is a journal, the proceedings or the book it sits in, the school or the institution, as the type says
        container = {"article": "journal", "inproceedings": "booktitle", "incollection": "booktitle", "phdthesis": "school", "techreport": "institution",
                     "book": "series", "unpublished": "howpublished"}.get(kind, "howpublished")
        fields = [("title", p.get("title", "")), ("author", authors), (container, p.get("journal", "")), ("publisher", p.get("publisher", "")),
                  ("year", p.get("year", "")), ("volume", p.get("volume", "")), ("number", p.get("issue", "")), ("pages", pages),
                  ("doi", p.get("doi", "")), ("url", p.get("url", "")), ("abstract", p.get("abstract", ""))]
        body = ",\n".join(f"  {k} = {{{v if k == 'author' else _bib_escape(v)}}}" for k, v in fields if v)
        entries.append(f"@{kind}{{{key},\n{body}\n}}")
    return "\n\n".join(entries) + ("\n" if entries else "")


def to_ris(papers: list[dict[str, Any]]) -> str:
    out = []
    for p in papers:
        lines = [f"TY  - {DT.to_ris(p.get('doc_type', ''))}"]
        lines += [f"AU  - {AU.reversed_name(a)}" for a in struct_of(p)]
        start, _, end = str(p.get("pages", "")).partition("-")
        for tag, value in (("TI", p.get("title")), ("T2" if DT.normal(p.get("doc_type", "")) in ("paper-conference", "chapter", "book", "report", "thesis") else "JO", p.get("journal")),
                           ("PB", p.get("publisher")), ("PY", p.get("year")), ("VL", p.get("volume")), ("IS", p.get("issue")),
                           ("SP", start.strip()), ("EP", end.strip().lstrip("-")), ("AB", p.get("abstract")), ("DO", p.get("doi")), ("UR", p.get("url"))):
            if value:
                lines.append(f"{tag}  - {value}")
        lines.append("ER  - ")
        out.append("\n".join(lines))
    return "\n\n".join(out) + ("\n" if out else "")


def to_csl(papers: list[dict[str, Any]]) -> str:
    items = []
    for p in papers:
        item: dict[str, Any] = {"id": _cite_key(p), "type": DT.normal(p.get("doc_type", "")), "title": p.get("title", "")}
        if p.get("publisher"):
            item["publisher"] = p["publisher"]
        authors = [AU.to_csl(a) for a in struct_of(p)]
        if authors:
            item["author"] = authors
        if p.get("journal"):
            item["container-title"] = p["journal"]
        if str(p.get("year", "")).isdigit():
            item["issued"] = {"date-parts": [[int(p["year"])]]}
        for src, dst in (("volume", "volume"), ("issue", "issue"), ("pages", "page"), ("abstract", "abstract")):
            if p.get(src):
                item[dst] = p[src]
        if p.get("doi"):
            item["DOI"] = p["doi"]
        if p.get("url"):
            item["URL"] = p["url"]
        items.append(item)
    return json.dumps(items, ensure_ascii=False, indent=2)


def _initials(given: str) -> str:
    return " ".join(w[0].upper() for w in re.split(r"[\s.-]+", given or "") if w and w[0].isalpha())


def to_gbt(papers: list[dict[str, Any]]) -> str:
    """A numbered reference list in the form of GB/T 7714-2015 for journal articles: [1] Smith J A, Doe B, et al. Title[J]. Journal, 2020. DOI: ...
    The form is the common one; the volume, issue and pages are not kept by the library, so they are not written. Check the journal's own rules."""
    out = []
    for n, p in enumerate(papers, 1):
        names = []
        for a in struct_of(p):
            names.append(a["literal"] or f"{AU.surname(a)} {' '.join(AU.initials(a['given']))}".strip())
        author = ", ".join(names[:3]) + (", et al" if len(names) > 3 else "")
        mark = {"article-journal": "J", "paper-conference": "C", "article": "J", "book": "M", "chapter": "M", "thesis": "D", "report": "R", "patent": "P",
                "webpage": "EB/OL", "dataset": "DS"}[DT.normal(p.get("doc_type", ""))]
        line = f"[{n}] {author + '. ' if author else ''}{(p.get('title') or '').rstrip('.')}[{mark}]."
        tail = ", ".join(x for x in (p.get("journal", ""), p.get("publisher", ""), str(p.get("year", ""))) if x)
        if tail:
            line += f" {tail}."
        if p.get("doi"):
            line += f" DOI: {p['doi']}."
        out.append(line)
    return "\n".join(out) + ("\n" if out else "")


def _csv_cell(value: Any) -> str:
    """A cell for a spreadsheet: a text that starts with = + - @ would be run as a formula, so it is led by an apostrophe."""
    s = str(value if value is not None else "")
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def to_csv(papers: list[dict[str, Any]]) -> str:
    """One row per paper for Excel (UTF-8 with a byte order mark, so Chinese titles open correctly)."""
    import csv
    import io

    head = ["Title", "Authors", "Year", "Journal", "Type", "Volume", "Issue", "Pages", "DOI", "URL", "Status", "Rating", "Tags", "Abstract", "Note", "Added"]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(head)
    for p in papers:
        added = time.strftime("%Y-%m-%d", time.localtime(p["added"])) if p.get("added") else ""
        w.writerow([_csv_cell(x) for x in (p.get("title"), "; ".join(AU.reversed_name(a) for a in struct_of(p)), p.get("year"), p.get("journal"), DT.label(p.get("doc_type", "")),
                                          p.get("volume"), p.get("issue"), p.get("pages"), p.get("doi"), p.get("url"), p.get("status"), p.get("rating") or "",
                                          "; ".join(p.get("tags") or []), p.get("abstract"), p.get("note"), added)])
    return "\ufeff" + buf.getvalue()


EXPORTS = {
    "csv": (to_csv, "text/csv; charset=utf-8", "csv"),
    "bibtex": (to_bibtex, "application/x-bibtex; charset=utf-8", "bib"),
    "ris": (to_ris, "application/x-research-info-systems; charset=utf-8", "ris"),
    "csl": (to_csl, "application/vnd.citationstyles.csl+json; charset=utf-8", "json"),
    "gbt": (to_gbt, "text/plain; charset=utf-8", "txt"),
}


def _register_styles() -> None:
    from biomni_ui.papers import citation_styles

    for name, fn in citation_styles.STYLES.items():  # P1-6: APA, IEEE, Vancouver and Harvard reference lists
        EXPORTS[name] = (fn, "text/plain; charset=utf-8", "txt")


_register_styles()


def export(fmt: str, status: str | None = None, level: str | None = None, ref_id: str | None = None,
           ids: list[str] | None = None) -> tuple[str, str, str]:
    """(text, media type, file extension) of the library, or of one status, one project or conversation, or the chosen papers (`ids`, in the
    order given)."""
    if fmt.startswith("csl:"):  # any citation style of the Citation Style Language project, by its id ("csl:nature")
        from biomni_ui.papers import csl_render

        rows = list_papers(status, limit=5000, level=level, ref_id=ref_id, ids=ids)
        if ids:
            order = {pid: i for i, pid in enumerate(ids)}
            rows.sort(key=lambda r: order.get(r["id"], 0))
        return csl_render.render_text(rows, fmt[4:]), "text/plain; charset=utf-8", "txt"
    if fmt not in EXPORTS:
        raise ValueError("The format must be " + ", ".join(EXPORTS) + ", or csl:<style id>.")
    fn, media, ext = EXPORTS[fmt]
    rows = list_papers(status, limit=5000, level=level, ref_id=ref_id, ids=ids)
    if ids:
        order = {pid: i for i, pid in enumerate(ids)}
        rows.sort(key=lambda r: order.get(r["id"], 0))
    return fn(rows), media, ext


# ---- the agent ----------------------------------------------------------------------------------------------------------------

def agent_save(resolver: refs.RefResolver, identifier_text: str) -> str:
    """save_paper: one or several identifiers. They are linked to the conversation and project the task runs in."""
    conv, proj = context()
    items = split_identifiers(identifier_text)
    if not items:
        return "Not saved: give a PMID, a DOI or a link."
    results = add_many(resolver, items, conv, proj)
    lines = []
    for r in results:
        if r["status"] == "error":
            lines.append(f"- not saved, {r['identifier'][:60]}: {r['error']}")
            continue
        p = r["paper"]
        head = "already in the library" if r["status"] == "existed" else "saved"
        who = authors_of(p.get("authors", ""))
        lines.append(f"- {head}: {p.get('title') or p.get('url')} ({', '.join(who[:3]) or 'no authors listed'}; "
                     f"{p.get('journal') or 'no journal'}, {p.get('year') or 'no year'}). Status: {p['status']}.")
    added = sum(r["status"] == "added" for r in results)
    return f"{added} of {len(results)} saved to the paper library" + (" (linked to this conversation and project)" if (conv or proj) else "") + ":\n" + "\n".join(lines)


def agent_list(status: str = "", query: str = "", scope: str = "auto") -> str:
    """list_papers: the papers of this conversation when scope is auto and there is one, otherwise the whole library."""
    conv, proj = context()
    st = status if status in STATUSES else None
    level, ref = None, None
    if scope == "conversation" and not conv:
        return "There is no conversation to list papers for; ask for the whole library instead."
    if scope == "conversation" or (scope == "auto" and conv):
        level, ref = "conversation", conv
    elif scope == "project" and proj:
        level, ref = "project", proj
    rows = list_papers(st, query, limit=30, level=level, ref_id=ref)
    where = " in this conversation" if level == "conversation" else (" in this project" if level == "project" else " in the library")
    if not rows:
        return "No papers" + where + (f" with status {status}" if st else "") + (f" matching {query!r}" if query else "") + "."
    lines = []
    for p in rows:
        who = authors_of(p.get("authors", ""))
        pdf = " [PDF]" if p.get("has_pdf") else ""
        lines.append(f"- [{p['status']}]{pdf} {p.get('title') or p.get('url')} ({', '.join(who[:2]) or 'no authors'}; {p.get('journal') or ''} {p.get('year') or ''}) {p.get('url')}")
    return "\n".join(lines)
