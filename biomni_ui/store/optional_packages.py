"""Optional packages and tools: what the open-source Biomni installs through conda and its shell scripts and this Windows version does not, offered as a list the person chooses from.

Nothing is installed by itself. The page shows, for each item, what it is for and what it needs; the person ticks what they want, can PREVIEW exactly which packages pip would add (nothing
is installed by a preview), and confirms before the install runs in the background with its output kept. Three groups:

  python   packages with a wheel or pure Python code for this Python on Windows, installed with pip into this app's own environment;
  unavailable   packages that need a C compiler or a Linux build (pysam, pybedtools, ...): listed with the reason and the way (WSL), never offered as a button that would fail;
  cli      command-line programs (PLINK 2, IQ-TREE, MUSCLE, ...): this app does not download programs from many sites by itself; each entry links its official page, and the person puts the
           programs in a folder and mounts that folder here, which puts it on the PATH of the agent's shell.

The package list was checked against PyPI on 2026-11-24 (a wheel for Python 3.12 on Windows, or pure Python, and a Python requirement this environment meets).
"""

from __future__ import annotations

import importlib
import importlib.metadata
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent.parent
STORE = ROOT / "ui_data" / "optional_tools.json"
BIN = ROOT / "ui_data" / "tools_bin"
PACKAGES_DIR = ROOT / "ui_data" / "packages"

MIRRORS: list[dict[str, str]] = [
    {"id": "official", "label": "Official PyPI (pypi.org)", "url": ""},
    {"id": "tuna", "label": "Tsinghua Mirror (China, fast)", "url": "https://pypi.tuna.tsinghua.edu.cn/simple"},
    {"id": "aliyun", "label": "Aliyun Mirror (China, fast)", "url": "https://mirrors.aliyun.com/pypi/simple/"},
]

PACKS: list[dict[str, Any]] = [
    {
        "id": "analysis",
        "title": "Analysis & Plotting Pack",
        "why": "Charts, volcano and Kaplan-Meier survival plots, statistical tests, meta-analysis, and machine learning.",
        "download_mb": 120,
        "packages": ["matplotlib", "scipy", "scikit-learn", "statsmodels", "lifelines"],
    },
    {
        "id": "genomics",
        "title": "Genomics, Single-Cell & Cheminformatics Pack",
        "why": "Single-cell RNA-seq (Scanpy), bulk RNA-seq DESeq2 (PyDESeq2), pathway enrichment (GSEApy), molecular chemistry (RDKit), and PCR primer design.",
        "download_mb": 180,
        "packages": ["scanpy", "pydeseq2", "gseapy", "rdkit", "primer3-py"],
    },
    {
        "id": "office-extra",
        "title": "Extended Office, PDF Annotation & ToolUniverse Pack",
        "why": "Editable PowerPoint slide decks (python-pptx), Excel charts (XlsxWriter), in-app PDF highlighting and rendering (PyMuPDF), and 2,700+ ToolUniverse scientific tools.",
        "download_mb": 150,
        "packages": ["python-pptx", "XlsxWriter", "pymupdf", "tooluniverse"],
    },
]

_MODULE_TO_PACK: dict[str, str] = {
    "matplotlib": "analysis",
    "pylab": "analysis",
    "scipy": "analysis",
    "sklearn": "analysis",
    "scikit-learn": "analysis",
    "statsmodels": "analysis",
    "lifelines": "analysis",
    "seaborn": "analysis",
    "scanpy": "genomics",
    "anndata": "genomics",
    "pydeseq2": "genomics",
    "gseapy": "genomics",
    "rdkit": "genomics",
    "primer3": "genomics",
    "primer3-py": "genomics",
    "pptx": "office-extra",
    "python-pptx": "office-extra",
    "xlsxwriter": "office-extra",
    "fitz": "office-extra",
    "pymupdf": "office-extra",
    "tooluniverse": "office-extra",
}
_MISSING_MOD_RE = re.compile(r"No module named ['\"]([A-Za-z0-9_.-]+)['\"]")


def detect_missing_pack(text: str) -> dict[str, Any] | None:
    """Inspect an error/traceback string and return the matching scientific extension pack, if any."""
    m = _MISSING_MOD_RE.search(text or "")
    if not m:
        return None
    root_mod = m.group(1).split(".", 1)[0].strip().lower()
    pack_id = _MODULE_TO_PACK.get(root_mod) or _MODULE_TO_PACK.get(_norm(root_mod))
    if not pack_id:
        return None
    pack = next((p for p in PACKS if p["id"] == pack_id), None)
    if not pack:
        return None
    return {
        "module": root_mod,
        "pack_id": pack["id"],
        "title": pack["title"],
        "download_mb": pack["download_mb"],
        "packages": list(pack["packages"]),
    }

