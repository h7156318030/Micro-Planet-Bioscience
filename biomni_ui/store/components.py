"""The components the app downloads or deploys on request, in one list: what each is for, whether it is on this computer, where it is, how big, and how to put it on another computer.

The app is small on purpose; the large parts are downloaded when the researcher asks (the offline speech recognition model, the film narration voice and its runtime, the data lake
datasets, R packages). Someone on a computer without access to the model hosts, or setting up several computers, needs to (1) see what exists and where it sits, (2) install it from the
network when there is one, and (3) carry it: `export_component` writes one component as a zip with a small manifest, `import_component` puts such a zip in place on another computer.
Nothing that holds a login (the browser profile) or a secret is ever listed for export.
"""

from __future__ import annotations

import json
import os
import shutil
import time
import zipfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
MANIFEST = "component.json"
FORMAT = 1


def _tree_size(path: Path) -> int:
    total = 0
    try:
        for dirpath, _dirs, files in os.walk(path):
            for f in files:
                try:
                    total += (Path(dirpath) / f).stat().st_size
                except OSError:
                    continue
    except OSError:
        return 0
    return total


def _entries() -> list[dict[str, Any]]:
    """Each component with how it is found and moved. `dir` is None for what has no folder of its own to carry."""
    from biomni_ui.film import component as film
    from biomni_ui.voice import engines

    out: list[dict[str, Any]] = []
    speech = engines.status()
    out.append({"id": "speech-recognition", "title": "Offline speech recognition (SenseVoice)", "kind": "voice",
                "purpose": "Hears you on this computer with no key and no network: voice chat, voice messages, WeChat voice messages.",
                "dir": engines.pack_dir(), "installed": bool(speech.get("installed")), "size_mb": int(speech.get("size_mb") or 0), "install": "/api/voice/packs/install", "remove": "/api/voice/packs/remove",
                "needs": "the Python packages sherpa-onnx (and pilk for WeChat voice messages), which the install adds; the model files are what this component carries",
                "movable": True})
    fc = film.status()
    out.append({"id": "film", "title": "Research film maker: narration voice and runtime", "kind": "voice",
                "purpose": "Makes the narrated explainer and replay films: the Kokoro narration voice model, and the Node packages the film package needs.",
                "dir": film.DIR, "installed": bool(fc.get("installed")), "size_mb": round(int(fc.get("download_bytes") or 0) / 1_048_576) or 165, "install": "/api/film-component/install", "remove": "/api/film-component", "remove_method": "DELETE",
                "needs": f"Node.js {fc.get('node_needed', '22.13')} or newer on the other computer",
                "movable": True})
    out.append({"id": "system-voices", "title": "Windows voices", "kind": "voice", "purpose": "Reads replies aloud with the voices Windows already has: nothing to download.",
                "dir": None, "installed": True, "size_mb": 0, "install": "", "remove": "", "needs": "", "movable": False})
    try:
        from biomni.config import default_config

        lake = Path(default_config.path).resolve() / "biomni_data" / "data_lake"  # relative to the folder the app runs in, as the agent reads it
    except Exception:  # noqa: BLE001
        lake = ROOT.parent / "data" / "biomni_data" / "data_lake"
    out.append({"id": "data-lake", "title": "Data lake datasets", "kind": "data", "purpose": "The datasets the analysis tools use. Each one is downloaded the first time something needs it.",
                "dir": lake, "installed": lake.is_dir() and any(lake.iterdir()), "size_mb": 0, "install": "", "remove": "", "needs": "", "movable": True})
    out.append({"id": "r-library", "title": "R packages", "kind": "software", "purpose": "The R packages the agent installs for Bioconductor, Seurat and survival analysis.",
                "dir": ROOT / "ui_data" / "r_library", "installed": (ROOT / "ui_data" / "r_library").is_dir(), "size_mb": 0, "install": "", "remove": "", "needs": "the same R version on the other computer", "movable": True})
    out.append({"id": "browser-profile", "title": "Browser profile of the agent", "kind": "private", "purpose": "The sign-ins of the browser the agent works in. Private: never exported.",
                "dir": ROOT / "ui_data" / "browser_profile", "installed": (ROOT / "ui_data" / "browser_profile").is_dir(), "size_mb": 0, "install": "", "remove": "", "needs": "", "movable": False})
    return out


