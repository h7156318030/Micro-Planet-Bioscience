"""P2-3: the structure of a paper PDF: sections, tables, figure captions, and the body text in reading order.

What it adds to pdf_figures.py (which saves the pictures) and to plain text extraction:
- reading order for two-column pages: a full-width block (title, abstract, a wide table) ends a band; inside a band the left column is read
  before the right one;
- headings: found by font size and weight against the body text of the same paper;
- tables: PyMuPDF's table finder, then the false ones dropped (a ruled box with one row, a mostly empty grid), the cell text cleaned, and the
  caption ("Table 1. ...") linked, above the table first and then below;
- figures: the captions ("Figure 1. ...", "Fig. 2", "图 3") with the picture next to them when the page has one (a figure drawn as
  vector lines has a caption and no picture);
- the text of the tables is taken out of the body, and each table is written where its caption stands, as a Markdown table.

Everything is local: PyMuPDF only. A PDF with no text layer (a scan) returns a warning that it needs OCR, not an empty success.
Acceptance for real papers is in docs/PDF_STRUCTURE_ACCEPTANCE_2026-11-20.md; a spot-check is run with pdf_structure_eval.py.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

MAX_PAGES = 300
CAPTION_GAP = 70  # points between a table and its caption
_TABLE_CAP = re.compile(r"^\s*(?P<kind>Table|TABLE|Tab\.|表)\s*(?P<num>S?\d+[A-Za-z]?|[IVX]+)\s*[.:：|]?\s*(?P<rest>.*)$", re.DOTALL)
_FIGURE_CAP = re.compile(r"^\s*(?P<kind>Figure|FIGURE|Fig\.|Fig|图)\s*(?P<num>S?\d+[A-Za-z]?)\s*[.:：|]?\s*(?P<rest>.*)$", re.DOTALL)
_HEADING_WORDS = re.compile(r"^(?:\d+(?:\.\d+)*\.?\s+)?(abstract|introduction|background|methods?|materials and methods|results?|discussion|conclusions?|"
                            r"references|acknowledg\w+|supplementary\w*|summary|摘要|引言|方法|结果|讨论|结论|参考文献)\b", re.IGNORECASE)


@dataclass
class Block:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str
    size: float = 0.0
    bold: float = 0.0
    page: int = 0
    kind: str = "text"  # text | heading | table_caption | figure_caption
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def width(self) -> float:
        return self.x1 - self.x0


def _join_lines(lines: list[str]) -> str:
    out = ""
    for line in (l.strip() for l in lines):
        if not line:
            continue
        if not out:
            out = line
        elif out.endswith("-") and line[:1].islower():
            out = out[:-1] + line  # a word split at the end of a line
        else:
            out += " " + line
    return out


def _page_blocks(page: Any, number: int) -> list[Block]:
    blocks = []
    for b in page.get_text("dict").get("blocks", []):
        if b.get("type") != 0:
            continue
        lines, sizes, bold_chars, chars = [], [], 0, 0
        for line in b.get("lines", []):
            spans = line.get("spans", [])
            lines.append("".join(s.get("text", "") for s in spans))
            for s in spans:
                n = len(s.get("text", "").strip())
                chars += n
                sizes += [s.get("size", 0.0)] * n
                if s.get("flags", 0) & 16 or "bold" in str(s.get("font", "")).lower():
                    bold_chars += n
        text = _join_lines(lines)
        if not text:
            continue
        x0, y0, x1, y1 = b["bbox"]
        blocks.append(Block(x0, y0, x1, y1, text, size=(sum(sizes) / len(sizes)) if sizes else 0.0, bold=(bold_chars / chars) if chars else 0.0, page=number))
    return blocks


def reading_order(blocks: list[Block], page_width: float) -> list[Block]:
    """Blocks in the order a person reads them. Full-width and straddling blocks split the page into bands; a band with text on both sides
    is read left column first."""
    mid = page_width / 2
    ordered: list[Block] = []
    band: list[Block] = []

    def flush() -> None:
        left = [b for b in band if b.x1 <= mid + 8]
        right = [b for b in band if b.x0 >= mid - 8 and b not in left]
        if left and right and len(left) + len(right) == len(band):
            ordered.extend(sorted(left, key=lambda b: (b.y0, b.x0)) + sorted(right, key=lambda b: (b.y0, b.x0)))
        else:
            ordered.extend(sorted(band, key=lambda b: (round(b.y0), b.x0)))
        band.clear()

    for b in sorted(blocks, key=lambda b: (b.y0, b.x0)):
        straddles = b.x0 < mid - 8 and b.x1 > mid + 8
        if straddles or b.width > 0.6 * page_width:
            flush()
            ordered.append(b)
        else:
            band.append(b)
    flush()
    return ordered


def _overlap_ratio(b: Block, bbox: tuple[float, float, float, float]) -> float:
    w = max(0.0, min(b.x1, bbox[2]) - max(b.x0, bbox[0]))
    h = max(0.0, min(b.y1, bbox[3]) - max(b.y0, bbox[1]))
    area = max((b.x1 - b.x0) * (b.y1 - b.y0), 1e-6)
    return (w * h) / area


def _clean_cell(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").replace("\n", " ")).strip()


def _tables(page: Any) -> list[dict[str, Any]]:
    """The real tables of a page: at least two rows and two columns, and not mostly empty."""
    import pymupdf

    try:
        found = page.find_tables().tables
    except Exception:
        return []
    out = []
    for t in found:
        try:  # the text of each cell is read from the page the way body text is: the finder's own cell text drops spaces and splits "25.1"
            rows = [[_clean_cell(page.get_text("text", clip=pymupdf.Rect(c))) if c else "" for c in row.cells] for row in t.rows]
        except Exception:
            rows = [[_clean_cell(c) for c in row] for row in t.extract()]
        rows = [r for r in rows if any(r)]
        if len(rows) < 2 or max((len(r) for r in rows), default=0) < 2:
            continue
        cells = [c for r in rows for c in r]
        if sum(1 for c in cells if c) < 0.4 * len(cells):
            continue
        out.append({"bbox": tuple(t.bbox), "rows": rows})
    return out


def _link_caption(captions: list[Block], bbox: tuple[float, float, float, float], used: set[int]) -> Block | None:
    """The caption nearest to a table or picture: above first (the convention for tables), else below, within CAPTION_GAP."""
    best, best_gap = None, 1e9
    for c in captions:
        if id(c) in used:
            continue
        if min(c.x1, bbox[2]) - max(c.x0, bbox[0]) <= 0:
            continue  # no horizontal overlap
        gap_above = bbox[1] - c.y1
        gap_below = c.y0 - bbox[3]
        gap = gap_above if -4 <= gap_above <= CAPTION_GAP else (gap_below + 3 if -4 <= gap_below <= CAPTION_GAP else None)
        if gap is not None and gap < best_gap:
            best, best_gap = c, gap
    return best


def _markdown_table(rows: list[list[str]]) -> str:
    width = max(len(r) for r in rows)
    padded = [r + [""] * (width - len(r)) for r in rows]
    esc = lambda c: c.replace("|", "\\|")  # noqa: E731
    lines = ["| " + " | ".join(esc(c) for c in padded[0]) + " |", "|" + "---|" * width]
    lines += ["| " + " | ".join(esc(c) for c in r) + " |" for r in padded[1:]]
    return "\n".join(lines)


def extract(path: str, max_pages: int = MAX_PAGES) -> dict[str, Any]:
    """{"pages", "title", "sections", "tables", "figures", "text", "warnings"} for the PDF at `path`. The text is Markdown: headings as ##,
    tables as Markdown tables where their captions stand."""
    import pymupdf

    doc = pymupdf.open(path)
    try:
        n_pages = min(len(doc), max_pages)
        page_blocks: list[list[Block]] = []
        sizes: Counter[float] = Counter()
        for number in range(n_pages):
            blocks = _page_blocks(doc[number], number + 1)
            page_blocks.append(blocks)
            for b in blocks:
                sizes[round(b.size, 1)] += len(b.text)
        warnings: list[str] = []
        if not sizes:
            return {"pages": n_pages, "title": "", "sections": [], "tables": [], "figures": [], "text": "",
                    "warnings": ["This PDF has no text layer (a scan?), so its structure cannot be read. It needs OCR first."]}
        body_size = sizes.most_common(1)[0][0]
        tables_out: list[dict[str, Any]] = []
        figures_out: list[dict[str, Any]] = []
        sections: list[dict[str, Any]] = []
        out_lines: list[str] = []
        title = ""
        for number, blocks in enumerate(page_blocks, 1):
            page = doc[number - 1]
            width = page.rect.width
            tables = _tables(page)
            kept = [b for b in blocks if not any(_overlap_ratio(b, t["bbox"]) >= 0.6 for t in tables)]
            for b in kept:  # kind of each block
                first = b.text.strip()
                if _TABLE_CAP.match(first) and len(first) < 800:
                    b.kind = "table_caption"
                elif _FIGURE_CAP.match(first) and len(first) < 800:
                    b.kind = "figure_caption"
                elif (len(first) <= 120 and not first.endswith((".", ",", ";")) and b.text.count("\n") <= 1
                      and (b.size >= body_size * 1.12 or (b.bold > 0.8 and len(first) <= 80) or _HEADING_WORDS.match(first) and b.bold > 0.5)):
                    b.kind = "heading"
            if number == 1 and not title:
                heads = [b for b in kept if b.kind == "heading" or b.size > body_size * 1.3]
                if heads:
                    biggest = max(heads, key=lambda b: (b.size, -b.y0))
                    title = biggest.text.strip()
            table_caps = [b for b in kept if b.kind == "table_caption"]
            used: set[int] = set()
            linked: dict[int, dict[str, Any]] = {}
            for t in sorted(tables, key=lambda t: t["bbox"][1]):
                cap = _link_caption(table_caps, t["bbox"], used)
                label, caption = "", ""
                if cap is not None:
                    used.add(id(cap))
                    m = _TABLE_CAP.match(cap.text)
                    label, caption = f"Table {m.group('num')}", m.group("rest").strip()
                    linked[id(cap)] = t
                record = {"label": label, "caption": caption, "page": number, "bbox": [round(v, 1) for v in t["bbox"]], "rows": t["rows"],
                          "n_rows": len(t["rows"]), "n_cols": max(len(r) for r in t["rows"])}
                t["record"] = record
                tables_out.append(record)
                if cap is None:
                    warnings.append(f"Page {number}: a table was found with no 'Table N' caption next to it.")
            images = []
            for info in page.get_images(full=True):
                try:
                    images += [tuple(r) for r in page.get_image_rects(info[0])]
                except Exception:
                    continue
            for cap in (b for b in kept if b.kind == "figure_caption"):
                m = _FIGURE_CAP.match(cap.text)
                near = [r for r in images if min(cap.x1, r[2]) - max(cap.x0, r[0]) > 0 and (-4 <= cap.y0 - r[3] <= 400 or -4 <= r[1] - cap.y1 <= 400)]
                pic = min(near, key=lambda r: min(abs(cap.y0 - r[3]), abs(r[1] - cap.y1))) if near else None
                figures_out.append({"label": f"Figure {m.group('num')}", "caption": m.group("rest").strip(), "page": number,
                                    "bbox": [round(v, 1) for v in pic] if pic else None})
            for b in reading_order(kept, width):
                if b.kind == "heading":
                    level = 1 if b.size >= body_size * 1.4 else 2
                    sections.append({"title": b.text.strip(), "level": level, "page": number})
                    out_lines.append(("# " if level == 1 else "## ") + b.text.strip())
                elif b.kind == "table_caption" and id(b) in linked:
                    t = linked[id(b)]
                    out_lines.append(f"**{t['record']['label']}.** {t['record']['caption']}")
                    out_lines.append(_markdown_table(t["rows"]))
                elif b.kind == "figure_caption":
                    m = _FIGURE_CAP.match(b.text)
                    out_lines.append(f"**Figure {m.group('num')}.** {m.group('rest').strip()}")
                else:
                    out_lines.append(b.text.strip())
            for t in tables:  # a table whose caption was not found is still given, after the page's text
                if "record" in t and not t["record"]["label"]:
                    out_lines.append("**Table (no caption found).**")
                    out_lines.append(_markdown_table(t["rows"]))
        return {"pages": n_pages, "title": title, "sections": sections, "tables": tables_out, "figures": figures_out,
                "text": "\n\n".join(out_lines), "warnings": warnings}
    finally:
        doc.close()
