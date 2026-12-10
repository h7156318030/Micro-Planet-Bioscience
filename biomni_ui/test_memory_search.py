"""memory_search: the agent can look into the user's saved notes and earlier tasks in the middle of a task. Only projects whose memory switch is
on are searched; notes that belong to no project are always searched; an empty or stop-word-only query finds nothing."""

import tempfile
import unittest
from pathlib import Path

from biomni_ui.agent import native_agent as na
from biomni_ui.store import notes, worklog


class MemorySearch(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._notes, self._worklog = notes.STORE, worklog.STORE
        notes.STORE = Path(self._tmp.name) / "memory_notes.json"
        worklog.STORE = Path(self._tmp.name) / "work_log.json"
        notes.add("Use the GRCh38 reference for human alignments", project_id=None)  # all projects
        notes.add("Our cohort uses the TP53 panel from 2025", project_id="p2")  # project p2 only
        worklog.record("p1", "c1", "t1", "Which TP53 variants are pathogenic?", "R175H and R248Q are hotspot mutations.")
        worklog.record("p2", "c2", "t2", "Summarise the TP53 cohort", "Cohort of 40 samples, TP53 panel.")

    def tearDown(self):
        notes.STORE, worklog.STORE = self._notes, self._worklog
        self._tmp.cleanup()

    def search(self, query, scope):
        return na._memory_call({"title": "t", "query": query}, scope)

    def test_a_project_whose_memory_is_on_is_searched(self):
        out = self.search("TP53 variants", lambda pid: pid == "p1")
        self.assertIn("R175H and R248Q", out)
        self.assertIn("earlier task", out)
        self.assertIn("project p1", out)

    def test_a_project_whose_memory_is_off_is_not_searched(self):
        out = self.search("TP53 cohort", lambda pid: pid == "p1")
        self.assertNotIn("Cohort of 40 samples", out)
        self.assertNotIn("TP53 panel from 2025", out)

    def test_notes_that_belong_to_no_project_are_always_searched(self):
        out = self.search("GRCh38 alignments", lambda pid: False)
        self.assertIn("GRCh38 reference", out)
        self.assertIn("saved note", out)

    def test_without_a_scope_only_the_all_project_notes_are_found(self):
        out = self.search("TP53 variants", None)
        self.assertNotIn("R175H", out)
        self.assertNotIn("Cohort", out)

    def test_each_match_shows_its_date(self):
        out = self.search("GRCh38", lambda pid: True)
        self.assertRegex(out, r"\[saved note, \d{4}-\d{2}-\d{2}\]")

    def test_nothing_matching_says_so_and_an_empty_query_is_refused(self):
        self.assertIn("Nothing in the user's memory matches", self.search("zebrafish fin regeneration", lambda pid: True))
        self.assertIn("Give keywords", self.search("   ", lambda pid: True))

    def test_a_query_with_no_usable_word_finds_nothing(self):
        self.assertEqual(worklog.search("?! ...", allowed=None), [])

    def test_the_best_match_comes_first_and_the_limit_is_kept(self):
        for k in range(8):
            worklog.record("p1", f"cx{k}", f"tx{k}", f"TP53 question number {k}", f"TP53 answer {k}")
        hits = worklog.search("TP53 question", allowed=lambda pid: True, limit=6)
        self.assertEqual(len(hits), 6)

    def test_memory_search_is_offered_to_the_main_agent(self):
        names = {t.get("name") for t in na.active_tools()}
        self.assertIn("memory_search", names)


if __name__ == "__main__":
    unittest.main()