def listing() -> list[dict[str, Any]]:
    """The components for the settings page: where each is, how big it is now, whether it is installed, and what can be done with it."""
    rows = []
    for e in _entries():
        d: Path | None = e["dir"]
        size = _tree_size(d) if d is not None and d.is_dir() else 0
        rows.append({"id": e["id"], "title": e["title"], "kind": e["kind"], "purpose": e["purpose"], "path": str(d) if d is not None else "", "installed": bool(e["installed"]),
                     "size_bytes": size, "download_mb": e["size_mb"], "can_install": bool(e["install"]), "can_remove": bool(e["remove"]), "can_move": bool(e["movable"] and d is not None),
                     "needs": e["needs"], "install_url": e["install"], "remove_url": e["remove"], "remove_method": e.get("remove_method", "POST")})
    return rows


def _entry(cid: str) -> dict[str, Any]:
    found = next((e for e in _entries() if e["id"] == cid), None)
    if found is None:
        raise KeyError(cid)
    return found


def export_component(cid: str, folder: str) -> Path:
    """Write the component as `<folder>/biomni-component-<id>.zip` (its files with a manifest). Raises ValueError with a readable reason."""
    e = _entry(cid)
    d: Path | None = e["dir"]
    if not e["movable"] or d is None:
        raise ValueError("This component has nothing to carry to another computer.")
    if not d.is_dir() or not any(d.iterdir()):
        raise ValueError("This component is not installed on this computer, so there is nothing to export. Install it first.")
    target = Path(str(folder or "").strip().strip('"'))
    if not target.is_absolute():
        raise ValueError("Give the full path of a folder, for example D:\\exports.")
    target.mkdir(parents=True, exist_ok=True)
    out = target / f"biomni-component-{cid}.zip"
    files = [f for f in d.rglob("*") if f.is_file() and not f.name.endswith(".part")]
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        z.writestr(MANIFEST, json.dumps({"format": FORMAT, "id": cid, "title": e["title"], "created": time.strftime("%Y-%m-%d %H:%M:%S"), "files": len(files), "needs": e["needs"]}, ensure_ascii=False))
        for f in files:
            z.write(f, f.relative_to(d).as_posix())
    return out


def import_component(cid: str, zip_path: str) -> dict[str, Any]:
    """Put a component exported from another computer in place. The zip must name this component in its manifest; nothing is written outside the component's folder."""
    e = _entry(cid)
    d: Path | None = e["dir"]
    if not e["movable"] or d is None:
        raise ValueError("This component cannot be imported.")
    src = Path(str(zip_path or "").strip().strip('"'))
    if not src.is_file():
        raise ValueError("No such file. Give the full path of the zip that was exported from the other computer.")
    try:
        z = zipfile.ZipFile(src)
    except zipfile.BadZipFile as ex:
        raise ValueError("This is not a zip file.") from ex
    with z:
        try:
            manifest = json.loads(z.read(MANIFEST).decode("utf-8"))
        except (KeyError, ValueError) as ex:
            raise ValueError("This zip has no component manifest: it was not made by the export here.") from ex
        if manifest.get("id") != cid:
            raise ValueError(f"This zip holds “{manifest.get('id')}”, not “{cid}”.")
        d.mkdir(parents=True, exist_ok=True)
        base = d.resolve()
        count = 0
        for info in z.infolist():
            if info.filename == MANIFEST or info.is_dir():
                continue
            dest = (d / info.filename).resolve()
            if base != dest and base not in dest.parents:
                raise ValueError("The zip holds a path outside the component's folder; it was not imported.")
            dest.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as s, open(dest, "wb") as t:
                shutil.copyfileobj(s, t)
            count += 1
    return {"imported": count, "path": str(d), "size_bytes": _tree_size(d)}
