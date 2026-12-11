"""Unit tests for the Batch Structured Literature Dataset Extractor."""

from __future__ import annotations

import unittest

from biomni_ui.papers import extractor


class TestLiteratureExtractor(unittest.TestCase):
    def test_rule_extraction_captures_values_and_provenance_quotes(self) -> None:
        docs = [
            {
                "source_id": "PMID:38000001",
                "title": "KRAS G12D inhibitor MRTX1133 in PDAC organoids",
                "year": "2024",
                "text": (
                    "We evaluated KRAS G12D inhibition in 42 patient-derived PDAC organoids (n=42). "
                    "MRTX1133 achieved an IC50=12.5 nM in sensitive lines using scRNA-seq profiling. "
                    "We demonstrate that YAP1 activation mediates bypass resistance."
                ),
            }
        ]
        cols = extractor.PRESETS[0]["columns"]
        res = extractor.extract_dataset(docs, cols)
        self.assertEqual(res["count"], 1)
        cells = res["rows"][0]["cells"]
        self.assertIn("KRAS", cells["target"]["value"])
        self.assertIn("IC50=12.5 nM", cells["potency"]["value"])
        self.assertTrue(len(cells["potency"]["quote"]) > 10)
        self.assertIn("YAP1", cells["finding"]["value"])

    def test_csv_and_xlsx_export(self) -> None:
        cols = extractor.PRESETS[1]["columns"]
        res = extractor.extract_dataset(
            [
                {
                    "source_id": "NCT05123456",
                    "title": "Phase II NSCLC Trial",
                    "year": "2025",
                    "text": "Phase II study NCT05123456 enrolled 120 patients with NSCLC. ORR=45.2% with Grade 3 neutropenia in 8%.",
                }
            ],
            cols,
        )
        csv_bytes = extractor.export_csv_bytes(res["columns"], res["rows"])
        self.assertTrue(csv_bytes.startswith(b"\xef\xbb\xbf"))
        self.assertIn(b"NCT05123456", csv_bytes)
        xlsx_bytes = extractor.export_xlsx_bytes(res["columns"], res["rows"])
        self.assertTrue(xlsx_bytes[:2] == b"PK")


if __name__ == "__main__":
    unittest.main()
