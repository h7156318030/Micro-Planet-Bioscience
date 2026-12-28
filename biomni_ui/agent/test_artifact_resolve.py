"""Unit tests for Manager._artifacts() resolving relative filenames inside the conversation workdir."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from biomni_ui.agent.runner import Manager, Task


class ArtifactResolveTests(unittest.TestCase):
    def test_artifacts_resolves_relative_file_in_conversation_dir(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            conv_dir = tmp_path / "conv_123"
            conv_dir.mkdir()
            txt = conv_dir / "egfp_qpcr_design.txt"
            txt.write_text("forward primer: ATGGTGAGCAAGGGCGAGG", encoding="utf-8")
            png = conv_dir / "egfp_qpcr_position_diagram.png"
            png.write_bytes(b"\x89PNG\r\n\x1a\n")

            mgr = Manager.__new__(Manager)
            unrelated = tmp_path / "unrelated_root"
            unrelated.mkdir()
            mgr.roots = [unrelated]

            task = Task(prompt="design qPCR primers", conversation_id="conv_123")

            with patch("biomni_ui.agent.runner.workdir.conversation_dir", return_value=conv_dir):
                arts = mgr._artifacts(
                    ["egfp_qpcr_design.txt", "egfp_qpcr_position_diagram.png"],
                    task=task,
                    produced=("egfp_qpcr_design.txt",),
                )

            self.assertEqual([a["name"] for a in arts], ["egfp_qpcr_design.txt", "egfp_qpcr_position_diagram.png"])
            self.assertIs(arts[0].get("produced"), True)
            self.assertNotIn("produced", arts[1])
            self.assertEqual(Path(arts[0]["path"]).resolve(), txt.resolve())
            self.assertEqual(Path(arts[1]["path"]).resolve(), png.resolve())

    def test_artifacts_ignores_missing_hallucinated_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            conv_dir = tmp_path / "conv_456"
            conv_dir.mkdir()
            unrelated = tmp_path / "unrelated_root"
            unrelated.mkdir()

            mgr = Manager.__new__(Manager)
            mgr.roots = [unrelated]

            task = Task(prompt="fake file", conversation_id="conv_456")
            with patch("biomni_ui.agent.runner.workdir.conversation_dir", return_value=conv_dir):
                arts = mgr._artifacts(["does_not_exist.png"], task=task)
            self.assertEqual(arts, [])

    def test_emit_step_answer_fallback_delivers_existing_conversation_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            conv_dir = tmp_path / "conv_789"
            conv_dir.mkdir()
            real_file = conv_dir / "egfp_qpcr_design.txt"
            real_file.write_text("primers ok", encoding="utf-8")
            unrelated = tmp_path / "unrelated_root"
            unrelated.mkdir()

            mgr = Manager.__new__(Manager)
            mgr.roots = [unrelated]

            task = Task(prompt="design primers", conversation_id="conv_789")

            with (
                patch("biomni_ui.agent.runner.workdir.conversation_dir", return_value=conv_dir),
                patch("biomni_ui.agent.runner.workdir.add_event"),
            ):
                emit = mgr._emit_step(task)
                emit({"type": "answer", "text": "保存文件：`egfp_qpcr_design.txt`，另见 `missing_plot.png`。"})

            deliver_evs = [e for e in task.events if e.get("type") == "deliver"]
            self.assertEqual(len(deliver_evs), 1)
            self.assertEqual([a["name"] for a in deliver_evs[0]["artifacts"]], ["egfp_qpcr_design.txt"])

    def test_emit_step_answer_fallback_skips_plan_and_working_folder(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            conv_dir = tmp_path / "conv_skip"
            (conv_dir / "work").mkdir(parents=True)
            (conv_dir / "plan.md").write_text("# Plan", encoding="utf-8")
            (conv_dir / "work" / "tmp.csv").write_text("a,b\n1,2\n", encoding="utf-8")
            real_out = conv_dir / "final.csv"
            real_out.write_text("a,b\n1,2\n", encoding="utf-8")
            unrelated = tmp_path / "unrelated_root"
            unrelated.mkdir()

            mgr = Manager.__new__(Manager)
            mgr.roots = [unrelated]
            task = Task(prompt="test", conversation_id="conv_skip")

            with (
                patch("biomni_ui.agent.runner.workdir.conversation_dir", return_value=conv_dir),
                patch("biomni_ui.agent.runner.workdir.add_event"),
            ):
                emit = mgr._emit_step(task)
                emit({"type": "answer", "text": "见 `plan.md`、`work/tmp.csv` 和 `final.csv`。"})

            deliver_evs = [e for e in task.events if e.get("type") == "deliver"]
            self.assertEqual(len(deliver_evs), 1)
            self.assertEqual([a["name"] for a in deliver_evs[0]["artifacts"]], ["final.csv"])


if __name__ == "__main__":
    unittest.main()
