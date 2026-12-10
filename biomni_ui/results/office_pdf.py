"""A Word, PowerPoint or Excel file shown as its pages: converted to PDF with LibreOffice (headless), kept in a cache so a file is converted once. The page shows the PDF in its own viewer,
so a document looks as it does in Word (headings, tables, pictures, slides) and not as a run of text. Where LibreOffice is not installed the page falls back to the text of the file."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

from biomni_ui import deck_render

SUFFIXES = {".docx", ".doc", ".docm", ".odt", ".rtf", ".pptx", ".ppt", ".pptm", ".odp", ".xlsx", ".xls", ".xlsm", ".ods"}
CACHE = Path(__file__).resolve().parent.parent.parent / "ui_data" / "preview_cache"
TIMEOUT = 180
_lock = threading.Lock()  # one conversion at a time: LibreOffice with one profile is not safe to start twice


def available() -> bool:
    return deck_render.find_soffice() is not None


def cached_name(src: Path) -> str:
    st = src.stat()
    return hashlib.sha1(f"{src.resolve()}|{st.st_mtime_ns}|{st.st_size}".encode("utf-8")).hexdigest()[:20] + ".pdf"


def to_pdf(src: Path, cache: Path | None = None) -> Path:
    """The PDF of an Office file. Raises ValueError for a file of another kind and RuntimeError when it cannot be converted (LibreOffice missing, or it failed)."""
    cache = cache or CACHE
    if src.suffix.lower() not in SUFFIXES or not src.is_file():
        raise ValueError("This kind of file is not converted.")
    out = cache / cached_name(src)
    if out.is_file():
        return out
    soffice = deck_render.find_soffice()
    if soffice is None:
        raise RuntimeError("LibreOffice is not installed on this computer, so the pages cannot be drawn. The text of the file is shown instead.")
    cache.mkdir(parents=True, exist_ok=True)
    with _lock:
        if out.is_file():
            return out
        with tempfile.TemporaryDirectory(prefix="office-pdf-") as tmp:
            try:
                made = deck_render.convert(soffice, src, "pdf", tmp, TIMEOUT)
            except (OSError, subprocess.TimeoutExpired) as e:
                raise RuntimeError(f"LibreOffice did not finish ({type(e).__name__}).") from e
            if made is None:
                raise RuntimeError("LibreOffice could not convert this file.")
            shutil.move(str(made), out)
    return out
