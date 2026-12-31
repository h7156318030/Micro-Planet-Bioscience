"""Office documents: Word (.docx), Excel (.xlsx), PDF and calendar files (.ics), plus reading them back.

These are tools for the agent. `fast_tools` lists them in SCHEMAS, so they reach the registry and the code namespace like make_deck does.
Each function writes into the task's folder (the current directory) and returns one line naming the file, so the Results panel shows it.
No function overwrites an existing file: a name already taken gets " (2)", and fill_docx always writes a copy of the template.
Nothing here sends, uploads, moves or deletes anything.

Section format shared by make_docx and make_pdf: a list of dicts, each with `heading` and any of `level` (1 to 3), `text` (paragraphs;
lines starting with "- " become bullets, other lines are kept as written), `table` (rows; the first row is the header), `figure`
(a PNG file name from make_chart) and `caption`.
"""

from __future__ import annotations

import csv
import html
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

MODULE = "biomni_ui.office"
MAX_READ = 30000  # characters returned by read_office per call
MAX_SHEET_ROWS = 300  # rows per sheet returned by read_office
MAX_CSV_ROWS = 1200  # rows of a CSV or TSV file returned by read_office
CJK = re.compile(r"[\u3000-\u9fff\uff00-\uffef]")
BULLET = re.compile(r"^\s*[-•·]\s+")
PLACEHOLDER = re.compile(r"\{\{[^{}]+\}\}")


def _p(name: str, type_: str, description: str, default: Any = None) -> dict[str, Any]:
    return {"name": name, "type": type_, "description": description, "default": default}


# ---- shared helpers -----------------------------------------------------------------------------------------------------

def _is_cjk(text: str) -> bool:
    return bool(CJK.search(text))


def _target(filename: str, default: str, ext: str) -> Path:
    """The file to write: the given name (or the default) with the extension, and never an existing file."""
    name = Path(str(filename or default)).name.strip()
    stem = name[: -len(ext)] if name.lower().endswith(ext) else name
    stem = stem.strip() or default
    path = Path(stem + ext)
    n = 2
    while path.exists():
        path = Path(f"{stem} ({n}){ext}")
        n += 1
    return path


def _default_name(title: str, fallback: str) -> str:
    s = re.sub(r"[^\w\u3400-\u9fff]+", "_", str(title)).strip("_")[:40]
    return s or fallback


def _cell(value: Any) -> str:
    return "" if value is None else str(value)


