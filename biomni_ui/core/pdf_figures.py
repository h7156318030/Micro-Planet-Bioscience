"""Pictures from a PDF on this computer: the pictures embedded in its pages (figures, photos), saved as PNG files with their page numbers.
Figures drawn as vector lines are not pictures and are not saved, so a short list says so. Nothing leaves the computer."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

MIN_SIDE = 120  # smaller pictures are logos, bullets and rules, not figures
MAX_FIGURES = 40  # the most pictures one call saves
MAX_PAGES = 300  # the most pages read in one file


def extract(path: str, out_dir: Path, min_side: int = MIN_SIDE, max_figures: int = 12) -> list[dict[str, Any]]:
    """Saves the pictures of the PDF at `path` into `out_dir` as PNG files and returns what was saved: page, file, size."""
    import pymupdf

    doc = pymupdf.open(path)
    seen: set[int] = set()
    found: list[dict[str, Any]] = []
    try:
        for number, page in enumerate(doc, 1):
            if number > MAX_PAGES or len(found) >= max_figures:
                break
            for info in page.get_images(full=True):
                xref = info[0]
                if xref in seen:
                    continue
                seen.add(xref)
                try:
                    pix = pymupdf.Pixmap(doc, xref)
                except (RuntimeError, ValueError):
                    continue
                if pix.width < min_side or pix.height < min_side:
                    continue
                if pix.colorspace is not None and pix.colorspace.n != 3:  # CMYK or grey: saved as RGB, which every viewer shows
                    pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
                out_dir.mkdir(parents=True, exist_ok=True)
                target = out_dir / f"p{number:03d}_img{len(found) + 1}.png"
                pix.save(str(target))
                found.append({"page": number, "file": str(target), "width": pix.width, "height": pix.height})
                if len(found) >= max_figures:
                    break
    finally:
        doc.close()
    return found


def pdf_figures(path: str, out_dir: str = "figures", max_figures: int = 12) -> str:
    """The agent's tool: the pictures of a PDF file, saved as PNG files, as JSON with the page and size of each."""
    p = Path(path)
    if not p.is_file():
        return json.dumps({"error": f"File not found: {path}"}, ensure_ascii=False)
    if p.suffix.lower() != ".pdf":
        return json.dumps({"error": "Give a .pdf file."}, ensure_ascii=False)
    try:
        found = extract(str(p), Path(out_dir), max_figures=max(1, min(int(max_figures), MAX_FIGURES)))
    except Exception as e:  # a readable reason for the agent, not a traceback
        return json.dumps({"error": f"Could not read {p.name}: {type(e).__name__}: {e}"}, ensure_ascii=False)
    note = "" if found else (
        f"No picture of at least {MIN_SIDE} px was found. Figures drawn as vector lines are not pictures; read the text instead and say so."
    )
    return json.dumps({"file": p.name, "figures": found, "note": note}, ensure_ascii=False, indent=2)
