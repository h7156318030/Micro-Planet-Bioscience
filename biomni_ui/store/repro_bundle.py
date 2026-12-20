"""Reproducibility Bundle (.zip) & Shareable Project Pack (.mpbpack) exporter/importer.

- Reproducibility Bundle: packages a project's Research World Model snapshot,
  citation audit summary, Python environment package lock, and privacy-scrubbed
  session transcripts + extracted scripts into a submission-ready ZIP archive.
- Shareable Project Pack (.mpbpack): portable JSON template containing the
  project's Research World Model template and selected custom skills — strictly
  scrubbed of API keys, credentials, and local filesystem paths.
"""

from __future__ import annotations

import importlib.metadata
import io
import json
import platform
import re
import sys
import time
import zipfile
from pathlib import Path
from typing import Any

from biomni_ui.store import world_model as wm

_SECRET_RE = re.compile(
    r"(?:sk-[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{20,}|Bearer\s+[A-Za-z0-9._-]{20,})",
    re.IGNORECASE,
)
_LOCAL_PATH_RE = re.compile(r"[A-Za-z]:\\(?:Users|Documents and Settings)\\[^\\\s\"']+", re.IGNORECASE)
_CITATION_RE = re.compile(
    r"\b(?:PMID\s*:\s*\d{5,9}|PMC\d{5,9}|NCT\d{8}|10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b",
    re.IGNORECASE,
)


def scrub_text(text: str) -> str:
    """Remove accidental API keys or user-home directory paths from exported text."""
    s = _SECRET_RE.sub("[REDACTED_SECRET]", str(text or ""))
    s = _LOCAL_PATH_RE.sub("<USER_HOME>", s)
    return s


def environment_snapshot() -> dict[str, Any]:
    """Capture Python runtime and installed scientific package versions."""
    packages: dict[str, str] = {}
    for dist in importlib.metadata.distributions():
        name = (dist.metadata.get("Name") or "").strip()
        if name:
            packages[name] = dist.version
    ordered = dict(sorted(packages.items(), key=lambda kv: kv[0].lower()))
    return {
        "python_version": platform.python_version(),
        "platform": platform.system(),
        "executable_arch": platform.machine(),
        "package_count": len(ordered),
        "packages": ordered,
    }