def _paragraphs(text: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for line in str(text).splitlines():
        if not line.strip():
            continue
        if BULLET.match(line):
            out.append(("bullet", BULLET.sub("", line, count=1).strip()))
        else:
            out.append(("p", line.strip()))
    return out


def _outline(title: str, summary: str, sections: list[dict[str, Any]], sources: list[str] | None) -> list[tuple[Any, ...]]:
    """One flat list of blocks, so the Word and PDF writers render the same content in the same order."""
    out: list[tuple[Any, ...]] = [("title", str(title))]
    if summary:
        out.append(("summary", str(summary)))
    for s in sections or []:
        head = str(s.get("heading") or "").strip()
        if head:
            level = min(max(int(s.get("level", 1) or 1), 1), 3)
            out.append((f"h{level}", head))
        if s.get("text"):
            out += _paragraphs(str(s["text"]))
        if s.get("table"):
            rows = [[_cell(c) for c in row] for row in s["table"] if row]
            if rows:
                out.append(("table", rows))
        if s.get("figure"):
            out.append(("figure", str(s["figure"]), str(s.get("caption", "") or "")))
    if sources:
        heading = "参考来源" if _is_cjk(str(title)) else "Sources"
        out.append(("h1", heading))
        out.append(("sources", [str(x) for x in sources]))
    return out


# ---- Word -----------------------------------------------------------------------------------------------------------------

def _strip_theme_fonts(rfonts: Any) -> None:
    from docx.oxml.ns import qn

    for att in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        if rfonts.get(qn(att)) is not None:
            del rfonts.attrib[qn(att)]


def _style_font(style: Any, name: str, size: float, bold: bool = False, color: Any = None) -> None:
    from docx.oxml.ns import qn
    from docx.shared import Pt

    style.font.name = name
    style.font.size = Pt(size)
    style.font.bold = bold
    if color is not None:
        style.font.color.rgb = color
    rfonts = style.element.get_or_add_rPr().get_or_add_rFonts()
    _strip_theme_fonts(rfonts)
    rfonts.set(qn("w:eastAsia"), name)


def _shade(cell: Any, fill: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    cell._tc.get_or_add_tcPr().append(shd)


def _page_number(section: Any) -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    para = section.footer.paragraphs[0]
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    run = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = "1"
    run.append(text)
    field.append(run)
    para._p.append(field)


def _write_docx(outline: list[tuple[Any, ...]], path: Path, subtitle: str, style: str) -> dict[str, int]:
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    gov = style == "gov"
    body = "仿宋_GB2312" if gov else "Microsoft YaHei"
    head = "黑体" if gov else "Microsoft YaHei"
    ink = RGBColor(0, 0, 0) if gov else RGBColor(0x1F, 0x3A, 0x33)
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)  # A4
    if gov:
        section.top_margin, section.bottom_margin = Cm(3.7), Cm(3.5)
        section.left_margin, section.right_margin = Cm(2.8), Cm(2.6)
    else:
        section.top_margin = section.bottom_margin = Cm(2.2)
        section.left_margin = section.right_margin = Cm(2.4)
    _page_number(section)

    normal = doc.styles["Normal"]
    _style_font(normal, body, 16 if gov else 10.5)
    if gov:
        normal.paragraph_format.line_spacing = Pt(28)
        normal.paragraph_format.space_after = Pt(0)
    else:
        normal.paragraph_format.space_after = Pt(6)
        normal.paragraph_format.line_spacing = 1.3
    for level, size in ((1, 16 if gov else 14), (2, 16 if gov else 12), (3, 16 if gov else 11)):
        face = ("楷体_GB2312" if level == 2 else head) if gov else head
        heading = doc.styles[f"Heading {level}"]
        _style_font(heading, face, size, bold=not gov, color=ink)
        heading.paragraph_format.space_before = Pt(12 if level == 1 else 8)
        heading.paragraph_format.space_after = Pt(6)
    counts = {"sections": 0, "tables": 0, "figures": 0}

    for block in outline:
        kind = block[0]
        if kind == "title":
            para = doc.add_paragraph()
            para.alignment = WD_ALIGN_PARAGRAPH.CENTER
            title_face = "方正小标宋简体" if gov else head
            run = para.add_run(block[1])
            run.font.size = Pt(22 if gov else 20)
            run.font.bold = not gov
            run.font.name = title_face
            run._r.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), title_face)
            run.font.color.rgb = ink
            if subtitle:
                sub = doc.add_paragraph()
                sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
                sub_run = sub.add_run(subtitle)
                sub_run.font.size = Pt(11)
                sub_run.font.color.rgb = RGBColor(0x6A, 0x65, 0x55)
        elif kind == "summary":
            para = doc.add_paragraph()
            label = para.add_run("概要：" if _is_cjk(block[1]) else "Summary: ")
            label.bold = True
            para.add_run(block[1])
        elif kind in ("h1", "h2", "h3"):
            doc.add_heading(block[1], level=int(kind[1]))
            counts["sections"] += 1
        elif kind == "p":
            para = doc.add_paragraph(block[1])
            if gov:
                para.paragraph_format.first_line_indent = Pt(32)
        elif kind == "bullet":
            doc.add_paragraph(block[1], style="List Bullet")
        elif kind == "table":
            rows = block[1]
            width = max(len(r) for r in rows)
            table = doc.add_table(rows=len(rows), cols=width)
            table.style = doc.styles["Table Grid"]
            table.alignment = WD_TABLE_ALIGNMENT.CENTER
            for i, row in enumerate(rows):
                for j in range(width):
                    cell = table.cell(i, j)
                    cell.text = row[j] if j < len(row) else ""
                    for par in cell.paragraphs:
                        par.paragraph_format.space_after = Pt(0)
                        for run in par.runs:
                            run.font.size = Pt(9.5 if not gov else 12)
                            run.bold = i == 0
                    if i == 0:
                        _shade(cell, "EFECE4")
            counts["tables"] += 1
            doc.add_paragraph()
        elif kind == "figure":
            fig = Path(block[1])
            if fig.exists():
                doc.add_picture(str(fig), width=Cm(14.5))
                doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
                counts["figures"] += 1
                if block[2]:
                    cap = doc.add_paragraph()
                    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    cap_run = cap.add_run(block[2])
                    cap_run.font.size = Pt(9.5)
                    cap_run.italic = True
            else:
                doc.add_paragraph(f"(figure not found: {fig.name})")
        elif kind == "sources":
            for i, item in enumerate(block[1], 1):
                para = doc.add_paragraph(f"{i}. {item}")
                para.paragraph_format.left_indent = Cm(0.6)
                para.paragraph_format.first_line_indent = Cm(-0.6)
    doc.save(str(path))
    return counts


