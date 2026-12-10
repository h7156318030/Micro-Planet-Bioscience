"""Unit tests for Adversarial Hypothesis Red-Team Debate Mode (/debate)."""

from __future__ import annotations

import unittest

from biomni_ui.agent import hypothesis_debate as hd


class TestHypothesisDebate(unittest.TestCase):
    def test_detects_en_and_zh_prefixes(self) -> None:
        self.assertTrue(hd.is_debate_prompt("/debate Why do PDAC tumors resist KRAS G12D inhibitors?"))
        self.assertTrue(hd.is_debate_prompt("/假设对抗 为什么胰腺癌对 KRAS G12D 抑制剂产生耐药？"))
        self.assertFalse(hd.is_debate_prompt("Summarize recent KRAS papers"))
        self.assertEqual(
            hd.strip_debate_prefix("/debate Why do PDAC tumors resist KRAS G12D inhibitors?"),
            "Why do PDAC tumors resist KRAS G12D inhibitors?",
        )

    def test_build_debate_instructions_includes_red_team_rules(self) -> None:
        inst = hd.build_debate_instructions("/debate EGFR exon 20 resistance", world_model_brief="Objective: EGFR")
        self.assertIn("Adversarial Red-Team Critique", inst)
        self.assertIn("Counter-evidence", inst)
        self.assertIn("EGFR exon 20 resistance", inst)
        self.assertIn("Objective: EGFR", inst)

    def test_parse_debate_scorecard_extracts_structured_hypotheses(self) -> None:
        sample = """
### H1: YAP1-TEAD transcriptional reprogramming bypasses KRAS dependency
- **Status:** supported
- **Confidence:** high
- **Supporting:** Activated YAP1 rescues KRAS ablation in PDAC organoids (PMID:35111111, 10.1038/s41586-022-00001-1)
- **Counter-evidence:** Subset of resistant models show no YAP1 nuclear localization (PMID:36222222)
- **Next falsification test:** Treat resistant organoids with VT3989 TEAD inhibitor; expected positive: IC50 drops >5x; negative: no sensitization.

### H2: Secondary RTK amplification (MET/HER2) reactivates MAPK signaling
- **Status:** weakened
- **Confidence:** medium
- **Supporting:** MET amplification detected in 12% of post-progression biopsies (NCT05123456)
- **Counter-evidence:** MET inhibition alone failed to reverse resistance in 3/4 cell lines
- **Next falsification test:** CRISPR knockout of MET in resistant clone R2.

Open question: Do YAP1 and MET mechanisms co-occur in the same single-cell subclones?
"""
        parsed = hd.parse_debate_scorecard(sample)
        self.assertEqual(len(parsed["hypotheses"]), 2)
        h1 = parsed["hypotheses"][0]
        self.assertEqual(h1["status"], "supported")
        self.assertEqual(h1["confidence"], "high")
        self.assertIn("PMID:35111111", h1["supporting_evidence"])
        self.assertIn("PMID:36222222", h1["counter_evidence"])
        self.assertIn("VT3989", h1["next_test"])

        h2 = parsed["hypotheses"][1]
        self.assertEqual(h2["status"], "weakened")
        self.assertIn("NCT05123456", h2["supporting_evidence"])
        self.assertEqual(len(parsed["open_questions"]), 1)


if __name__ == "__main__":
    unittest.main()
