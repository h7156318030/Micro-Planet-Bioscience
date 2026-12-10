"""Bringing a library in from other reference managers: RIS, BibTeX, EndNote XML and CSL-JSON (the formats NoteExpress, Zotero, Mendeley,
EndNote and most others export). The format can be left to "auto": it is told from the text. Each record becomes a saved paper, unless the library already has the same paper (same DOI, or the same title):
then the existing one is linked to the project or conversation, and nothing is saved twice.

Nothing here reaches the network: the records are read from the file the user chose, and only that.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import uuid
import xml.etree.ElementTree as ET
from typing import Any

from biomni_ui.papers import authors as AU
from biomni_ui.papers import doctype as DT

MAX_BYTES = 8 * 1024 * 1024  # a file this large is more than a library's worth; larger ones are refused
MAX_RECORDS = 5000
_RIS_LINE = re.compile(r"^([A-Z][A-Z0-9])  - ?(.*)$")
_BIB_START = re.compile(r"@(\w+)\s*[{(]")
_BIB_FIELD = re.compile(r"\s*,?\s*([A-Za-z][A-Za-z0-9_-]*)\s*=\s*")


def _clean(value: str) -> str:
    return " ".join(str(value or "").replace("{", "").replace("}", "").split())


def _doi(value: str) -> str:
    v = (value or "").strip()
    v = re.sub(r"^(?:doi:\s*|https?://(?:dx\.)?doi\.org/)", "", v, flags=re.IGNORECASE)
    return v.strip().lower() if v.startswith("10.") else ""


def _year(value: str) -> str:
    m = re.search(r"(19|20)\d{2}", value or "")
    return m.group(0) if m else ""


def _record(**kw: Any) -> dict[str, Any]:
    rec = {"title": "", "authors": [], "journal": "", "year": "", "doi": "", "url": "", "pmid": "", "abstract": "", "volume": "", "issue": "",
           "pages": "", "tags": [], "zotero_key": "", "author_structs": [], "doc_type": "", "publisher": ""}
    rec.update(kw)
    return rec


def add_author(rec: dict[str, Any], person: dict[str, Any] | str | None) -> None:
    """Add one author, already split (a dict) or as text ("Family, Given" is read as it is, "Given Family" is a guess and marked so)."""
    a = AU.parse_name(person) if isinstance(person, str) else person
    if a:
        rec["author_structs"].append(a)
        # A name written without a comma ("Smith JA") is listed as written; "Family, Given" and fields given apart read "Given Family".
        rec["authors"].append(_clean(person) if isinstance(person, str) and "," not in person else AU.display(a))


def parse_ris(text: str) -> list[dict[str, Any]]:
    """RIS records: one record per TY ... ER block. The tags used are the common ones (TI, AU, JO, PY, DO, UR, AN)."""
    records: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for raw in text.splitlines():
        m = _RIS_LINE.match(raw.rstrip())
        if not m:
            continue
        tag, value = m.group(1), m.group(2).strip()
        if tag == "TY":
            cur = _record(doc_type=DT.from_ris(value))
            records.append(cur)
            continue
        if cur is None:
            continue
        if tag == "ER":
            cur = None
        elif tag in ("AU", "A1"):
            if value:
                add_author(cur, value)
        elif tag in ("TI", "T1") and not cur["title"]:
            cur["title"] = _clean(value)
        elif tag in ("JO", "JF", "JA", "T2") and not cur["journal"]:
            cur["journal"] = _clean(value)
        elif tag in ("PY", "Y1", "DA") and not cur["year"]:
            cur["year"] = _year(value)
        elif tag == "DO" and not cur["doi"]:
            cur["doi"] = _doi(value)
        elif tag == "UR" and not cur["url"]:
            cur["url"] = value
        elif tag == "AN" and value.isdigit():
            cur["pmid"] = value
        elif tag in ("AB", "N2") and not cur["abstract"]:
            cur["abstract"] = value
        elif tag == "VL" and not cur["volume"]:
            cur["volume"] = _clean(value)
        elif tag == "IS" and not cur["issue"]:
            cur["issue"] = _clean(value)
        elif tag == "SP" and not cur["pages"]:
            cur["pages"] = _clean(value)
        elif tag == "EP" and cur["pages"] and "-" not in cur["pages"]:
            cur["pages"] = f"{cur['pages']}-{_clean(value)}"
        elif tag == "KW" and value:
            cur["tags"].append(_clean(value))
        elif tag == "PB" and not cur["publisher"]:
            cur["publisher"] = _clean(value)
    return [r for r in records if r["title"] or r["doi"]]


def _bib_fields(body: str) -> dict[str, str]:
    """The fields of one BibTeX entry body (after the cite key): name = {value}, name = "value" or name = number."""
    out: dict[str, str] = {}
    i = body.find(",")
    if i < 0:
        return out
    s = body[i + 1:]
    pos = 0
    while True:
        m = _BIB_FIELD.search(s, pos)
        if not m:
            break
        name, j = m.group(1).lower(), m.end()
        if j < len(s) and s[j] == "{":
            depth, k = 0, j
            while k < len(s):
                if s[k] == "{":
                    depth += 1
                elif s[k] == "}":
                    depth -= 1
                    if depth == 0:
                        break
                k += 1
            value, pos = s[j + 1:k], k + 1
        elif j < len(s) and s[j] == '"':
            k = s.find('"', j + 1)
            value, pos = (s[j + 1:k], k + 1) if k > 0 else (s[j + 1:], len(s))
        else:
            word = re.match(r"[^,\s}]+", s[j:])
            value = word.group(0) if word else ""
            pos = j + len(value)
        out[name] = value
    return out


def parse_bibtex(text: str) -> list[dict[str, Any]]:
    """BibTeX entries (@article, @inproceedings and the rest; @comment, @string and @preamble are skipped). Nested braces are read."""
    records: list[dict[str, Any]] = []
    pos = 0
    while True:
        m = _BIB_START.search(text, pos)
        if not m:
            break
        kind = m.group(1).lower()
        opener = text[m.end() - 1]
        closer = "}" if opener == "{" else ")"
        depth, k = 1, m.end()
        while k < len(text) and depth:
            c = text[k]
            if c == opener:
                depth += 1
            elif c == closer:
                depth -= 1
            k += 1
        body = text[m.end():k - 1]
        pos = k
        if kind in ("comment", "preamble", "string"):
            continue
        f = _bib_fields(body)
        authors = [a for a in re.split(r"\s+and\s+", f.get("author", "")) if a.strip() and a.strip().lower() != "others"]
        rec = _record(title=_clean(f.get("title", "")), doc_type=DT.from_bibtex(kind), publisher=_clean(f.get("publisher", "")),
                      journal=_clean(f.get("journal") or f.get("booktitle") or f.get("school") or f.get("institution") or f.get("series", "")),
                      year=_year(f.get("year", "")), doi=_doi(f.get("doi", "")), url=f.get("url", "").strip(),
                      pmid=f.get("pmid", "").strip() if f.get("pmid", "").strip().isdigit() else "",
                      abstract=" ".join(f.get("abstract", "").replace("{", "").replace("}", "").split()), volume=_clean(f.get("volume", "")),
                      issue=_clean(f.get("number", "")), pages=_clean(f.get("pages", "")).replace("--", "-"),
                      tags=[_clean(k) for k in re.split(r"[;,]", f.get("keywords", "")) if _clean(k)])
        for a in authors:
            add_author(rec, a)
        if rec["title"] or rec["doi"]:
            records.append(rec)
    return records


def parse_endnote_xml(text: str) -> list[dict[str, Any]]:
    """EndNote XML (File > Export, XML): each <record> with its titles, authors, dates, DOI and links."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError as e:
        raise ValueError(f"The file is not valid EndNote XML ({e.msg}).") from e

    def first(rec: ET.Element, *paths: str) -> str:
        for path in paths:
            el = rec.find(path)
            if el is not None and el.text and el.text.strip():
                return " ".join(el.text.split())
        return ""

    records = []
    for rec in root.iter("record"):
        urls = [" ".join(u.text.split()) for u in rec.findall("urls/related-urls/url") if u.text and u.text.strip()]
        rec_out = _record(
            title=first(rec, "titles/title", ".//title"),
            journal=first(rec, "titles/secondary-title", "periodical/full-title", "titles/alt-title"),
            year=_year(first(rec, "dates/year")),
            doi=_doi(first(rec, "electronic-resource-num")),
            url=urls[0] if urls else "",
            abstract=first(rec, "abstract"), volume=first(rec, "volume"), issue=first(rec, "number"), pages=first(rec, "pages"),
            tags=[" ".join(k.text.split()) for k in rec.findall("keywords/keyword") if k.text and k.text.strip()],
            publisher=first(rec, "publisher"),
            doc_type=DT.from_endnote(rec.find("ref-type")),
        )
        for a in rec.findall("contributors/authors/author"):
            if a.text and a.text.strip():
                add_author(rec_out, " ".join(a.text.split()))
        if rec_out["title"] or rec_out["doi"]:
            records.append(rec_out)
    return records


