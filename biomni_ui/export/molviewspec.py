"""Declarative MolViewSpec (.mvsj) 3D molecular scene builder for Mol* (M8)."""

from __future__ import annotations

import json
from typing import Any


def build_mvsj_scene(
    *,
    pdb_id: str | None = None,
    structure_url: str | None = None,
    fmt: str = "mmcif",
    color: str = "#2a9d8f",
    highlight_residues: list[int] | None = None,
    label: str | None = None,
) -> dict[str, Any]:
    """Build a valid MolViewSpec v1 scene tree dict."""
    url = structure_url or (f"https://files.rcsb.org/download/{pdb_id.upper()}.cif" if pdb_id else "")
    if not url:
        raise ValueError("Either pdb_id or structure_url is required")
    children: list[dict[str, Any]] = [
        {"kind": "representation", "params": {"type": "cartoon"}, "children": [{"kind": "color", "params": {"color": color}}]}
    ]
    if highlight_residues:
        for res in highlight_residues[:20]:
            children.append({
                "kind": "component",
                "params": {"selector": {"label_seq_id": int(res)}},
                "children": [{
                    "kind": "representation",
                    "params": {"type": "ball_and_stick"},
                    "children": [{"kind": "color", "params": {"color": "#e76f51"}}],
                }],
            })
    tree = {
        "kind": "root",
        "children": [{
            "kind": "download",
            "params": {"url": url},
            "children": [{
                "kind": "parse",
                "params": {"format": fmt},
                "children": [{
                    "kind": "structure",
                    "params": {"type": "model"},
                    "children": children,
                }],
            }],
        }],
    }
    return {
        "metadata": {
            "version": "1",
            "title": label or f"MolViewSpec {pdb_id or 'structure'}",
            "generator": "Micro-Planet Bioscience 0.2.1",
        },
        "root": tree,
    }


def dumps_mvsj(**kwargs: Any) -> str:
    return json.dumps(build_mvsj_scene(**kwargs), indent=2, ensure_ascii=False)
