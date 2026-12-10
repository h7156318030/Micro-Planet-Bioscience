"""Render a PowerPoint deck to page images, so a deck can be checked by looking at it (not only by reading its text).

Uses LibreOffice (headless, PDF export) and PyMuPDF (page pictures). Returns JSON text: the PNG files of the pages, or an
explanation when LibreOffice is not installed. Nothing is sent to any service.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

PROFILE = Path(__file__).resolve().parent.parent / "ui_data" / "soffice_profile"
LIBREOFFICE_CANDIDATES = [
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
]
CONVERT_TIMEOUT = 120


def find_soffice() -> str | None:
    found = shutil.which("soffice")
    if found:
        return found
    for candidate in LIBREOFFICE_CANDIDATES:
        if Path(candidate).is_file():
            return candidate
    return None


@contextmanager
def _kept_profile() -> Iterator[Path | None]:
    """The LibreOffice profile kept between conversions (setting up a new one takes about ten seconds), or None while another conversion, in this or another of
    the app's processes, holds it: two LibreOffice runs cannot share one."""
    handle = None
    try:
        PROFILE.parent.mkdir(parents=True, exist_ok=True)
        handle = open(PROFILE.parent / f"{PROFILE.name}.lock", "a+b")
        handle.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        if handle is not None:
            handle.close()
        handle = None
    if handle is None:
        yield None
        return
    try:
        yield PROFILE
    finally:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        handle.close()


def convert(soffice: str, source: Path, target: str, outdir: str, timeout: int) -> Path | None:
    """Converts a file with LibreOffice into `outdir` (target: "pdf", "xlsx"). Returns the new file, or None when it could not be made. Raises OSError or
    subprocess.TimeoutExpired when LibreOffice does not run or does not finish."""
    made = Path(outdir) / f"{Path(source).stem}.{target}"

    def attempt(profile: Path) -> bool:
        proc = subprocess.run([soffice, f"-env:UserInstallation={profile.resolve().as_uri()}", "--headless", "--convert-to", target, "--outdir", str(outdir), str(source)],
                              capture_output=True, timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return proc.returncode == 0 and made.is_file()

    with _kept_profile() as kept:
        if kept is not None and attempt(kept):
            return made
        with tempfile.TemporaryDirectory(prefix="soffice-profile-", ignore_cleanup_errors=True) as fresh:
            if not attempt(Path(fresh) / "profile"):
                return None
        if kept is not None:  # a new profile worked where the kept one did not: it is spoiled and is made again next time
            shutil.rmtree(kept, ignore_errors=True)
    return made


def render_deck(path: str, dpi: int = 80) -> str:
    """Render each page of the .pptx to <deck folder>/<deck name>_pages/page_NN.png and describe the result (JSON text)."""
    deck = Path(path)
    if deck.suffix.lower() != ".pptx" or not deck.is_file():
        return json.dumps({"error": "Give the path of an existing .pptx file."}, ensure_ascii=False)
    soffice = find_soffice()
    if soffice is None:
        return json.dumps({"error": "LibreOffice is not installed, so the slides cannot be drawn. Read the text with read_office instead and say that the layout was not checked."}, ensure_ascii=False)
    with tempfile.TemporaryDirectory(prefix="deck-render-") as tmp:
        try:
            pdf = convert(soffice, deck, "pdf", tmp, CONVERT_TIMEOUT)
        except (OSError, subprocess.TimeoutExpired) as e:
            return json.dumps({"error": f"LibreOffice did not finish ({type(e).__name__})."}, ensure_ascii=False)
        if pdf is None:
            return json.dumps({"error": "LibreOffice could not convert this deck to PDF."}, ensure_ascii=False)
        import pymupdf

        out_dir = deck.parent / f"{deck.stem}_pages"
        out_dir.mkdir(parents=True, exist_ok=True)
        pages: list[str] = []
        with pymupdf.open(pdf) as doc:
            for number, page in enumerate(doc, start=1):
                target = out_dir / f"page_{number:02d}.png"
                page.get_pixmap(dpi=dpi).save(target)
                pages.append(str(target))
    return json.dumps({"pages": pages, "count": len(pages), "folder": str(out_dir)}, ensure_ascii=False, indent=2)