PYTHON: list[dict[str, str]] = [
    {"id": "lazyslide", "pip": "lazyslide", "title": "LazySlide", "why": "Whole-slide pathology images with scverse-style analysis (in the open-source Biomni library list).", "note": ""},
    {"id": "cellxgene-census", "pip": "cellxgene-census", "title": "CELLxGENE Census", "why": "Query the CELLxGENE single-cell atlas by tissue, disease or cell type.", "note": "Pulls tiledbsoma, a large binary wheel."},
    {"id": "pyranges", "pip": "pyranges", "title": "PyRanges", "why": "Genomic interval arithmetic (overlaps, joins, nearest) in pandas style.", "note": ""},
    {"id": "pyscenic", "pip": "pyscenic", "title": "pySCENIC", "why": "Gene regulatory network inference from single-cell expression.", "note": "Brings dask and several scientific packages."},
    {"id": "arboreto", "pip": "arboreto", "title": "Arboreto", "why": "GRNBoost2 / GENIE3 network inference (the engine of pySCENIC).", "note": ""},
    {"id": "openbabel", "pip": "openbabel-wheel", "title": "Open Babel", "why": "Convert between chemical file formats and compute molecule properties.", "note": "Installed from the openbabel-wheel package, which carries a Windows build."},
    {"id": "pymassspec", "pip": "PyMassSpec", "title": "PyMassSpec", "why": "Mass spectrometry (GC-MS) data processing.", "note": ""},
    {"id": "cryosparc-tools", "pip": "cryosparc-tools", "title": "cryosparc-tools", "why": "Script cryo-EM jobs and read their results.", "note": ""},
    {"id": "tiledb", "pip": "tiledb", "title": "TileDB", "why": "Array storage; the base of TileDB-SOMA.", "note": ""},
    {"id": "pylabrobot", "pip": "PyLabRobot", "title": "PyLabRobot", "why": "Control liquid-handling robots from Python.", "note": ""},
    {"id": "pytdc", "pip": "PyTDC", "title": "PyTDC (Therapeutics Data Commons)", "why": "Benchmark datasets for drug discovery tasks.", "note": "Built from source on install: small, pure Python, takes a minute."},
    {"id": "pymc", "pip": "pymc", "title": "PyMC", "why": "Bayesian modelling (the open-source Biomni list names PyMC3, which is retired; PyMC is its successor).", "note": "Heavy: brings pytensor and arviz."},
    {"id": "pyhmmer", "pip": "pyhmmer", "title": "PyHMMER", "why": "HMMER profile searches from Python, with a Windows wheel.", "note": ""},
    {"id": "pydeseq2", "pip": "pydeseq2", "title": "PyDESeq2", "why": "Differential expression (a Python port of DESeq2) for bulk RNA-seq counts.", "note": ""},
    {"id": "decoupler", "pip": "decoupler", "title": "decoupler", "why": "Pathway and transcription-factor activity from expression data.", "note": ""},
]

UNAVAILABLE: list[dict[str, str]] = [
    {"id": "pysam", "title": "pysam", "why": "Reading BAM/CRAM/VCF files", "reason": "No Windows wheel: it is built from C sources with htslib.", "way": "Inside WSL (pip or conda), after WSL is repaired on the Pipelines page."},
    {"id": "pybedtools", "title": "pybedtools", "why": "Python wrapper of bedtools", "reason": "Needs the bedtools program, which has no Windows build, and a C compiler.", "way": "Inside WSL."},
    {"id": "cyvcf2", "title": "cyvcf2", "why": "Fast VCF parsing", "reason": "No Windows wheel (htslib).", "way": "Inside WSL."},
    {"id": "pyBigWig", "title": "pyBigWig", "why": "Reading bigWig/bigBed tracks", "reason": "No Windows wheel (libBigWig).", "way": "Inside WSL."},
    {"id": "tiledbsoma", "title": "tiledbsoma", "why": "SOMA single-cell storage", "reason": "No Windows wheel for Python 3.12 (a 27 MB source build).", "way": "Inside WSL, or wait for a Windows wheel."},
    {"id": "fanc", "title": "FAN-C", "why": "Hi-C analysis", "reason": "Source only; needs a compiler.", "way": "Inside WSL."},
    {"id": "mageck", "title": "MAGeCK", "why": "CRISPR screen analysis", "reason": "Not published on PyPI; it is a Linux program.", "way": "Inside WSL with conda (bioconda)."},
    {"id": "pymzml", "title": "pymzML", "why": "Mass spectrometry mzML reading", "reason": "The newest release needs Python 3.13 or newer; this environment is Python 3.12.", "way": "Upgrade Python first (see the version document)."},
]

