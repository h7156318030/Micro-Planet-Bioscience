"""S6-4: pins are kept on the server. Migration 19 adds the column to a version-18 database; the list shows the pin; a pinned
conversation is never archived by the retention setting; the PATCH route pins and unpins."""

import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from biomni_ui.store import db_migrations
from biomni_ui.core import retention
from biomni_ui import server as srv
from biomni_ui.store.store import Store

DAY = 86400


class Migration19(unittest.TestCase):
    def test_a_version_18_database_gets_the_pin_column_and_keeps_its_rows(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            db = sqlite3.connect(Path(tmp) / "old.db")
            db.row_factory = sqlite3.Row
            db.execute("CREATE TABLE conversations (id TEXT PRIMARY KEY, title TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL, "
                       "project_id TEXT NOT NULL DEFAULT 'quick', notes TEXT NOT NULL DEFAULT '', archived INTEGER NOT NULL DEFAULT 0)")
            db.execute("INSERT INTO conversations (id, title, created, updated) VALUES ('c1', 'Kept', 1, 1)")
            db.execute("PRAGMA user_version = 18")
            db.commit()
            self.assertEqual(db_migrations.migrate(db), db_migrations.LATEST)
            row = db.execute("SELECT title, pinned FROM conversations WHERE id='c1'").fetchone()
            self.assertEqual((row["title"], row["pinned"]), ("Kept", 0))
            db.close()


class Pins(unittest.TestCase):
    def setUp(self):
        # the messaging hook (set when the server module is imported) must not run here: it reads the real messaging store
        from biomni_ui.store import store as store_module

        saved_hook = store_module.STATUS_HOOK
        store_module.STATUS_HOOK = None
        self.addCleanup(setattr, store_module, "STATUS_HOOK", saved_hook)
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.store = Store(Path(self._tmp.name) / "t.db")
        self.addCleanup(self.store.close)
        self.store.create_task("t1", "c1", "pinned question")
        self.store.create_task("t2", "c2", "plain question")
        self.store.set_status("t1", "done")
        self.store.set_status("t2", "done")

    def flags(self):
        return {r["id"]: r["pinned"] for r in self.store.list_conversations()}

    def test_pin_and_unpin(self):
        self.assertTrue(self.store.set_pinned("c1", True))
        self.assertEqual(self.flags(), {"c1": 1, "c2": 0})
        self.assertTrue(self.store.set_pinned("c1", False))
        self.assertEqual(self.flags(), {"c1": 0, "c2": 0})
        self.assertFalse(self.store.set_pinned("missing", True))

    def test_a_pinned_conversation_is_not_archived_by_the_retention_setting(self):
        now = time.time()
        self.store._run("UPDATE conversations SET updated=?", (now - 40 * DAY,))
        self.store.set_pinned("c1", True)
        self.assertEqual(retention.archive_old(self.store, "30", now), ["c2"])


class PinRoute(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.store = Store(Path(self._tmp.name) / "t.db")
        self.addCleanup(self.store.close)
        self.store.create_task("t1", "c1", "a question")
        patcher = mock.patch.object(srv, "store", self.store)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = TestClient(srv.app)

    def test_patch_pins_then_unpins(self):
        self.assertEqual(self.client.patch("/api/conversations/c1", json={"pinned": True}).status_code, 200)
        self.assertEqual([c["pinned"] for c in self.client.get("/api/conversations").json()], [1])
        self.assertEqual(self.client.patch("/api/conversations/c1", json={"pinned": False}).status_code, 200)
        self.assertEqual([c["pinned"] for c in self.client.get("/api/conversations").json()], [0])

    def test_pinning_an_unknown_conversation_is_404(self):
        self.assertEqual(self.client.patch("/api/conversations/missing", json={"pinned": True}).status_code, 404)


if __name__ == "__main__":
    unittest.main()
