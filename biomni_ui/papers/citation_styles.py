"""P1-6: formatted reference lists in the styles researchers are asked for: APA 7, IEEE, Vancouver (NLM) and Harvard.

The library already exports data formats (BibTeX, RIS, CSL-JSON) and GB/T 7714. This adds the readable reference lists. Each function takes the
library's paper records (title, authors "Smith JA, Doe B", journal, year, doi) and returns plain text, one reference per line.

Limits, stated plainly:
- These are native formatters for journal articles, not a CSL processor. The CSL-JSON export is there for a full processor (Zotero, Word,
  Pandoc) when the journal wants a style that is not here.
- Volume, issue and pages are written when the library has them (an import brings them, and the paper's detail pane lets you fill them in);
  a paper saved by PMID or DOI has none until then. Check each reference against the journal's own rules before submitting.
- Italics are not marked (plain text). Authors are written as the library holds them.
"""

from __future__ import annotations

import re
from typing import Any


def _people(p: dict[str, Any]) -> list[tuple[str, str]]:
    from biomni_ui.papers import papers

    # (surname with its particle, given names): the split names the library keeps; a group name is one surname
    return [(papers.AU.surname(a), a["given"]) for a in papers.struct_of(p)]


def _letters(given: str) -> list[str]:
    """The initials of a given name: 'JA' (PubMed) -> J, A;  'John Adam' -> J, A;  'Jean-Luc' -> J, L."""
    g = (given or "").strip()
    if not g:
        return []
    squeezed = g.replace(".", "").replace(" ", "")
    if " " not in g.replace(".", " ").strip() and squeezed.isupper() and len(squeezed) <= 3:
        return list(squeezed)
    return [w[0].upper() for w in re.split(r"[\s.-]+", g) if w and w[0].isalpha()]


def _clean_title(title: str) -> str:
    return re.sub(r"\s+", " ", (title or "").strip()).rstrip(".")


def _end(text: str) -> str:
    """The text with one closing full stop (kept as ? or ! when it already ends so)."""
    return text if text.endswith(("?", "!", ".")) else text + "."


def _doi_url(doi: str) -> str:
    d = (doi or "").strip()
    d = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", d, flags=re.IGNORECASE)
    return f"https://doi.org/{d}" if d else ""


def _doi_bare(doi: str) -> str:
    return _doi_url(doi).replace("https://doi.org/", "")


def _year(p: dict[str, Any]) -> str:
    return str(p.get("year") or "").strip()


def _vip(p: dict[str, Any]) -> tuple[str, str, str]:
    """Volume, issue and pages, when the library has them (an import or an edit fills them)."""
    return str(p.get("volume") or "").strip(), str(p.get("issue") or "").strip(), str(p.get("pages") or "").strip()


def _volume_issue(volume: str, issue: str) -> str:
    return f"{volume}({issue})" if volume and issue else volume or (f"({issue})" if issue else "")


def _sort_key(p: dict[str, Any]) -> tuple[str, str]:
    people = _people(p)
    return ((people[0][0].lower() if people else (p.get("title") or "").lower()), _year(p))


def apa(papers: list[dict[str, Any]]) -> str:
    """APA 7th edition, alphabetical by first author:  Smith, J. A., Doe, B., & Roe, C. (2020). Title. Journal. https://doi.org/..."""
    lines = []
    for p in sorted(papers, key=_sort_key):
        names = []
        for family, given in _people(p):
            initials = " ".join(f"{c}." for c in _letters(given))
            names.append(f"{family}, {initials}" if initials else family)
        if len(names) > 20:
            author = ", ".join(names[:19]) + ", . . . " + names[-1]
        elif len(names) > 1:
            author = ", ".join(names[:-1]) + ", & " + names[-1]
        else:
            author = names[0] if names else ""
        title = _end(_clean_title(p.get("title", "")))
        head = f"{author} ({_year(p) or 'n.d.'}). {title}" if author else f"{title} ({_year(p) or 'n.d.'})."
        vol, issue, pages = _vip(p)
        journal = ", ".join(x for x in (p.get("journal", "").strip(), _volume_issue(vol, issue), pages.replace("--", "–")) if x)
        journal = _end(journal) if journal else ""
        lines.append(" ".join(x for x in (head, journal, _doi_url(p.get("doi", ""))) if x))
    return "\n".join(lines) + ("\n" if lines else "")


