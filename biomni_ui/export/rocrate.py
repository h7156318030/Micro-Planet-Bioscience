"""W3C RO-Crate 1.1 metadata builder & MCP Apps ui:// sandbox policy (M8)."""

from __future__ import annotations

import datetime
from typing import Any


def build_rocrate_metadata(
    *,
    name: str,
    description: str = "",
    files: list[dict[str, str]] | None = None,
    license_url: str = "https://creativecommons.org/licenses/by/4.0/",
    creator: str = "Micro-Planet Bioscience 0.2.1",
) -> dict[str, Any]:
    """Emit a FAIR-compliant RO-Crate 1.1 JSON-LD `ro-crate-metadata.json` dict."""
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    parts = [{"@id": f.get("path", "")} for f in (files or []) if f.get("path")]
    graph: list[dict[str, Any]] = [
        {
            "@id": "ro-crate-metadata.json",
            "@type": "CreativeWork",
            "conformsTo": {"@id": "https://w3id.org/ro/crate/1.1"},
            "about": {"@id": "./"},
        },
        {
            "@id": "./",
            "@type": "Dataset",
            "name": name,
            "description": description,
            "datePublished": now,
            "license": {"@id": license_url},
            "creator": {"@type": "Organization", "name": creator},
            "hasPart": parts,
        },
    ]
    for f in files or []:
        p = f.get("path")
        if not p:
            continue
        graph.append({
            "@id": p,
            "@type": "File",
            "name": f.get("name") or p,
            "encodingFormat": f.get("mime") or "application/octet-stream",
        })
    return {"@context": "https://w3id.org/ro/crate/1.1/context", "@graph": graph}


def mcp_app_sandbox_policy(uri: str) -> dict[str, Any]:
    """Safe sandboxed iframe policy for MCP Apps `ui://` resources (blocks XSS escalation)."""
    if not (uri or "").startswith("ui://"):
        raise ValueError("MCP App resource URI must start with ui://")
    return {
        "uri": uri,
        "sandbox": "allow-scripts",
        "csp": "default-src 'none'; img-src data: blob:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'none'; frame-ancestors 'self'",
        "allow_top_navigation": False,
        "allow_forms": False,
    }


def a2a_agent_card(base_url: str = "http://127.0.0.1:8765") -> dict[str, Any]:
    """Standard A2A Agent Card (`/.well-known/agent.json`)."""
    return {
        "name": "Micro-Planet Bioscience",
        "description": "Local bilingual biomedical research agent with 38 cached connectors, literature screening, provenance DAG, BFTS hypothesis trees, and Bio-Model Hub.",
        "url": base_url.rstrip("/"),
        "version": "0.2.1",
        "protocolVersion": "0.2",
        "capabilities": {
            "streaming": True,
            "pushNotifications": False,
            "stateTransitionHistory": True,
        },
        "skills": [
            {"id": "literature_screening", "name": "Literature Search & Jev Screening"},
            {"id": "bio_connectors", "name": "38 Cached Biomedical Database Connectors"},
            {"id": "hypothesis_bfts", "name": "Best-First Hypothesis Tree Exploration"},
            {"id": "figure_critic", "name": "Publication Figure Quality Audit"},
            {"id": "fair_export", "name": "Marimo, Typst, MolViewSpec & RO-Crate Export"},
        ],
    }
