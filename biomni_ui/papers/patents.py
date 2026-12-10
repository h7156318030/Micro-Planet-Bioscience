"""Patent sources the agent can search with the user's own account: Lens.org (patents with their families, dates and applicants).

The token is the user's. It is stored in ui_data/patent_keys.json on this computer, is sent only to the Lens.org address, is never shown in full
(a short hint only), and is never written into an answer. A search needs the token and the switch for the Lens.org connector in Settings.
Lens.org changes its interface from time to time; a refused or changed response is reported as a message, never as a crash.
"""

from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parent.parent.parent
STORE = ROOT / "ui_data" / "patent_keys.json"
LENS_SEARCH = "https://api.lens.org/patent/search"
TIMEOUT = 25
UA = {"User-Agent": "biomni-desk-patents/0.1 (local research use)"}
_lock = threading.Lock()
_TOKEN = re.compile(r"^[A-Za-z0-9_\-.]{8,300}$")


def _load() -> dict[str, Any]:
    try:
        data = json.loads(STORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save(data: dict[str, Any]) -> None:
    STORE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STORE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STORE)


def mask(token: str) -> str:
    return "" if not token else (token[:3] + "…" + token[-3:]) if len(token) > 10 else "•••"


def token(name: str = "lens") -> str:
    return str(_load().get(f"{name}_token") or "")


def status() -> dict[str, Any]:
    tok = token("lens")
    return {"lens": {"set": bool(tok), "hint": mask(tok)}}


def set_token(name: str, value: str | None) -> dict[str, Any]:
    """Save a token, or remove it when the value is empty. The value is checked for its shape and never returned."""
    if name != "lens":
        raise ValueError("The patent source must be lens.")
    with _lock:
        data = _load()
        value = (value or "").strip()
        if not value:
            data.pop("lens_token", None)
        else:
            if not _TOKEN.match(value):
                raise ValueError("That does not look like a Lens.org token (letters, digits and . _ - only, 8 to 300 characters).")
            data["lens_token"] = value
        _save(data)
    return status()


_FIELDS = ["lens_id", "jurisdiction", "doc_number", "kind", "date_published", "biblio", "title", "applicant"]


def _title(rec: dict[str, Any]) -> str:
    if rec.get("title"):
        return str(rec["title"])
    titles = ((rec.get("biblio") or {}).get("invention_title")) or []
    for t in titles:
        if isinstance(t, dict) and t.get("text"):
            return str(t["text"])
    return ""


def _applicant(rec: dict[str, Any]) -> str:
    if rec.get("applicant"):
        return str(rec["applicant"])
    parties = ((rec.get("biblio") or {}).get("parties") or {}).get("applicants") or []
    names = [str(a.get("name") or (a.get("extracted_name") or {}).get("value", "") if isinstance(a.get("extracted_name"), dict) else a.get("name", ""))
             for a in parties if isinstance(a, dict)]
    return "; ".join(n for n in names if n)[:120]


def lens_search(query: str, max_results: int = 10) -> str:
    """The text answer of one Lens.org patent search. Never raises; never includes the token."""
    q = " ".join((query or "").split())[:300]
    if not q:
        return "Give search words for the patent search."
    tok = token("lens")
    if not tok:
        return "Lens.org needs your token: add it in Settings → Connections → Patent sources. Nothing was searched."
    body = {"query": {"query_string": {"query": q}}, "size": max(1, min(int(max_results), 20)), "include": _FIELDS}
    try:
        r = requests.post(LENS_SEARCH, data=json.dumps(body), headers={**UA, "Authorization": tok, "Content-Type": "application/json"}, timeout=TIMEOUT)
    except requests.RequestException as e:
        return f"Lens.org search failed: {type(e).__name__}."
    if r.status_code in (401, 403):
        return "Lens.org refused the token. Check it in Settings → Connections → Patent sources."
    if r.status_code == 429:
        return "Lens.org's limit for this token is reached. Try again later."
    if r.status_code >= 400:
        return f"Lens.org search failed: HTTP {r.status_code}."
    try:
        data = r.json()
    except ValueError:
        return "Lens.org answered with something that is not a list of patents."
    records = data.get("data") if isinstance(data, dict) else None
    if not isinstance(records, list):
        return "Lens.org answered without a patent list (its interface may have changed)."
    rows = []
    for rec in records[:max(1, min(int(max_results), 20))]:
        if not isinstance(rec, dict):
            continue
        number = f"{rec.get('jurisdiction', '')}{rec.get('doc_number', '')}{('-' + str(rec['kind'])) if rec.get('kind') else ''}"
        rows.append(f"{rec.get('lens_id', '')} | {number or '—'} | {str(rec.get('date_published', ''))[:10] or '—'} | "
                    f"{_title(rec)[:110] or '(no title)'} | {_applicant(rec) or '—'}")
    total = data.get("total", len(rows))
    if not rows:
        return f"Lens.org found no patent for “{q}”."
    return f"Lens.org patents for “{q}” ({total} in all; the first {len(rows)}):\n" + "\n".join(rows)
