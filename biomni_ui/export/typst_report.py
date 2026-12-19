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


def compile_typst_or_fallback(typ_source: str, out_pdf: str | Path) -> dict[str, Any]:
    """Compile `.typ` via `typst` binary if installed; otherwise report clean fallback."""
    out = Path(out_pdf)
    typ_path = out.with_suffix(".typ")
    typ_path.write_text(typ_source, encoding="utf-8")
    exe = shutil.which("typst")
    if not exe:
        return {
            "ok": True,
            "engine": "typst_source_only",
            "typ_path": str(typ_path),
            "pdf_path": None,
            "note": "typst binary not installed; saved .typ source. Install Typst or use ReportLab PDF fallback.",
        }
    try:
        subprocess.run([exe, "compile", str(typ_path), str(out)], check=True, capture_output=True, text=True, timeout=30)
        return {"ok": True, "engine": "typst", "typ_path": str(typ_path), "pdf_path": str(out)}
    except Exception as e:
        return {"ok": False, "engine": "typst", "typ_path": str(typ_path), "error": f"{type(e).__name__}: {e}"}
