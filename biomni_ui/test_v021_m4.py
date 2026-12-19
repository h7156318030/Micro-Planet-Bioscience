"""Unit tests for v0.2.1 M4: KB autodiscover & hybrid bi-temporal memory."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from biomni_ui.store import hybrid_memory, kb_autodiscover


class TestM4KnowledgeAndMemory(unittest.TestCase):
    def test_autodiscover_classifies_research_folders(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            reg = root / "FDA_Guidelines"
            reg.mkdir()
            (reg / "ich_e6_gcp.pdf").write_text("pdf", encoding="utf-8")
            (reg / "fda_oncology_2026.pdf").write_text("pdf", encoding="utf-8")
            data = root / "scRNA_Datasets"
            data.mkdir()
            (data / "counts.csv").write_text("a,b\n1,2\n", encoding="utf-8")
            (data / "metadata.tsv").write_text("id\tgroup\n1\tA\n", encoding="utf-8")

            found = kb_autodiscover.discover_folders([root], max_depth=2)
            by_name = {f["name"]: f for f in found}
            self.assertIn("FDA_Guidelines", by_name)
            self.assertEqual(by_name["FDA_Guidelines"]["suggested_category"], "regulations")
            self.assertIn("scRNA_Datasets", by_name)
            self.assertEqual(by_name["scRNA_Datasets"]["suggested_category"], "datasets")

    def test_bitemporal_memory_supersedes_older_duplicate(self) -> None:
        notes = [
            {"id": "n1", "category": "preference", "status": "approved", "created_at": "2026-01-01", "text": "Use ggplot2 publication theme for RNA-seq volcano plots"},
            {"id": "n2", "category": "preference", "status": "approved", "created_at": "2026-06-01", "text": "Use ggplot2 publication theme for RNA-seq volcano plots always"},
            {"id": "n3", "category": "fact", "status": "approved", "created_at": "2026-03-01", "text": "TP53 is a tumor suppressor gene"},
        ]
        resolved = hybrid_memory.resolve_bitemporal_notes(notes)
        by_id = {r["id"]: r for r in resolved}
        self.assertTrue(by_id["n2"]["is_active"])
        self.assertFalse(by_id["n1"]["is_active"])
        self.assertEqual(by_id["n1"]["superseded_by"], "n2")
        self.assertTrue(by_id["n3"]["is_active"])

    def test_hybrid_search_fuses_kb_and_active_notes(self) -> None:
        hits = hybrid_memory.hybrid_search(
            "RNA-seq volcano plots",
            kb_results=[{"id": "k1", "title": "RNA-seq pipeline SOP", "subtitle": "volcano", "snippet": "DESeq2 volcano plot guide", "kind": "file"}],
            note_items=[
                {"id": "n1", "category": "pref", "status": "approved", "created_at": "2026-01-01", "text": "Prefer volcano plots for RNA-seq"},
                {"id": "n2", "category": "pref", "status": "approved", "created_at": "2026-06-01", "text": "Prefer volcano plots for RNA-seq with FDR 0.05"},
            ],
        )
        ids = [h["id"] for h in hits]
        self.assertIn("k1", ids)
        self.assertIn("n2", ids)
        self.assertNotIn("n1", ids)


if __name__ == "__main__":
    unittest.main()