def parse_csl_json(text: str) -> list[dict[str, Any]]:
    """CSL-JSON: a list of items (Zotero, Mendeley, Pandoc, this library's own export), or an object with an "items" list."""
    try:
        data = json.loads(text)
    except ValueError as e:
        raise ValueError(f"The file is not valid CSL-JSON ({e}).") from e
    if isinstance(data, dict):
        data = data.get("items") or [data]
    if not isinstance(data, list):
        raise ValueError("CSL-JSON must be a list of items.")
    records = []
    for it in data:
        if not isinstance(it, dict):
            continue
        issued = it.get("issued") or {}
        parts = issued.get("date-parts") if isinstance(issued, dict) else None
        year = _year(str(parts[0][0])) if parts and parts[0] else _year(str(issued.get("raw", "") if isinstance(issued, dict) else ""))
        title = it.get("title", "")
        container = it.get("container-title", "")
        if isinstance(title, list):
            title = title[0] if title else ""
        if isinstance(container, list):
            container = container[0] if container else ""
        rec = _record(title=_clean(str(title)), doc_type=DT.normal(it.get("type", "")), publisher=_clean(str(it.get("publisher", ""))),
                      journal=_clean(str(container)), year=year, doi=_doi(str(it.get("DOI", ""))), url=str(it.get("URL", "")).strip(),
                      pmid=str(it.get("PMID", "")).strip() if str(it.get("PMID", "")).strip().isdigit() else "",
                      abstract=" ".join(str(it.get("abstract", "")).split()), volume=_clean(str(it.get("volume", ""))),
                      issue=_clean(str(it.get("issue", ""))), pages=_clean(str(it.get("page", ""))).replace("--", "-"))
        for a in it.get("author") or []:
            add_author(rec, AU.from_csl(a))
        if rec["title"] or rec["doi"]:
            records.append(rec)
    return records


