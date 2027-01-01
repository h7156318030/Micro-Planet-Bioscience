"""Which of the listed software and datasets are really on this computer, and how a missing one can be put there.

The list of software and data the agent was told about, and the page showed, is the one of the original Biomni release: it was written for a prepared Linux machine and was never checked
here. A package on it that is not installed looked the same as one that is. This measures every entry (Python packages in the interpreter the Python tool runs, R packages with the app's R
library, command-line programs on the PATH, files of the data lake) and offers for each missing one only what can really be done:

- "pip":      a Python package with prebuilt files for this computer. It is looked up first (nothing installed); one that would change the version of something already installed is not
              installed from here, so the app's own environment cannot be broken by a click.
- "r":        an R package, into the app's own R library.
- "download": a data file from the Biomni release.
- "link":     a command-line program: the official download page, and whether it exists for Windows.
- "":         nothing that works on this computer.

Nothing is installed unless the researcher asks for it on the page.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
R_LIBRARY = ROOT / "ui_data" / "r_library"
S3 = "https://biomni-release.s3.amazonaws.com/data_lake/"
TTL = 600  # seconds a measurement is used before it is taken again

_IMPORT_NAME = {"pytdc": "tdc", "PyMassSpec": "pyms", "python-libsbml": "libsbml", "viennarna": "RNA", "opencv-python": "cv2", "scikit-learn": "sklearn", "scikit-bio": "skbio",
                "scikit-image": "skimage", "umap-learn": "umap", "faiss-cpu": "faiss", "biom-format": "biom", "harmony-pytorch": "harmony", "googlesearch-python": "googlesearch",
                "biopython": "Bio", "PyLabRobot": "pylabrobot", "cellxgene-census": "cellxgene_census", "cryosparc-tools": "cryosparc", "python-docx": "docx"}
# a command-line program: the names it is started by, its official download page, and where it runs ("windows", "linux", or "check": see the page)
_CLI: dict[str, tuple[tuple[str, ...], str, str]] = {
    "samtools": (("samtools",), "https://www.htslib.org/download/", "linux"),
    "bowtie2": (("bowtie2",), "https://github.com/BenLangmead/bowtie2/releases", "check"),
    "bwa": (("bwa",), "https://github.com/lh3/bwa", "linux"),
    "bedtools": (("bedtools",), "https://github.com/arq5x/bedtools2/releases", "linux"),
    "macs2": (("macs2", "macs3"), "https://github.com/macs3-project/MACS", "linux"),
    "fastqc": (("fastqc",), "https://www.bioinformatics.babraham.ac.uk/projects/fastqc/", "windows"),
    "trimmomatic": (("trimmomatic",), "https://github.com/usadellab/Trimmomatic", "windows"),
    "mafft": (("mafft",), "https://mafft.cbrc.jp/alignment/software/windows.html", "windows"),
    "Homer": (("homer2", "findMotifs.pl"), "http://homer.ucsd.edu/homer/", "linux"),
    "FastTree": (("FastTree", "fasttree"), "https://morgannprice.github.io/fasttree/", "windows"),
    "muscle": (("muscle",), "https://github.com/rcedgar/muscle/releases", "windows"),
    "plink": (("plink",), "https://www.cog-genomics.org/plink/", "windows"),
    "plink2": (("plink2",), "https://www.cog-genomics.org/plink/2.0/", "windows"),
    "gcta64": (("gcta64", "gcta"), "https://yanglab.westlake.edu.cn/software/gcta/", "windows"),
    "iqtree2": (("iqtree2", "iqtree"), "https://iqtree.github.io/", "windows"),
    "diamond": (("diamond",), "https://github.com/bbuchfink/diamond/releases", "windows"),
    "vina": (("vina",), "https://github.com/ccsb-scripps/AutoDock-Vina/releases", "windows"),
    "ADFR": (("adfr", "prepare_receptor"), "https://ccsb.scripps.edu/adfr/downloads/", "check"),
    "autosite": (("autosite",), "https://ccsb.scripps.edu/adfr/downloads/", "check"),
    "plannotate": (("plannotate",), "https://github.com/mmcguffi/pLannotate", "linux"),
}
# Python packages on the list that publish no prebuilt files for Windows (looked up 2026-11-26): the page says so instead of offering a click that fails
_NO_WINDOWS = frozenset(("pysam", "pybedtools", "mageck", "cyvcf2", "fanc", "pyBigWig", "pytdc"))

_lock = threading.Lock()
_probe_lock = threading.Lock()
_cache: dict[str, Any] = {"at": 0.0, "rows": None}
_job: dict[str, Any] = {"name": "", "running": False, "ok": None, "log": []}


def _norm(name: str) -> str:
    return name.lower().replace("_", "-").replace(".", "-")


def _lists() -> tuple[dict[str, str], dict[str, str]]:
    """(software name -> description, data file -> description): the lists the agent and the page work from."""
    from biomni.env_desc import data_lake_dict, library_content_dict

    return dict(library_content_dict), dict(data_lake_dict)


def kind_of(name: str, description: str) -> str:
    if "[R Package]" in description:
        return "r"
    return "cli" if name in _CLI else "python"


def data_folder() -> Path:
    """The data lake the agent reads: unified with biomni_ui.store.data_lake first, then BIOMNI_DATA_PATH/.env/default."""
    try:
        from biomni_ui.store import data_lake

        found = data_lake.detect_existing_dir()
        if found is not None:
            return found.resolve()
        configured = str(data_lake._read_config().get("dir") or "").strip()
        if configured:
            return Path(configured).resolve()
    except Exception:  # noqa: BLE001
        pass
    chosen = os.environ.get("BIOMNI_DATA_PATH") or os.environ.get("BIOMNI_PATH") or ""
    if not chosen:
        try:
            for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
                key, sep, value = line.partition("=")
                if sep and key.strip() in ("BIOMNI_DATA_PATH", "BIOMNI_PATH"):
                    chosen = value.strip().strip('"').strip("'")
        except OSError:
            pass
    if not chosen:
        try:
            from biomni.config import default_config

            chosen = default_config.path
        except Exception:  # noqa: BLE001
            chosen = str(ROOT.parent / "data")
    return Path(chosen).resolve() / "biomni_data" / "data_lake"


def _python() -> str:
    from biomni_ui.core import interpreters

    return interpreters.selected_python()


def _python_have(names: list[str]) -> set[str]:
    """The names that are installed in the interpreter of the Python tool, without importing them."""
    code = ("import sys, json, importlib.util, importlib.metadata as md\n"
            "ask = json.loads(sys.stdin.read())\n"
            "norm = lambda s: s.lower().replace('_', '-').replace('.', '-')\n"
            "have = {norm(d.metadata['Name'] or '') for d in md.distributions()}\n"
            "def found(mod):\n"
            "    try:\n"
            "        return importlib.util.find_spec(mod) is not None\n"
            "    except Exception:\n"
            "        return False\n"
            "print(json.dumps([n for n, mod in ask if norm(n) in have or found(mod)]))\n")
    ask = [[n, _IMPORT_NAME.get(n, n.replace("-", "_"))] for n in names]
    out = subprocess.run([_python(), "-X", "utf8", "-c", code], input=json.dumps(ask), capture_output=True, text=True, encoding="utf-8", timeout=120)
    return set(json.loads(out.stdout.strip().splitlines()[-1]))


def _versions() -> dict[str, str]:
    """The packages installed in the interpreter of the Python tool, with their versions."""
    code = "import json, importlib.metadata as md; print(json.dumps({(d.metadata['Name'] or '').lower().replace('_', '-').replace('.', '-'): d.version for d in md.distributions()}))"
    out = subprocess.run([_python(), "-X", "utf8", "-c", code], capture_output=True, text=True, encoding="utf-8", timeout=120)
    return json.loads(out.stdout.strip().splitlines()[-1])


def _r_have(names: list[str]) -> set[str] | None:
    """The R packages that load, or None when R is not there."""
    from biomni_ui.tools import pykernel

    rscript = pykernel.locate_rscript()
    if not rscript:
        return None
    env = {**os.environ}
    if R_LIBRARY.is_dir():
        env["R_LIBS"] = str(R_LIBRARY) + (os.pathsep + env["R_LIBS"] if env.get("R_LIBS") else "")
    quoted = ", ".join(f'"{n}"' for n in names if re.fullmatch(r"[A-Za-z0-9.]+", n))
    code = f"p <- c({quoted}); cat(p[vapply(p, requireNamespace, logical(1), quietly = TRUE)], sep = '\\n')"
    out = subprocess.run([rscript, "--vanilla", "-e", code], capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=180)
    return {line.strip() for line in out.stdout.splitlines() if line.strip()}


def measure() -> list[dict[str, Any]]:
    """Every listed software and data file: installed or not, and what can be done about a missing one."""
    software, data = _lists()
    kinds = {n: kind_of(n, d) for n, d in software.items()}
    py = [n for n, k in kinds.items() if k != "r"]
    have_py = _python_have(py)
    r_names = [n for n, k in kinds.items() if k == "r"]
    have_r = _r_have(r_names)
    rows: list[dict[str, Any]] = []
    for name, description in software.items():
        kind = kinds[name]
        row: dict[str, Any] = {"name": name, "kind": kind, "installed": False, "method": "", "url": "", "platform": ""}
        if kind == "cli":
            starts, url, platform = _CLI[name]
            row["installed"] = any(shutil.which(s) for s in starts) or name in have_py
            if not row["installed"]:
                row.update(method="link", url=url, platform=platform)
        elif kind == "r":
            row["installed"] = name in (have_r or set())
            if not row["installed"] and have_r is not None:
                row["method"] = "r"
        else:
            row["installed"] = name in have_py
            if not row["installed"]:
                if os.name == "nt" and name in _NO_WINDOWS:
                    row["platform"] = "linux"
                else:
                    row["method"] = "pip"
        rows.append(row)
    folder = data_folder()
    for name in data:
        there = (folder / name).exists()
        rows.append({"name": name, "kind": "data", "installed": there, "method": "" if there else "download", "url": "" if there else S3 + name, "platform": ""})
    return rows


def rows(refresh: bool = False) -> list[dict[str, Any]]:
    """The measurement, taken again when it is old or asked for. Slow the first time (it starts Python and R)."""
    with _probe_lock:
        if refresh or _cache["rows"] is None or time.time() - _cache["at"] > TTL:
            found = measure()
            _cache.update(rows=found, at=time.time())
        return list(_cache["rows"])


def cached() -> list[dict[str, Any]] | None:
    """The last measurement, or None before there is one. Never measures."""
    return list(_cache["rows"]) if _cache["rows"] is not None else None


def start() -> None:
    """Measure in the background, so the first question and the first page do not wait."""
    def work() -> None:
        try:
            rows()
        except Exception as e:  # noqa: BLE001 - without a measurement nothing is claimed either way
            print(f"software check skipped: {type(e).__name__}: {e}")

    threading.Thread(target=work, daemon=True, name="software-check").start()


def app_parts() -> list[str]:
    """The app's own add-ons, which live in their own places: a shell command does not see them."""
    out: list[str] = []
    try:
        from biomni_ui.papers import papers_qa

        if papers_qa.available():
            out.append("PaperQA2 (question answering over the full text of the saved papers): installed in its own environment and switched on; it is the ask_papers tool")
        elif papers_qa.installed():
            out.append("PaperQA2: installed in its own environment, but switched off or without a model endpoint (paper library settings)")
        else:
            out.append("PaperQA2: not installed")
    except Exception:  # noqa: BLE001
        pass
    try:
        there = importlib.util.find_spec("tooluniverse") is not None
        out.append(f"ToolUniverse (a large collection of database tools): {'installed' if there else 'not installed'}")
    except (ImportError, ValueError):
        pass
    return out


