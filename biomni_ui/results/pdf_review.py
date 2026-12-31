"""Reading and annotating a PDF in the page: page pictures, the words on each page (to select), and PDF annotations (highlight, underline, strike-out, notes) written
into the file itself, so any PDF reader shows them. Before the first change a copy of the file as it was is kept.

Words and annotations are placed in the coordinates of the page as it is seen (a rotated page included).
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any

try:
    import pymupdf  # type: ignore[import-untyped]
except ImportError:
    pymupdf = None  # type: ignore[assignment]

MAX_BYTES = 150_000_000
MAX_PAGES = 3000
MAX_PIXELS_WIDE = 3200
KINDS = {"highlight": "add_highlight_annot", "underline": "add_underline_annot", "strikeout": "add_strikeout_annot"}
COLOURS = {"highlight": (1, 0.86, 0.2), "underline": (0.1, 0.45, 0.9), "strikeout": (0.9, 0.2, 0.2), "note": (1, 0.75, 0)}


class ReviewError(ValueError):
    """Something the person can be told: the file or the requested change cannot be handled."""


class Changed(ReviewError):
    """The file changed since the page read it."""


def _validate_pdf_file(path: Path) -> None:
    if path.suffix.lower() != ".pdf":
        raise ReviewError("This is not a PDF file.")
    if path.stat().st_size > MAX_BYTES:
        raise ReviewError("The PDF is too large to annotate here.")
    with path.open("rb") as f:
        if b"%PDF-" not in f.read(1024):  # the reader would open an error page saved as .pdf as if it were a document
            raise ReviewError("The file is not a real PDF (it may be an error page saved under a .pdf name).")


def _open(path: Path):
    _validate_pdf_file(path)
    if pymupdf is None:
        raise ReviewError("PyMuPDF is not installed, so PDF annotations cannot be edited here.")
    try:
        doc = pymupdf.open(str(path))
    except Exception as e:
        raise ReviewError(f"The PDF could not be read: {type(e).__name__}: {str(e)[:160]}") from e
    if doc.needs_pass:
        doc.close()
        raise ReviewError("The PDF is protected by a password.")
    if doc.page_count > MAX_PAGES:
        doc.close()
        raise ReviewError("The PDF has too many pages to annotate here.")
    return doc


def _page(doc: Any, number: int) -> Any:
    if not 0 <= number < doc.page_count:
        raise ReviewError("That page does not exist.")
    return doc[number]


def _seen(page: Any, rect: Any) -> list[float]:
    r = pymupdf.Rect(rect) * page.rotation_matrix
    r.normalize()
    return [round(v, 2) for v in (r.x0, r.y0, r.x1, r.y1)]


def _annotations(doc: Any) -> list[dict[str, Any]]:
    out = []
    for page in doc:
        for a in page.annots() or []:
            kind = a.type[1]
            if kind in ("Link", "Popup", "Widget"):
                continue
            info = a.info
            quote = ""
            if a.vertices and kind in ("Highlight", "Underline", "StrikeOut", "Squiggly"):
                points = a.vertices
                quads = [pymupdf.Quad(points[i:i + 4]).rect for i in range(0, len(points) - 3, 4)]
                quote = " ".join(" ".join(w[4] for w in page.get_text("words") if pymupdf.Rect(w[:4]).intersects(q + (1, 1, -1, -1))) for q in quads)[:500]
            out.append({"page": page.number, "xref": a.xref, "type": kind, "author": info.get("title", ""), "text": info.get("content", ""), "quote": quote, "rect": _seen(page, a.rect)})
    return out


def read(path: Path) -> dict[str, Any]:
    """The pages' sizes, the annotations, and a version to send back with a change."""
    _validate_pdf_file(path)
    if pymupdf is None:
        # Read-only fallback via pdfplumber / pypdfium2 when PyMuPDF is not installed.
        import pdfplumber

        with pdfplumber.open(str(path)) as pdf:
            pages = [[round(float(p.width), 2), round(float(p.height), 2)] for p in pdf.pages]
        return {"name": path.name, "version": str(path.stat().st_mtime_ns), "pages": pages, "annotations": [], "readonly": True}
    doc = _open(path)
    try:
        return {"name": path.name, "version": str(path.stat().st_mtime_ns), "pages": [[round(p.rect.width, 2), round(p.rect.height, 2)] for p in doc], "annotations": _annotations(doc)}
    finally:
        doc.close()


