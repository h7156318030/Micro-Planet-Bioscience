"""Opening the store must not change tasks that are running in another process (the server marks them only when it starts)."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from biomni_ui.store.store import Store


class StartupMark(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "t.db"
        first = Store(self.path)
        first.close()
        con = sqlite3.connect(self.path)
        con.execute("CREATE TABLE IF NOT EXISTS tasks (id TEXT, conversation_id TEXT, prompt TEXT, created REAL, status TEXT)")
        con.execute("DELETE FROM tasks")
        con.execute("INSERT INTO tasks VALUES ('live', 'c', 'q', 0, 'running')")
        con.commit()
        con.close()

    def _status(self):
        con = sqlite3.connect(self.path)
        row = con.execute("SELECT status FROM tasks WHERE id='live'").fetchone()
        con.close()
        return row[0]

    def test_opening_the_store_leaves_a_running_task_alone(self):
        Store(self.path).close()
        self.assertEqual(self._status(), "running")

    def test_the_server_start_marks_it_interrupted(self):
        Store(self.path, mark_interrupted=True).close()
        self.assertEqual(self._status(), "interrupted")


if __name__ == "__main__":
    unittest.main()