def facts() -> str:
    """For the task's instructions: what is installed and what is not, so the model neither plans on a missing program nor denies one that is there."""
    found = cached()
    if found is None:
        return ""
    labels = (("python", "Python"), ("r", "R"), ("cli", "command-line"), ("data", "data files"))
    missing = [f"{label}: " + ", ".join(r["name"] for r in found if r["kind"] == kind and not r["installed"])
               for kind, label in labels if any(r["kind"] == kind and not r["installed"] for r in found)]
    lines = ["## What is installed (checked on this computer)"]
    lines += [f"- {part}." for part in app_parts()]
    if missing:
        lines.append("- Listed by the specialist library but NOT installed here; do not plan on them or claim to have used them. " + "; ".join(missing) + ".")
        lines.append("- Everything else the library lists is installed. What can be done about a missing one differs: some install with a button, command-line programs come from their own "
                     "download page, some do not run on Windows. The researcher sees which in Resource center → Tools → Packages.")
    lines.append("- Asked what this app has or whether it has some tool, call app_inventory when it is offered. A shell check alone (pip show, which) does not see the app's add-ons.")
    return "\n".join(lines)


# ---- installing, only when the researcher asks ----------------------------------------------------------------------------------------

def _row(name: str) -> dict[str, Any]:
    found = next((r for r in rows() if r["name"] == name), None)
    if found is None:
        raise ValueError("That is not on the list of software and data.")
    if found["installed"]:
        raise ValueError(f"{name} is already installed.")
    if found["method"] not in ("pip", "r", "download"):
        raise ValueError(f"{name} cannot be installed from here.")
    return found


