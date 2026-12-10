"""Round 4, the community hub: the user's own score and note for a skill (kept on this computer), and the checks shown before an install
(no licence, archived, a repository not changed for a long time). The install policy itself is unchanged and is tested elsewhere."""

import json
import tempfile
import time
import unittest
from pathlib import Path

from biomni_ui.skills import hub


class Ratings(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved = hub.RATINGS
        hub.RATINGS = Path(self._tmp.name) / "hub_ratings.json"
        self.url = "https://github.com/example/skills/blob/main/a/SKILL.md"

    def tearDown(self):
        hub.RATINGS = self._saved
        self._tmp.cleanup()

    def test_a_score_and_note_are_kept_and_read_back(self):
        out = hub.set_rating(self.url, 4, "  useful   for QC  ")
        self.assertEqual(out["score"], 4)
        self.assertEqual(out["note"], "useful for QC")
        self.assertEqual(hub.ratings()[self.url]["score"], 4)
        self.assertTrue(json.loads(hub.RATINGS.read_text(encoding="utf-8")))

    def test_a_score_outside_one_to_five_is_refused(self):
        with self.assertRaises(ValueError):
            hub.set_rating(self.url, 6)
        with self.assertRaises(ValueError):
            hub.set_rating(self.url, 0)

    def test_only_https_addresses_are_kept(self):
        with self.assertRaises(ValueError):
            hub.set_rating("http://example.org/x", 3)
        with self.assertRaises(ValueError):
            hub.set_rating("", 3)

    def test_clearing_the_score_and_the_note_removes_the_entry(self):
        hub.set_rating(self.url, 2, "note")
        hub.set_rating(self.url, None, "")
        self.assertNotIn(self.url, hub.ratings())

    def test_a_note_alone_is_kept_without_a_score(self):
        out = hub.set_rating(self.url, None, "to read later")
        self.assertIsNone(out["score"])
        self.assertEqual(hub.ratings()[self.url]["note"], "to read later")

    def test_the_store_keeps_at_most_five_hundred_entries(self):
        for n in range(505):
            hub.set_rating(f"https://github.com/example/skills/blob/main/s{n}/SKILL.md", 3)
        self.assertLessEqual(len(hub.ratings()), 500)


class Warnings(unittest.TestCase):
    def test_a_skill_with_a_licence_a_live_repository_and_recent_changes_has_no_warning(self):
        item = {"license": "MIT", "archived": False, "last_changed": "2026-10-01T00:00:00Z"}
        self.assertEqual(hub.warnings_of(item, now=time.mktime((2026, 11, 12, 0, 0, 0, 0, 0, -1))), [])

    def test_no_licence_is_said_before_the_skill_is_added(self):
        out = hub.warnings_of({"license": "", "archived": False, "last_changed": ""})
        self.assertTrue(any("No licence" in w for w in out))

    def test_an_archived_repository_is_said(self):
        out = hub.warnings_of({"license": "MIT", "archived": True, "last_changed": "2026-10-01"})
        self.assertTrue(any("archived" in w for w in out))

    def test_a_repository_not_changed_for_two_years_is_said_with_its_date(self):
        now = time.mktime((2026, 11, 12, 0, 0, 0, 0, 0, -1))
        out = hub.warnings_of({"license": "MIT", "archived": False, "last_changed": "2023-03-01T10:00:00Z"}, now=now)
        self.assertTrue(any("2023-03-01" in w for w in out))

    def test_an_unreadable_date_is_not_a_warning(self):
        self.assertEqual(hub.warnings_of({"license": "MIT", "archived": False, "last_changed": "unknown"}), [])


if __name__ == "__main__":
    unittest.main()
