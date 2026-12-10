"""Reference lists in any of the ~10,000 CSL styles (APA, Vancouver, Nature, Cell, GB/T 7714, a journal's own…), through citeproc-py.

The styles are the Citation Style Language project's: ~2,900 independent styles and ~8,000 journal styles that point to one (the
`citeproc-py-styles` package). A user can add a style file of their own (a journal's .csl that is not in the package); it is kept in
ui_data/csl_styles and wins over a package style with the same id. The library's own hand-written formatters (citation_styles.py) stay as the
fallback when this engine is not installed or a style cannot be used.

What is rendered: journal articles (what the library holds), from the split author names, with volume, issue, pages and DOI when the library has
them. The output is plain text, or HTML with the italics and bold the style asks for (so a paste into Word keeps them).
"""

from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any

from biomni_ui.papers import authors as AU

ROOT = Path(__file__).resolve().parent.parent.parent
USER_DIR = ROOT / "ui_data" / "csl_styles"
CATALOG_FILE = Path(__file__).resolve().parent / "csl_catalog.json"  # shipped with the code: reading ~11,000 style files for their titles takes minutes
MAX_STYLE_BYTES = 1024 * 1024
_ID = re.compile(r"^[a-z0-9][a-z0-9\-]{0,120}$")
_lock = threading.Lock()
_catalog: list[dict[str, str]] | None = None

# Styles researchers ask for most, in the order the page offers them. An id that is not in the installed package is left out.
COMMON = ["apa", "ieee", "american-medical-association", "nlm-citation-sequence", "harvard-cite-them-right", "chicago-author-date",
          "modern-language-association", "nature", "science", "cell", "china-national-standard-gb-t-7714-2015-numeric"]


def available() -> bool:
    try:
        import citeproc  # noqa: F401
        import citeproc_styles  # noqa: F401
    except ImportError:
        return False
    return True


def _package_dir() -> Path | None:
    try:
        import citeproc_styles

        return Path(citeproc_styles.__file__).resolve().parent / "styles"
    except ImportError:
        return None


def style_path(style_id: str) -> Path:
    """The file of a style: the user's own, else the package's (a journal style that points to an independent one is resolved to it)."""
    if not _ID.match(style_id or ""):
        raise ValueError("That is not a style name.")
    mine = USER_DIR / f"{style_id}.csl"
    if mine.is_file():
        return mine
    try:
        import citeproc_styles

        return Path(str(citeproc_styles.get_style_filepath(style_id)))
    except ImportError as e:
        raise ValueError("The citation style engine is not installed.") from e
    except Exception as e:
        raise ValueError(f"No citation style named {style_id!r}.") from e


def _title_of(path: Path) -> str:
    from lxml import etree

    try:
        for _, el in etree.iterparse(str(path), tag="{http://purl.org/net/xbiblio/csl}title"):
            return " ".join((el.text or "").split())
    except Exception:
        pass
    return ""


def _build_catalog(read_titles: bool = False) -> list[dict[str, str]]:
    """Every style in the package. Reading the titles out of ~11,000 files is slow (minutes on Windows), so titles are read only when asked
    (`python -m biomni_ui.papers.csl_render` rewrites the shipped catalog); otherwise a title is made from the id."""
    base = _package_dir()
    out: list[dict[str, str]] = []
    if base is None or not base.is_dir():
        return out
    for sub, kind in ((base, "independent"), (base / "dependent", "journal")):
        if not sub.is_dir():
            continue
        for f in sorted(sub.glob("*.csl")):
            title = (_title_of(f) if read_titles else "") or f.stem.replace("-", " ").title()
            out.append({"id": f.stem, "title": title, "kind": kind})
    return out


def catalog() -> list[dict[str, str]]:
    """Every installed style: id, title, kind (independent or a journal's style). Read once and kept in ui_data/csl_catalog.json."""
    global _catalog
    with _lock:
        if _catalog is not None:
            return _catalog
        try:
            import citeproc_styles

            version = str(getattr(citeproc_styles, "__version__", ""))
        except ImportError:
            return []
        try:
            cached = json.loads(CATALOG_FILE.read_text(encoding="utf-8"))
            if cached.get("version") == version and cached.get("styles"):
                _catalog = cached["styles"]
                return _catalog
        except (OSError, ValueError):
            pass
        _catalog = _build_catalog()  # the shipped catalog is missing or for another package version: titles come from the ids
        return _catalog


def mine() -> list[dict[str, str]]:
    if not USER_DIR.is_dir():
        return []
    return [{"id": f.stem, "title": _title_of(f) or f.stem, "kind": "mine"} for f in sorted(USER_DIR.glob("*.csl"))]


def search(query: str = "", limit: int = 40) -> list[dict[str, str]]:
    """Styles whose id or title has every word of the query; the user's own first, then the independent ones, then the journals'."""
    words = [w for w in re.split(r"\s+", (query or "").lower().strip()) if w]
    rows = mine() + [c for c in catalog() if c["kind"] == "independent"] + [c for c in catalog() if c["kind"] == "journal"]
    seen: set[str] = set()
    out = []
    for r in rows:
        if r["id"] in seen:
            continue
        hay = f"{r['id']} {r['title']}".lower()
        if all(w in hay for w in words):
            seen.add(r["id"])
            out.append(r)
        if len(out) >= limit:
            break
    return out


def common() -> list[dict[str, str]]:
    by_id = {c["id"]: c for c in catalog()}
    by_id.update({c["id"]: c for c in mine()})
    return [by_id[i] for i in COMMON if i in by_id]


