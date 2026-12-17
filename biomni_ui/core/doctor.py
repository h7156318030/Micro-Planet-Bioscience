"""One report of what stops Biomni from working, and what to do about each problem.

Each check returns a row {id, label, status, detail, fix}. status is "ok", "warn" or "fail":
- fail: the app cannot answer a task (no model, agent failed to start, data folder not writable).
- warn: the app works but something is weaker (no DPAPI, a bio package missing, no R).
- ok: nothing to do.

The inputs are passed in rather than read from the server, so the checks can be tested without starting it.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any, Callable

OK, WARN, FAIL = "ok", "warn", "fail"
_RANK = {OK: 0, WARN: 1, FAIL: 2}


def _row(check_id: str, label: str, status: str, detail: str, fix: str = "", *, key: str | None = None,
         vars: dict[str, Any] | None = None, install: list[str] | None = None) -> dict[str, Any]:
    """One line of the report. `key` and `vars` let the page translate the detail; `install` lists pip names it can install."""
    return {"id": check_id, "label": label, "status": status, "detail": detail, "fix": fix,
            "key": key or detail, "vars": vars or {}, "install": install or []}


def check_model(setup_problem: str | None) -> dict[str, str]:
    if setup_problem:
        return _row("model", "Model", FAIL, setup_problem, "Open Settings, then Models, and add a model or log in to ChatGPT.")
    return _row("model", "Model", OK, "A model is ready to answer.")


def check_agent(agent_error: str | None, agent_ready: bool) -> dict[str, str]:
    if agent_error:
        return _row("agent", "Agent", FAIL, f"The agent failed to start: {agent_error}",
                    "Check the server window for the traceback, fix the cause, then restart Biomni.")
    if not agent_ready:
        return _row("agent", "Agent", WARN, "The agent is still starting up.", "Wait a minute and check again.")
    return _row("agent", "Agent", OK, "The agent is running.")


def check_storage(data_dir: Path) -> dict[str, str]:
    """Writes and removes a probe file. A folder that cannot be written breaks every save."""
    probe = data_dir / f".doctor-{uuid.uuid4().hex}.tmp"
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError as e:
        return _row("storage", "Data folder", FAIL, f"Cannot write to {data_dir}: {e.strerror or e}",
                    "Give your user write access to this folder, or move the data folder.")
    return _row("storage", "Data folder", OK, f"Writable: {data_dir}", key="Writable: {path}", vars={"path": str(data_dir)})


def check_secrets(dpapi_ok: bool) -> dict[str, str]:
    if dpapi_ok:
        return _row("secrets", "Key storage", OK, "API keys are encrypted with Windows DPAPI.")
    return _row("secrets", "Key storage", WARN,
                "Windows DPAPI is not available, so API keys are stored as plain text on this computer.",
                "Run Biomni on Windows with pywin32 installed to encrypt stored keys.")


def check_python_packages(have: list[str], missing: list[str]) -> dict[str, str]:
    if not missing:
        return _row("python", "Python packages", OK, f"All {len(have)} checked packages are installed.")
    return _row("python", "Python packages", WARN,
                f"Not installed: {', '.join(missing)}. Tools that need them will fall back or fail.",
                "Install the missing packages into the Biomni environment, for example: pip install <name>.")


def check_r(r: dict[str, Any] | None) -> dict[str, Any]:
    if r is None:
        return _row("r", "R", WARN, "The R check has not finished yet.", "Wait a minute and check again.")
    if not r.get("available"):
        return _row("r", "R", WARN, "Rscript is not installed, so R packages such as Seurat or DESeq2 are unavailable.",
                    "Install R if an analysis needs it. Python analyses are not affected.")
    if r.get("missing"):
        names = ", ".join(r["missing"])
        return _row("r", "R", WARN, f"R is installed; not installed: {names}.",
                    "Install the missing R packages if an analysis needs them.",
                    key="R is installed; not installed: {names}.", vars={"names": names})
    return _row("r", "R", OK, "R and the checked R packages are installed.")


def check_runtime() -> dict[str, Any]:
    """Which Python runs the notebooks and the tools: the one this program was started with."""
    import platform
    import sys

    version = platform.python_version()
    return _row("runtime", "Notebook runtime", OK, f"Python {version} at {sys.executable}",
                key="Python {version} at {path}", vars={"version": version, "path": sys.executable})


# The Python packages Biomni's tools import, by field. The first name is the import name; PIP_NAMES maps it to the package name.
PY_GROUPS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("python-sc", "Single-cell analysis", ("scanpy", "anndata", "muon", "squidpy", "decoupler", "celltypist", "harmonypy", "scvi")),
    ("python-stats", "Statistics and data", ("pandas", "numpy", "scipy", "statsmodels", "sklearn", "lifelines", "gseapy", "pydeseq2")),
    ("python-omics", "Sequences and genomics", ("Bio", "pysam")),
    ("python-chem", "Chemistry", ("rdkit",)),
)
# The packages for reading PDFs (the literature tools and the preview), shown under Local features.
PDF_PACKAGES: tuple[str, ...] = ("PyPDF2", "pymupdf")
PIP_NAMES = {"Bio": "biopython", "sklearn": "scikit-learn", "scvi": "scvi-tools"}


def pip_name(import_name: str) -> str:
    return PIP_NAMES.get(import_name, import_name)


def installable_names() -> set[str]:
    """The only package names the installer may install: the ones this report checks."""
    names = [n for _, _, group in PY_GROUPS for n in group] + list(PDF_PACKAGES)
    return {pip_name(n) for n in names}


def _group_row(check_id: str, label: str, names: tuple[str, ...], probe: Callable[..., tuple[list[str], list[str]]]) -> dict[str, Any]:
    have, missing = probe(tuple(names))
    if not missing:
        return _row(check_id, label, OK, f"All {len(names)} checked packages are installed.",
                    key="All {n} checked packages are installed.", vars={"n": len(names)})
    shown = ", ".join(missing)
    return _row(check_id, label, WARN, f"Not installed: {shown}. Tools that need them will fall back or fail.",
                "Use the install button below to add the missing packages.",
                key="Not installed: {names}. Tools that need them will fall back or fail.", vars={"names": shown},
                install=[pip_name(n) for n in missing])


# The literature services the tools call. Each is asked for one tiny answer; a server error or no answer counts as not reachable.
LITERATURE_SERVICES: tuple[tuple[str, str], ...] = (
    ("PubMed (NCBI)", "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/einfo.fcgi?retmode=json"),
    ("OpenAlex", "https://api.openalex.org/works?per-page=1"),
    ("Crossref", "https://api.crossref.org/works?rows=1"),
)


def probe_literature() -> list[tuple[str, bool]]:
    """Asks each literature service for a small answer, in parallel, with a short wait."""
    import concurrent.futures

    import requests

    def one(item: tuple[str, str]) -> tuple[str, bool]:
        name, url = item
        try:
            r = requests.get(url, timeout=4, headers={"User-Agent": "biomni-ui-diagnostics"})
            return name, r.status_code < 500
        except requests.RequestException:
            return name, False

    with concurrent.futures.ThreadPoolExecutor(max_workers=len(LITERATURE_SERVICES)) as pool:
        return list(pool.map(one, LITERATURE_SERVICES))


def check_literature(results: list[tuple[str, bool]]) -> dict[str, Any]:
    reachable = ", ".join(name for name, good in results if good)
    unreachable = ", ".join(name for name, good in results if not good)
    if not unreachable:
        return _row("literature", "Literature services", OK, f"Reachable: {reachable}.",
                    key="Reachable: {names}.", vars={"names": reachable})
    return _row("literature", "Literature services", WARN, f"Not reachable: {unreachable}.",
                "Check the internet connection and the proxy under Network settings.",
                key="Not reachable: {names}.", vars={"names": unreachable})


def run(
    *,
    setup_problem: str | None,
    agent_error: str | None,
    agent_ready: bool,
    data_dir: Path,
    dpapi_ok: bool,
    python_probe: Callable[..., tuple[list[str], list[str]]],
    r_probe: Callable[[], dict[str, Any] | None],
    literature_probe: Callable[[], list[tuple[str, bool]]] | None = None,
) -> dict[str, Any]:
    """All checks, plus the worst status. The probes are called here, so they can be slow; the caller decides when."""
    checks = [
        check_model(setup_problem),
        check_agent(agent_error, agent_ready),
        check_storage(data_dir),
        check_secrets(dpapi_ok),
        check_runtime(),
    ]
    checks += [_group_row(gid, label, names, python_probe) for gid, label, names in PY_GROUPS]
    checks.append(_group_row("pdf", "PDF reading", PDF_PACKAGES, python_probe))
    checks.append(check_r(r_probe()))
    if literature_probe is not None:
        checks.append(check_literature(literature_probe()))
    worst = max((c["status"] for c in checks), key=lambda s: _RANK[s], default=OK)
    return {"status": worst, "checks": checks}
