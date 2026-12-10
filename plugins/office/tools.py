"""More office work for the agent (2026-11-13): PDF pages, merging and images, tables out of PDFs, table conversion, document conversion with
Pandoc, and adding sections to an existing Word file.

The base tools (Word, Excel, PDF from text, calendar, reading any of them) are in biomni_ui/office.py. These follow the same rules: each
function writes into the task's folder, never overwrites a file (a name already taken gets " (2)"), returns one line naming the file so
the Results panel shows it, and changes nothing else. Nothing here sends, uploads, moves or deletes a file.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from biomni_ui.office import _cell, _default_name, _paragraphs, _target
# the base tools live in biomni_ui/office.py (the app reads them too); this plugin offers them to the agent with its own settings
from biomni_ui.office import SCHEMAS as BASE_SCHEMAS  # noqa: E402
from biomni_ui.office import fill_docx, make_docx, make_ics, make_pdf, make_xlsx, read_office  # noqa: E402,F401

MODULE = "biomni_plugin_office"
MAX_TABLE_ROWS = 5000
MAX_RENDER_PAGES = 60


def _p(name: str, type_: str, description: str, default: Any = None) -> dict[str, Any]:
    return {"name": name, "type": type_, "description": description, "default": default}


def _pdf_reader(path: str):
    from PyPDF2 import PdfReader

    src = Path(path)
    if not src.is_file() or src.suffix.lower() != ".pdf":
        raise ValueError(f"Not a PDF file found in the folder: {path}")
    return PdfReader(str(src))


def _pages(spec: str, count: int) -> list[int]:
    """Page numbers from a text such as '1-3, 5, 8-' (1-based). An empty text means every page. Returns 0-based indexes."""
    spec = (spec or "").strip()
    if not spec:
        return list(range(count))
    picked: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        m = re.fullmatch(r"(\d*)\s*-\s*(\d*)", part)
        if m:
            lo = int(m.group(1) or 1)
            hi = int(m.group(2) or count)
            if lo < 1 or hi > count or lo > hi:
                raise ValueError(f"Pages {part} are outside 1-{count}.")
            picked.extend(range(lo - 1, hi))
        elif part.isdigit():
            n = int(part)
            if n < 1 or n > count:
                raise ValueError(f"Page {n} is outside 1-{count}.")
            picked.append(n - 1)
        else:
            raise ValueError(f"Cannot read the page list '{part}'. Use numbers such as '1-3,5'.")
    seen: set[int] = set()
    return [p for p in picked if not (p in seen or seen.add(p))]


# ---- PDF ------------------------------------------------------------------------------------------------------------------

def pdf_merge(paths: list[str], filename: str = "") -> str:
    """Join several PDF files, in the order given, into one new PDF."""
    from PyPDF2 import PdfWriter

    if not paths:
        return "No PDF files given."
    writer = PdfWriter()
    pages = 0
    for path in paths:
        reader = _pdf_reader(path)
        for page in reader.pages:
            writer.add_page(page)
            pages += 1
    out = _target(filename, "merged", ".pdf")
    with open(out, "wb") as fh:
        writer.write(fh)
    return f"Merged {len(paths)} PDF file(s), {pages} pages, into {out.name}."


def pdf_pages(path: str, pages: str = "", filename: str = "") -> str:
    """Make a new PDF from some pages of one PDF ('1-3,5' or '2-'), in the order written. The original is not changed."""
    from PyPDF2 import PdfWriter

    reader = _pdf_reader(path)
    chosen = _pages(pages, len(reader.pages))
    writer = PdfWriter()
    for i in chosen:
        writer.add_page(reader.pages[i])
    out = _target(filename, f"{Path(path).stem}_pages", ".pdf")
    with open(out, "wb") as fh:
        writer.write(fh)
    return f"Wrote {len(chosen)} of {len(reader.pages)} pages into {out.name}."


def pdf_to_images(path: str, pages: str = "", dpi: int = 110, out_dir: str = "pdf_pages") -> str:
    """Draw pages of a PDF as PNG pictures (for slides, a figure from a paper, or looking at a page). Returns the file names."""
    try:
        import pymupdf as fitz
    except ImportError:  # the older name of the same package
        import fitz  # type: ignore

    src = Path(path)
    if not src.is_file() or src.suffix.lower() != ".pdf":
        return f"Not a PDF file found in the folder: {path}"
    doc = fitz.open(str(src))
    try:
        chosen = _pages(pages, doc.page_count)
        if len(chosen) > MAX_RENDER_PAGES:
            return f"At most {MAX_RENDER_PAGES} pages at a time; give a shorter page list."
        target = Path(out_dir or "pdf_pages")
        target.mkdir(parents=True, exist_ok=True)
        zoom = max(50, min(int(dpi or 110), 300)) / 72.0
        names = []
        for i in chosen:
            pix = doc[i].get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
            name = target / f"{src.stem}_p{i + 1:03d}.png"
            pix.save(str(name))
            names.append(str(name.as_posix()))
    finally:
        doc.close()
    return f"Drew {len(names)} page(s) as PNG: " + ", ".join(names[:20]) + (" ..." if len(names) > 20 else "")


def pdf_tables(path: str, pages: str = "", filename: str = "") -> str:
    """Find the tables on the given pages of a PDF and write them to an Excel workbook, one sheet per table (the first row is the header).
    A scanned PDF has no text to read, so it gives no tables; say so instead of guessing."""
    import pdfplumber
    from openpyxl import Workbook
    from openpyxl.styles import Font

    src = Path(path)
    if not src.is_file() or src.suffix.lower() != ".pdf":
        return f"Not a PDF file found in the folder: {path}"
    wb = Workbook()
    wb.remove(wb.active)
    found = 0
    with pdfplumber.open(str(src)) as pdf:
        chosen = _pages(pages, len(pdf.pages))
        for i in chosen:
            for k, table in enumerate(pdf.pages[i].extract_tables() or [], 1):
                rows = [row for row in table if any((c or "").strip() for c in row)]
                if not rows:
                    continue
                found += 1
                ws = wb.create_sheet(f"p{i + 1}_t{k}"[:31])
                width = max(len(r) for r in rows)
                for r, row in enumerate(rows, 1):
                    for c in range(width):
                        value = (row[c] if c < len(row) else "") or ""
                        cell = ws.cell(row=r, column=c + 1)
                        cell.value = value
                        cell.data_type = "s"  # text stays text, even when it starts with '='
                        if r == 1:
                            cell.font = Font(bold=True)
                ws.freeze_panes = "A2"
    if not found:
        return ("No tables found on those pages. If the PDF is a scan, it has no text to read; "
                "an OCR step is needed first.")
    out = _target(filename, f"{src.stem}_tables", ".xlsx")
    wb.save(str(out))
    return f"Found {found} table(s) and wrote them to {out.name} (one sheet per table)."


# ---- tables ---------------------------------------------------------------------------------------------------------------

def convert_table(path: str, to: str = "xlsx", filename: str = "") -> str:
    """Convert a table file: CSV, TSV, Excel or JSON into CSV, TSV, Excel or JSON. CSV output is UTF-8 with a byte-order mark, so Excel
    shows Chinese correctly. Reads at most 5000 rows."""
    import pandas as pd

    src = Path(path)
    if not src.is_file():
        return f"File not found in the folder: {path}"
    to = (to or "xlsx").lower().strip(".")
    if to not in ("csv", "tsv", "xlsx", "json"):
        return "Choose csv, tsv, xlsx or json for the output."
    suffix = src.suffix.lower()
    if suffix in (".csv", ".tsv", ".txt"):
        df = pd.read_csv(src, sep="\t" if suffix == ".tsv" else None, engine="python", nrows=MAX_TABLE_ROWS, encoding_errors="replace")
    elif suffix in (".xlsx", ".xlsm", ".xls"):
        df = pd.read_excel(src, nrows=MAX_TABLE_ROWS)
    elif suffix == ".json":
        df = pd.read_json(src)
        df = df.head(MAX_TABLE_ROWS)
    else:
        return f"Cannot read {src.name}: the table types are csv, tsv, xlsx, xls and json."
    out = _target(filename, f"{src.stem}_converted", "." + to)
    if to == "csv":
        df.to_csv(out, index=False, encoding="utf-8-sig")
    elif to == "tsv":
        df.to_csv(out, index=False, sep="\t", encoding="utf-8-sig")
    elif to == "json":
        df.to_json(out, orient="records", force_ascii=False, indent=2)
    else:
        df.to_excel(out, index=False)
    return f"Converted {src.name} ({len(df)} rows, {len(df.columns)} columns) into {out.name}."


# ---- documents with Pandoc ------------------------------------------------------------------------------------------------

PANDOC_FORMATS = {"docx": "docx", "md": "gfm", "html": "html5", "odt": "odt", "rtf": "rtf"}


def _pandoc() -> str | None:
    found = shutil.which("pandoc")
    if found:
        return found
    for candidate in (
        Path(os.environ.get("LOCALAPPDATA", "")) / "Pandoc" / "pandoc.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Pandoc" / "pandoc.exe",
    ):
        if candidate.is_file():
            return str(candidate)
    return None


def convert_document(path: str, to: str = "docx", filename: str = "") -> str:
    """Convert a document with Pandoc: Markdown, HTML, Word or ODT into Word, Markdown, HTML, ODT or RTF. Tables, headings and lists
    carry over. Needs Pandoc on this computer; if it is missing the reply says so."""
    src = Path(path)
    if not src.is_file():
        return f"File not found in the folder: {path}"
    to = (to or "docx").lower().strip(".")
    if to not in PANDOC_FORMATS:
        return "Choose docx, md, html, odt or rtf for the output."
    exe = _pandoc()
    if exe is None:
        return "Pandoc is not installed on this computer, so the document cannot be converted. Use make_docx or make_pdf instead."
    ext = {"md": ".md", "docx": ".docx", "html": ".html", "odt": ".odt", "rtf": ".rtf"}[to]
    out = _target(filename, f"{src.stem}_converted", ext)
    args = [exe, str(src), "--to", PANDOC_FORMATS[to], "--output", str(out)]
    if src.suffix.lower() == ".md":
        args[1:1] = ["--from", "markdown"]
    proc = subprocess.run(args, capture_output=True, text=True, timeout=180, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if proc.returncode != 0 or not out.exists():
        return "Pandoc could not convert the file: " + (proc.stderr.strip()[-300:] or "no output")
    return f"Converted {src.name} into {out.name}."


# ---- Word: add to an existing document ---------------------------------------------------------------------------------

def docx_append(path: str, sections: list[dict[str, Any]], filename: str = "") -> str:
    """Add sections at the end of a copy of an existing Word file (the original is left as it is). Sections use the same keys as make_docx:
    'heading', 'level', 'text' (lines; '- ' makes bullets), 'table' (first row = header), 'figure' (a PNG file) and 'caption'."""
    from docx import Document
    from docx.shared import Cm

    src = Path(path)
    if not src.is_file() or src.suffix.lower() != ".docx":
        return f"Not a .docx file found in the folder: {path}"
    if not isinstance(sections, list) or not sections:
        return "No sections given: pass a list of {'heading', 'text', 'table', 'figure'} dicts."
    doc = Document(str(src))
    counts = {"sections": 0, "tables": 0, "figures": 0}
    for sec in sections:
        if not isinstance(sec, dict):
            continue
        heading = str(sec.get("heading") or "").strip()
        if heading:
            doc.add_heading(heading, level=min(3, max(1, int(sec.get("level") or 1))))
            counts["sections"] += 1
        for kind, body in _paragraphs(str(sec.get("text") or "")):
            if kind == "bullet":
                try:
                    doc.add_paragraph(body, style="List Bullet")
                except KeyError:  # a template without the list style
                    doc.add_paragraph("• " + body)
            else:
                doc.add_paragraph(body)
        rows = [[_cell(c) for c in row] for row in (sec.get("table") or []) if isinstance(row, list)]
        if rows:
            width = max(len(r) for r in rows)
            table = doc.add_table(rows=len(rows), cols=width)
            try:
                table.style = "Table Grid"
            except KeyError:
                pass
            for r, row in enumerate(rows):
                for c, value in enumerate(row):
                    table.cell(r, c).text = value
            counts["tables"] += 1
        figure = str(sec.get("figure") or "").strip()
        if figure and Path(figure).is_file():
            doc.add_picture(figure, width=Cm(15))
            counts["figures"] += 1
            caption = str(sec.get("caption") or "").strip()
            if caption:
                para = doc.add_paragraph(caption)
                para.runs[0].italic = True
    out = _target(filename, f"{src.stem}_added", ".docx")
    doc.save(str(out))
    return (f"Saved {out.name} with {counts['sections']} added heading(s), {counts['tables']} table(s) and "
            f"{counts['figures']} figure(s). The original {src.name} is unchanged.")


DOC_SCHEMAS: list[dict[str, Any]] = [
    {
        "name": "pdf_merge",
        "module": MODULE,
        "description": "Join several PDF files into one new PDF, in the order given (a report from parts, a supplement with its figures).",
        "required_parameters": [_p("paths", "list[str]", "PDF file names in the order to join them, e.g. ['part1.pdf', 'part2.pdf']")],
        "optional_parameters": [_p("filename", "str", "File name for the result, without extension", "")],
    },
    {
        "name": "pdf_pages",
        "module": MODULE,
        "description": "Make a new PDF from some pages of one PDF ('1-3,5' or '2-' for page 2 to the end). The original is not changed.",
        "required_parameters": [_p("path", "str", "The PDF file")],
        "optional_parameters": [
            _p("pages", "str", "Pages such as '1-3,5' (1-based); empty for all pages", ""),
            _p("filename", "str", "File name for the result, without extension", ""),
        ],
    },
    {
        "name": "pdf_to_images",
        "module": MODULE,
        "description": (
            "Draw pages of a PDF as PNG pictures (up to 60 at a time), for a slide, a figure taken from a paper, or looking at a page with "
            "look_at_image. Returns the file names."
        ),
        "required_parameters": [_p("path", "str", "The PDF file")],
        "optional_parameters": [
            _p("pages", "str", "Pages such as '1-3,5' (1-based); empty for all pages", ""),
            _p("dpi", "int", "Resolution of the pictures, 50 to 300", 110),
            _p("out_dir", "str", "Folder for the PNG files, in the task folder", "pdf_pages"),
        ],
    },
    {
        "name": "pdf_tables",
        "module": MODULE,
        "description": (
            "Find the tables in a PDF (a paper, a report, a supplement) and write them to an Excel workbook, one sheet per table. Cells stay text. "
            "A scanned PDF has no text, so no tables are found; say so rather than guessing the numbers."
        ),
        "required_parameters": [_p("path", "str", "The PDF file")],
        "optional_parameters": [
            _p("pages", "str", "Pages such as '3-5' (1-based); empty for all pages", ""),
            _p("filename", "str", "File name for the workbook, without extension", ""),
        ],
    },
    {
        "name": "convert_table",
        "module": MODULE,
        "description": "Convert a table between CSV, TSV, Excel and JSON (up to 5000 rows). CSV output opens with Chinese text intact in Excel.",
        "required_parameters": [
            _p("path", "str", "The table file, e.g. 'samples.csv' or 'data.xlsx'"),
            _p("to", "str", "'csv', 'tsv', 'xlsx' or 'json'"),
        ],
        "optional_parameters": [_p("filename", "str", "File name for the result, without extension", "")],
    },
    {
        "name": "convert_document",
        "module": MODULE,
        "description": (
            "Convert a document with Pandoc between Word, Markdown, HTML, ODT and RTF; headings, tables and lists carry over. Use it to turn a Markdown "
            "draft into Word, or a Word file into Markdown to edit. Needs Pandoc on this computer."
        ),
        "required_parameters": [
            _p("path", "str", "The file, e.g. 'draft.md' or 'manuscript.docx'"),
            _p("to", "str", "'docx', 'md', 'html', 'odt' or 'rtf'"),
        ],
        "optional_parameters": [_p("filename", "str", "File name for the result, without extension", "")],
    },
    {
        "name": "docx_append",
        "module": MODULE,
        "description": (
            "Add sections to the end of a copy of an existing Word file (a lab report, a protocol, a thesis chapter), keeping the file's own styles. "
            "Sections use the make_docx keys: heading, level, text, table, figure, caption."
        ),
        "required_parameters": [
            _p("path", "str", "The .docx file to continue"),
            _p("sections", "list[dict]", "The sections to add, in order"),
        ],
        "optional_parameters": [_p("filename", "str", "File name for the copy, without extension", "")],
    },
]


# the tools this plugin offers: the base office tools, then the ones added here
SCHEMAS: list[dict[str, Any]] = [*BASE_SCHEMAS, *DOC_SCHEMAS]
