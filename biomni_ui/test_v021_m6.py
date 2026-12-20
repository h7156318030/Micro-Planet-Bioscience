"""Unit & integration tests for v0.2.1 M6: BFTS hypothesis tree, Figure-Critic loop, and native_agent wiring."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from biomni_ui import server
from biomni_ui.agent import figure_critic
from biomni_ui.agent import native_agent as na
from biomni_ui.agent.hypothesis_tree import HypothesisTree
from biomni_ui.routes import science_v2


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

    def test_native_agent_post_plot_figure_critic_hook_and_max_rounds(self) -> None:
        events: list[dict] = []
        seen_outputs: list[str] = []
        step_idx = {"n": 0}

        def fake_pykernel_run(sess, code, cwd, cancel, **kwargs):
            step_idx["n"] += 1
            out_path = Path(cwd) / "plot.png"
            if step_idx["n"] <= 2:
                # Tiny invalid PNG (< 1024 bytes, or 100x100 blank if Pillow installed)
                try:
                    from PIL import Image

                    Image.new("RGB", (120, 100), (255, 255, 255)).save(out_path)
                except ImportError:
                    out_path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 64)
            else:
                # 3rd write: touch file again; should NOT emit a 3rd figure_critic event
                out_path.write_bytes(out_path.read_bytes() + b"1")
            return f"plot saved step {step_idx['n']}"

        script = iter([
            [{"type": "function_call", "name": "python", "call_id": "p1", "arguments": json.dumps({"title": "plot1", "code": "plot1()"})}],
            [{"type": "function_call", "name": "python", "call_id": "p2", "arguments": json.dumps({"title": "plot2", "code": "plot2()"})}],
            [{"type": "function_call", "name": "python", "call_id": "p3", "arguments": json.dumps({"title": "plot3", "code": "plot3()"})}],
            [{"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "Finished plot."}]}],
        ])

        def call(model, effort, instr, items, tools, on_text=None):
            if instr == na.JUDGE_SYSTEM:
                return [{"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "CONTINUE"}]}], {}
            for it in items:
                if it.get("type") == "function_call_output":
                    seen_outputs.append(str(it.get("output") or ""))
            return next(script), {"seconds": 0, "usage": {}}

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, patch(
            "biomni_ui.tools.pykernel.run", side_effect=fake_pykernel_run
        ), patch("biomni_ui.tools.pykernel.POOL.close", lambda *a: None), patch(
            "biomni_ui.core.permissions.serve", lambda *a: None
        ):
            answer, _, _ = na.run(
                model="m",
                effort="low",
                question="Plot chart",
                history=[],
                instructions="i",
                emit=events.append,
                cancel=lambda: False,
                cwd=Path(tmp),
                call=call,
                image_call=lambda p, q: "Overlapping axis labels detected",
            )

        self.assertEqual(answer, "Finished plot.")
        fc_events = [e for e in events if e.get("type") == "figure_critic"]
        self.assertEqual(len(fc_events), 2)  # bounded to MAX_REPAIR_ROUNDS = 2
        self.assertEqual(fc_events[0]["file"], "plot.png")
        self.assertEqual(fc_events[0]["round"], 1)
        self.assertFalse(fc_events[0]["passed"])
        self.assertTrue(fc_events[0]["can_retry"])
        self.assertIn("Overlapping axis labels", fc_events[0]["vlm_notes"])
        self.assertEqual(fc_events[1]["round"], 2)
        self.assertFalse(fc_events[1]["can_retry"])

        obs_events = [e for e in events if e.get("type") == "observation"]
        self.assertIn("300 DPI", obs_events[0]["text"])  # repair_prompt appended in round 1
        self.assertNotIn("300 DPI", obs_events[1]["text"])  # round 2 can_retry=False -> not appended

    def test_native_agent_hypothesis_tree_tool_persists_and_serves_route(self) -> None:
        events: list[dict] = []
        sess_id = "conv_m6_test"

        script = iter([
            [{"type": "function_call", "name": "hypothesis_tree", "call_id": "h0", "arguments": json.dumps({
                "title": "Init tree", "op": "init", "question": "Mechanism of resistance?", "prune_threshold": 0.35
            })}],
            [{"type": "function_call", "name": "hypothesis_tree", "call_id": "h1", "arguments": json.dumps({
                "title": "Branch 1", "op": "branch", "statement": "YAP1 activation", "evidence_score": 0.9, "novelty_score": 0.8, "feasibility_score": 0.8, "evidence_refs": ["PMID:111"]
            })}],
            [{"type": "function_call", "name": "hypothesis_tree", "call_id": "h2", "arguments": json.dumps({
                "title": "Branch 2", "op": "branch", "statement": "Noise artifact", "evidence_score": 0.1, "novelty_score": 0.1, "feasibility_score": 0.1
            })}],
            [{"type": "function_call", "name": "hypothesis_tree", "call_id": "h3", "arguments": json.dumps({
                "title": "Prune & select", "op": "prune"
            })}],
            [{"type": "function_call", "name": "hypothesis_tree", "call_id": "h4", "arguments": json.dumps({
                "title": "Select next", "op": "select"
            })}],
            [{"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "Selected YAP1."}]}],
        ])

        def call(model, effort, instr, items, tools, on_text=None):
            if instr == na.JUDGE_SYSTEM:
                return [{"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "CONTINUE"}]}], {}
            return next(script), {"seconds": 0, "usage": {}}

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            trees_dir = Path(tmp) / "hypothesis_trees"
            with patch.object(na, "HYPOTHESIS_TREES_DIR", trees_dir), patch.object(
                science_v2, "HYPOTHESIS_TREES_DIR", trees_dir
            ):
                answer, _, _ = na.run(
                    session=sess_id,
                    model="m",
                    effort="low",
                    question="Test BFTS",
                    history=[],
                    instructions="i",
                    emit=events.append,
                    cancel=lambda: False,
                    cwd=Path(tmp),
                    call=call,
                )
                self.assertEqual(answer, "Selected YAP1.")
                ht_events = [e for e in events if e.get("type") == "hypothesis_tree"]
                self.assertEqual(len(ht_events), 5)
                last_tree = ht_events[-1]["tree"]
                self.assertEqual(len(last_tree["nodes"]), 3)
                pruned_nodes = [n for n in last_tree["nodes"] if n["pruned"]]
                self.assertEqual(len(pruned_nodes), 1)
                self.assertEqual(pruned_nodes[0]["statement"], "Noise artifact")

                persisted = trees_dir / f"{sess_id}.json"
                self.assertTrue(persisted.is_file())

                client = TestClient(server.app)
                resp = client.get(f"/api/science/bfts/{sess_id}")
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(resp.json()["root_id"], "h_root")
                self.assertEqual(len(resp.json()["nodes"]), 3)


if __name__ == "__main__":
    unittest.main()
