"""The kind of a reference (journal article, conference paper, book, chapter, thesis...) and how each format and citation style names it.

A library that treats everything as a journal article formats a book or a thesis wrongly in every citation style. The type is kept as the
Citation Style Language name (the one the styles read) and translated for each format at the edge: RIS, BibTeX, Zotero, Crossref, PubMed.
Pure data and small functions; nothing here reaches the app.
"""

from __future__ import annotations

DEFAULT = "article-journal"

# CSL type, label, RIS TY, BibTeX entry, Zotero itemType, the name of the "container" a reader sees for this type
TYPES: list[tuple[str, str, str, str, str, str]] = [
    ("article-journal", "Journal article", "JOUR", "article", "journalArticle", "Journal"),
    ("paper-conference", "Conference paper", "CPAPER", "inproceedings", "conferencePaper", "Proceedings"),
    ("article", "Preprint", "UNPB", "unpublished", "preprint", "Server or journal"),
    ("book", "Book", "BOOK", "book", "book", "Series"),
    ("chapter", "Book chapter", "CHAP", "incollection", "bookSection", "Book title"),
    ("thesis", "Thesis", "THES", "phdthesis", "thesis", "University"),
    ("report", "Report", "RPRT", "techreport", "report", "Institution"),
    ("patent", "Patent", "PAT", "misc", "patent", "Patent office"),
    ("webpage", "Web page", "ELEC", "misc", "webpage", "Website"),
    ("dataset", "Dataset", "DATA", "misc", "dataset", "Repository"),
]
IDS = [t[0] for t in TYPES]
_RIS = {t[2]: t[0] for t in TYPES} | {"CONF": "paper-conference", "CPAPER": "paper-conference", "ABST": "paper-conference", "EBOOK": "book", "ECHAP": "chapter",
                                       "GEN": DEFAULT, "JFULL": DEFAULT, "MGZN": DEFAULT, "NEWS": DEFAULT, "ELEC": "webpage", "RPRT": "report",
                                       "DISS": "thesis", "THES": "thesis", "PAT": "patent", "DATA": "dataset", "PPR": "article", "UNPB": "article"}
_BIB = {"article": DEFAULT, "inproceedings": "paper-conference", "conference": "paper-conference", "proceedings": "paper-conference",
        "book": "book", "inbook": "chapter", "incollection": "chapter", "phdthesis": "thesis", "mastersthesis": "thesis", "thesis": "thesis",
        "techreport": "report", "report": "report", "patent": "patent", "online": "webpage", "electronic": "webpage", "dataset": "dataset",
        "unpublished": "article", "misc": DEFAULT}
_ZOTERO = {t[4]: t[0] for t in TYPES} | {"magazineArticle": DEFAULT, "newspaperArticle": DEFAULT, "document": DEFAULT, "manuscript": "article"}
_CROSSREF = {"journal-article": DEFAULT, "proceedings-article": "paper-conference", "book": "book", "monograph": "book", "edited-book": "book",
             "reference-book": "book", "book-chapter": "chapter", "book-section": "chapter", "reference-entry": "chapter", "dissertation": "thesis",
             "report": "report", "posted-content": "article", "dataset": "dataset", "peer-review": DEFAULT}


def normal(value: str) -> str:
    """A type as the library stores it: a known CSL name, else the default. Empty and unknown types become a journal article."""
    v = str(value or "").strip()
    return v if v in IDS else DEFAULT


def from_ris(ty: str) -> str:
    return _RIS.get(str(ty or "").strip().upper(), DEFAULT)


def from_bibtex(kind: str) -> str:
    return _BIB.get(str(kind or "").strip().lower(), DEFAULT)


def from_zotero(item_type: str) -> str:
    return _ZOTERO.get(str(item_type or "").strip(), DEFAULT)


def from_crossref(kind: str) -> str:
    return _CROSSREF.get(str(kind or "").strip().lower(), DEFAULT)


_ENDNOTE = {"17": "JOUR", "10": "RPRT", "6": "BOOK", "5": "CHAP", "47": "CONF", "32": "THES", "12": "ELEC", "25": "PAT", "59": "DATA", "27": "RPRT"}


def from_endnote(element: object) -> str:
    """EndNote XML <ref-type name="Journal Article">17</ref-type>: the number is EndNote's own reference type; the name is read when it is a known one."""
    number = str(getattr(element, "text", "") or "").strip()
    name = str(getattr(element, "attrib", {}).get("name", "") if element is not None else "").lower()
    if number in _ENDNOTE:
        return from_ris(_ENDNOTE[number])
    for word, ris in (("conference", "CONF"), ("book section", "CHAP"), ("chapter", "CHAP"), ("book", "BOOK"), ("thesis", "THES"), ("report", "RPRT"),
                      ("patent", "PAT"), ("web", "ELEC"), ("preprint", "UNPB")):
        if word in name:
            return from_ris(ris)
    return DEFAULT


def from_pubmed(pubtypes: list[str] | None) -> str:
    """PubMed's publication types: a preprint is told by its type; everything else PubMed holds is read as an article."""
    low = {str(t).lower() for t in pubtypes or []}
    if "preprint" in low:
        return "article"
    if "book" in low or "books and documents" in low:
        return "book"
    return DEFAULT


def row(csl: str) -> tuple[str, str, str, str, str, str]:
    return next(t for t in TYPES if t[0] == normal(csl))


def to_ris(csl: str) -> str:
    return row(csl)[2] if normal(csl) != "paper-conference" else "CONF"


def to_bibtex(csl: str) -> str:
    return row(csl)[3]


def to_zotero(csl: str) -> str:
    return row(csl)[4]


def label(csl: str) -> str:
    return row(csl)[1]


def listing() -> list[dict[str, str]]:
    return [{"id": t[0], "label": t[1], "container": t[5]} for t in TYPES]
