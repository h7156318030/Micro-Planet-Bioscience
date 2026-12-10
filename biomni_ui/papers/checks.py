"""Checks a reference manager makes on papers it holds, each started by the user (nothing here runs by itself):

- retractions and corrections: Crossref holds the notices publishers deposit and the Retraction Watch database; a paper with a notice against
  its DOI is marked retracted, under an expression of concern, or corrected. A paper without a DOI cannot be checked.
- author names: the names a lookup gave as text ("John Smith") are guesses; the DOI's Crossref record has family and given names apart, so the
  guess is replaced by them when the two lists plainly describe the same authors.
- preview before saving: what a list of PMIDs and DOIs would save, with the ones already in the library marked, so a wrong number is caught
  before it becomes a row.

Only the DOI, a PMID or a link goes to Crossref, PubMed or the page itself, as the library's lookup always did.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any

from biomni_ui.agent import refs
from biomni_ui.papers import authors as AU
from biomni_ui.papers import papers

RETRACTED = {"retraction", "withdrawal", "removal", "partial_retraction", "retracted"}
CONCERN = {"expression_of_concern", "expression-of-concern", "concern"}
CORRECTED = {"correction", "erratum", "corrigendum", "addendum", "clarification", "corrected"}
MAX_CHECK = 60  # papers per request: each is a call to Crossref


def _state_of(kinds: set[str]) -> str:
    if kinds & RETRACTED:
        return "retracted"
    if kinds & CONCERN:
        return "concern"
    if kinds & CORRECTED:
        return "corrected"
    return ""


def _notices(message: dict[str, Any], doi: str) -> list[dict[str, str]]:
    out = []
    for n in message.get("updated-by") or []:  # on the work itself
        if isinstance(n, dict):
            out.append({"type": str(n.get("type") or n.get("label") or "").lower().replace(" ", "_"), "doi": str(n.get("DOI") or ""), "source": str(n.get("source") or "")})
    return out


def retraction_of(doi: str, get: Any = None) -> dict[str, Any]:
    """{state, notices}: state is "retracted", "concern", "corrected" or "" (nothing found). Raises ValueError when Crossref cannot be reached."""
    get = get or refs._get
    doi = doi.strip().lower()
    if not re.fullmatch(r"10\.\d{4,9}/\S{1,200}", doi):
        raise ValueError("This paper has no usable DOI.")
    try:
        r = get(refs.CROSSREF + doi)
        if r.status_code == 404:
            raise ValueError("Crossref does not know this DOI.")
        if not r.ok:
            raise ValueError(f"Crossref answered {r.status_code}.")
        message = (refs._json_of(r) or {}).get("message") or {}
        notices = _notices(message, doi)
        # the notices that point at this DOI, for records that do not list them on the work itself
        q = get(refs.CROSSREF.rstrip("/"), params={"filter": f"updates:{doi}", "rows": 20, "select": "DOI,type,update-to"})
        if q.ok:
            for item in ((refs._json_of(q) or {}).get("message") or {}).get("items") or []:
                for u in item.get("update-to") or []:
                    if isinstance(u, dict) and str(u.get("DOI", "")).lower() == doi:
                        note = {"type": str(u.get("type") or "").lower().replace(" ", "_"), "doi": str(item.get("DOI") or ""), "source": str(u.get("source") or "")}
                        if note not in notices:
                            notices.append(note)
    except ValueError:
        raise
    except Exception as e:  # network errors, bad JSON
        raise ValueError(f"Crossref could not be reached ({type(e).__name__}).") from e
    kept = [n for n in notices if _state_of({n["type"]})]
    return {"state": _state_of({n["type"] for n in kept}), "notices": kept[:6]}


def check_retractions(paper_ids: list[str], get: Any = None) -> list[dict[str, Any]]:
    """Check each paper once and keep the answer (when and what). One result per paper: state, notices, or the reason it could not be checked."""
    out: list[dict[str, Any]] = []
    for pid in paper_ids[:MAX_CHECK]:
        p = papers.get(pid)
        if p is None:
            out.append({"id": pid, "status": "failed", "message": "No such paper."})
            continue
        if not p.get("doi"):
            out.append({"id": pid, "status": "skipped", "message": "No DOI to check."})
            continue
        try:
            info = retraction_of(p["doi"], get)
        except ValueError as e:
            out.append({"id": pid, "status": "failed", "message": str(e)})
            continue
        db = papers._db()
        try:
            db.execute("UPDATE papers SET retraction = ?, retraction_checked = ? WHERE id = ?", (json.dumps(info, ensure_ascii=False) if info["state"] else "", time.time(), pid))
            db.commit()
        finally:
            db.close()
        out.append({"id": pid, "status": "checked", "state": info["state"], "notices": info["notices"], "message": ""})
    return out


def _tokens(a: dict[str, Any]) -> set[str]:
    return {t.lower().strip(".") for t in re.split(r"[\s\-]+", " ".join([a.get("given", ""), a.get("particle", ""), a.get("family", ""), a.get("literal", "")])) if t}


def same_people(stored: list[dict[str, Any]], source: list[dict[str, Any]]) -> bool:
    """Do the two lists describe the same authors? Each source author's whole family name must be among one stored author's words (order and
    given names are not compared: a guess may have the two the wrong way round, which is what is being repaired)."""
    if not stored or not source or abs(len(stored) - len(source)) > max(2, len(source) // 5):
        return False
    pool = [_tokens(a) for a in stored]
    hits = 0
    for s in source:
        family = {t.lower().strip(".") for t in re.split(r"[\s\-]+", " ".join([s.get("particle", ""), s.get("family", "")]).strip() or s.get("literal", "")) if t}
        if family and any(family <= tokens for tokens in pool):
            hits += 1
    return hits >= 0.8 * len(source)


def verify_authors(paper_id: str, resolver: refs.RefResolver | None = None) -> dict[str, Any]:
    """Replace a paper's guessed names by the split names its DOI (Crossref) or PMID (PubMed) gives. Names the user wrote are never touched."""
    p = papers.get(paper_id)
    if p is None:
        return {"id": paper_id, "status": "failed", "message": "No such paper."}
    stored = p["author_list"]
    if not p["authors_unsure"]:
        return {"id": paper_id, "status": "same", "message": "The names were not guesses."}
    resolver = resolver or papers.default_resolver()
    looks = []
    if p.get("doi"):
        looks.append(("doi", p["doi"]))
    if str(p.get("key", "")).startswith("pmid:"):
        looks.append(("pmid", p["key"].split(":", 1)[1]))
    if not looks:
        return {"id": paper_id, "status": "no_source", "message": "No DOI or PMID to check the names against."}
    for kind, ident in looks:
        rec = resolver.resolve([{"kind": kind, "id": ident}]).get(refs.key_of(kind, ident)) or {}
        source = AU.clean_list(rec.get("authors_struct"))
        if not source:
            continue
        if not same_people(stored, source):
            return {"id": paper_id, "status": "mismatch", "message": "The lookup lists other authors than the library does; nothing was changed."}
        people = [dict(a, guess=False) for a in source]
        db = papers._db()
        try:
            db.execute("UPDATE papers SET authors = ?, authors_json = ?, updated = ? WHERE id = ?", (AU.text_of(people)[:papers.EDITABLE["authors"]], AU.dumps(people), time.time(), paper_id))
            db.commit()
        finally:
            db.close()
        papers._index(paper_id)
        return {"id": paper_id, "status": "updated", "message": "The names were taken from " + ("Crossref." if kind == "doi" else "PubMed.")}
    return {"id": paper_id, "status": "no_source", "message": "The lookup gave no author names."}