def preview(name: str, run: Any = None) -> dict[str, Any]:
    """What installing would do, without doing it: {ok, method, adds, changes, size_bytes, why}."""
    row = _row(name)
    out: dict[str, Any] = {"name": name, "method": row["method"], "ok": False, "adds": [], "changes": [], "size_bytes": 0, "why": ""}
    if row["method"] == "r":
        out.update(ok=True, adds=[f"{name} and the R packages it needs, into the app's R library"])
        return out
    if row["method"] == "download":
        import requests

        try:
            head = requests.head(row["url"], timeout=30, allow_redirects=True)
            head.raise_for_status()
            size = int(head.headers.get("content-length") or 0)
        except Exception as e:  # noqa: BLE001
            out["why"] = f"The data server could not be reached ({type(e).__name__})."
            return out
        free = shutil.disk_usage(data_folder().anchor or ".").free
        out.update(size_bytes=size, adds=[name], ok=size < free - 2_000_000_000)
        if not out["ok"]:
            out["why"] = "There is not enough free space on the disk."
        return out
    p = (run or subprocess.run)([_python(), "-m", "pip", "install", "--dry-run", "--only-binary=:all:", "--quiet", "--report", "-", name],
                                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240,
                                env={**os.environ, "PYTHONUTF8": "1"})  # a Chinese Windows console encoding made pip fail on package descriptions
    if p.returncode:
        errors = [line for line in p.stderr.splitlines() if line.startswith("ERROR")]
        out["why"] = "pip finds no prebuilt version that fits this computer and what is installed." + (f" ({errors[0][:200]})" if errors else "")
        return out
    report = json.loads(p.stdout)
    have = _versions()
    for item in report.get("install", []):
        pkg, version = item["metadata"]["name"], item["metadata"]["version"]
        if _norm(pkg) in have:
            out["changes"].append(f"{pkg} {have[_norm(pkg)]} → {version}")
        else:
            out["adds"].append(f"{pkg}=={version}")
    if out["changes"]:
        out["why"] = "Installing it would change packages the app already uses, so it is not installed from here."
    out["ok"] = bool(out["adds"]) and not out["changes"]
    return out


