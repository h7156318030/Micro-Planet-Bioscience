"""U6: archiving conversations. Migration 18 adds the flag to an older database; archive and restore change only the flag (nothing is
deleted); the PATCH route accepts it; the office-text route refuses files outside the workspace."""

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from biomni_ui.store import db_migrations
from biomni_ui import server as srv
from biomni_ui.store.store import Store


class Migration18(unittest.TestCase):
    def test_older_database_gets_the_flag_and_keeps_its_rows(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            path = Path(tmp) / "old.db"
            db = sqlite3.connect(path)
            db.row_factory = sqlite3.Row
            # A version-17 conversations table: no archived column yet.
            db.execute("CREATE TABLE conversations (id TEXT PRIMARY KEY, title TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL, "
                       "project_id TEXT NOT NULL DEFAULT 'quick', notes TEXT NOT NULL DEFAULT '')")
            db.execute("INSERT INTO conversations (id, title, created, updated) VALUES ('c1', 'Old chat', 1, 1)")
            db.execute("PRAGMA user_version = 17")
            db.commit()
            self.assertEqual(db_migrations.migrate(db), db_migrations.LATEST)
            cols = {r[1] for r in db.execute("PRAGMA table_info(conversations)")}
            self.assertIn("archived", cols)
            row = db.execute("SELECT title, archived FROM conversations WHERE id='c1'").fetchone()
            self.assertEqual((row["title"], row["archived"]), ("Old chat", 0))
            db.close()


class ArchiveStore(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.store = Store(Path(self._tmp.name) / "t.db")
        self.addCleanup(self.store.close)
        self.store.create_task("t1", "c1", "First question")
        self.store.create_task("t2", "c2", "Second question")

    def flags(self):
        return {r["id"]: r["archived"] for r in self.store.list_conversations()}

    def test_archive_and_restore_only_change_the_flag(self):
        self.assertEqual(self.flags(), {"c1": 0, "c2": 0})
        self.assertTrue(self.store.set_archived("c1", True))
        self.assertEqual(self.flags(), {"c1": 1, "c2": 0})
        self.assertIsNotNone(self.store.get_conversation("c1"))  # still there, with its tasks
        self.assertTrue(self.store.set_archived("c1", False))
        self.assertEqual(self.flags(), {"c1": 0, "c2": 0})

    def test_unknown_conversation_is_reported(self):
        self.assertFalse(self.store.set_archived("nope", True))


class ArchiveRoute(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.store = Store(Path(self._tmp.name) / "t.db")
        self.addCleanup(self.store.close)
        self.store.create_task("t1", "c1", "A question")
        patcher = mock.patch.object(srv, "store", self.store)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = TestClient(srv.app)

    def test_patch_archives_then_restores(self):
        r = self.client.patch("/api/conversations/c1", json={"archived": True})
        self.assertEqual(r.status_code, 200)
        self.assertEqual([c["archived"] for c in self.client.get("/api/conversations").json()], [1])
        r = self.client.patch("/api/conversations/c1", json={"archived": False})
        self.assertEqual(r.status_code, 200)
        self.assertEqual([c["archived"] for c in self.client.get("/api/conversations").json()], [0])

    def test_patch_unknown_conversation_is_404(self):
        r = self.client.patch("/api/conversations/missing", json={"archived": True})
        self.assertEqual(r.status_code, 404)

    def test_office_text_refuses_a_path_outside_the_workspace(self):
        r = self.client.get("/api/office-text", params={"p": "C:/Windows/win.ini"})
        self.assertEqual(r.status_code, 404)


if __name__ == "__main__":
    unittest.main()
