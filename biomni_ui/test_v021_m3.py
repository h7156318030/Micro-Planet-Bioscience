"""Unit tests for v0.2.1 M3: progressive skill/connector routing & missing-pack detection."""

from __future__ import annotations

import unittest

from biomni_ui.agent import native_agent
from biomni_ui.skills import skill_router
from biomni_ui.store import optional_packages
from biomni_ui.tools import fast_connectors


class TestM3ProgressiveRouting(unittest.TestCase):
    def test_system_prompt_injects_only_relevant_connectors(self) -> None:
        p = native_agent.system_prompt(question="Find TP53 pathogenic variants in ClinVar and UniProt")
        self.assertIn("clinvar_search", p)
        self.assertIn("uniprot_search", p)
        full_doc = fast_connectors.render_connector_skill_doc(list(fast_connectors.REGISTRY.keys()))
        routed = skill_router.render_routed_context("Find TP53 pathogenic variants in ClinVar and UniProt")
        self.assertLess(len(routed["prompt_snippet"]), len(full_doc) * 0.35)

    def test_bilingual_chinese_query_routing(self) -> None:
        cids = skill_router.select_connectors("查询 EGFR 突变与临床试验 NCT04487080")
        self.assertIn("clinicaltrials_study", cids)
        self.assertTrue(any(c in cids for c in ("clinvar_search", "ensembl_vep", "gnomad_gene")))

    def test_missing_pack_detection(self) -> None:
        info = optional_packages.detect_missing_pack("ModuleNotFoundError: No module named 'scanpy'")
        self.assertIsNotNone(info)
        self.assertEqual(info["pack_id"], "genomics")
        info2 = optional_packages.detect_missing_pack("ModuleNotFoundError: No module named 'pptx'")
        self.assertIsNotNone(info2)
        self.assertEqual(info2["pack_id"], "office-extra")


if __name__ == "__main__":
    unittest.main()
