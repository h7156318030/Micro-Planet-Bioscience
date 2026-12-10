"""The spot-check of the PDF structure layer on real papers, scored against docs/PDF_STRUCTURE_ACCEPTANCE_2026-11-20.md.

    python -m biomni_ui.core.pdf_structure_eval <folder with the PDFs> <answers.json>

answers.json has one entry per PDF file name, written by hand from the paper (what a person sees):

    {"paper1.pdf": {
        "tables": [{"label": "Table 1", "cells": ["Group", "Treated", "120", "25.1"]}],     # cells to look for in that table
        "figures": ["Figure 1", "Figure 2"],
        "sections": ["Abstract", "Introduction", "Methods", "Results", "Discussion"],
        "order": ["first words of a left-column paragraph", "first words of a right-column paragraph"]     # two-column papers only
    }}

Scores (all papers together) against the acceptance lines: table recall >= 0.80, cell accuracy >= 0.90, caption correctness >= 0.90,
reading order right in every paper that gives `order`, heading recall >= 0.90. The exit code is 0 only when every line passes.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

LINES = {"table_recall": 0.80, "cell_accuracy": 0.90, "caption_correct": 0.90, "heading_recall": 0.90}


def score_paper(result: dict[str, Any], answer: dict[str, Any]) -> dict[str, Any]:
    """Counts for one paper: what was expected, what was found, what was right."""
    found_tables = {t["label"]: t for t in result["tables"] if t["label"]}
    expected_tables = answer.get("tables", [])
    tables_found = sum(1 for t in expected_tables if t["label"] in found_tables)
    cells_expected = cells_right = 0
    for t in expected_tables:
        got = found_tables.get(t["label"])
        have = {c for row in (got["rows"] if got else []) for c in row}
        cells_expected += len(t.get("cells", []))
        cells_right += sum(1 for c in t.get("cells", []) if c in have)
    expected_labels = {t["label"] for t in expected_tables} | set(answer.get("figures", []))
    detected = [t["label"] for t in result["tables"] if t["label"]] + [f["label"] for f in result["figures"]]
    captions_right = sum(1 for lbl in detected if lbl in expected_labels)
    titles = [s["title"].lower() for s in result["sections"]]
    expected_sections = answer.get("sections", [])
    sections_found = sum(1 for s in expected_sections if any(s.lower() in t for t in titles))
    order = answer.get("order")
    order_ok = None
    if order and len(order) == 2:
        text = result["text"]
        order_ok = order[0] in text and order[1] in text and text.index(order[0]) < text.index(order[1])
    return {"tables_expected": len(expected_tables), "tables_found": tables_found, "cells_expected": cells_expected, "cells_right": cells_right,
            "captions_detected": len(detected), "captions_right": captions_right, "sections_expected": len(expected_sections),
            "sections_found": sections_found, "order_ok": order_ok, "warnings": result.get("warnings", [])}


def total(rows: dict[str, dict[str, Any]]) -> dict[str, Any]:
    def ratio(a: str, b: str) -> float | None:
        top, bottom = sum(r[a] for r in rows.values()), sum(r[b] for r in rows.values())
        return round(top / bottom, 3) if bottom else None

    orders = [r["order_ok"] for r in rows.values() if r["order_ok"] is not None]
    scores = {"table_recall": ratio("tables_found", "tables_expected"), "cell_accuracy": ratio("cells_right", "cells_expected"),
              "caption_correct": ratio("captions_right", "captions_detected"), "heading_recall": ratio("sections_found", "sections_expected"),
              "reading_order": f"{sum(orders)}/{len(orders)}" if orders else None}
    verdict = {k: (scores[k] is not None and scores[k] >= line) for k, line in LINES.items()}
    verdict["reading_order"] = bool(orders) and all(orders)
    return {"scores": scores, "pass": verdict, "all_pass": all(verdict.values()), "papers": len(rows)}


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    from biomni_ui.core import pdf_structure

    folder, answers = Path(argv[0]), json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    rows = {}
    for name, answer in answers.items():
        path = folder / name
        if not path.is_file():
            print(f"{name}: file not found")
            continue
        rows[name] = score_paper(pdf_structure.extract(str(path)), answer)
        print(name, {k: v for k, v in rows[name].items() if k != "warnings"})
    if not rows:
        print("No paper was scored.")
        return 2
    summary = total(rows)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if len(rows) < 10:
        print(f"Note: the acceptance standard asks for 10 papers; {len(rows)} were scored, so this is not the full check.")
    return 0 if summary["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