def status() -> dict[str, Any]:
    with _lock:
        return {**_job, "log": list(_job["log"][-60:])}


def _say(text: str) -> None:
    with _lock:
        _job["log"].append(text.rstrip()[:300])
        del _job["log"][:-300]


def _pip_install_cmd(packages: list[str], mirror: str = "official") -> list[str]:
    """Build a fast pip install command, using Rust `uv` when available and respecting PyPI mirror choice."""
    from biomni_ui.store import optional_packages

    mirror_url = ""
    for m in optional_packages.MIRRORS:
        if m["id"] == mirror:
            mirror_url = m["url"]
            break
    uv = optional_packages.uv_path() if hasattr(optional_packages, "uv_path") else None
    if uv:
        cmd = [uv, "pip", "install", "--python", _python(), "--prefer-binary"]
        if mirror_url:
            cmd += ["--index-url", mirror_url]
        return cmd + packages
    cmd = [_python(), "-m", "pip", "install", "--no-cache-dir", "--disable-pip-version-check", "--prefer-binary"]
    if mirror_url:
        cmd += ["-i", mirror_url]
    return cmd + packages


def install(name: str) -> dict[str, Any]:
    """Start installing one missing entry in the background (one at a time). It is looked up again first: only what the preview allows is done."""
    plan = preview(name)
    if not plan["ok"]:
        raise ValueError(plan["why"] or f"{name} cannot be installed.")
    with _lock:
        if _job["running"]:
            raise RuntimeError("An install is already running. Wait for it to finish.")
        _job.update(name=name, running=True, ok=None, log=[], batch=None)
    threading.Thread(target=_install, args=(_row(name), plan), daemon=True, name="install").start()
    return status()


