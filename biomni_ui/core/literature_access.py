"""Literature access: the contact email and an optional NCBI key. They are stored encrypted (secrets_store), shown without the key,
and used only in the requests to the literature services (PubMed through NCBI, OpenAlex, Crossref) that accept them."""

from __future__ import annotations

from typing import Any

from biomni_ui.core import secrets_store

NAME = "literature"


def _load() -> dict[str, str]:
    data = secrets_store.load_json(NAME) or {}
    return {k: v for k, v in data.items() if isinstance(v, str)}


def public_state() -> dict[str, Any]:
    """What the settings page may show: the email, and whether the NCBI key is saved (never the key itself)."""
    d = _load()
    return {"contact_email": d.get("contact_email", ""), "ncbi_key_saved": bool(d.get("ncbi_api_key"))}


def update(contact_email: str | None, ncbi_api_key: str | None) -> dict[str, Any]:
    """Changes the values that are given (None keeps a value; an empty string clears it)."""
    d = _load()
    if contact_email is not None:
        d["contact_email"] = contact_email.strip()
    if ncbi_api_key is not None:
        d["ncbi_api_key"] = ncbi_api_key.strip()
    d = {k: v for k, v in d.items() if v}
    if d:
        secrets_store.save_json(NAME, d)
    else:
        secrets_store.delete(NAME)
    return public_state()


def ncbi_params() -> dict[str, str]:
    """The api_key parameter for NCBI E-utilities, when a key is saved (it allows more requests per second)."""
    key = _load().get("ncbi_api_key")
    return {"api_key": key} if key else {}


def mailto_param() -> dict[str, str]:
    """The mailto parameter that OpenAlex and Crossref use to identify a client (their polite pool)."""
    email = _load().get("contact_email")
    return {"mailto": email} if email else {}