def ieee(papers: list[dict[str, Any]]) -> str:
    """IEEE, numbered in the order given:  [1] J. A. Smith, B. Doe, and C. Roe, "Title," Journal, 2020, doi: 10..."""
    lines = []
    for n, p in enumerate(papers, 1):
        names = []
        for family, given in _people(p):
            initials = " ".join(f"{c}." for c in _letters(given))
            names.append(f"{initials} {family}".strip())
        if len(names) > 6:
            author = names[0] + " et al."
        elif len(names) > 2:
            author = ", ".join(names[:-1]) + ", and " + names[-1]
        elif len(names) == 2:
            author = f"{names[0]} and {names[1]}"
        else:
            author = names[0] if names else ""
        title = _clean_title(p.get("title", ""))
        quoted = f"“{title}{'' if title.endswith(('?', '!')) else ','}”"
        vol, issue, pages = _vip(p)
        tail = ", ".join(x for x in (p.get("journal", "").strip(), f"vol. {vol}" if vol else "", f"no. {issue}" if issue else "",
                                     f"pp. {pages}" if "-" in pages else (f"p. {pages}" if pages else ""), _year(p)) if x)
        doi = _doi_bare(p.get("doi", ""))
        body = " ".join(x for x in (f"{author}," if author else "", quoted, tail + ("," if doi else ".") if tail else "") if x)
        if doi:
            body += f" doi: {doi}."
        lines.append(f"[{n}] {body}".rstrip())
    return "\n".join(lines) + ("\n" if lines else "")


def vancouver(papers: list[dict[str, Any]]) -> str:
    """Vancouver (NLM), numbered in the order given:  1. Smith JA, Doe B, Roe C. Title. Journal. 2020. doi:10..."""
    lines = []
    for n, p in enumerate(papers, 1):
        names = [f"{family} {''.join(_letters(given))}".strip() for family, given in _people(p)]
        author = ", ".join(names[:6]) + (", et al" if len(names) > 6 else "")
        parts = [_end(author) if author else "", _end(_clean_title(p.get("title", "")))]
        journal = p.get("journal", "").strip()
        vol, issue, pages = _vip(p)
        locator = _volume_issue(vol, issue) + (f":{pages}" if pages else "")
        if journal:
            parts.append(_end(journal) if not (_year(p) and locator) else f"{journal}.")
        if _year(p):
            parts.append(f"{_year(p)}{';' + locator if locator else ''}.")
        if p.get("doi"):
            parts.append(f"doi:{_doi_bare(p['doi'])}")
        lines.append(f"{n}. " + " ".join(x for x in parts if x))
    return "\n".join(lines) + ("\n" if lines else "")


def harvard(papers: list[dict[str, Any]]) -> str:
    """Harvard (Cite Them Right), alphabetical:  Smith, J.A., Doe, B. and Roe, C. (2020) 'Title', Journal. Available at: https://doi.org/..."""
    lines = []
    for p in sorted(papers, key=_sort_key):
        names = []
        for family, given in _people(p):
            initials = "".join(f"{c}." for c in _letters(given))
            names.append(f"{family}, {initials}" if initials else family)
        if len(names) > 3:
            author = names[0] + " et al."
        elif len(names) > 1:
            author = ", ".join(names[:-1]) + " and " + names[-1]
        else:
            author = names[0] if names else ""
        title = _clean_title(p.get("title", ""))
        head = f"{author} ({_year(p) or 'no date'}) '{title}'" if author else f"'{title}' ({_year(p) or 'no date'})"
        vol, issue, pages = _vip(p)
        journal = ", ".join(x for x in (p.get("journal", "").strip(), _volume_issue(vol, issue), (f"pp. {pages}" if "-" in pages else f"p. {pages}") if pages else "") if x)
        line = f"{head}, {journal}." if journal else f"{head}."
        if p.get("doi"):
            line += f" Available at: {_doi_url(p['doi'])}."
        lines.append(line)
    return "\n".join(lines) + ("\n" if lines else "")


STYLES = {"apa": apa, "ieee": ieee, "vancouver": vancouver, "harvard": harvard}