def install_batch(names: list[str], mirror: str = "official") -> dict[str, Any]:
    """One-click single or multi-select batch install of missing Python/R/data entries with live queue progress."""
    cleaned = [n.strip() for n in dict.fromkeys(names or []) if isinstance(n, str) and n.strip()]
    if not cleaned:
        raise ValueError("Select at least one package or data file to install.")
    if len(cleaned) > 30:
        raise ValueError("Select at most 30 items per batch.")
    all_rows = {r["name"]: r for r in rows()}
    queue: list[dict[str, Any]] = []
    for n in cleaned:
        row = all_rows.get(n)
        if row is None:
            raise ValueError(f"{n} is not on the list of software and data.")
        if row.get("installed"):
            continue
        if row.get("method") not in ("pip", "r", "download"):
            raise ValueError(f"{n} cannot be installed automatically from here.")
        queue.append(row)
    if not queue:
        raise ValueError("All selected items are already installed.")
    label = queue[0]["name"] if len(queue) == 1 else f"{len(queue)} packages"
    batch_state = {
        "total": len(queue),
        "done": 0,
        "current": queue[0]["name"],
        "succeeded": [],
        "failed": [],
        "mirror": mirror or "official",
    }
    with _lock:
        if _job["running"]:
            raise RuntimeError("An install is already running. Wait for it to finish.")
        _job.update(name=label, running=True, ok=None, log=[], batch=batch_state)
    threading.Thread(target=_install_batch_worker, args=(queue, mirror or "official"), daemon=True, name="install-batch").start()
    return status()


