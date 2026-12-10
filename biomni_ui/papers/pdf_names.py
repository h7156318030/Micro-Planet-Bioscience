"""The names of the paper library's PDF files, and the list that ties each file to its paper.

The rule (the common "author_year_journal_title_identifier" form of reference managers, kept short):

    FirstAuthor_Year_Journal_Short-title_PMID12345678.pdf
    Jongh_2026_NatCommun_SLITRK2-knockdown-rescues-axonal_PMID43020779.pdf

- First author: the family name (a Chinese name stays whole); "Anon" when no author is known.
- Year: four digits, "nd" when unknown.
- Journal: its usual abbreviation (Nature Biotechnology -> NatBiotechnol); left out when unknown.
- Short title: the first five meaningful words, at most 40 characters.
- Identifier: the PubMed id, else the DOI (its last part), else the library's own id. It is what makes the name unique and traceable.
"""

from __future__ import annotations

import csv
import io
import re
from pathlib import Path
from typing import Any

from biomni_ui.papers import authors as AU

INDEX_NAME = "_文献清单_paper-index.csv"
NAME_LIMIT = 150
RULE = "FirstAuthor_Year_Journal_Short-title_PMID(or DOI).pdf"

# Words of journal titles as the standard (ISO 4 / NLM) abbreviations write them; a word that is not here is kept.
_ABBREV = {
    "journal": "J", "the": "", "of": "", "and": "", "&": "", "in": "", "for": "", "on": "", "de": "", "la": "", "nature": "Nat", "science": "Sci", "sciences": "Sci",
    "scientific": "Sci", "biotechnology": "Biotechnol", "biology": "Biol", "biological": "Biol", "biomedical": "Biomed", "biomedicine": "Biomed",
    "communications": "Commun", "communication": "Commun", "medicine": "Med", "medical": "Med", "research": "Res", "therapy": "Ther", "therapeutics": "Ther",
    "therapies": "Ther", "molecular": "Mol", "cellular": "Cell", "clinical": "Clin", "immunology": "Immunol", "immunotherapy": "Immunother", "oncology": "Oncol",
    "engineering": "Eng", "international": "Int", "european": "Eur", "american": "Am", "genetics": "Genet", "genomics": "Genomics", "genome": "Genome",
    "reviews": "Rev", "review": "Rev", "proceedings": "Proc", "national": "Natl", "academy": "Acad", "investigation": "Invest", "experimental": "Exp",
    "pharmacology": "Pharmacol", "pharmaceutical": "Pharm", "chemistry": "Chem", "chemical": "Chem", "technology": "Technol", "development": "Dev",
    "discovery": "Discov", "hematology": "Hematol", "haematology": "Haematol", "pathology": "Pathol", "physiology": "Physiol", "microbiology": "Microbiol",
    "virology": "Virol", "neuroscience": "Neurosci", "neurology": "Neurol", "reports": "Rep", "report": "Rep", "advances": "Adv", "annals": "Ann", "annual": "Annu",
    "bulletin": "Bull", "archives": "Arch", "frontiers": "Front", "current": "Curr", "opinion": "Opin", "expert": "Expert", "stem": "Stem", "cells": "Cells",
    "acids": "Acids", "nucleic": "Nucleic", "blood": "Blood", "cancer": "Cancer", "cell": "Cell", "gene": "Gene", "human": "Hum", "translational": "Transl",
    "signal": "Signal", "transduction": "Transduct", "targeted": "Target",
}
_STOP = {"a", "an", "the", "of", "in", "on", "for", "and", "to", "with", "by", "from", "at", "as", "is", "are", "via"}
_IN_PHRASES = {"vivo", "vitro", "situ", "silico", "utero"}  # "in vivo" is the subject of a paper, not a filler word
_BAD = re.compile(r"[^\w一-鿿.-]+")


def _clean(text: str, limit: int) -> str:
    return _BAD.sub("", str(text or "").replace("_", "-"))[:limit].strip(".-")