CLI: list[dict[str, str]] = [
    {"id": "plink2", "exe": "plink2", "title": "PLINK 2", "why": "Genotype data: GWAS, quality control, population structure.", "page": "https://www.cog-genomics.org/plink/2.0/", "windows": "yes"},
    {"id": "iqtree2", "exe": "iqtree2", "title": "IQ-TREE 2", "why": "Maximum-likelihood phylogenetic trees.", "page": "https://iqtree.github.io/", "windows": "yes"},
    {"id": "muscle", "exe": "muscle", "title": "MUSCLE", "why": "Multiple sequence alignment.", "page": "https://github.com/rcedgar/muscle/releases", "windows": "yes"},
    {"id": "fasttree", "exe": "FastTree", "title": "FastTree", "why": "Fast approximate phylogenetic trees.", "page": "http://www.microbesonline.org/fasttree/", "windows": "yes"},
    {"id": "mafft", "exe": "mafft", "title": "MAFFT", "why": "Multiple sequence alignment.", "page": "https://mafft.cbrc.jp/alignment/software/windows.html", "windows": "yes"},
    {"id": "diamond", "exe": "diamond", "title": "DIAMOND", "why": "Fast protein sequence search (BLAST-like).", "page": "https://github.com/bbuchfink/diamond/releases", "windows": "yes"},
    {"id": "vina", "exe": "vina", "title": "AutoDock Vina", "why": "Molecular docking.", "page": "https://github.com/ccsb-scripps/AutoDock-Vina/releases", "windows": "yes"},
    {"id": "bowtie2", "exe": "bowtie2", "title": "Bowtie 2", "why": "Short-read alignment.", "page": "https://github.com/BenLangmead/bowtie2/releases", "windows": "yes"},
    {"id": "fastqc", "exe": "fastqc", "title": "FastQC", "why": "Sequencing read quality control (needs Java).", "page": "https://www.bioinformatics.babraham.ac.uk/projects/fastqc/", "windows": "yes"},
    {"id": "samtools", "exe": "samtools", "title": "samtools", "why": "BAM/CRAM manipulation.", "page": "https://www.htslib.org/download/", "windows": "no"},
    {"id": "bwa", "exe": "bwa", "title": "BWA", "why": "Read alignment.", "page": "https://github.com/lh3/bwa", "windows": "no"},
    {"id": "bedtools", "exe": "bedtools", "title": "bedtools", "why": "Genomic interval arithmetic.", "page": "https://bedtools.readthedocs.io/", "windows": "no"},
    {"id": "homer", "exe": "findMotifsGenome.pl", "title": "HOMER", "why": "Motif discovery.", "page": "http://homer.ucsd.edu/homer/", "windows": "no"},
]

_lock = threading.Lock()
_jobs: dict[str, dict[str, Any]] = {}


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def installed_version(pip_name: str) -> str:
    try:
        return importlib.metadata.version(pip_name)
    except importlib.metadata.PackageNotFoundError:
        pass
    if PACKAGES_DIR.is_dir():
        want = _norm(pip_name)
        for dist in importlib.metadata.distributions(path=[str(PACKAGES_DIR)]):
            name = dist.metadata.get("Name") or ""
            if _norm(name) == want:
                return dist.version or "installed"
    return ""