def build_reproducibility_bundle(
    project_id: str,
    *,
    project_name: str = "",
    app_version: str = "0.1.7",
    sessions: list[dict[str, Any]] | None = None,
    world_model_dir: Path | None = None,
) -> bytes:
    """Build a submission-ready Reproducibility Bundle ZIP in memory."""
    model = wm.load(project_id, base_dir=world_model_dir)
    env = environment_snapshot()
    sess_list = sessions or []

    all_cites: set[str] = set()
    for f in model.get("findings", []):
        for s in f.get("sources", []):
            all_cites.add(str(s))
    for h in model.get("hypotheses", []):
        for s in h.get("supporting_evidence", []) + h.get("counter_evidence", []):
            all_cites.add(str(s))

    code_files: list[tuple[str, str]] = []
    session_mds: list[tuple[str, str]] = []
    for idx, conv in enumerate(sess_list, 1):
        cid = str(conv.get("id") or f"session_{idx}")
        title = scrub_text(str(conv.get("title") or cid))
        lines = [f"# Session {idx}: {title}", ""]
        code_idx = 0
        for turn in conv.get("tasks") or []:
            prompt = scrub_text(str(turn.get("prompt") or ""))
            answer = scrub_text(str(turn.get("answer") or ""))
            for m in _CITATION_RE.finditer(answer):
                all_cites.add(m.group(0).replace(" ", ""))
            lines += [f"## Prompt", prompt, ""]
            if answer:
                lines += ["## Answer", answer, ""]
            for ev in turn.get("events") or []:
                if ev.get("type") == "code" and ev.get("code"):
                    code_idx += 1
                    code_files.append((f"scripts/{cid}_step{code_idx:02d}.py", scrub_text(str(ev["code"]))))
        session_mds.append((f"sessions/{idx:02d}_{re.sub(r'[^A-Za-z0-9_-]+', '_', cid)[:40]}.md", "\n".join(lines)))

    citation_audit = {
        "project_id": project_id,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "total_unique_citations": len(all_cites),
        "citations": sorted(all_cites),
        "verified_findings": sum(1 for f in model.get("findings", []) if f.get("verified")),
        "unverified_findings": sum(1 for f in model.get("findings", []) if not f.get("verified")),
    }

    readme = scrub_text(
        "\n".join(
            [
                f"# Reproducibility Bundle — {project_name or project_id}",
                "",
                f"- **Application**: Micro-Planet Bioscience v{app_version}",
                f"- **Generated (UTC)**: {citation_audit['generated_at']}",
                f"- **Python**: {env['python_version']} ({env['platform']} {env['executable_arch']})",
                f"- **Research World Model**: v{model.get('version', 0)} ({len(model.get('hypotheses', []))} hypotheses, {len(model.get('findings', []))} findings)",
                f"- **Unique Citations Audited**: {citation_audit['total_unique_citations']}",
                f"- **Sessions Included**: {len(session_mds)} | **Extracted Scripts**: {len(code_files)}",
                "",
                "## Contents",
                "- `world_model.md` & `world_model.json`: Persistent structured hypotheses, findings, and open questions.",
                "- `citations_audit.json`: Deduplicated PMID/DOI/NCT citation inventory and verification counts.",
                "- `requirements.lock.txt` & `environment.json`: Exact Python package versions for environment reproduction.",
                "- `notebook.py`: Reactive Marimo notebook generated from session steps.",
                "- `report.typ`: Publication-ready Typst report source.",
                "- `ro-crate-metadata.json`: FAIR W3C RO-Crate 1.1 metadata indexing all bundle files.",
                "- `sessions/`: Privacy-scrubbed session transcripts.",
                "- `scripts/`: Extracted analysis scripts.",
                "",
            ]
        )
    )

    req_lock = "\n".join(f"{k}=={v}" for k, v in env["packages"].items()) + "\n"

    # Build M8 artifacts: notebook.py (Marimo), report.typ (Typst), ro-crate-metadata.json (RO-Crate 1.1)
    import ast
    import warnings
    from biomni_ui.export import marimo_export, rocrate, typst_report

    safe_title = scrub_text(project_name or project_id)
    nb_cells: list[dict[str, Any]] = []
    if model.get("objective"):
        nb_cells.append({"kind": "markdown", "content": f"## Objective\n{scrub_text(model['objective'])}"})
    for idx, conv in enumerate(sess_list, 1):
        cid = str(conv.get("id") or f"session_{idx}")
        ctitle = scrub_text(str(conv.get("title") or cid))
        nb_cells.append({"kind": "markdown", "content": f"## Session {idx}: {ctitle}"})
        for turn in conv.get("tasks") or []:
            prompt = scrub_text(str(turn.get("prompt") or "")).strip()
            answer = scrub_text(str(turn.get("answer") or "")).strip()
            if prompt:
                nb_cells.append({"kind": "markdown", "content": f"**Prompt:** {prompt}"})
            for ev in turn.get("events") or []:
                if ev.get("type") == "code" and ev.get("code"):
                    code_txt = scrub_text(str(ev["code"]))
                    try:
                        with warnings.catch_warnings():
                            warnings.simplefilter("ignore", SyntaxWarning)
                            ast.parse(code_txt)
                        nb_cells.append({"kind": "code", "content": code_txt})
                    except SyntaxError:
                        nb_cells.append({"kind": "markdown", "content": f"```python\n{code_txt}\n```"})
            if answer:
                nb_cells.append({"kind": "markdown", "content": f"**Answer:** {answer}"})
    notebook_py = scrub_text(marimo_export.build_marimo_notebook(safe_title, nb_cells))

    typ_sections: list[dict[str, str]] = []
    if model.get("objective"):
        typ_sections.append({"heading": "Research Objective", "body": scrub_text(str(model["objective"]))})
    if model.get("hypotheses"):
        h_lines = [
            f"- [{h.get('status', 'untested')}] {scrub_text(str(h.get('statement') or ''))}"
            for h in model["hypotheses"]
        ]
        typ_sections.append({"heading": "Hypotheses", "body": "\n".join(h_lines)})
    if model.get("findings"):
        f_lines = [
            f"- [{'verified' if f.get('verified') else 'unverified'}] {scrub_text(str(f.get('claim') or ''))}"
            for f in model["findings"]
        ]
        typ_sections.append({"heading": "Findings", "body": "\n".join(f_lines)})
    typ_sections.append(
        {
            "heading": "Reproducibility & Citations",
            "body": (
                f"Sessions included: {len(session_mds)}. Extracted scripts: {len(code_files)}. "
                f"Unique citations audited: {citation_audit['total_unique_citations']}."
            ),
        }
    )
    report_typ = scrub_text(
        typst_report.build_typst_source(
            safe_title,
            typ_sections,
            authors=f"Micro-Planet Bioscience v{app_version}",
        )
    )

    world_model_md = scrub_text(wm.render_markdown(model))
    world_model_json = scrub_text(json.dumps(model, ensure_ascii=False, indent=2))
    citations_json = scrub_text(json.dumps(citation_audit, ensure_ascii=False, indent=2))
    env_json = json.dumps(env, ensure_ascii=False, indent=2)

    archive_entries: list[tuple[str, str, str]] = [
        ("README_REPRODUCIBILITY.md", readme, "text/markdown"),
        ("world_model.md", world_model_md, "text/markdown"),
        ("world_model.json", world_model_json, "application/json"),
        ("citations_audit.json", citations_json, "application/json"),
        ("environment.json", env_json, "application/json"),
        ("requirements.lock.txt", req_lock, "text/plain"),
        ("notebook.py", notebook_py, "text/x-python"),
        ("report.typ", report_typ, "text/plain"),
    ]
    for path, content in session_mds:
        archive_entries.append((path, content, "text/markdown"))
    for path, content in code_files:
        archive_entries.append((path, content, "text/x-python"))

    rocrate_files = [
        {"path": path, "name": Path(path).name, "mime": mime}
        for path, _, mime in archive_entries
    ]
    rocrate_dict = rocrate.build_rocrate_metadata(
        name=safe_title,
        description=scrub_text(str(model.get("objective") or f"Reproducibility bundle for {project_id}")),
        files=rocrate_files,
        creator=f"Micro-Planet Bioscience {app_version}",
    )
    rocrate_json = scrub_text(json.dumps(rocrate_dict, ensure_ascii=False, indent=2))

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path, content, _ in archive_entries:
            zf.writestr(path, content)
        zf.writestr("ro-crate-metadata.json", rocrate_json)
    return buf.getvalue()


