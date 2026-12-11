"""Institutional Literature Access (EZproxy & OpenURL resolver).

Stores user-configured university/institute proxy prefix and OpenURL resolver
locally under ``ui_data/institutional_access.json`` (never transmitted to third
parties) and resolves institutional access links for DOIs, PMIDs, and URLs.
"""

from __future__ import annotations

import json
import urllib.parse
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
STORE = ROOT / "ui_data" / "institutional_access.json"

DEFAULT: dict[str, str] = {
    "institution_name": "",
    "ezproxy_prefix": "",
    "openurl_base": "",
}


def _validate_http_url(url: str, field: str) -> str:
    s = str(url or "").strip()
    if not s:
        return ""
    parsed = urllib.parse.urlparse(s)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"{field} must be a valid http:// or https:// URL")
    return s[:400]


def load(*, path: Path | None = None) -> dict[str, str]:
    target = path if path is not None else STORE
    if not target.exists():
        return dict(DEFAULT)
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return dict(DEFAULT)
    except (OSError, ValueError):
        return dict(DEFAULT)
    return {
        "institution_name": str(raw.get("institution_name") or "").strip()[:160],
        "ezproxy_prefix": str(raw.get("ezproxy_prefix") or "").strip()[:400],
        "openurl_base": str(raw.get("openurl_base") or "").strip()[:400],
    }


def save(data: dict[str, Any], *, path: Path | None = None) -> dict[str, str]:
    cleaned = {
        "institution_name": str(data.get("institution_name") or "").strip()[:160],
        "ezproxy_prefix": _validate_http_url(str(data.get("ezproxy_prefix") or ""), "ezproxy_prefix"),
        "openurl_base": _validate_http_url(str(data.get("openurl_base") or ""), "openurl_base"),
    }
    target = path if path is not None else STORE
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(cleaned, ensure_ascii=False, indent=2), encoding="utf-8")
    return cleaned


def resolve_links(
    *,
    doi: str = "",
    pmid: str = "",
    url: str = "",
    path: Path | None = None,
) -> dict[str, Any]:
    """Build direct EZproxy and OpenURL links for a paper identifier or publisher URL."""
    cfg = load(path=path)
    doi_clean = re_clean_doi(doi)
    pmid_clean = "".join(ch for ch in str(pmid or "") if ch.isdigit())
    target_url = str(url or "").strip()
    if not target_url and doi_clean:
        target_url = f"https://doi.org/{doi_clean}"
    elif not target_url and pmid_clean:
        target_url = f"https://pubmed.ncbi.nlm.nih.gov/{pmid_clean}/"

    ezproxy_url = ""
    if cfg["ezproxy_prefix"] and target_url:
        prefix = cfg["ezproxy_prefix"]
        if "url=" in prefix.lower():
            ezproxy_url = f"{prefix}{urllib.parse.quote(target_url, safe='')}"
        else:
            ezproxy_url = f"{prefix.rstrip('/')}/{target_url}"

    openurl_link = ""
    if cfg["openurl_base"] and (doi_clean or pmid_clean):
        params: list[tuple[str, str]] = [("ctx_ver", "Z39.88-2004")]
        if doi_clean:
            params.append(("rft_id", f"info:doi/{doi_clean}"))
        if pmid_clean:
            params.append(("rft_id", f"info:pmid/{pmid_clean}"))
        sep = "&" if "?" in cfg["openurl_base"] else "?"
        openurl_link = f"{cfg['openurl_base']}{sep}{urllib.parse.urlencode(params)}"

    return {
        "configured": bool(cfg["ezproxy_prefix"] or cfg["openurl_base"]),
        "institution_name": cfg["institution_name"],
        "target_url": target_url,
        "ezproxy_url": ezproxy_url,
        "openurl_link": openurl_link,
    }


def re_clean_doi(doi: str) -> str:
    s = str(doi or "").strip()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:", "DOI:"):
        if s.lower().startswith(prefix.lower()):
            s = s[len(prefix) :].strip()
    return s
