"""Auto-discover local biomedical research folders & suggest Knowledge Base categories.

Read-only, bounded-depth scan over standard user folders (Desktop, Documents, Downloads, Zotero).
Never modifies, moves, or deletes any source file.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

SCIENTIFIC_EXTS: set[str] = {
    ".pdf", ".csv", ".tsv", ".xlsx", ".xls", ".docx", ".pptx", ".md", ".txt",
    ".bib", ".ris", ".enw", ".fasta", ".fa", ".fastq", ".fq", ".vcf", ".bed",
    ".gtf", ".gff", ".h5ad", ".rds", ".pdb", ".cif", ".mmcif", ".mol", ".sdf",
}

_SKIP_DIRS: set[str] = {
    "node_modules", ".git", ".venv", "venv", "__pycache__", "appdata",
    "program files", "program files (x86)", "windows", "system32", "temp",
    "cache", ".cache", "ui_data", "dist", "build", ".next",
}

_CATEGORY_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("regulations", ("fda", "ema", "nmpa", "ich", "gcp", "glp", "gmp", "guideline", "regulation", "regulatory", "法规", "指南", "审评", "药监")),
    ("protocols", ("protocol", "sop", "method", "assay", "workflow", "experiment", "实验方案", "流程", "操作手册", "标准操作")),
    ("datasets", ("dataset", "data", "omics", "rna", "scrna", "gwas", "tcga", "cohort", "csv", "raw_data", "数据", "组学", "转录组", "临床数据")),
    ("templates", ("template", "rubric", "checklist", "form", "draft", "模板", "清单", "范本")),
    ("literature", ("paper", "literature", "zotero", "mendeley", "endnote", "pdf", "article", "preprint", "review", "ref", "文献", "论文", "综述", "资料")),
]


def classify_folder(folder_name: str, sample_files: list[str]) -> tuple[str, float]:
    """Return (recommended_category, confidence 0..1) from folder name + sample filenames."""
    blob = f"{folder_name} {' '.join(sample_files)}".lower()
    best_cat = "literature"
    best_score = 0.0
    for cat, kws in _CATEGORY_RULES:
        hits = sum(1 for kw in kws if kw in blob)
        if hits > best_score:
            best_score = float(hits)
            best_cat = cat
    # File-extension tie-breaker for datasets
    data_exts = sum(1 for f in sample_files if Path(f).suffix.lower() in {".csv", ".tsv", ".xlsx", ".h5ad", ".vcf", ".fastq", ".fasta"})
    if data_exts >= max(2, len(sample_files) // 2) and best_score < 2:
        return "datasets", 0.78
    conf = min(0.96, 0.55 + 0.14 * best_score) if best_score > 0 else 0.45
    return best_cat, round(conf, 2)


def _default_roots() -> list[Path]:
    home = Path.home()
    candidates = [
        home / "Zotero" / "storage",
        home / "Documents",
        home / "Desktop",
        home / "Downloads",
    ]
    return [p for p in candidates if p.is_dir()]


def _inspect_dir(path: Path, max_files: int = 80) -> dict[str, Any] | None:
    count = 0
    samples: list[str] = []
    ext_counts: dict[str, int] = {}
    try:
        for entry in os.scandir(path):
            if count >= max_files:
                break
            if not entry.is_file(follow_symlinks=False):
                continue
            ext = Path(entry.name).suffix.lower()
            if ext in SCIENTIFIC_EXTS:
                count += 1
                ext_counts[ext] = ext_counts.get(ext, 0) + 1
                if len(samples) < 6:
                    samples.append(entry.name)
    except (OSError, PermissionError):
        return None
    if count < 2:
        return None
    cat, conf = classify_folder(path.name, samples)
    return {
        "path": str(path),
        "name": path.name,
        "scientific_files": count,
        "extensions": ext_counts,
        "sample_files": samples,
        "suggested_category": cat,
        "confidence": conf,
    }


def discover_folders(
    roots: list[str | Path] | None = None,
    *,
    existing_paths: set[str] | None = None,
    max_depth: int = 2,
    max_results: int = 20,
) -> list[dict[str, Any]]:
    """Scan authorized user roots (read-only) and return ranked candidate KB folders."""
    root_paths = [Path(r) for r in roots] if roots else _default_roots()
    mounted = {os.path.normcase(os.path.abspath(p)) for p in (existing_paths or set())}
    results: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _walk(cur: Path, depth: int) -> None:
        if len(results) >= max_results * 2 or depth > max_depth:
            return
        norm = os.path.normcase(os.path.abspath(str(cur)))
        if norm in seen:
            return
        seen.add(norm)
        if depth > 0 and norm not in mounted:
            info = _inspect_dir(cur)
            if info:
                results.append(info)
        if depth == max_depth:
            return
        try:
            for entry in os.scandir(cur):
                if not entry.is_dir(follow_symlinks=False):
                    continue
                low = entry.name.lower()
                if low.startswith(".") or low in _SKIP_DIRS:
                    continue
                _walk(Path(entry.path), depth + 1)
        except (OSError, PermissionError):
            return

    for rp in root_paths:
        if rp.is_dir():
            _walk(rp, 0)

    results.sort(key=lambda r: (-r["scientific_files"], -r["confidence"], r["name"].lower()))
    return results[:max_results]
