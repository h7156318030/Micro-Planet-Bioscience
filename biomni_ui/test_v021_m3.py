"""Unit tests for v0.2.1 M3: progressive skill/connector routing, manual injection & missing-pack detection."""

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
        self.assertEqual(routed["manual_chars"], 0)

    def test_bilingual_chinese_query_routing(self) -> None:
        cids = skill_router.select_connectors("查询 EGFR 突变与临床试验 NCT04487080")
        self.assertIn("clinicaltrials_study", cids)
        self.assertTrue(any(c in cids for c in ("clinvar_search", "ensembl_vep", "gnomad_gene")))

    def test_missing_pack_detection(self) -> None:
        cases = [
            ("ModuleNotFoundError: No module named 'scanpy'", "genomics"),
            ("ModuleNotFoundError: No module named 'pptx'", "office-extra"),
            ("ModuleNotFoundError: No module named 'tooluniverse'", "literature-ai"),
            ("ModuleNotFoundError: No module named 'edge_tts'", "literature-ai"),
            ("ModuleNotFoundError: No module named 'playwright'", "literature-ai"),
            ("ModuleNotFoundError: No module named 'decoupler'", "singlecell-extra"),
            ("ModuleNotFoundError: No module named 'openbabel'", "singlecell-extra"),
            ("ModuleNotFoundError: No module named 'reportlab'", "office-extra"),
            ("ModuleNotFoundError: No module named 'seaborn'", "analysis"),
            ("ModuleNotFoundError: No module named 'plotly'", "analysis"),
        ]
        for err, expected_pack in cases:
            info = optional_packages.detect_missing_pack(err)
            self.assertIsNotNone(info, err)
            assert info is not None
            self.assertEqual(info["pack_id"], expected_pack, err)

    def test_render_routed_context_injects_full_skill_manual_bounded(self) -> None:
        catalog = [
            {
                "id": "figure-style-composer",
                "title": "Figure Style Composer",
                "description": "Publication journal figure formatting and volcano plot typography",
                "tags": ["figure", "volcano", "matplotlib"],
            },
            {
                "id": "huge-skill",
                "title": "Huge Figure Guide",
                "description": "Very large publication figure manual",
                "tags": ["figure", "publication"],
            },
            {
                "id": "unrelated-astronomy",
                "title": "Astronomy Stars",
                "description": "Telescope calibration",
                "tags": ["astronomy"],
            },
        ]
        manuals = {
            "figure-style-composer": {
                "id": "figure-style-composer",
                "title": "Figure Style Composer",
                "enabled": True,
                "when_to_use": "Creating Nature/Cell publication figures",
                "uses": "matplotlib, seaborn",
                "body": "Step 1: Set 300 DPI and Arial 8pt labels.\nStep 2: Export SVG and PNG.",
            },
            "huge-skill": {
                "id": "huge-skill",
                "title": "Huge Figure Guide",
                "enabled": True,
                "body": "A" * 9000,
            },
        }

        routed = skill_router.render_routed_context(
            "Make a publication figure volcano plot",
            catalog,
            skill_loader=lambda sid: manuals.get(sid),
            max_manual_chars=6000,
        )
        self.assertIn("figure-style-composer", routed["skills"])
        self.assertGreater(routed["manual_chars"], 0)
        self.assertLessEqual(routed["manual_chars"], 6000)
        self.assertIn("Set 300 DPI", routed["prompt_snippet"])
        self.assertIn("Routed Skill Manuals", routed["prompt_snippet"])

        tight = skill_router.render_routed_context(
            "Make a publication figure volcano plot",
            catalog,
            skill_loader=lambda sid: manuals.get(sid),
            max_manual_chars=350,
        )
        self.assertGreater(tight["manual_chars"], 0)
        self.assertLessEqual(tight["manual_chars"], 350)

    def test_render_routed_context_skips_disabled_or_missing_skills(self) -> None:
        catalog = [
            {"id": "disabled-skill", "title": "Disabled Volcano Skill", "description": "volcano plot", "tags": ["volcano"]},
            {"id": "missing-skill", "title": "Missing Volcano Skill", "description": "volcano plot", "tags": ["volcano"]},
        ]
        routed = skill_router.render_routed_context(
            "volcano plot",
            catalog,
            skill_loader=lambda sid: {"id": sid, "title": sid, "enabled": False, "body": "ignored"} if sid == "disabled-skill" else None,
        )
        self.assertEqual(routed["manual_chars"], 0)

    def test_native_agent_system_prompt_supports_skill_manual_injection_opt_in(self) -> None:
        catalog = [
            {
                "id": "figure-style-composer",
                "title": "Figure Style Composer",
                "description": "Publication journal figure formatting and volcano plot typography",
                "tags": ["figure", "volcano"],
            }
        ]
        manual = {
            "id": "figure-style-composer",
            "title": "Figure Style Composer",
            "enabled": True,
            "body": "Always use 300 DPI and clean axis labels.",
        }
        without_loader = native_agent.system_prompt(question="Plot a publication volcano figure", skill_catalog=catalog)
        self.assertNotIn("Always use 300 DPI", without_loader)

        with_loader = native_agent.system_prompt(
            question="Plot a publication volcano figure",
            skill_catalog=catalog,
            skill_loader=lambda sid: manual if sid == "figure-style-composer" else None,
        )
        self.assertIn("Always use 300 DPI", with_loader)
        self.assertIn("Routed Skill Manuals", with_loader)


if __name__ == "__main__":
    unittest.main()