def item_of(p: dict[str, Any], key: str) -> dict[str, Any]:
    """A CSL-JSON item for a saved paper."""
    from biomni_ui.papers import doctype

    item: dict[str, Any] = {"id": key, "type": doctype.normal(p.get("doc_type", "")), "title": p.get("title", "")}
    if p.get("publisher"):
        item["publisher"] = p["publisher"]
    from biomni_ui.papers import papers

    people = [AU.to_csl(a) for a in papers.struct_of(p)]
    if people:
        item["author"] = people
    if p.get("journal"):
        item["container-title"] = p["journal"]
    year = str(p.get("year", ""))
    if year.isdigit():
        item["issued"] = {"date-parts": [[int(year)]]}
    for src, dst in (("volume", "volume"), ("issue", "issue"), ("pages", "page")):
        if p.get(src):
            item[dst] = str(p[src]).replace("--", "-")
    if p.get("doi"):
        item["DOI"] = p["doi"]
    if p.get("url"):
        item["URL"] = p["url"]
    return item


def _clean(text: str) -> str:
    text = re.sub(r"[ \t]+", " ", text).strip()
    return re.sub(r"^(\[\d+\]|\(\d+\)|\d+\.)(?=[^\s\d])", r"\1 ", text)  # the number of a numbered style is followed by a space


def render(papers_: list[dict[str, Any]], style_id: str, html: bool = False) -> list[str]:
    """One formatted reference per paper, in the order the style asks (sorted by author for author-date styles, in the order given for numbered
    ones). Raises ValueError with a reason when the style cannot be found or used."""
    if not papers_:
        return []
    try:
        from citeproc import Citation, CitationItem, CitationStylesBibliography, CitationStylesStyle, formatter
        from citeproc.source.json import CiteProcJSON
    except ImportError as e:
        raise ValueError("The citation style engine (citeproc-py) is not installed.") from e
    path = style_path(style_id)
    items = [item_of(p, f"p{i}") for i, p in enumerate(papers_)]
    try:
        style = CitationStylesStyle(str(path), validate=False)
        bib = CitationStylesBibliography(style, CiteProcJSON(items), formatter.html if html else formatter.plain)
        for it in items:
            bib.register(Citation([CitationItem(it["id"])]))
        bib.sort()
        lines = [_clean(str(entry)) for entry in bib.bibliography()]
    except Exception as e:  # a style the engine cannot run, or a malformed one the user added
        raise ValueError(f"The style {style_id!r} could not be used ({type(e).__name__}: {str(e)[:120]}).") from e
    return [ln for ln in lines if ln]


def render_text(papers_: list[dict[str, Any]], style_id: str) -> str:
    lines = render(papers_, style_id)
    return "\n".join(lines) + ("\n" if lines else "")


def add_style(xml_text: str) -> dict[str, str]:
    """Keep a style file the user chose. It must be a CSL style that the engine can run on a sample paper; its id names the file."""
    if len(xml_text.encode("utf-8")) > MAX_STYLE_BYTES:
        raise ValueError("A style file is at most 1 MB.")
    from lxml import etree

    try:
        root = etree.fromstring(xml_text.encode("utf-8"))
    except etree.XMLSyntaxError as e:
        raise ValueError(f"This is not a valid XML file ({e}).") from e
    ns = "{http://purl.org/net/xbiblio/csl}"
    if root.tag != f"{ns}style":
        raise ValueError("This is not a CSL style file (its first element must be <style>).")
    if root.find(f"{ns}info/{ns}link[@rel='independent-parent']") is not None:
        raise ValueError("This style points to another style (a dependent style). Add the style it points to instead.")
    id_el = root.find(f"{ns}info/{ns}id")
    raw_id = ((id_el.text if id_el is not None else "") or "").strip().rstrip("/").rsplit("/", 1)[-1].lower()
    sid = re.sub(r"[^a-z0-9\-]+", "-", raw_id).strip("-")[:100]
    if not _ID.match(sid or ""):
        raise ValueError("The style has no usable <id>.")
    USER_DIR.mkdir(parents=True, exist_ok=True)
    target = USER_DIR / f"{sid}.csl"
    previous = target.read_bytes() if target.is_file() else None
    target.write_text(xml_text, encoding="utf-8")
    try:
        sample = {"title": "A sample paper", "authors_json": AU.dumps([AU.make("Bovenkamp", "M", particle="van den")]), "journal": "Journal", "year": "2020",
                  "volume": "1", "issue": "2", "pages": "3-4", "doi": "10.1/x"}
        if not render([sample], sid):
            raise ValueError("The style produced no reference for a sample paper.")
    except ValueError:
        if previous is None:
            target.unlink(missing_ok=True)
        else:
            target.write_bytes(previous)
        raise
    return {"id": sid, "title": _title_of(target) or sid, "kind": "mine"}


def remove_style(style_id: str) -> bool:
    if not _ID.match(style_id or ""):
        return False
    target = USER_DIR / f"{style_id}.csl"
    if not target.is_file():
        return False
    target.unlink()
    return True


if __name__ == "__main__":  # rewrite the shipped catalog (slow: reads every style's title)
    import citeproc_styles

    rows = _build_catalog(read_titles=True)
    CATALOG_FILE.write_text(json.dumps({"version": str(getattr(citeproc_styles, "__version__", "")), "styles": rows}, ensure_ascii=False), encoding="utf-8")
    print(len(rows), "styles")