def make_docx(title: str, sections: list[dict[str, Any]], filename: str = "", subtitle: str = "", summary: str = "",
              sources: list[str] | None = None, style: str = "default") -> str:
    """Write a Word document (.docx, A4, Chinese text works). `style` is "default" or "gov" (Chinese party and government
    document layout: 方正小标宋 title, 黑体 and 楷体 headings, 仿宋 body, 28 pt line spacing)."""
    path = _target(filename, _default_name(title, "document"), ".docx")
    counts = _write_docx(_outline(title, summary, sections, sources), path, subtitle, "gov" if style == "gov" else "default")
    return (f"Word document saved: {path.name} ({counts['sections']} headings, {counts['tables']} tables, "
            f"{counts['figures']} figures). Open it in Word or WPS.")


def fill_docx(path: str, values: dict[str, Any], filename: str = "") -> str:
    """Fill a Word template: every {{name}} in the text, tables, headers and footers becomes values["name"]. Writes a copy and
    leaves the template as it was. A placeholder split across formatting runs takes the formatting of its first run."""
    from docx import Document

    src = Path(path)
    if not src.exists() or src.suffix.lower() != ".docx":
        return f"Template not found or not a .docx file: {path}"
    doc = Document(str(src))
    mapping = {"{{" + str(k).strip().strip("{}").strip() + "}}": _cell(v) for k, v in (values or {}).items()}
    replaced = 0
    for para in _all_paragraphs(doc):
        replaced += _replace(para, mapping)
    left = sorted({m.group(0) for para in _all_paragraphs(doc) for m in PLACEHOLDER.finditer(para.text)})
    out = _target(filename, f"{src.stem}_filled", ".docx")
    doc.save(str(out))
    msg = f"Filled {replaced} placeholder(s) in {src.name}; saved a copy as {out.name}."
    if left:
        msg += " Still unfilled (no value given): " + ", ".join(left[:12])
    return msg


def _all_paragraphs(doc: Any) -> list[Any]:
    out = list(doc.paragraphs)

    def from_tables(tables: Any) -> None:
        for t in tables:
            for row in t.rows:
                for cell in row.cells:
                    out.extend(cell.paragraphs)
                    from_tables(cell.tables)

    from_tables(doc.tables)
    for s in doc.sections:
        for part in (s.header, s.footer):
            out.extend(part.paragraphs)
            from_tables(part.tables)
    return out


def _replace(para: Any, mapping: dict[str, str]) -> int:
    text = para.text
    hits = sum(text.count(k) for k in mapping if k in text)
    if not hits:
        return 0
    for run in para.runs:  # the easy case: a placeholder inside one run keeps its formatting
        new = run.text
        for k, v in mapping.items():
            new = new.replace(k, v)
        if new != run.text:
            run.text = new
    if any(k in para.text for k in mapping) and para.runs:  # a placeholder split across runs
        new = para.text
        for k, v in mapping.items():
            new = new.replace(k, v)
        para.runs[0].text = new
        for run in para.runs[1:]:
            run.text = ""
    return hits


# ---- PDF ------------------------------------------------------------------------------------------------------------------