def verify_all(paper_ids: list[str], resolver: refs.RefResolver | None = None) -> list[dict[str, Any]]:
    return [verify_authors(pid, resolver) for pid in paper_ids[:MAX_CHECK]]


PUBMED_SEARCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"


def pubmed_abstract_for_doi(doi: str, get: Any = None) -> str:
    """The abstract PubMed holds for a DOI ("" when PubMed has none or the DOI matches more than one record). Publishers often do not deposit
    abstracts with Crossref, but PubMed has them; this is the second place to look."""
    get = get or refs._get
    try:
        r = get(PUBMED_SEARCH, params={"db": "pubmed", "term": f"{doi}[AID]", "retmode": "json"})
        ids = ((refs._json_of(r) or {}).get("esearchresult") or {}).get("idlist") or []
        if len(ids) != 1:
            return ""
        f = get(refs.PUBMED_FETCH, params={"db": "pubmed", "id": ids[0], "retmode": "xml"})
        return refs.parse_pubmed_abstracts(f.text).get(ids[0], "") if f.ok else ""
    except Exception:
        return ""


def complete_details(paper_ids: list[str], resolver: refs.RefResolver | None = None, get: Any = None) -> list[dict[str, Any]]:
    """Fill in what a paper is missing (abstract, volume, issue, pages, publisher, and the type when it is still the default) from its DOI or PMID.
    Fields the library already has are never overwritten."""
    resolver = resolver or papers.default_resolver()
    out: list[dict[str, Any]] = []
    for pid in paper_ids[:MAX_CHECK]:
        p = papers.get(pid)
        if p is None:
            out.append({"id": pid, "status": "failed", "message": "No such paper.", "fields": []})
            continue
        looks = []
        if p.get("doi"):
            looks.append(("doi", p["doi"]))
        if str(p.get("key", "")).startswith("pmid:"):
            looks.append(("pmid", p["key"].split(":", 1)[1]))
        if not looks:
            out.append({"id": pid, "status": "no_source", "message": "No DOI or PMID to look up.", "fields": []})
            continue
        found: dict[str, Any] = {}
        for kind, ident in looks:  # the first lookup that has a value for a field wins
            rec = resolver.resolve([{"kind": kind, "id": ident}]).get(refs.key_of(kind, ident)) or {}
            for key, value in rec.items():
                if value and not found.get(key):
                    found[key] = value
        if not p.get("abstract") and not found.get("abstract") and p.get("doi"):
            found["abstract"] = pubmed_abstract_for_doi(p["doi"], get)
        sets, args, changed = [], [], []
        for field in ("abstract", "volume", "issue", "pages", "publisher"):
            if not p.get(field) and found.get(field):
                sets.append(f"{field} = ?")
                args.append(str(found[field])[:papers.EDITABLE[field]])
                changed.append(field)
        if p.get("doc_type") == papers.DT.DEFAULT and found.get("doc_type") and found["doc_type"] != papers.DT.DEFAULT:
            sets.append("doc_type = ?")
            args.append(papers.DT.normal(found["doc_type"]))
            changed.append("doc_type")
        if not sets:
            out.append({"id": pid, "status": "same", "message": "Nothing to add.", "fields": []})
            continue
        sets.append("updated = ?")
        args.append(time.time())
        db = papers._db()
        try:
            db.execute(f"UPDATE papers SET {', '.join(sets)} WHERE id = ?", (*args, pid))
            db.commit()
        finally:
            db.close()
        papers._index(pid)
        out.append({"id": pid, "status": "updated", "message": "Added: " + ", ".join(changed) + ".", "fields": changed})
    return out