def first_author(row: dict[str, Any]) -> str:
    people = AU.loads(row.get("authors_json") or "") or AU.parse_list(row.get("authors") or "")
    person = people[0] if people else {}
    name = person.get("literal") or f"{person.get('particle') or ''}{person.get('family') or ''}"
    if not name:
        name = re.split(r"[,;，；]", str(row.get("authors") or ""))[0]
    return _clean("".join(str(name).split()), 24) or "Anon"


def journal_short(journal: str) -> str:
    text = re.sub(r"\([^)]*\)", " ", str(journal or "")).split(":")[0].split("=")[0]
    if re.search(r"[一-鿿]", text):
        return _clean(text.replace(" ", ""), 12)
    words = [w for w in re.split(r"[\s,/]+", text.strip().rstrip(".")) if w]
    if len(words) <= 1:
        return _clean(words[0] if words else "", 20)
    parts = []
    for word in words:
        key = word.strip(".").lower()
        short = _ABBREV.get(key, word.strip("."))
        parts.append(short[:1].upper() + short[1:] if short else "")
    return _clean("".join(parts), 24)


def short_title(title: str) -> str:
    text = re.sub(r"<[^>]+>", " ", str(title or ""))
    if len(re.findall(r"[一-鿿]", text)) >= 4:
        return _clean("".join(text.split()), 20)
    words = [w for w in (_clean(w, 30) for w in re.split(r"[\s:;,/()\[\]{}]+", text)) if w]
    meaningful = [w for n, w in enumerate(words) if w.lower() not in _STOP or (w.lower() == "in" and n + 1 < len(words) and words[n + 1].lower() in _IN_PHRASES)] or words
    out = ""
    for word in meaningful[:5]:
        if out and len(out) + 1 + len(word) > 40:
            break
        out = f"{out}-{word}" if out else word[:40]
    return out


def identifier(row: dict[str, Any]) -> str:
    key = str(row.get("key") or "")
    if key.lower().startswith("pmid:"):
        return "PMID" + _clean(key[5:], 12)
    doi = str(row.get("doi") or "").strip()
    if doi:
        return "DOI-" + _clean(doi.split("/", 1)[-1].replace("/", "-"), 28)
    return "ID" + _clean(str(row.get("id") or ""), 8)


def pdf_name(row: dict[str, Any]) -> str:
    year = re.search(r"(19|20)\d\d", str(row.get("year") or ""))
    parts = [first_author(row), year.group(0) if year else "nd", journal_short(row.get("journal") or ""), short_title(row.get("title") or ""), identifier(row)]
    ident = parts[-1]
    head = "_".join(p for p in parts[:-1] if p)[: NAME_LIMIT - len(ident) - 5].rstrip("_.-")
    return f"{head}_{ident}.pdf"


def free_name(folder: Path, wanted: str, own: str = "") -> str:
    """The name, numbered when another file already has it (`own`: the file's present name, which it may keep)."""
    name, n = wanted, 1
    while name.lower() != own.lower() and (folder / name).exists():
        n += 1
        name = f"{wanted[:-4]}-{n}.pdf"
    return name


def index_csv(rows: list[dict[str, Any]]) -> str:
    """The list kept beside the PDFs: which paper each file is. Opens in Excel (UTF-8 with a mark)."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(["文件名 file", "第一作者 first author", "年份 year", "期刊 journal", "标题 title", "PMID", "DOI"])
    for row in sorted(rows, key=lambda r: str(r.get("pdf_path") or "").lower()):
        key = str(row.get("key") or "")
        cells = [row.get("pdf_path") or "", first_author(row), row.get("year") or "", row.get("journal") or "", row.get("title") or "",
                 key[5:] if key.lower().startswith("pmid:") else "", row.get("doi") or ""]
        writer.writerow([f"'{c}" if str(c).startswith(("=", "+", "-", "@")) else c for c in cells])  # a title is text, never a formula
    return "﻿" + out.getvalue()