def make_pdf(title: str, sections: list[dict[str, Any]], filename: str = "", summary: str = "",
             sources: list[str] | None = None) -> str:
    """Write a PDF (A4, page numbers, Chinese text works) from the same section format as make_docx. Returns the file name."""
    from PIL import Image as PILImage
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    font = "STSong-Light"  # Adobe's built-in Chinese (and Latin) font: needs no file on the computer
    try:
        pdfmetrics.getFont(font)
    except KeyError:
        pdfmetrics.registerFont(UnicodeCIDFont(font))
    ink = colors.HexColor("#1f3a33")
    base = ParagraphStyle("base", fontName=font, fontSize=10.5, leading=17, spaceAfter=6)
    styles = {
        "title": ParagraphStyle("title", parent=base, fontSize=20, leading=28, alignment=1, spaceAfter=12, textColor=ink),
        "h1": ParagraphStyle("h1", parent=base, fontSize=15, leading=22, spaceBefore=10, spaceAfter=6, textColor=ink),
        "h2": ParagraphStyle("h2", parent=base, fontSize=12.5, leading=19, spaceBefore=8, spaceAfter=4, textColor=ink),
        "h3": ParagraphStyle("h3", parent=base, fontSize=11, leading=17, spaceBefore=6, spaceAfter=3, textColor=ink),
        "summary": ParagraphStyle("summary", parent=base, backColor=colors.HexColor("#f4f1ea"), borderPadding=6, spaceAfter=12),
        "bullet": ParagraphStyle("bullet", parent=base, leftIndent=14, bulletIndent=2, bulletFontName="Helvetica", spaceAfter=3),
        "cell": ParagraphStyle("cell", parent=base, fontSize=9, leading=12, spaceAfter=0),
        "cellh": ParagraphStyle("cellh", parent=base, fontSize=9, leading=12, spaceAfter=0, textColor=ink),
    }
    story: list[Any] = []
    for block in _outline(title, summary, sections, sources):
        kind = block[0]
        if kind == "summary":
            label = "概要：" if _is_cjk(block[1]) else "Summary: "
            story.append(Paragraph(f"<b>{label}</b>{html.escape(block[1], quote=False)}", styles["summary"]))
        elif kind in ("title", "h1", "h2", "h3"):
            story.append(Paragraph(html.escape(block[1], quote=False), styles[kind]))
        elif kind == "p":
            story.append(Paragraph(html.escape(block[1], quote=False), base))
        elif kind == "bullet":
            story.append(Paragraph(html.escape(block[1], quote=False), styles["bullet"], bulletText="•"))
        elif kind == "table":
            rows = block[1]
            width = max(len(r) for r in rows)
            data = []
            for i, row in enumerate(rows):
                padded = row + [""] * (width - len(row))
                data.append([Paragraph(html.escape(c, quote=False), styles["cellh" if i == 0 else "cell"]) for c in padded])
            frame = A4[0] - 4.8 * cm
            table = Table(data, colWidths=[frame / width] * width, repeatRows=1)
            table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#efece4")),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9c4b6")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]))
            story += [table, Spacer(1, 8)]
        elif kind == "figure":
            fig = Path(block[1])
            if fig.exists():
                with PILImage.open(fig) as im:
                    w, h = im.size
                width = min(15 * cm, w)
                story.append(Image(str(fig), width=width, height=width * h / w))
                if block[2]:
                    story.append(Paragraph(f"<i>{html.escape(block[2], quote=False)}</i>", styles["cell"]))
                story.append(Spacer(1, 8))
            else:
                story.append(Paragraph(f"(figure not found: {html.escape(fig.name, quote=False)})", base))
        elif kind == "sources":
            for i, item in enumerate(block[1], 1):
                story.append(Paragraph(f"{i}. {html.escape(item, quote=False)}", styles["bullet"]))

    def footer(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        canvas.setFont(font, 9)
        canvas.setFillColor(colors.HexColor("#6a6555"))
        canvas.drawCentredString(A4[0] / 2, 1.1 * cm, str(doc.page))
        canvas.restoreState()

    path = _target(filename, _default_name(title, "document"), ".pdf")
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=2.4 * cm, rightMargin=2.4 * cm, topMargin=2.2 * cm,
                            bottomMargin=2.2 * cm, title=str(title))
    blocks = len(story)  # build() empties the list, so count first
    doc.build(story or [Spacer(1, 1)], onFirstPage=footer, onLaterPages=footer)
    return f"PDF saved: {path.name} ({blocks} blocks). Page numbers are added at the foot of each page."


# ---- Excel ----------------------------------------------------------------------------------------------------------------

def _sheet_title(name: str, taken: list[str]) -> str:
    base = re.sub(r"[\[\]:*?/\\]", " ", str(name or "Sheet")).strip()[:28] or "Sheet"
    title, n = base, 2
    while title in taken:
        title = f"{base[:26]} {n}"
        n += 1
    return title