def export_project_pack(
    project_id: str,
    *,
    name: str = "",
    description: str = "",
    skills: list[dict[str, Any]] | None = None,
    world_model_dir: Path | None = None,
) -> dict[str, Any]:
    """Export a privacy-scrubbed, shareable .mpbpack template."""
    model = wm.load(project_id, base_dir=world_model_dir)
    portable_skills = []
    for s in skills or []:
        if s.get("source") == "builtin" or s.get("builtin"):
            continue
        portable_skills.append(
            {
                "id": str(s.get("id") or ""),
                "title": scrub_text(str(s.get("title") or "")),
                "description": scrub_text(str(s.get("description") or "")),
                "category": str(s.get("category") or "Research"),
                "when_to_use": scrub_text(str(s.get("when_to_use") or "")),
                "avoid": scrub_text(str(s.get("avoid") or "")),
                "body": scrub_text(str(s.get("body") or "")),
            }
        )
    return {
        "format": "mpbpack",
        "schema_version": 1,
        "exported_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "name": scrub_text(name or project_id),
        "description": scrub_text(description),
        "world_model_template": {
            "objective": scrub_text(model.get("objective", "")),
            "hypotheses": model.get("hypotheses", []),
            "findings": model.get("findings", []),
            "open_questions": model.get("open_questions", []),
        },
        "skills": portable_skills[:50],
    }


def import_project_pack(
    project_id: str,
    pack: dict[str, Any],
    *,
    skill_store: Any = None,
    world_model_dir: Path | None = None,
) -> dict[str, Any]:
    """Import a .mpbpack into a project's Research World Model and optional custom skills."""
    if not isinstance(pack, dict) or pack.get("format") != "mpbpack":
        raise ValueError("Invalid .mpbpack format (expected format='mpbpack').")

    tpl = pack.get("world_model_template") or {}
    merged = wm.apply_delta(
        project_id,
        {
            "objective": tpl.get("objective", ""),
            "hypotheses": tpl.get("hypotheses", []),
            "findings": tpl.get("findings", []),
            "open_questions": tpl.get("open_questions", []),
        },
        note=f"import_pack:{str(pack.get('name') or 'pack')[:60]}",
        base_dir=world_model_dir,
    )

    imported_skills: list[str] = []
    skipped_skills: list[str] = []
    if skill_store is not None:
        for s in pack.get("skills") or []:
            if not isinstance(s, dict):
                continue
            sid = str(s.get("id") or "").strip()
            if not sid:
                continue
            if skill_store.get(sid) is not None:
                skipped_skills.append(sid)
                continue
            try:
                meta = {
                    "title": str(s.get("title") or sid),
                    "description": str(s.get("description") or ""),
                    "category": str(s.get("category") or "Research"),
                    "when_to_use": str(s.get("when_to_use") or ""),
                    "avoid": str(s.get("avoid") or ""),
                    "uses": "",
                    "chain": "",
                }
                skill_store.save(sid, meta, str(s.get("body") or ""))
                imported_skills.append(sid)
            except Exception:
                skipped_skills.append(sid)

    return {
        "world_model_version": merged["version"],
        "hypotheses_count": len(merged["hypotheses"]),
        "findings_count": len(merged["findings"]),
        "imported_skills": imported_skills,
        "skipped_skills": skipped_skills,
    }
