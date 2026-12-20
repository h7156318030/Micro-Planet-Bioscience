"""Modular Export v2 routes (M8): Typst compile/export, MCP ui:// policy, and SSRF-hardened structure proxy."""

from __future__ import annotations

import base64
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

from fastapi import APIRouter, Body, HTTPException, Query, Response

router = APIRouter(tags=["export_v2"])

ALLOWED_STRUCTURE_HOSTS = frozenset({"files.rcsb.org", "alphafold.ebi.ac.uk"})
MAX_PROXY_BYTES = 32 * 1024 * 1024


def _markdown_to_sections(md: str) -> list[dict[str, str]]:
    sections: list[dict[str, str]] = []
    heading = "Report"
    buf: list[str] = []
    for raw in (md or "").splitlines():
        s = raw.strip()
        if s.startswith("#"):
            text = s.lstrip("#").strip()
            if buf:
                sections.append({"heading": heading, "body": "\n".join(buf).strip()})
                buf = []
            if text:
                heading = text
        else:
            buf.append(raw)
    if buf or not sections:
        sections.append({"heading": heading, "body": "\n".join(buf).strip()})
    return sections


def validate_structure_url(url: str) -> str:
    """Strictly validate remote structure URL against the HTTPS PDB/AlphaFold allowlist."""
    raw = (url or "").strip()
    if not raw or any(ord(ch) < 32 or ch.isspace() for ch in raw):
        raise ValueError("Invalid structure URL")
    parsed = urlparse(raw)
    if parsed.scheme != "https":
        raise ValueError("Only https:// structure URLs are allowed")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("Credentials in structure URL are not allowed")
    try:
        port = parsed.port
    except ValueError as e:
        raise ValueError("Invalid port in structure URL") from e
    if port not in (None, 443):
        raise ValueError("Only default HTTPS port 443 is allowed")
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_STRUCTURE_HOSTS:
        raise ValueError(f"Host {host or '<empty>'} is not in the structure proxy allowlist")
    if not parsed.path or parsed.path == "/":
        raise ValueError("Structure URL path is required")
    return raw


@router.post("/api/export/typst")
def api_export_typst(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from biomni_ui.export import typst_report

    title = str(body.get("title") or "Research Report")
    authors = str(body.get("authors") or "Micro-Planet Bioscience")
    raw_sections = body.get("sections")
    if isinstance(raw_sections, list) and raw_sections:
        sections = [
            {"heading": str(s.get("heading") or "Section"), "body": str(s.get("body") or "")}
            for s in raw_sections
            if isinstance(s, dict)
        ]
    else:
        sections = _markdown_to_sections(str(body.get("markdown") or body.get("content") or ""))

    typ_source = typst_report.build_typst_source(title, sections, authors=authors)
    out: dict[str, Any] = {"filename": "report.typ", "content": typ_source}

    if body.get("compile_pdf"):
        with tempfile.TemporaryDirectory() as tmp:
            res = typst_report.compile_typst_or_fallback(typ_source, Path(tmp) / "report.pdf")
            out["ok"] = bool(res.get("ok"))
            out["engine"] = res.get("engine")
            pdf_path = res.get("pdf_path")
            if pdf_path and Path(pdf_path).is_file():
                out["pdf_base64"] = base64.b64encode(Path(pdf_path).read_bytes()).decode("ascii")
                out["pdf_filename"] = "report.pdf"
            elif res.get("error"):
                out["error"] = res["error"]
    return out


@router.get("/api/export/mcp-ui-policy")
def api_export_mcp_ui_policy(uri: str = Query("")) -> dict[str, Any]:
    from biomni_ui.export import rocrate

    try:
        return rocrate.mcp_app_sandbox_policy(uri)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.get("/api/export/structure-proxy")
def api_export_structure_proxy(url: str = Query("")) -> Response:
    try:
        current_url = validate_structure_url(url)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    import httpx
    from biomni_ui.core import http_cache

    try:
        with httpx.Client(follow_redirects=False, timeout=20.0) as no_redir_client:
            for _hop in range(3):
                resp = http_cache.pooled_get(current_url, client=no_redir_client)
                try:
                    if resp.status_code in (301, 302, 303, 307, 308):
                        loc = resp.headers.get("location") if hasattr(resp, "headers") else None
                        if not loc:
                            raise HTTPException(status_code=400, detail="Redirect without Location header")
                        next_url = urljoin(current_url, str(loc))
                        try:
                            current_url = validate_structure_url(next_url)
                        except ValueError as e:
                            raise HTTPException(status_code=400, detail=f"Disallowed redirect target: {e}") from e
                        continue

                    resp_url = getattr(resp, "url", None)
                    if resp_url:
                        try:
                            validate_structure_url(str(resp_url))
                        except ValueError as e:
                            raise HTTPException(status_code=400, detail=f"Disallowed response URL: {e}") from e

                    if resp.status_code >= 400:
                        status = 502 if resp.status_code >= 500 else resp.status_code
                        raise HTTPException(status_code=status, detail=f"Upstream returned HTTP {resp.status_code}")

                    content = resp.content
                    if len(content) > MAX_PROXY_BYTES:
                        raise HTTPException(status_code=413, detail="Structure payload exceeds maximum allowed size")

                    ctype = "text/plain; charset=utf-8"
                    if hasattr(resp, "headers") and resp.headers:
                        ctype = resp.headers.get("content-type", ctype)
                    return Response(content=content, media_type=ctype, status_code=200)
                finally:
                    if hasattr(resp, "close"):
                        resp.close()
        raise HTTPException(status_code=400, detail="Too many redirects")
    except HTTPException:
        raise
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"Failed to fetch structure: {e}") from e