def _display_width(value: Any) -> int:
    text = str(value) if value is not None else ""
    if text.startswith("="):
        return 12
    return sum(2 if _is_cjk(ch) else 1 for ch in text)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def make_xlsx(sheets: list[dict[str, Any]], filename: str = "") -> str:
    """Write an Excel workbook (.xlsx). Each sheet is {'name', 'header': [...], 'rows': [[...], ...], 'widths': [...] (optional),
    'formats': {header: number format such as '#,##0.00' or '0.0%'}, 'total': True (adds a SUM row under the numeric columns),
    'chart': {'kind': 'bar' or 'line', 'title', 'category': header name, 'values': [header names], 'anchor': 'H2'} (optional)}.
    A cell whose text starts with '=' is a formula. Header row is bold and frozen; a filter is added to the header."""
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, LineChart, Reference
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    if not sheets:
        return "No sheets given: pass at least one {'name', 'header', 'rows'} dict."
    known = {"name", "header", "rows", "widths", "formats", "total", "chart"}
    blank = [spec for spec in sheets if not spec.get("header") and not spec.get("rows")]
    misnamed = sorted({str(k) for spec in blank for k in spec if k not in known})  # the cells were passed under another name ('data'): writing an empty sheet would hide that
    if misnamed or len(blank) == len(sheets):
        given = f" The key{'s' if len(misnamed) > 1 else ''} {', '.join(repr(k) for k in misnamed)} {'are' if len(misnamed) > 1 else 'is'} not read." if misnamed else ""
        return f"Nothing was done: a sheet has no 'header' and no 'rows', so the workbook would be empty.{given} Pass each sheet as {{'name', 'header': [...], 'rows': [[...], ...]}}."
    wb = Workbook()
    wb.remove(wb.active)
    fill = PatternFill("solid", fgColor="EFECE4")
    side = Side(style="thin", color="C9C4B6")
    border = Border(left=side, right=side, top=side, bottom=side)
    names: list[str] = []
    total_rows = 0
    for spec in sheets:
        title = _sheet_title(spec.get("name", ""), names)
        names.append(title)
        ws = wb.create_sheet(title)
        data_rows = spec.get("rows") or []
        header = [_cell(h) for h in (spec.get("header") or [f"Column {i}" for i in range(1, len(data_rows[0]) + 1)])] if data_rows or spec.get("header") else []
        width = len(header)
        rows = []
        for r in data_rows:
            vals = list(r)[:width]
            rows.append(vals + [None] * (width - len(vals)))
        ws.append(header)
        for cell in ws[1]:
            cell.font = Font(bold=True)
            cell.fill = fill
            cell.border = border
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        for r in rows:
            ws.append(["" if v is None else v for v in r])
        n = len(rows)
        total_rows += n
        formats = spec.get("formats") or {}
        for j, h in enumerate(header, 1):
            for i in range(2, n + 2):
                cell = ws.cell(row=i, column=j)
                cell.border = border
                if formats.get(h):
                    cell.number_format = str(formats[h])
        if spec.get("total") and n:
            total_row = n + 2
            label = ws.cell(row=total_row, column=1, value="合计" if _is_cjk(" ".join(header)) else "Total")
            label.font = Font(bold=True)
            for j in range(2, width + 1):
                column = [r[j - 1] for r in rows]
                filled = [v for v in column if v not in (None, "")]
                if filled and all(_is_number(v) or (isinstance(v, str) and v.startswith("=")) for v in filled):
                    col = get_column_letter(j)
                    cell = ws.cell(row=total_row, column=j, value=f"=SUM({col}2:{col}{n + 1})")
                    cell.font = Font(bold=True)
                    cell.number_format = str(formats.get(header[j - 1]) or "#,##0.00")
        ws.freeze_panes = "A2"
        if n:
            ws.auto_filter.ref = f"A1:{get_column_letter(width)}{n + 1}"
        widths = spec.get("widths") or []
        for j, h in enumerate(header, 1):
            if j - 1 < len(widths):
                w = float(widths[j - 1])
            else:
                w = min(max([_display_width(h)] + [_display_width(r[j - 1]) for r in rows] + [8]) + 2, 50)
            ws.column_dimensions[get_column_letter(j)].width = w
        chart = spec.get("chart")
        if chart and n:
            chart_obj = LineChart() if chart.get("kind") == "line" else BarChart()
            chart_obj.title = str(chart.get("title", ""))
            chart_obj.height, chart_obj.width = 8, 16
            added = 0
            for name in chart.get("values") or []:
                if name in header:
                    col = header.index(name) + 1
                    chart_obj.add_data(Reference(ws, min_col=col, min_row=1, max_row=n + 1), titles_from_data=True)
                    added += 1
            if added:
                cat = header.index(chart["category"]) + 1 if chart.get("category") in header else 1
                chart_obj.set_categories(Reference(ws, min_col=cat, min_row=2, max_row=n + 1))
                ws.add_chart(chart_obj, chart.get("anchor") or f"{get_column_letter(width + 2)}2")
    path = _target(filename, "workbook", ".xlsx")
    wb.save(str(path))
    return (f"Workbook saved: {path.name} ({len(names)} sheet(s), {total_rows} data rows). Formulas are calculated when the file "
            "is opened in Excel or WPS.")


# ---- reading ------------------------------------------------------------------------------------------------------------

def _read_docx(path: Path) -> str:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(str(path))
    lines: list[str] = []
    for child in doc.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para = Paragraph(child, doc)
            text = para.text.strip()
            if not text:
                continue
            style = para.style.name if para.style is not None else ""
            heading = re.match(r"^(?:Heading|标题)\s*(\d)$", style)  # English and Chinese Word style names
            if heading:
                lines.append("#" * int(heading.group(1)) + " " + text)
            else:
                lines.append(text)
        elif tag == "tbl":
            table = Table(child, doc)
            for row in table.rows:
                lines.append(" | ".join(c.text.strip() for c in row.cells))
            lines.append("")
    return "\n".join(lines)


