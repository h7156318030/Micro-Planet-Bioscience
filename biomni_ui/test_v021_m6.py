"""Unit tests for v0.2.1 M6: BFTS hypothesis tree & Figure-Critic loop."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from biomni_ui.agent import figure_critic
from biomni_ui.agent.hypothesis_tree import HypothesisTree


class TestM6HypothesisAndCritic(unittest.TestCase):
    def test_bfts_branch_prune_and_best_path(self) -> None:
        t = HypothesisTree("Does KRAS G12C drive resistance via YAP1?", prune_threshold=0.35)
        h1 = t.branch(t.root_id, "YAP1 nuclear translocation bypasses ERK", evidence_score=0.88, novelty_score=0.72, feasibility_score=0.80, evidence_refs=["PMID:123456"])
        h2 = t.branch(t.root_id, "Unrelated mitochondrial artifact", evidence_score=0.10, novelty_score=0.20, feasibility_score=0.30)
        h3 = t.branch(t.root_id, "RTK feedback reactivation", evidence_score=0.65, novelty_score=0.40, feasibility_score=0.75)
        pruned = t.prune_low_scoring()
        self.assertEqual(pruned, [h2.id])
        self.assertEqual(t.best_path()[-1].id, h1.id)
        self.assertEqual(t.select_next().id, h1.id)
        t.refute(h1.id, "Negative ChIP-seq validation")
        self.assertEqual(t.best_path()[-1].id, h3.id)
        md = t.render_markdown()
        self.assertIn("REFUTED", md)
        self.assertIn("PRUNED", md)

    def test_figure_critic_catches_blank_and_small_images(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "blank.png"
            try:
                from PIL import Image, ImageDraw

                Image.new("RGB", (200, 150), (255, 255, 255)).save(bad)
                res_bad = figure_critic.inspect_figure(bad, round_num=1)
                self.assertFalse(res_bad["passed"])
                self.assertTrue(res_bad["can_retry"])
                self.assertIn("300 DPI", res_bad["repair_prompt"])

                good = Path(tmp) / "good.png"
                im = Image.new("RGB", (800, 600), (255, 255, 255))
                dr = ImageDraw.Draw(im)
                for i in range(10):
                    dr.rectangle([40 + i * 70, 500 - i * 40, 80 + i * 70, 520], fill=(20, 120, 180))
                im.save(good)
                res_good = figure_critic.inspect_figure(good, round_num=1)
                self.assertTrue(res_good["passed"])
            except ImportError:
                res_missing = figure_critic.inspect_figure(bad, round_num=1)
                self.assertFalse(res_missing["passed"])


if __name__ == "__main__":
    unittest.main()
