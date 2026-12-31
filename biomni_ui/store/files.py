"""Locate and safely serve files the agent produced (figures, tables, reports)."""

from __future__ import annotations

from pathlib import Path

ALLOWED_EXT = {
    ".png": "image", ".jpg": "image", ".jpeg": "image", ".gif": "image", ".webp": "image", ".svg": "image",
    ".bmp": "image", ".tif": "image", ".tiff": "image",
    ".pdf": "pdf", ".csv": "table", ".tsv": "table", ".html": "html", ".htm": "html",
    ".txt": "text", ".json": "text", ".yaml": "text", ".yml": "text", ".toml": "text", ".xml": "text",
    ".sql": "text", ".log": "text", ".py": "text", ".r": "text", ".sh": "text",
    ".xlsx": "table", ".xls": "table", ".ods": "table", ".parquet": "table",
    ".md": "text", ".fasta": "text", ".fa": "text", ".fastq": "text", ".vcf": "text",
    ".gff": "text", ".gff3": "text", ".gtf": "text", ".sam": "text", ".bam": "text",
    ".gb": "text", ".gbk": "text", ".ab1": "text",
    ".gz": "text", ".zip": "text", ".tar": "text", ".bz2": "text", ".xz": "text",
    ".h5ad": "text", ".h5": "text", ".hdf5": "text", ".npy": "text", ".npz": "text", ".rds": "text", ".mtx": "text",
    ".doc": "text", ".docx": "text", ".ppt": "text", ".pptx": "text", ".rtf": "text", ".odt": "text", ".ics": "text",
    ".mp4": "video", ".webm": "video", ".mov": "video",
    ".srt": "text", ".wav": "video",  # subtitles of a make_video result (text); its narration track, played by the video player
    # scientific formats with their own viewers in the Results panel (notebook, alignment, structure, track, 2D molecules); they
    # are read as text, so they are never run or rendered as HTML
    ".ipynb": "text", ".aln": "text", ".fas": "text", ".faa": "text", ".fna": "text", ".pdb": "text", ".cif": "text",
    ".mmcif": "text", ".sdf": "text", ".mol": "text", ".mol2": "text", ".xyz": "text", ".bed": "text", ".bedgraph": "text",
    ".narrowpeak": "text", ".smi": "text", ".smiles": "text",
}
MAX_UPLOAD_BYTES = 100 * 1024 * 1024


APP_DATA = Path(__file__).resolve().parent.parent.parent / "ui_data"  # the app's own files: keys, login, settings, the database
WORKING_PICTURES = ("computer_shots", "browser_shots")  # the screenshots the agent took; kept in ui_data, shown in the step that took them
USER_DATA_DIRS = (*WORKING_PICTURES, "uploads", "results", "workspace_data", "papers_pdf")  # user uploads, workspace data, PDFs and conversation results under ui_data are allowed


def is_app_data(path: Path) -> bool:
    """True for the app's own files (keys, login, settings, the database). They are never served as results; screenshots, uploads and results are allowed."""
    try:
        rel = path.resolve().relative_to(APP_DATA.resolve())
    except ValueError:
        return False
    return not (rel.parts and rel.parts[0] in USER_DATA_DIRS)


def resolve(candidate: str, roots: list[Path]) -> Path | None:
    """Return the real path of `candidate` if it exists inside one of `roots`, has an allowed type and is not the app's own data."""
    p = Path(candidate)
    options = [p] if p.is_absolute() else [r / p for r in roots]
    for opt in options:
        try:
            real = opt.resolve(strict=True)
        except (OSError, RuntimeError):
            continue
        if real.is_file() and real.suffix.lower() in ALLOWED_EXT and is_inside(real, roots) and not is_app_data(real):
            return real
    return None


def is_inside(path: Path, roots: list[Path]) -> bool:
    for r in roots:
        try:
            path.relative_to(r.resolve())
            return True
        except ValueError:
            continue
    return False


def describe(path: Path) -> dict:
    st = path.stat()
    return {"name": path.name, "path": str(path), "kind": ALLOWED_EXT[path.suffix.lower()],
            "mtime": st.st_mtime, "size": st.st_size}


UNFILED = "_unfiled"  # uploads made with no conversation chosen (not seen by any conversation's drive)


def safe_scope(scope: str) -> str:
    """The folder name that keeps one conversation's uploads apart (a conversation id, or a draft id for a chat not yet started). Raises ValueError."""
    s = (scope or "").strip()
    if not s:
        return UNFILED
    if len(s) > 64 or not all(ch.isalnum() or ch in "-_" for ch in s):
        raise ValueError("Bad upload scope")
    return s


def safe_upload_name(filename: str) -> str:
    """The file name to store an upload under: a plain base name, allowed type only. Raises ValueError otherwise."""
    name = Path(filename.replace("\\", "/")).name.strip().strip(".")
    name = "".join(ch for ch in name if ch.isalnum() or ch in "._- ()+，,（）") or ""
    if not name or Path(name).suffix.lower() not in ALLOWED_EXT:
        raise ValueError("This file type is not supported. Allowed types: " + ", ".join(sorted(ALLOWED_EXT)))
    return name[:120]
