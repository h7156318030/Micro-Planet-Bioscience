"""Publication-grade Typst report generator with ReportLab fallback status (M8)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any


def _escape_typst(text: str) -> str:
    return (text or "").replace("\\", "\\\\").replace("#", "\\#").replace("$", "\\$").replace("@", "\\@")


def build_typst_source(title: str, sections: list[dict[str, str]], *, authors: str = "Micro-Planet Bioscience") -> str:
    """Build clean publication-style Typst markup."""
    lines = [
        '#set page(paper: "a4", margin: (x: 2.2cm, y: 2.2cm))',
        '#set text(font: "New Computer Modern", size: 10.5pt)',
        '#set heading(numbering: "1.1")',
        "",
        f'#align(center)[#text(size: 18pt, weight: "bold")[{_escape_typst(title)}]]',
        f'#align(center)[#text(size: 10pt, fill: luma(90))[{_escape_typst(authors)}]]',
        "#v(1.2em)",
        "",
    ]
    for sec in sections:
        heading = _escape_typst(sec.get("heading") or "Section")
        body = _escape_typst(sec.get("body") or "")
        lines.append(f"= {heading}")
        lines.append(body)
        lines.append("")
    return "\n".join(lines)


def _unescape_typst(text: str) -> str:
    return (
        (text or "")
        .replace("\\@", "@")
        .replace("\\$", "$")
        .replace("\\#", "#")
        .replace("\\\\", "\\")
    )


def _render_reportlab_pdf(typ_source: str, out: Path) -> None:
    """Render publication-clean PDF from Typst source using ReportLab."""
    import re
    from xml.sax.saxutils import escape

    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    out.parent.mkdir(parents=True, exist_ok=True)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "TypstTitle",
        parent=styles["Title"],
        fontSize=18,
        leading=22,
        spaceAfter=6,
    )
    author_style = ParagraphStyle(
        "TypstAuthor",
        parent=styles["Normal"],
        fontSize=10,
        leading=13,
        spaceAfter=14,
        alignment=1,
    )
    h1_style = ParagraphStyle(
        "TypstH1",
        parent=styles["Heading1"],
        fontSize=13,
        leading=17,
        spaceBefore=10,
        spaceAfter=4,
    )
    h2_style = ParagraphStyle(
        "TypstH2",
        parent=styles["Heading2"],
        fontSize=11.5,
        leading=15,
        spaceBefore=8,
        spaceAfter=3,
    )
    body_style = ParagraphStyle(
        "TypstBody",
        parent=styles["Normal"],
        fontSize=10,
        leading=14,
        spaceAfter=6,
    )

    story: list[Any] = []
    para_buf: list[str] = []

    def flush_para() -> None:
        if not para_buf:
            return
        text = " ".join(para_buf).strip()
        para_buf.clear()
        if text:
            story.append(Paragraph(escape(_unescape_typst(text)), body_style))

    title_re = re.compile(r"#align\(center\)\[#text\([^)]*size:\s*18pt[^)]*\)\[(.*)\]\]$")
    author_re = re.compile(r"#align\(center\)\[#text\([^)]*size:\s*10pt[^)]*\)\[(.*)\]\]$")

    for raw in (typ_source or "").splitlines():
        line = raw.strip()
        if not line:
            flush_para()
            continue
        m_title = title_re.match(line)
        if m_title:
            flush_para()
            story.append(Paragraph(escape(_unescape_typst(m_title.group(1))), title_style))
            continue
        m_author = author_re.match(line)
        if m_author:
            flush_para()
            story.append(Paragraph(escape(_unescape_typst(m_author.group(1))), author_style))
            continue
        if line.startswith(("#set ", "#v(", "#pagebreak")):
            flush_para()
            continue
        if line.startswith("== "):
            flush_para()
            story.append(Paragraph(escape(_unescape_typst(line[3:].strip())), h2_style))
            continue
        if line.startswith("= "):
            flush_para()
            story.append(Paragraph(escape(_unescape_typst(line[2:].strip())), h1_style))
            continue
        para_buf.append(line)

    flush_para()
    if not story:
        story.append(Spacer(1, 12))

    doc = SimpleDocTemplate(
        str(out),
        pagesize=A4,
        leftMargin=2.2 * cm,
        rightMargin=2.2 * cm,
        topMargin=2.2 * cm,
        bottomMargin=2.2 * cm,
    )
    doc.build(story)


def compile_typst_or_fallback(typ_source: str, out_pdf: str | Path) -> dict[str, Any]:
    """Compile `.typ` via `typst` binary if installed; otherwise render PDF via ReportLab."""
    out = Path(out_pdf)
    out.parent.mkdir(parents=True, exist_ok=True)
    typ_path = out.with_suffix(".typ")
    typ_path.write_text(typ_source, encoding="utf-8")
    exe = shutil.which("typst")
    if not exe:
        try:
            _render_reportlab_pdf(typ_source, out)
            return {
                "ok": True,
                "engine": "reportlab_fallback",
                "typ_path": str(typ_path),
                "pdf_path": str(out),
            }
        except Exception as e:
            return {
                "ok": True,
                "engine": "typst_source_only",
                "typ_path": str(typ_path),
                "pdf_path": None,
                "note": f"typst binary not installed; ReportLab fallback failed: {type(e).__name__}: {e}",
            }
    try:
        subprocess.run([exe, "compile", str(typ_path), str(out)], check=True, capture_output=True, text=True, timeout=30)
        return {"ok": True, "engine": "typst", "typ_path": str(typ_path), "pdf_path": str(out)}
    except Exception as e:
        return {"ok": False, "engine": "typst", "typ_path": str(typ_path), "error": f"{type(e).__name__}: {e}"}
