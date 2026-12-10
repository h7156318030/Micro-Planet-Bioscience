import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.papers import papers as P
from biomni_ui.store import db_migrations


class Trash(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.file = Path(self._tmp.name) / "app.db"
        db = sqlite3.connect(self.file)
        db_migrations.migrate(db)
        db.close()

        def connect():
            c = sqlite3.connect(self.file)
            c.row_factory = sqlite3.Row
            return c

        patch = mock.patch.object(P.notes, "_connect", side_effect=connect)
        patch.start()
        self.addCleanup(patch.stop)
        patch_index = mock.patch.object(P, "_unindex", lambda pid: None)
        patch_index.start()
        self.addCleanup(patch_index.stop)
        patch_add = mock.patch.object(P, "_index", lambda pid: None)
        patch_add.start()
        self.addCleanup(patch_add.stop)

    def add(self, pid, title="A paper"):
        db = P.notes._connect()
        db.execute(
            "INSERT INTO papers (id, key, title, status, added, updated) VALUES (?,?,?,?,?,?)",
            (pid, "key-" + pid, title, "to_read", 1.0, 1.0),
        )
        db.commit()
        db.close()

    def test_a_trashed_paper_leaves_the_list_and_the_counts(self):
        self.add("p1")
        self.add("p2")
        self.assertTrue(P.trash("p1"))
        self.assertEqual([p["id"] for p in P.list_papers()], ["p2"])
        self.assertEqual(P.counts()["all"] if "all" in P.counts() else sum(P.counts().values()), 1)

    def test_the_trash_lists_what_was_moved_there(self):
        self.add("p1")
        P.trash("p1")
        self.assertEqual([p["id"] for p in P.list_trash()], ["p1"])

    def test_restore_brings_the_paper_back(self):
        self.add("p1")
        P.trash("p1")
        self.assertTrue(P.restore("p1"))
        self.assertEqual([p["id"] for p in P.list_papers()], ["p1"])
        self.assertEqual(P.list_trash(), [])

    def test_trashing_twice_or_restoring_a_live_paper_changes_nothing(self):
        self.add("p1")
        self.assertTrue(P.trash("p1"))
        self.assertFalse(P.trash("p1"))
        self.assertFalse(P.restore("missing"))
        P.restore("p1")
        self.assertFalse(P.restore("p1"))

    def test_emptying_the_trash_for_good_removes_the_record(self):
        self.add("p1")
        P.trash("p1")
        self.assertTrue(P.remove("p1"))
        self.assertEqual(P.list_trash(), [])
        self.assertFalse(P.remove("p1"))


if __name__ == "__main__":
    unittest.main()
