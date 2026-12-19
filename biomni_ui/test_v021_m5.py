"""Unit tests for v0.2.1 M5: live session bridge, handoff safety, and folder watchers."""

from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from biomni_ui.agent import session_bridge
from biomni_ui.automation import watchers


class TestM5ProactiveFusion(unittest.TestCase):
    def test_session_bridge_snapshot_and_prompt(self) -> None:
        snap = session_bridge.build_bridge_snapshot(
            conversations=[{"id": "conv-12345678", "title": "TP53 drug screen", "project_id": "proj-1"}],
            active_notes=[{"id": "n1", "category": "preference", "text": "Always cite PMIDs"}],
            recent_files=["volcano.png", "deg_table.csv"],
        )
        self.assertEqual(snap["project_id"], "proj-1")
        self.assertEqual(snap["outbound_policy"], "draft_propose")
        prompt = session_bridge.render_bridge_prompt(snap)
        self.assertIn("TP53 drug screen", prompt)
        self.assertIn("volcano.png", prompt)
        self.assertIn("draft/confirm", prompt)

    def test_handoff_enforces_approval_on_draft_propose(self) -> None:
        h = session_bridge.build_handoff_payload(prompt="Email collaborator summary", target="draft_propose")
        self.assertTrue(h["requires_approval"])
        with self.assertRaises(ValueError):
            session_bridge.build_handoff_payload(prompt="   ")

    def test_folder_watcher_detects_new_scientific_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "old.pdf").write_text("pdf", encoding="utf-8")
            s1 = watchers.snapshot_folder(root)
            time.sleep(0.05)
            (root / "new_paper.pdf").write_text("pdf2", encoding="utf-8")
            (root / "ignore.bin").write_text("x", encoding="utf-8")
            s2 = watchers.snapshot_folder(root)
            diff = watchers.detect_new_files(s1, s2)
            self.assertEqual(diff, ["new_paper.pdf"])
            cards = watchers.build_suggestion_cards("Papers", diff)
            self.assertEqual(len(cards), 1)
            self.assertTrue(cards[0]["requires_approval"])


if __name__ == "__main__":
    unittest.main()