def picture(path: Path, number: int, zoom: float = 1.5) -> bytes:
    """One page as a PNG, annotations drawn."""
    _validate_pdf_file(path)
    if pymupdf is None:
        import io

        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(str(path))
        try:
            if not 0 <= number < len(pdf):
                raise ReviewError("That page does not exist.")
            page = pdf[number]
            w, h = page.get_size()
            scale = max(0.3, min(float(zoom), 5.0, MAX_PIXELS_WIDE / max(w, 1)))
            img = page.render(scale=scale).to_pil()
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            return buf.getvalue()
        finally:
            pdf.close()
    doc = _open(path)
    try:
        page = _page(doc, number)
        zoom = max(0.3, min(float(zoom), 5.0, MAX_PIXELS_WIDE / max(page.rect.width, 1)))
        return page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), annots=True, alpha=False).tobytes("png")
    finally:
        doc.close()


def words(path: Path, number: int) -> list[list[Any]]:
    """[x0, y0, x1, y1, word, line] for every word of a page, in reading order."""
    _validate_pdf_file(path)
    if pymupdf is None:
        import pdfplumber

        with pdfplumber.open(str(path)) as pdf:
            if not 0 <= number < len(pdf.pages):
                raise ReviewError("That page does not exist.")
            ws = pdf.pages[number].extract_words() or []
            return [[round(float(w["x0"]), 2), round(float(w["top"]), 2), round(float(w["x1"]), 2), round(float(w["bottom"]), 2), w["text"], idx] for idx, w in enumerate(ws)]
    doc = _open(path)
    try:
        page = _page(doc, number)
        lines: dict[tuple[int, int], int] = {}
        return [[*_seen(page, w[:4]), w[4], lines.setdefault((w[5], w[6]), len(lines))] for w in page.get_text("words")]
    finally:
        doc.close()


def change(path: Path, op: str, *, original: Path, version: str = "", page: int = 0, first: int = -1, last: int = -1, kind: str = "highlight", text: str = "",
           point: list[float] | None = None, xref: int = 0, author: str = "") -> dict[str, Any]:
    """Add an annotation (a mark over the words first..last of a page, or a note at a point) or delete one, and save. `original` is where the untouched copy goes."""
    if version and version != str(path.stat().st_mtime_ns):
        raise Changed("The file changed since it was opened here. It has been read again; make the change once more.")
    if path.resolve() == original.resolve():
        raise ReviewError("This is the kept original. Make changes in the file it was copied from.")
    doc = _open(path)
    temporary = path.with_name(f"~review-{os.getpid()}-{path.name}")
    try:
        target = _page(doc, page)
        author = " ".join(str(author or "").split())[:80] or "审阅者"
        text = str(text or "")[:20_000]
        if op == "add" and kind in KINDS:
            found = target.get_text("words")
            if not 0 <= first <= last < len(found):
                raise Changed("Those words are no longer there. Select them again.")
            lines: dict[tuple[int, int], pymupdf.Rect] = {}
            for w in found[first:last + 1]:
                key = (w[5], w[6])
                lines[key] = lines[key] | pymupdf.Rect(w[:4]) if key in lines else pymupdf.Rect(w[:4])
            annot = getattr(target, KINDS[kind])(quads=[r.quad for r in lines.values()])
            annot.set_colors(stroke=COLOURS[kind])
            annot.set_info(title=author, content=text)
            annot.update()
        elif op == "add" and kind == "note":
            if not text.strip():
                raise ReviewError("Write the note.")
            if not point or len(point) != 2:
                raise ReviewError("Click the place for the note.")
            where = pymupdf.Point(point[0], point[1]) * target.derotation_matrix
            annot = target.add_text_annot(where, text, icon="Comment")
            annot.set_colors(stroke=COLOURS["note"])
            annot.set_info(title=author, content=text)
            annot.update()
        elif op == "delete":
            annot = next((a for a in target.annots() or [] if a.xref == xref), None)
            if annot is None:
                raise Changed("That annotation is no longer there.")
            target.delete_annot(annot)
        else:
            raise ReviewError("Unknown change.")
        doc.save(str(temporary), garbage=1, deflate=True)
        doc.close()
        if not original.exists():
            original.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, original)
        os.replace(temporary, path)
    except PermissionError as e:
        raise ReviewError("The file could not be saved: it is open in another program. Close it there and try again.") from e
    finally:
        if not doc.is_closed:
            doc.close()
        if temporary.exists():
            temporary.unlink(missing_ok=True)
    return read(path)