def _read_pptx(path: Path) -> str:
    from pptx import Presentation

    prs = Presentation(str(path))
    lines: list[str] = []
    for i, slide in enumerate(prs.slides, 1):
        lines.append(f"## Slide {i}")
        for shape in slide.shapes:
            if shape.has_text_frame and shape.text_frame.text.strip():
                lines.append(shape.text_frame.text.strip())
            if getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    lines.append(" | ".join(c.text.strip() for c in row.cells))
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame.text.strip():
            lines.append("Notes: " + slide.notes_slide.notes_text_frame.text.strip())
    return "\n".join(lines)


def _read_xlsx(path: Path) -> str:
    from openpyxl import load_workbook

    shown = load_workbook(str(path), data_only=True)
    raw = load_workbook(str(path), data_only=False)
    lines: list[str] = []
    for name in shown.sheetnames:
        ws_v = shown[name]
        ws_f = raw[name]
        lines.append(f"## Sheet: {name} ({ws_v.max_row} rows x {ws_v.max_column} columns)")
        for i, (row_v, row_f) in enumerate(zip(ws_v.iter_rows(values_only=True), ws_f.iter_rows(values_only=True)), 1):
            if i > MAX_SHEET_ROWS:
                lines.append(f"... first {MAX_SHEET_ROWS} rows shown")
                break
            cells = []
            for v, f in zip(row_v, row_f):
                if v is None and isinstance(f, str) and f.startswith("="):
                    cells.append(f)  # no cached value (file written by a program): show the formula
                else:
                    cells.append("" if v is None else str(v))
            if any(cells):
                lines.append(" | ".join(cells).rstrip(" |"))
        lines.append("")
    return "\n".join(lines)


def _read_pdf(path: Path) -> str:
    fitz = None
    try:
        import pymupdf as fitz  # type: ignore[no-redef]
    except ImportError:
        try:
            import fitz  # type: ignore[no-redef]
        except ImportError:
            fitz = None

    if fitz is not None:
        from biomni_ui.core import ocr  # a page with no text layer (a scan) is read by OCR when the OCR package is installed

        use_ocr = ocr.available()
        pdf = fitz.open(str(path))
        try:
            parts = []
            for i, page in enumerate(pdf, 1):
                text = page.get_text().strip()
                heading = f"--- page {i} ---"
                if not text and use_ocr and i <= ocr.MAX_PAGES:
                    text = ocr.page_text(page).strip()
                    heading = f"--- page {i} (OCR) ---"
                parts.append(f"{heading}\n{text}")
            return "\n".join(parts)
        finally:
            pdf.close()

    # Fallback when PyMuPDF is unavailable: use pdfplumber, then PyPDF2.
    try:
        import pdfplumber

        with pdfplumber.open(str(path)) as pdf:
            return "\n".join(f"--- page {i} ---\n{(page.extract_text() or '').strip()}" for i, page in enumerate(pdf.pages, 1))
    except Exception:
        pass
    from PyPDF2 import PdfReader

    reader = PdfReader(str(path))
    return "\n".join(f"--- page {i} ---\n{(page.extract_text() or '').strip()}" for i, page in enumerate(reader.pages, 1))


def _read_csv(path: Path, delimiter: str) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "gbk"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", errors="replace")
    rows = csv.reader(text.splitlines(), delimiter=delimiter)
    return "\n".join(" | ".join(r) for i, r in enumerate(rows) if i < MAX_CSV_ROWS)


PRIVATE = re.compile(r"(?i)(/secrets/|\.env$|providers\.json$|chatgpt_auth|account\.json$|settings\.json$|prefs\.json$)")  # matched against the resolved path, slashes forward
_ALLOWED_UI_DATA = re.compile(r"(?i)/ui_data/(workspace_data|uploads|results|papers_pdf|profile_cv)(/|$)")


def _is_private_office_path(path: Path) -> bool:
    s = str(path.resolve()).replace("\\", "/")
    if PRIVATE.search(s):
        return True
    if "/ui_data/" in s.lower() and not _ALLOWED_UI_DATA.search(s):
        return True
    return False