def preview(text: str, resolver: refs.RefResolver | None = None) -> list[dict[str, Any]]:
    """What saving these identifiers would add: one entry per identifier with its title, authors, journal and year, and `existing` (the id of the
    paper the library already has) so it is not saved twice. Nothing is saved."""
    resolver = resolver or papers.default_resolver()
    out: list[dict[str, Any]] = []
    for ident in papers.split_identifiers(text):
        entry: dict[str, Any] = {"identifier": ident, "ok": False, "existing": None, "title": "", "authors": "", "journal": "", "year": "", "doi": "", "error": ""}
        try:
            kind, value = papers.parse_identifier(ident)
        except ValueError as e:
            entry["error"] = str(e)
            out.append(entry)
            continue
        db = papers._db()
        try:
            row = db.execute("SELECT id FROM papers WHERE key = ? AND trashed = 0", (f"{kind}:{value}",)).fetchone()
        finally:
            db.close()
        rec = {} if row else (resolver.resolve([{"kind": kind, "id": value}]).get(refs.key_of(kind, value)) or {})
        if row:
            paper = papers.get(row["id"]) or {}
            entry.update(ok=True, existing=row["id"], title=paper.get("title", ""), authors=paper.get("authors", ""), journal=paper.get("journal", ""), year=paper.get("year", ""), doi=paper.get("doi", ""))
        elif rec and (rec.get("title") or kind == "url"):
            names = [str(a) for a in rec.get("author_list") or []]
            doi = str(rec.get("doi") or (value if kind == "doi" else "")).lower()
            same = papers.find_duplicate(doi, rec.get("title", ""), str(rec.get("year", ""))) if doi or rec.get("title") else None
            entry.update(ok=True, existing=same, title=rec.get("title") or rec.get("site", ""), authors=", ".join(names[:4]) + (f" … (+{len(names) - 4})" if len(names) > 4 else ""),
                         journal=rec.get("journal", ""), year=str(rec.get("year", "")), doi=doi)
        else:
            entry["error"] = "Could not be looked up. Check the number or the DOI."
        out.append(entry)
    return out