def _install_batch_worker(queue: list[dict[str, Any]], mirror: str) -> None:
    succeeded: list[str] = []
    failed: list[dict[str, str]] = []
    total = len(queue)
    try:
        for idx, row in enumerate(queue, 1):
            nm = row["name"]
            with _lock:
                _job["name"] = nm if total == 1 else f"[{idx}/{total}] {nm}"
                if isinstance(_job.get("batch"), dict):
                    _job["batch"]["current"] = nm
            _say(f"=== [{idx}/{total}] Installing {nm} ({row['method']}) ===")
            item_ok = False
            err_msg = ""
            try:
                if row["method"] == "pip":
                    rc = _stream(_pip_install_cmd([nm], mirror=mirror))
                    item_ok = rc == 0
                    if not item_ok:
                        err_msg = f"pip exited with code {rc}"
                elif row["method"] == "r":
                    item_ok = _install_r(nm)
                    if not item_ok:
                        err_msg = "R package installation failed"
                else:
                    item_ok = _download(row["url"], data_folder() / nm)
                    if not item_ok:
                        err_msg = "Download failed"
            except Exception as e:  # noqa: BLE001
                err_msg = f"{type(e).__name__}: {e}"
                _say(err_msg)
            if item_ok:
                succeeded.append(nm)
            else:
                failed.append({"name": nm, "error": err_msg or "Install failed"})
            with _lock:
                if isinstance(_job.get("batch"), dict):
                    _job["batch"]["done"] = idx
                    _job["batch"]["succeeded"] = list(succeeded)
                    _job["batch"]["failed"] = list(failed)
    finally:
        try:
            rows(refresh=True)
        except Exception as e:  # noqa: BLE001
            _say(f"Refresh after install failed: {type(e).__name__}")
        with _lock:
            if isinstance(_job.get("batch"), dict):
                _job["batch"]["current"] = ""
            _job.update(running=False, ok=len(failed) == 0)


def _stream(command: list[str]) -> int:
    proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", env={**os.environ, "PYTHONUTF8": "1"})
    assert proc.stdout is not None
    for line in proc.stdout:
        _say(line)
    return proc.wait()


def _install(row: dict[str, Any], plan: dict[str, Any]) -> None:
    ok = False
    try:
        if row["method"] == "pip":
            ok = _stream([_python(), "-m", "pip", "install", "--only-binary=:all:", *plan["adds"]]) == 0  # exactly the versions that were shown
        elif row["method"] == "r":
            ok = _install_r(row["name"])
        else:
            ok = _download(row["url"], data_folder() / row["name"])
    except Exception as e:  # noqa: BLE001 - the page shows why
        _say(f"{type(e).__name__}: {e}")
    finally:
        try:
            rows(refresh=True)
        except Exception as e:  # noqa: BLE001
            _say(f"The check afterwards failed: {type(e).__name__}")
        with _lock:
            _job.update(running=False, ok=ok)


def _install_r(name: str) -> bool:
    from biomni_ui.tools import pykernel

    rscript = pykernel.locate_rscript()
    if not rscript or not re.fullmatch(r"[A-Za-z0-9.]+", name):
        return False
    R_LIBRARY.mkdir(parents=True, exist_ok=True)
    lib = R_LIBRARY.as_posix()
    code = (f'lib <- "{lib}"; .libPaths(c(lib, .libPaths())); options(repos = c(CRAN = "https://cloud.r-project.org"))\n'
            'if (!requireNamespace("BiocManager", quietly = TRUE)) install.packages("BiocManager", lib = lib)\n'
            f'BiocManager::install("{name}", lib = lib, update = FALSE, ask = FALSE)\n'
            f'if (!requireNamespace("{name}", quietly = TRUE)) quit(status = 1)\n')
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        script = Path(tmp) / "install.R"
        script.write_text(code, encoding="utf-8")
        return _stream([rscript, "--vanilla", str(script)]) == 0


def _download(url: str, target: Path) -> bool:
    import requests

    part = target.with_name(target.name + ".part")
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with requests.get(url, stream=True, timeout=60) as r:
            r.raise_for_status()
            total, got, shown = int(r.headers.get("content-length") or 0), 0, -1
            with open(part, "wb") as f:
                for chunk in r.iter_content(chunk_size=1 << 20):
                    f.write(chunk)
                    got += len(chunk)
                    percent = int(got * 100 / total) if total else 0
                    if percent // 5 != shown:
                        shown = percent // 5
                        _say(f"{percent}% ({got // 1_048_576} MB)")
        if total and got != total:
            _say("The download stopped early.")
            return False
        part.replace(target)
        return True
    finally:
        part.unlink(missing_ok=True)