def read_office(path: str, start: int = 0, max_chars: int = MAX_READ) -> str:
    """Read the text of a .docx, .pptx, .xlsx, .pdf, .csv/.tsv, .txt, .md or .ics file, with its headings, tables and sheets.
    Long files come back in parts: use `start` (the number printed at the end) to read on."""
    p = Path(path)
    if _is_private_office_path(p):
        return "Refused: that file is part of the application's private data. Read a file from the project or the workspace instead."
    if not p.exists():
        return f"File not found: {path}"
    ext = p.suffix.lower()
    try:
        if ext == ".docx":
            text = _read_docx(p)
        elif ext == ".pptx":
            text = _read_pptx(p)
        elif ext in (".xlsx", ".xlsm"):
            text = _read_xlsx(p)
        elif ext == ".pdf":
            text = _read_pdf(p)
        elif ext in (".csv", ".tsv"):
            text = _read_csv(p, "\t" if ext == ".tsv" else ",")
        elif ext in (".txt", ".md", ".ics"):
            text = p.read_text(encoding="utf-8", errors="replace")
        else:
            return ("Not supported: " + (ext or "no extension") + ". Supported: .docx, .pptx, .xlsx, .pdf, .csv, .tsv, .txt, .md, .ics. "
                    "Old .doc, .xls and .ppt files: save them as .docx, .xlsx or .pptx first.")
    except Exception as e:  # a readable reason for the agent, not a traceback
        return f"Could not read {p.name}: {type(e).__name__}: {e}"
    start = max(int(start or 0), 0)
    chunk = text[start:start + int(max_chars)]
    end = start + len(chunk)
    tail = f"\n\n[characters {start}-{end} of {len(text)} shown; call again with start={end} for more]" if end < len(text) else ""
    return f"{p.name} ({len(text)} characters)\n\n{chunk}{tail}"


# ---- calendar -----------------------------------------------------------------------------------------------------------

def _when(raw: str) -> tuple[datetime, bool]:
    for fmt, all_day in (("%Y-%m-%d %H:%M", False), ("%Y-%m-%dT%H:%M", False), ("%Y-%m-%d", True)):
        try:
            return datetime.strptime(raw, fmt), all_day
        except ValueError:
            continue
    raise ValueError(f"Bad date or time {raw!r}: use 'YYYY-MM-DD HH:MM' or 'YYYY-MM-DD' for an all-day event")


def _escape(text: Any) -> str:
    return str(text).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


def _fold(line: str) -> str:
    """Calendar lines are at most 75 bytes; longer ones continue on the next line after a space."""
    out: list[str] = []
    cur = ""
    for ch in line:
        if len((cur + ch).encode("utf-8")) > 75:
            out.append(cur)
            cur = " " + ch
        else:
            cur += ch
    out.append(cur)
    return "\r\n".join(out)


