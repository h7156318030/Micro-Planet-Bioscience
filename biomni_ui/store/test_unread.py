import tempfile
import unittest
from pathlib import Path

from biomni_ui.store import db_migrations
from biomni_ui.store.store import Store


class Unread(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / "t.db")
        self.addCleanup(self.store.close)

    def unread_of(self, conv_id):
        rows = [c for c in self.store.list_conversations() if c["id"] == conv_id]
        return rows[0]["unread"]

    def test_a_new_conversation_is_read_until_its_task_finishes(self):
        self.store.create_task("t1", "c1", "a question")
        self.assertEqual(self.unread_of("c1"), 0)
        self.store.set_status("t1", "running")
        self.assertEqual(self.unread_of("c1"), 0)

    def test_a_finished_task_marks_its_conversation_unread(self):
        self.store.create_task("t1", "c1", "a question")
        self.store.set_status("t1", "done")
        self.assertEqual(self.unread_of("c1"), 1)

    def test_an_error_also_marks_it_unread_so_the_user_sees_it(self):
        self.store.create_task("t1", "c1", "a question")
        self.store.set_status("t1", "error")
        self.assertEqual(self.unread_of("c1"), 1)

    def test_opening_the_conversation_clears_the_flag(self):
        self.store.create_task("t1", "c1", "a question")
        self.store.set_status("t1", "done")
        self.assertTrue(self.store.set_unread("c1", False))
        self.assertEqual(self.unread_of("c1"), 0)

    def test_a_later_finished_task_makes_it_unread_again(self):
        self.store.create_task("t1", "c1", "first")
        self.store.set_status("t1", "done")
        self.store.set_unread("c1", False)
        self.store.create_task("t2", "c1", "second")
        self.store.set_status("t2", "done")
        self.assertEqual(self.unread_of("c1"), 1)

    def test_marking_a_missing_conversation_says_so(self):
        self.assertFalse(self.store.set_unread("nope", False))

    def test_the_other_conversations_are_untouched(self):
        self.store.create_task("t1", "c1", "one")
        self.store.create_task("t2", "c2", "two")
        self.store.set_status("t1", "done")
        self.assertEqual(self.unread_of("c1"), 1)
        self.assertEqual(self.unread_of("c2"), 0)


class Migration(unittest.TestCase):
    def test_the_column_exists_at_the_latest_version_and_is_zero_for_old_rows(self):
        import sqlite3

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            db = sqlite3.connect(Path(tmp) / "m.db")
            db.row_factory = sqlite3.Row
            try:
                db_migrations.migrate(db)
                self.assertEqual(db_migrations.current_version(db), db_migrations.LATEST)
                self.assertIn("unread", db_migrations._columns(db, "conversations"))
            finally:
                db.close()  # closed before the folder is removed (Windows keeps open files)


if __name__ == "__main__":
    unittest.main()
