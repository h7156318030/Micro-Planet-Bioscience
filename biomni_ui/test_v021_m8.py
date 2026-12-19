"""Unit tests for v0.2.1 M8: Marimo, Typst, MolViewSpec, RO-Crate, MCP ui:// & A2A."""

from __future__ import annotations

import ast
import json
import tempfile
import unittest
from pathlib import Path

from biomni_ui.export import marimo_export, molviewspec, rocrate, typst_report


class TestM8OpenScientificStack(unittest.TestCase):
    def test_marimo_export_is_valid_python(self) -> None:
        src = marimo_export.build_marimo_notebook(
            "TP53 Analysis",
            [
                {"kind": "markdown", "content": "## Overview\nExpression analysis."},
                {"kind": "code", "content": "x = [1, 2, 3]\ntotal = sum(x)"},
            ],
        )
        ast.parse(src)
        self.assertIn("marimo.App()", src)
        self.assertIn("total = sum(x)", src)

    def test_typst_export_saves_source_gracefully(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            typ = typst_report.build_typst_source("KRAS Study", [{"heading": "Results", "body": "IC50 = $12 nM #1"}])
            res = typst_report.compile_typst_or_fallback(typ, Path(tmp) / "report.pdf")
            self.assertTrue(res["ok"])
            self.assertTrue(Path(res["typ_path"]).is_file())

    def test_molviewspec_scene_json(self) -> None:
        raw = molviewspec.dumps_mvsj(pdb_id="1tup", highlight_residues=[175, 248])
        data = json.loads(raw)
        self.assertEqual(data["metadata"]["version"], "1")
        self.assertIn("1TUP.cif", raw)

    def test_rocrate_and_sandbox_and_a2a(self) -> None:
        rc = rocrate.build_rocrate_metadata(
            name="EGFR Bundle",
            files=[{"path": "results/deg.csv", "name": "DEG Table", "mime": "text/csv"}],
        )
        self.assertEqual(rc["@graph"][0]["conformsTo"]["@id"], "https://w3id.org/ro/crate/1.1")
        pol = rocrate.mcp_app_sandbox_policy("ui://demo/widget")
        self.assertFalse(pol["allow_top_navigation"])
        self.assertIn("connect-src 'none'", pol["csp"])
        card = rocrate.a2a_agent_card("http://127.0.0.1:18765")
        self.assertEqual(card["version"], "0.2.1")
        self.assertGreaterEqual(len(card["skills"]), 4)


if __name__ == "__main__":
    unittest.main()