def make_ics(events: list[dict[str, Any]], filename: str = "") -> str:
    """Write calendar events as an .ics file that Outlook, Apple Calendar and Google Calendar can import. Each event is
    {'summary', 'start': 'YYYY-MM-DD HH:MM' or 'YYYY-MM-DD' (all day), 'end' (optional, default one hour or one day later),
    'location', 'description', 'alarm_minutes' (reminder before a timed event, default 15; None for no reminder)}.
    Times have no time zone: they are read as the local time of the person who opens the file."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Biomni Desk//Office//EN", "CALSCALE:GREGORIAN"]
    for ev in events or []:
        start, all_day = _when(str(ev.get("start") or "").strip())
        end_raw = str(ev.get("end") or "").strip()
        end = _when(end_raw)[0] if end_raw else start + (timedelta(days=1) if all_day else timedelta(hours=1))
        summary = str(ev.get("summary") or "Event")
        lines += ["BEGIN:VEVENT", f"UID:{uuid.uuid4().hex}@biomni-desk", f"DTSTAMP:{stamp}"]
        if all_day:
            lines += [f"DTSTART;VALUE=DATE:{start:%Y%m%d}", f"DTEND;VALUE=DATE:{end:%Y%m%d}"]
        else:
            lines += [f"DTSTART:{start:%Y%m%dT%H%M%S}", f"DTEND:{end:%Y%m%dT%H%M%S}"]
        lines.append("SUMMARY:" + _escape(summary))
        if ev.get("location"):
            lines.append("LOCATION:" + _escape(ev["location"]))
        if ev.get("description"):
            lines.append("DESCRIPTION:" + _escape(ev["description"]))
        minutes = ev.get("alarm_minutes", 15)
        if minutes is not None and not all_day:
            lines += ["BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:" + _escape(summary), f"TRIGGER:-PT{int(minutes)}M", "END:VALARM"]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    path = _target(filename, "calendar", ".ics")
    path.write_bytes(("\r\n".join(_fold(x) for x in lines) + "\r\n").encode("utf-8"))  # bytes: no newline translation on Windows
    count = len(events or [])
    return f"Calendar saved: {path.name} ({count} event(s)). Open it to add them to Outlook, Apple Calendar or Google Calendar."


# ---- tool schemas (read by fast_tools) ------------------------------------------------------------------------------------

SCHEMAS: list[dict[str, Any]] = [
    {
        "name": "make_docx",
        "module": MODULE,
        "description": (
            "Write an editable Word document (.docx, A4, Chinese text works) for a report, plan, weekly report, minutes or memo. "
            "Sections: {'heading', 'level', 'text' (lines; '- ' makes bullets), 'table' (first row = header), 'figure' (PNG from make_chart), 'caption'}. "
            "style='gov' gives the Chinese party and government document layout (方正小标宋 title, 仿宋 body). Returns the file name."
        ),
        "required_parameters": [
            _p("title", "str", "Document title"),
            _p("sections", "list[dict]", "The sections, in order (see the description)"),
        ],
        "optional_parameters": [
            _p("filename", "str", "File name without extension", ""),
            _p("subtitle", "str", "Line under the title, e.g. date and author", ""),
            _p("summary", "str", "Short summary placed under the title (conclusion first)", ""),
            _p("sources", "list[str]", "Source lines, e.g. 'PMID: 123 | title' or a URL; listed at the end", None),
            _p("style", "str", "'default' or 'gov'", "default"),
        ],
    },
    {
        "name": "make_pdf",
        "module": MODULE,
        "description": (
            "Write a PDF (A4, page numbers, Chinese text works) from the same sections as make_docx, for a file that must not change. Returns the file name."
        ),
        "required_parameters": [
            _p("title", "str", "Document title"),
            _p("sections", "list[dict]", "The sections, in order, as for make_docx"),
        ],
        "optional_parameters": [
            _p("filename", "str", "File name without extension", ""),
            _p("summary", "str", "Short summary under the title", ""),
            _p("sources", "list[str]", "Source lines listed at the end", None),
        ],
    },
    {
        "name": "make_xlsx",
        "module": MODULE,
        "description": (
            "Write an Excel workbook (.xlsx) with one or more sheets: bold frozen header, filter, number formats, formulas (cells starting with '='), "
            "an optional SUM total row and an optional bar or line chart per sheet. Use it for budgets, trackers, data tables and summaries. Returns the file name."
        ),
        "required_parameters": [
            _p("sheets", "list[dict]", "Each {'name', 'header': [...], 'rows': [[...]], 'formats': {header: format}, 'total': bool, 'chart': {...}}"),
        ],
        "optional_parameters": [_p("filename", "str", "File name without extension", "")],
    },
    {
        "name": "read_office",
        "module": MODULE,
        "description": (
            "Read the text of a Word, PowerPoint, Excel, PDF, CSV, text or calendar file, keeping headings, tables and sheets, so it can be summarised, "
            "checked or translated. Long files come back in parts: call again with the start number printed at the end."
        ),
        "required_parameters": [_p("path", "str", "File name or path, e.g. 'contract.docx' or the path of a file the user attached")],
        "optional_parameters": [
            _p("start", "int", "Character to start from (0 for the beginning)", 0),
            _p("max_chars", "int", "How many characters to return", MAX_READ),
        ],
    },
    {
        "name": "fill_docx",
        "module": MODULE,
        "description": (
            "Fill a Word template: every {{name}} placeholder becomes the value given for name (letters, forms, contracts with blanks). "
            "Writes a copy and leaves the template unchanged. Lists the placeholders that had no value."
        ),
        "required_parameters": [
            _p("path", "str", "The .docx template"),
            _p("values", "dict", "{placeholder name: value}, e.g. {'name': 'Li Wei', 'date': '2026-11-12'}"),
        ],
        "optional_parameters": [_p("filename", "str", "File name for the copy, without extension", "")],
    },
    {
        "name": "make_ics",
        "module": MODULE,
        "description": (
            "Write calendar events as an .ics file (meetings, deadlines, follow-ups) that Outlook, Apple Calendar or Google Calendar can import. "
            "Each event: {'summary', 'start': 'YYYY-MM-DD HH:MM' (or 'YYYY-MM-DD' for all day), 'end', 'location', 'description', 'alarm_minutes'}."
        ),
        "required_parameters": [_p("events", "list[dict]", "The events, each as described")],
        "optional_parameters": [_p("filename", "str", "File name without extension", "calendar")],
    },
]
