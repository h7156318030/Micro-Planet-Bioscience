"""S6-3: the task list's retention. Old conversations are archived, never deleted; a running one is never archived; "forever" keeps
everything; an unknown setting is read as "forever"."""

import tempfile
import time
import unittest
from pathlib import Path

from biomni_ui.core import prefs, retention
from biomni_ui.store.store import Store

DAY = 86400


class Choices(unittest.TestCase):
    def test_days_for_each_setting(self):
        self.assertEqual(retention.days_of("30"), 30)
        self.assertEqual(retention.days_of("90"), 90)
        self.assertIsNone(retention.days_of("forever"))
        self.assertIsNone(retention.days_of("7"))

    def test_the_preference_keeps_a_known_value_and_falls_back_for_others(self):
        self.assertEqual(prefs.clean({"prefs": {"history_keep": "60"}})["prefs"]["history_keep"], "60")
        self.assertEqual(prefs.clean({"prefs": {"history_keep": "7"}})["prefs"]["history_keep"], "forever")
        self.assertEqual(prefs.DEFAULTS["prefs"]["history_keep"], "forever")


class Archiving(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.store = Store(Path(self._tmp.name) / "t.db")
        self.addCleanup(self.store.close)
        self.now = time.time()
        self.store.create_task("t-old", "c-old", "an old question")
        self.store.create_task("t-new", "c-new", "a new question")
        self.store.create_task("t-run", "c-run", "an old question still running")
        self.store._run("UPDATE conversations SET updated=? WHERE id IN ('c-old', 'c-run')", (self.now - 40 * DAY,))
        # a task starts as running in the schema: the finished ones are marked done, as a finished task is in the app
        self.store.set_status("t-old", "done")
        self.store.set_status("t-new", "done")
        self.store.set_status("t-run", "running")

    def archived(self):
        return {r["id"]: r["archived"] for r in self.store.list_conversations()}

    def test_only_old_finished_conversations_are_archived(self):
        ids = retention.archive_old(self.store, "30", self.now)
        self.assertEqual(ids, ["c-old"])
        self.assertEqual(self.archived(), {"c-old": 1, "c-new": 0, "c-run": 0})

    def test_nothing_is_deleted(self):
        retention.archive_old(self.store, "30", self.now)
        self.assertEqual(len(self.store.list_conversations()), 3)
        self.assertIsNotNone(self.store.get_conversation("c-old"))

    def test_forever_archives_nothing(self):
        self.assertEqual(retention.archive_old(self.store, "forever", self.now), [])
        self.assertEqual(self.archived(), {"c-old": 0, "c-new": 0, "c-run": 0})

    def test_a_longer_window_keeps_the_old_one(self):
        self.assertEqual(retention.archive_old(self.store, "60", self.now), [])


if __name__ == "__main__":
    unittest.main()
