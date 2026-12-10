"""2D pictures of the molecules in a SMILES file (2026-11-13, the second part of the native renderers). A .smi or .smiles file holds
one molecule per line: the SMILES, then an optional name. RDKit (already in the environment) draws each molecule as SVG; the page asks
for them in blocks, so a long file is not drawn all at once.

A line that RDKit cannot parse is kept and reported, not dropped: the reader sees which entry is wrong.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

MAX_LINES = 20000  # molecules read from one file
MAX_BYTES = 8 * 1024 * 1024
SIZE = (260, 200)  # pixels of each drawing
SUFFIXES = (".smi", ".smiles")


def read_entries(path: Path) -> list[tuple[str, str]]:
    """The (SMILES, name) pairs of a file. Blank lines, '#' comments and a 'SMILES Name' header are skipped."""
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("This file is too large to draw here (more than 8 MB).")
    entries: list[tuple[str, str]] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        parts = text.split(None, 1)
        if not entries and parts[0].upper() == "SMILES":
            continue  # the header row of a SMILES table
        entries.append((parts[0], parts[1].strip() if len(parts) > 1 else ""))
        if len(entries) >= MAX_LINES:
            break
    return entries


def depict(smiles: str, size: tuple[int, int] = SIZE) -> tuple[str | None, str | None]:
    """The SVG of one molecule, or (None, reason) when it cannot be drawn."""
    try:
        from rdkit import Chem
        from rdkit.Chem.Draw import rdMolDraw2D
    except ImportError:
        return None, "RDKit is not installed, so this molecule cannot be drawn."
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return None, "This SMILES could not be parsed."
    drawer = rdMolDraw2D.MolDraw2DSVG(size[0], size[1])
    drawer.DrawMolecule(mol)
    drawer.FinishDrawing()
    return drawer.GetDrawingText(), None


def page(path: Path, offset: int = 0, limit: int = 24) -> dict[str, Any]:
    """One block of molecules: `items` from `offset`, the total count, and where the next block starts (None at the end)."""
    entries = read_entries(path)
    items = []
    for smiles, name in entries[offset: offset + limit]:
        svg, reason = depict(smiles)
        items.append({"smiles": smiles, "name": name, "svg": svg, "error": reason})
    nxt = offset + limit if offset + limit < len(entries) else None
    return {"total": len(entries), "items": items, "next": nxt}
