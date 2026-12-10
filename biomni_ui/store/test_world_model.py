"""Unit tests for the Project-level Research World Model."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from biomni_ui.store import world_model as wm


class TestWorldModel(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_empty_project_has_zero_prompt_overhead(self) -> None:
        model = wm.load("proj_empty", base_dir=self.base)
        self.assertEqual(model["version"], 0)
        self.assertEqual(model["hypotheses"], [])
        self.assertEqual(wm.render_prompt_brief("proj_empty", base_dir=self.base), "")

    def test_unverified_finding_invariant_when_sources_missing(self) -> None:
        saved = wm.save(
            "proj_a",
            {
                "objective": "Identify biomarkers of response to anti-PD-1 therapy.",
                "findings": [
                    {"claim": "CXCL9 correlates with response.", "sources": ["PMID:34567890"], "verified": True},
                    {"claim": "Uncited guess about gene X.", "sources": [], "verified": True},
                ],
            },
            base_dir=self.base,
        )
        self.assertEqual(saved["version"], 1)
        self.assertTrue(saved["findings"][0]["verified"])
        # Even though caller passed verified=True, missing sources MUST force verified=False.
        self.assertFalse(saved["findings"][1]["verified"])
        self.assertTrue((self.base / "proj_a.md").exists())

    def test_apply_delta_deduplicates_and_merges_evidence(self) -> None:
        wm.apply_delta(
            "proj_b",
            {
                "objective": "Evaluate KRAS G12D resistance pathways.",
                "hypotheses": [
                    {
                        "statement": "YAP1 activation drives bypass resistance.",
                        "status": "untested",
                        "confidence": "medium",
                        "supporting_evidence": ["PMID:11111111"],
                    }
                ],
            },
            base_dir=self.base,
        )
        updated = wm.apply_delta(
            "proj_b",
            {
                "hypotheses": [
                    {
                        "statement": "YAP1 activation drives bypass resistance.",
                        "status": "supported",
                        "confidence": "high",
                        "supporting_evidence": ["PMID:22222222"],
                        "counter_evidence": ["PMID:33333333"],
                        "next_test": "TEAD inhibitor rescue assay",
                    }
                ],
                "open_questions": [{"question": "Is TEAD1 or TEAD4 dominant?", "priority": "high"}],
            },
            base_dir=self.base,
        )
        self.assertEqual(len(updated["hypotheses"]), 1)
        h = updated["hypotheses"][0]
        self.assertEqual(h["status"], "supported")
        self.assertEqual(h["supporting_evidence"], ["PMID:11111111", "PMID:22222222"])
        self.assertEqual(h["counter_evidence"], ["PMID:33333333"])
        self.assertEqual(h["next_test"], "TEAD inhibitor rescue assay")
        brief = wm.render_prompt_brief("proj_b", base_dir=self.base)
        self.assertIn("Project Research World Model", brief)
        self.assertIn("YAP1 activation", brief)
        self.assertIn("PMID:33333333", brief)

    def test_version_history_and_rollback(self) -> None:
        wm.save("proj_c", {"objective": "V1 objective"}, note="v1", base_dir=self.base)
        wm.save("proj_c", {"objective": "V2 objective"}, note="v2", base_dir=self.base)
        cur = wm.load("proj_c", base_dir=self.base)
        self.assertEqual(cur["version"], 2)
        self.assertEqual(cur["objective"], "V2 objective")

        rolled = wm.rollback("proj_c", target_version=1, base_dir=self.base)
        self.assertEqual(rolled["objective"], "V1 objective")
        self.assertEqual(rolled["version"], 3)

    def test_extract_proposal_from_text(self) -> None:
        text = (
            "H1: Loss of KEAP1 stabilizes NRF2 and induces ferroptosis resistance (PMID:36123456).\n"
            "- High SLC7A11 expression predicts poor prognosis in LUAD (10.1038/s41586-023-00001-1).\n"
            "Open question: Does GPX4 inhibition restore sensitivity in KEAP1-mutant organoids?\n"
        )
        prop = wm.extract_proposal_from_text(text, task_id="task_1", files=["results/plot.png"], question="KEAP1 resistance")
        self.assertEqual(len(prop["hypotheses"]), 1)
        self.assertIn("PMID:36123456", prop["hypotheses"][0]["supporting_evidence"])
        self.assertEqual(len(prop["findings"]), 1)
        self.assertTrue(prop["findings"][0]["verified"])
        self.assertEqual(len(prop["open_questions"]), 1)
        self.assertEqual(prop["assets"][0]["kind"], "figure")


if __name__ == "__main__":
    unittest.main()
