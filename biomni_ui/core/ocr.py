"""Reading scanned PDF pages with RapidOCR (the rapidocr_onnxruntime package). It runs on this computer: the models come with the package,
and nothing is sent anywhere. The PDF reader uses it for a page that has no text layer, so scanned papers and CVs can be read."""

from __future__ import annotations

import importlib.util
from typing import Any

PACKAGE = "rapidocr_onnxruntime"  # the import name
PIP_NAME = "rapidocr-onnxruntime"  # the name pip installs
DPI = 200  # the resolution a page is drawn at before it is read
MAX_PAGES = 40  # the most pages of one file read this way: a scanned book would take too long

_engine: Any = None


def available() -> bool:
    return importlib.util.find_spec(PACKAGE) is not None


def _reader() -> Any:
    """The OCR engine, made once: loading its models takes a few seconds."""
    global _engine
    if _engine is None:
        from rapidocr_onnxruntime import RapidOCR

        _engine = RapidOCR()
    return _engine


def page_text(page: Any) -> str:
    """The text of one PDF page (a pymupdf page), read from a picture of it, one line of text per line."""
    import numpy as np

    pix = page.get_pixmap(dpi=DPI, alpha=False)
    picture = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.h, pix.w, pix.n)[:, :, ::-1]  # RGB to BGR, which the reader expects
    result, _elapsed = _reader()(np.ascontiguousarray(picture))
    return "\n".join(text for _box, text, _score in (result or []))


def ocr_pdf(path: str, max_pages: int = MAX_PAGES) -> str:
    """The text of a whole PDF read from its pictures, page by page, each page with a heading."""
    import pymupdf

    doc = pymupdf.open(path)
    try:
        return "\n".join(f"--- page {number} (OCR) ---\n{page_text(page)}" for number, page in enumerate(doc, 1) if number <= max_pages)
    finally:
        doc.close()