def _read() -> dict[str, Any]:
    try:
        return json.loads(STORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def folders() -> list[str]:
    """The folders the person mounted (programs inside are on the PATH of the agent's shell), only those that still exist."""
    return [f for f in (_read().get("folders") or []) if Path(f).is_dir()]


def tool_folders() -> list[str]:
    """The folders put in front of the PATH of the agent's shell: the app's own tool folder and the mounted ones."""
    return ([str(BIN)] if BIN.is_dir() else []) + folders()


def mount_folder(path: str, add: bool = True) -> list[str]:
    p = Path(str(path or "").strip().strip('"'))
    if add:
        if not p.is_absolute() or not p.is_dir():
            raise ValueError("Give the full path of a folder that exists, for example D:\\bio-tools.")
        if not any(f.is_file() for f in p.iterdir()):
            raise ValueError("The folder is empty: put the programs in it first.")
    data = _read()
    cur = [f for f in (data.get("folders") or []) if _norm(f) != _norm(str(p))]
    if add:
        cur.append(str(p))
    data["folders"] = cur
    STORE.parent.mkdir(parents=True, exist_ok=True)
    STORE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return cur


def _which(exe: str) -> str:
    path = ";".join(tool_folders() + [os.environ.get("PATH", "")])
    return shutil.which(exe, path=path) or ""


def _pack_views() -> list[dict[str, Any]]:
    out = []
    for p in PACKS:
        installed_pkgs = [pkg for pkg in p["packages"] if installed_version(pkg)]
        missing_pkgs = [pkg for pkg in p["packages"] if pkg not in installed_pkgs]
        out.append({
            **p,
            "installed_packages": installed_pkgs,
            "missing_packages": missing_pkgs,
            "installed": len(missing_pkgs) == 0,
            "partial": len(installed_pkgs) > 0 and len(missing_pkgs) > 0,
        })
    return out


def listing() -> dict[str, Any]:
    py = []
    for e in PYTHON:
        v = installed_version(e["pip"])
        py.append({**e, "installed": bool(v), "version": v})
    cli = []
    for e in CLI:
        found = _which(e["exe"]) if e["windows"] == "yes" else ""
        cli.append({**e, "found": found})
    with _lock:
        jobs = {k: {"state": v["state"], "log": list(v["log"])} for k, v in _jobs.items()}
    return {
        "packs": _pack_views(),
        "mirrors": MIRRORS,
        "packages_dir": str(PACKAGES_DIR),
        "python": py,
        "unavailable": UNAVAILABLE,
        "cli": cli,
        "folders": folders(),
        "jobs": jobs,
        "bin_folder": str(BIN),
    }


def uv_path() -> str | None:
    """Locate Rust `uv` binary if installed via BIOMNI_UV_PATH, bundled tools folder, or PATH (10-30x faster than pip)."""
    env_override = os.environ.get("BIOMNI_UV_PATH", "").strip()
    if env_override and Path(env_override).is_file():
        return env_override
    exe = "uv.exe" if os.name == "nt" else "uv"
    for cand in (
        BIN / exe,
        ROOT / "tools" / exe,
        ROOT / "tools" / "uv" / exe,
        ROOT.parent / "tools" / exe,
        ROOT.parent / "tools" / "uv" / exe,
    ):
        if cand.is_file():
            return str(cand)
    return shutil.which("uv")


def _pip(args: list[str], timeout: int) -> tuple[int, str]:
    uv = uv_path()
    if uv and args and args[0] == "install":
        uv_args = [uv, "pip", "install", "--python", sys.executable]
        skip_next = False
        for a in args[1:]:
            if skip_next:
                skip_next = False
                continue
            if a in ("--no-input", "--disable-pip-version-check", "--no-warn-script-location"):
                continue
            if a == "--timeout":
                skip_next = True
                continue
            uv_args.append(a)
        try:
            r = subprocess.run(uv_args, capture_output=True, timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if r.returncode == 0:
                return 0, ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", errors="replace")
        except (OSError, subprocess.SubprocessError):
            pass
    r = subprocess.run([sys.executable, "-m", "pip", *args], capture_output=True, timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.returncode, ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", errors="replace")


def _names(ids: list[str]) -> list[str]:
    known = {e["id"]: e["pip"] for e in PYTHON}
    bad = [i for i in ids if i not in known]
    if bad:
        raise ValueError("Not in the list: " + ", ".join(bad))
    if not ids:
        raise ValueError("Tick at least one package.")
    return [known[i] for i in ids]


def _mirror_args(mirror: str) -> list[str]:
    entry = next((m for m in MIRRORS if m["id"] == (mirror or "official")), None)
    if entry and entry["url"]:
        return ["-i", entry["url"], "--timeout", "60"]
    return []


def _activate_packages_dir() -> None:
    if PACKAGES_DIR.is_dir():
        p = str(PACKAGES_DIR)
        if p not in sys.path:
            sys.path.insert(0, p)
        cur = os.environ.get("PYTHONPATH", "")
        if p not in cur.split(os.pathsep):
            os.environ["PYTHONPATH"] = f"{p}{os.pathsep}{cur}" if cur else p
        importlib.invalidate_caches()


def preview(ids: list[str], pip: Callable[[list[str], int], tuple[int, str]] | None = None, mirror: str = "official") -> dict[str, Any]:
    """What pip would install for these, without installing anything (`pip install --dry-run`): the packages with versions."""
    names = _names(ids)
    code, out = (pip or _pip)(["install", "--dry-run", "--no-input", "--disable-pip-version-check", *_mirror_args(mirror), *names], 240)
    would = re.search(r"Would install (.+)", out)
    return {"ok": code == 0, "would_install": would.group(1).split() if would else [], "output": out[-1500:] if code != 0 else ""}


def install(ids: list[str], confirmed: bool, pip: Callable[[list[str], int], tuple[int, str]] | None = None, wait: bool = False, mirror: str = "official") -> dict[str, Any]:
    """Install the chosen packages in the background. Raises ValueError with a readable reason when not confirmed or already running."""
    names = _names(ids)
    if not confirmed:
        raise ValueError("Confirm the install first.")
    with _lock:
        if _jobs.get("python", {}).get("state") == "running":
            raise ValueError("An install is already running.")
        _jobs["python"] = {"state": "running", "log": [f"$ pip install {' '.join(names)}"], "started": time.time()}

    def work() -> None:
        try:
            code, out = (pip or _pip)(["install", "--no-input", "--disable-pip-version-check", *_mirror_args(mirror), *names], 1800)
            with _lock:
                _jobs["python"]["log"].extend(line for line in out.splitlines()[-25:] if line.strip())
                _jobs["python"]["state"] = "done" if code == 0 else "failed"
                _jobs["python"]["log"].append("Done." if code == 0 else f"pip failed (exit code {code}); nothing else was changed.")
        except Exception as e:  # noqa: BLE001
            with _lock:
                _jobs["python"]["state"] = "failed"
                _jobs["python"]["log"].append(f"{type(e).__name__}: {str(e)[:200]}")

    t = threading.Thread(target=work, daemon=True, name="optional-pip")
    t.start()
    if wait:
        t.join(30)
    with _lock:
        j = _jobs["python"]
        return {"state": j["state"], "log": list(j["log"])}


def install_pack(pack_id: str, confirmed: bool, mirror: str = "official", pip: Callable[[list[str], int], tuple[int, str]] | None = None, wait: bool = False) -> dict[str, Any]:
    """Install a curated scientific extension pack into ui_data/packages (persisted across app upgrades)."""
    pack = next((p for p in PACKS if p["id"] == pack_id), None)
    if pack is None:
        raise ValueError(f"Unknown pack: {pack_id}")
    if not confirmed:
        raise ValueError("Confirm the install first.")
    missing = [pkg for pkg in pack["packages"] if not installed_version(pkg)]
    if not missing:
        return {"state": "done", "log": [f"Pack '{pack['title']}' is already installed."]}
    with _lock:
        if _jobs.get("python", {}).get("state") == "running":
            raise ValueError("An install is already running.")
        _jobs["python"] = {
            "state": "running",
            "log": [f"Installing pack '{pack['title']}' into {PACKAGES_DIR}", f"$ pip install {' '.join(missing)}"],
            "started": time.time(),
        }

    def work() -> None:
        try:
            PACKAGES_DIR.mkdir(parents=True, exist_ok=True)
            args = [
                "install",
                "--no-input",
                "--disable-pip-version-check",
                "--upgrade",
                "--target",
                str(PACKAGES_DIR),
                *_mirror_args(mirror),
                *missing,
            ]
            code, out = (pip or _pip)(args, 1800)
            if code == 0:
                _activate_packages_dir()
            with _lock:
                _jobs["python"]["log"].extend(line for line in out.splitlines()[-25:] if line.strip())
                _jobs["python"]["state"] = "done" if code == 0 else "failed"
                _jobs["python"]["log"].append(
                    "Done. Packages are saved in your data folder and stay installed across upgrades."
                    if code == 0
                    else f"pip failed (exit code {code}); nothing else was changed."
                )
        except Exception as e:  # noqa: BLE001
            with _lock:
                _jobs["python"]["state"] = "failed"
                _jobs["python"]["log"].append(f"{type(e).__name__}: {str(e)[:200]}")

    t = threading.Thread(target=work, daemon=True, name="optional-pack-pip")
    t.start()
    if wait:
        t.join(30)
    with _lock:
        j = _jobs["python"]
        return {"state": j["state"], "log": list(j["log"])}
