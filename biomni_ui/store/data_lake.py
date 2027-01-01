"""Optional Biomni Data Lake manager: stratified pack download, incremental update, and local directory mounting.

The installer stays lean by default; large Biomni datasets are never bundled. Users can either:
1. Mount an existing local `data_lake` directory (e.g. from Biomni-Lite), or
2. Download stratified packs on demand from the official Biomni release bucket:
   - `starter` (~16 MB): gene_info.parquet, omim.parquet, hp.obo
   - `core` (~276 MB, recommended): starter + DisGeNET, Virus-Host PPI, MSigDB/MouseMine, GWAS Catalog, miRDB
   - `depmap` (~1.3 GB): DepMap CRISPR & expression tables
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "ui_data" / "data_lake_config.json"
DEFAULT_DIR = ROOT / "ui_data" / "data_lake"
S3_BASE = "https://biomni-release.s3.amazonaws.com/data_lake"

STARTER_FILES: list[str] = [
    "gene_info.parquet",
    "omim.parquet",
    "hp.obo",
]

CORE_FILES: list[str] = [
    *STARTER_FILES,
    "DisGeNET.parquet",
    "Virus-Host_PPI_P-HIPSTER_2020.parquet",
    "msigdb_human_h_hallmark_geneset.parquet",
    "msigdb_human_c2_curated_geneset.parquet",
    "msigdb_human_c3_regulatory_target_geneset.parquet",
    "msigdb_human_c3_subset_transcription_factor_targets_from_GTRD.parquet",
    "msigdb_human_c5_ontology_geneset.parquet",
    "mousemine_m5_ontology_geneset.parquet",
    "gwas_catalog.pkl",
    "miRDB_v6.0_results.parquet",
]

DEPMAP_FILES: list[str] = [
    "DepMap_Model.csv",
    "DepMap_CRISPRGeneEffect.csv",
    "DepMap_CRISPRGeneDependency.csv",
    "DepMap_OmicsExpressionProteinCodingGenesTPMLogp1.csv",
]

def _full_files() -> list[str]:
    try:
        from biomni.env_desc import data_lake_dict

        return sorted(str(k) for k in data_lake_dict.keys())
    except Exception:
        return list(dict.fromkeys([*CORE_FILES, *DEPMAP_FILES]))


FULL_FILES: list[str] = _full_files()

PACKS: dict[str, dict[str, Any]] = {
    "starter": {"id": "starter", "label": "Starter pack", "est_mb": 16, "files": STARTER_FILES},
    "core": {"id": "core", "label": "Core pack (recommended)", "est_mb": 276, "files": CORE_FILES},
    "depmap": {"id": "depmap", "label": "DepMap 筛选包", "est_mb": 1310, "files": DEPMAP_FILES},
    "full": {"id": "full", "label": f"完整官方包（全部 {len(FULL_FILES)} 文件）", "est_mb": 11200, "files": FULL_FILES},
}

_LOCK = threading.Lock()
_JOB: dict[str, Any] = {
    "running": False,
    "pack": "",
    "target_dir": "",
    "current_file": "",
    "done_files": 0,
    "total_files": 0,
    "skipped_files": 0,
    "downloaded_bytes": 0,
    "error": "",
    "finished_at": "",
}


def _read_config() -> dict[str, Any]:
    if not CONFIG_PATH.is_file():
        return {}
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_config(cfg: dict[str, Any]) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, CONFIG_PATH)


def detect_existing_dir() -> Path | None:
    """Return the first existing local data_lake directory following priority order, or None."""
    candidates: list[Path] = []
    cfg_dir = str(_read_config().get("dir") or "").strip()
    if cfg_dir:
        candidates.append(Path(cfg_dir))
    env_dir = os.environ.get("BIOMNI_DATA_LAKE_DIR", "").strip()
    if env_dir:
        candidates.append(Path(env_dir))
    data_root = (os.environ.get("BIOMNI_DATA_PATH") or os.environ.get("BIOMNI_PATH") or "").strip()
    if not data_root:
        try:
            for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
                key, sep, value = line.partition("=")
                if sep and key.strip() in ("BIOMNI_DATA_PATH", "BIOMNI_PATH"):
                    data_root = value.strip().strip('"').strip("'")
                    break
        except OSError:
            pass
    if data_root:
        candidates.append(Path(data_root) / "biomni_data" / "data_lake")
    candidates.extend([
        DEFAULT_DIR,
        Path(r"F:\Biomni-Lite\data\biomni_data\data_lake"),
        ROOT.parent / "Biomni-Lite" / "data" / "biomni_data" / "data_lake",
        ROOT / "data" / "biomni_data" / "data_lake",
        Path.home() / "biomni_data" / "data_lake",
    ])
    for p in candidates:
        try:
            if p.is_dir() and any(p.iterdir()):
                return p
        except OSError:
            continue
    return None


def get_dir(*, create: bool = False) -> Path:
    """Return the active/configured Data Lake directory (falls back to ui_data/data_lake)."""
    cfg_dir = str(_read_config().get("dir") or "").strip()
    if cfg_dir:
        p = Path(cfg_dir)
    else:
        found = detect_existing_dir()
        p = found if found is not None else DEFAULT_DIR
    if create:
        p.mkdir(parents=True, exist_ok=True)
    return p


def _notify_sdk() -> None:
    try:
        from biomni_ui.tools import mpb_sdk

        if hasattr(mpb_sdk, "refresh_data_lake_cache"):
            mpb_sdk.refresh_data_lake_cache()
    except Exception:
        pass


def set_dir(path: str) -> Path:
    """Persist a custom Data Lake directory override (or clear override when empty) and refresh SDK caches."""
    raw = str(path or "").strip().strip('"')
    cfg = _read_config()
    if raw:
        p = Path(raw)
        if not p.is_absolute():
            raise ValueError("Please provide an absolute directory path.")
        cfg["dir"] = str(p)
        _write_config(cfg)
    else:
        cfg.pop("dir", None)
        _write_config(cfg)
    _notify_sdk()
    return get_dir()


def _tree_size(path: Path) -> tuple[int, int]:
    if not path.is_dir():
        return 0, 0
    total = 0
    count = 0
    try:
        for entry in path.iterdir():
            if entry.is_file() and not entry.name.endswith(".part"):
                count += 1
                try:
                    total += entry.stat().st_size
                except OSError:
                    pass
    except OSError:
        return 0, 0
    return count, total


def status() -> dict[str, Any]:
    """Return current Data Lake folder stats, pack completion counts, and active download job."""
    d = get_dir()
    file_count, size_bytes = _tree_size(d)
    existing = set()
    if d.is_dir():
        try:
            existing = {p.name for p in d.iterdir() if p.is_file() and not p.name.endswith(".part") and p.stat().st_size > 0}
        except OSError:
            existing = set()
    packs_out = []
    for pid, meta in PACKS.items():
        flist = list(meta["files"])
        installed = sum(1 for fn in flist if fn in existing)
        packs_out.append({
            "id": pid,
            "label": meta["label"],
            "est_mb": meta["est_mb"],
            "files": flist,
            "installed_count": installed,
            "total_count": len(flist),
            "ready": installed == len(flist),
        })
    with _LOCK:
        job_copy = dict(_JOB)
    return {
        "dir": str(d),
        "custom_dir": str(_read_config().get("dir") or ""),
        "exists": d.is_dir(),
        "file_count": file_count,
        "size_bytes": size_bytes,
        "s3_base": S3_BASE,
        "packs": packs_out,
        "job": job_copy,
    }


def _download_worker(file_list: list[str], dest_dir: Path, force: bool, pack_id: str) -> None:
    downloaded_bytes = 0
    done = 0
    skipped = 0
    err_msg = ""
    try:
        dest_dir.mkdir(parents=True, exist_ok=True)
        timeout = httpx.Timeout(connect=15.0, read=60.0, write=30.0, pool=15.0)
        with httpx.Client(follow_redirects=True, timeout=timeout, trust_env=True) as client:
            for fn in file_list:
                safe_name = Path(fn).name
                if safe_name != fn or not safe_name:
                    continue
                target = dest_dir / safe_name
                with _LOCK:
                    _JOB["current_file"] = safe_name
                if not force and target.is_file() and target.stat().st_size > 0:
                    skipped += 1
                    done += 1
                    with _LOCK:
                        _JOB["done_files"] = done
                        _JOB["skipped_files"] = skipped
                    continue
                url = f"{S3_BASE}/{urllib.parse.quote(safe_name)}"
                part = dest_dir / f"{safe_name}.part"
                try:
                    with client.stream("GET", url) as resp:
                        resp.raise_for_status()
                        with part.open("wb") as fh:
                            for chunk in resp.iter_bytes(chunk_size=128 * 1024):
                                if chunk:
                                    fh.write(chunk)
                                    downloaded_bytes += len(chunk)
                                    with _LOCK:
                                        _JOB["downloaded_bytes"] = downloaded_bytes
                    os.replace(part, target)
                    done += 1
                    with _LOCK:
                        _JOB["done_files"] = done
                except Exception as exc:  # noqa: BLE001
                    try:
                        part.unlink(missing_ok=True)
                    except OSError:
                        pass
                    err_msg = f"{safe_name}: {exc}"
                    break
        _notify_sdk()
    finally:
        with _LOCK:
            _JOB["running"] = False
            _JOB["current_file"] = ""
            _JOB["error"] = err_msg
            _JOB["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            _JOB["pack"] = pack_id


def start_download(
    pack: str = "core",
    *,
    force: bool = False,
    target_dir: str = "",
    files: list[str] | None = None,
    block: bool = False,
) -> dict[str, Any]:
    """Start downloading a stratified Data Lake pack (or explicit file subset) in the background."""
    pack_id = str(pack or "core").strip().lower()
    if files is not None:
        file_list = [Path(f).name for f in files if str(f).strip()]
    elif pack_id in PACKS:
        file_list = list(PACKS[pack_id]["files"])
    else:
        raise ValueError(f"Unknown data lake pack: {pack_id}. Expected one of {sorted(PACKS)}")
    if not file_list:
        raise ValueError("No files selected for download.")
    dest = Path(target_dir.strip().strip('"')) if target_dir.strip() else get_dir(create=True)
    with _LOCK:
        if _JOB["running"]:
            raise RuntimeError("A Data Lake download is already running.")
        _JOB.update({
            "running": True,
            "pack": pack_id,
            "target_dir": str(dest),
            "current_file": file_list[0],
            "done_files": 0,
            "total_files": len(file_list),
            "skipped_files": 0,
            "downloaded_bytes": 0,
            "error": "",
            "finished_at": "",
        })
    if block:
        _download_worker(file_list, dest, bool(force), pack_id)
        return status()
    t = threading.Thread(
        target=_download_worker,
        args=(file_list, dest, bool(force), pack_id),
        name="data-lake-download",
        daemon=True,
    )
    t.start()
    return status()