PARSERS = {"ris": parse_ris, "bibtex": parse_bibtex, "endnote": parse_endnote_xml, "csljson": parse_csl_json}


def detect(text: str) -> str:
    """The format of the text: EndNote XML, CSL-JSON, BibTeX or RIS. Raises ValueError when it looks like none of them."""
    head = text.lstrip("\ufeff \t\r\n")[:4000]
    if head.startswith("<"):
        return "endnote"
    if head.startswith(("[", "{")):
        return "csljson"
    if re.search(r"^\s*@\w+\s*[{(]", head, re.MULTILINE):
        return "bibtex"
    if re.search(r"^TY  - ", head, re.MULTILINE):
        return "ris"
    raise ValueError("The format could not be told. It should be RIS, BibTeX, EndNote XML or CSL-JSON.")


def parse(fmt: str, text: str) -> list[dict[str, Any]]:
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise ValueError("The file is larger than 8 MB. Export a smaller part of the library.")
    if fmt == "auto":
        fmt = detect(text)
    fmt = {"csl": "csljson", "csl-json": "csljson", "xml": "endnote"}.get(fmt, fmt)
    if fmt not in PARSERS:
        raise ValueError("The format must be auto, ris, bibtex, endnote or csljson.")
    return PARSERS[fmt](text)[:MAX_RECORDS]


