"""v0.2.1 isolation: result files vs working files, and no context from other projects or sessions."""

from __future__ import annotations

import unittest
from unittest import mock

from biomni_ui.agent import auto_deliver
from biomni_ui.agent import session_bridge
from biomni_ui.store import hybrid_memory


class ResultFiles(unittest.TestCase):
    def test_a_file_is_named_only_by_its_whole_name(self):
        self.assertTrue(auto_deliver.mentioned("The figure is saved as plot.png.", "plot.png"))
        self.assertTrue(auto_deliver.mentioned("see `Report.PDF`, and more", "report.pdf"))
        self.assertFalse(auto_deliver.mentioned("data.png was used", "a.png"))
        self.assertFalse(auto_deliver.mentioned("the old report.pdf.bak", "report.pdf"))
        self.assertFalse(auto_deliver.mentioned("", "plot.png"))

    def test_the_results_are_the_named_files_outside_working_folders(self):
        made = [
            {"name": "volcano.png", "path": "C:/r/c1/volcano.png"},
            {"name": "draft_v1.png", "path": "C:/r/c1/draft_v1.png"},  # made on the way, not named
            {"name": "paper.pdf", "path": "C:/r/c1/downloads/paper.pdf"},  # named, but a download
            {"name": "plan.md", "path": "C:/r/c1/plan.md"},  # the plan is always in front on its own
            {"name": "volcano.png", "path": "C:/r/c1/volcano.png"},  # written twice: handed over once
        ]
        answer = "Result: volcano.png. I read paper.pdf and plan.md first."
        self.assertEqual(auto_deliver.pick_results(answer, made), ["C:/r/c1/volcano.png"])

    def test_an_answer_that_names_nothing_hands_over_nothing(self):
        self.assertEqual(auto_deliver.pick_results("Done.", [{"name": "a.csv", "path": "C:/r/a.csv"}]), [])


class OtherProjectsStayOut(unittest.TestCase):
    def test_notes_are_global_or_of_this_project_only(self):
        notes = [{"id": "g", "project_id": None}, {"id": "a", "project_id": "pa"}, {"id": "b", "project_id": "pb"}]
        self.assertEqual([n["id"] for n in session_bridge.scope_notes(notes, "pa")], ["g", "a"])
        self.assertEqual([n["id"] for n in session_bridge.scope_notes(notes, "quick")], ["g"])
        self.assertEqual([n["id"] for n in session_bridge.scope_notes(notes, None)], ["g"])

    def _hits(self):
        return [
            {"source": "kb", "id": "linked", "title": "Mine", "cosine": 0.6},
            {"source": "kb", "id": "other", "title": "Someone else's", "cosine": 0.9},
            {"source": "kb", "id": "weak", "title": "Linked but unrelated", "cosine": 0.1},
            {"source": "memory", "id": "n1", "title": "note", "cosine": 0.9},
        ]

    def test_only_items_linked_to_this_project_and_really_matching_are_shown(self):
        links = {"linked": [{"level": "project", "ref_id": "p1"}], "other": [{"level": "project", "ref_id": "p2"}], "weak": [{"level": "project", "ref_id": "p1"}]}
        with mock.patch.object(hybrid_memory, "hybrid_search", return_value=self._hits()), mock.patch("biomni_ui.store.kb.links_of", side_effect=lambda i: links.get(i, [])):
            self.assertEqual([h["id"] for h in hybrid_memory.project_kb_hits("q", "p1")], ["linked"])

    def test_a_quick_task_gets_no_library_items(self):
        with mock.patch.object(hybrid_memory, "hybrid_search", return_value=self._hits()) as search:
            self.assertEqual(hybrid_memory.project_kb_hits("q", None), [])
            self.assertEqual(hybrid_memory.project_kb_hits("q", "quick"), [])
            search.assert_not_called()


if __name__ == "__main__":
    unittest.main()