def import_records(records: list[dict[str, Any]], *, label: str = "", project_id: str = "", conversation_id: str = "") -> dict[str, Any]:
    """Save the records as papers. Returns counts and one line per record: added, existed (the library had it) or skipped (no title)."""
    from biomni_ui.papers import papers

    results: list[dict[str, Any]] = []
    added = existed = skipped = 0
    now = time.time()
    for rec in records:
        title = _clean(rec.get("title", ""))[:400]
        doi = _doi(rec.get("doi", ""))
        year = str(rec.get("year", ""))[:4]
        if not title:
            skipped += 1
            results.append({"title": doi or "(no title)", "status": "skipped", "paper_id": None, "reason": "no title in the record"})
            continue
        same = papers.find_duplicate(doi, title, year)
        if same:
            papers._link_context(same, conversation_id, project_id)
            if rec.get("zotero_key"):
                papers.set_zotero_key(same, str(rec["zotero_key"]))
            papers._index(same)
            existed += 1
            results.append({"title": title, "status": "existed", "paper_id": same, "reason": ""})
            continue
        key = f"doi:{doi}" if doi else f"import:{hashlib.sha1(f'{title.lower()}|{year}'.encode('utf-8')).hexdigest()[:16]}"
        db = papers._db()
        try:
            if db.execute("SELECT 1 FROM papers WHERE key = ?", (key,)).fetchone():
                key = f"import:{uuid.uuid4().hex[:16]}"
        finally:
            db.close()
        people = AU.clean_list(rec.get("author_structs")) or AU.parse_list(", ".join(a for a in rec.get("authors", []) if a))
        authors = (", ".join(a for a in rec.get("authors", []) if a) or AU.text_of(people))[:4000]
        url = (rec.get("url") or "").strip()[:500] or (f"https://doi.org/{doi}" if doi else "")
        if not url and rec.get("pmid"):
            url = f"https://pubmed.ncbi.nlm.nih.gov/{rec['pmid']}/"
        tags = ",".join(dict.fromkeys(str(t).strip()[:40] for t in rec.get("tags", []) if str(t).strip()))[:papers.MAX_TAGS]
        paper = {"id": uuid.uuid4().hex[:12], "key": key, "title": title, "authors": authors, "authors_json": AU.dumps(people), "journal": _clean(rec.get("journal", ""))[:200],
                 "year": year, "doi": doi, "url": url, "status": "to_read", "tags": tags, "note": f"Imported from {label}" if label else "",
                 "added": now, "updated": now, "abstract": str(rec.get("abstract", "")).strip()[:12000], "volume": _clean(rec.get("volume", ""))[:40],
                 "issue": _clean(rec.get("issue", ""))[:40], "pages": _clean(rec.get("pages", ""))[:40], "zotero_key": str(rec.get("zotero_key", ""))[:40],
                 "doc_type": DT.normal(rec.get("doc_type", "")), "publisher": _clean(rec.get("publisher", ""))[:200]}
        db = papers._db()
        try:
            db.execute(
                "INSERT INTO papers (id, key, title, authors, authors_json, journal, year, doi, url, status, tags, note, added, updated, abstract, volume, issue, pages, zotero_key, doc_type, publisher) "
                "VALUES (:id,:key,:title,:authors,:authors_json,:journal,:year,:doi,:url,:status,:tags,:note,:added,:updated,:abstract,:volume,:issue,:pages,:zotero_key,:doc_type,:publisher)", paper)
            db.commit()
        finally:
            db.close()
        papers._link_context(paper["id"], conversation_id, project_id)
        papers._index(paper["id"])
        added += 1
        results.append({"title": title, "status": "added", "paper_id": paper["id"], "reason": ""})
    return {"added": added, "existed": existed, "skipped": skipped, "results": results[:300], "total": len(records)}
