"""S5-2: the version numbers the health route reports come from one place each, and they agree with the code that defines them.

- schema: the database migration number (db_migrations.LATEST), which is also what a migrated database records;
- data_schema: the shape of the files in ui_data (versioning.SCHEMA), a separate number on purpose.
"""

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from biomni_ui.store import db_migrations, versioning
from biomni_ui import server as srv


class VersionSources(unittest.TestCase):
    def test_health_reports_the_database_migration_as_schema(self):
        with mock.patch.object(srv, "setup_problem", return_value=None):
            body = TestClient(srv.app).get("/api/health").json()
        self.assertEqual(body["schema"], db_migrations.LATEST)
        self.assertEqual(body["data_schema"], versioning.SCHEMA)
        self.assertEqual(body["api"], versioning.API)

    def test_a_migrated_database_records_the_same_number(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            db = sqlite3.connect(Path(tmp) / "t.db")
            # A fresh database: create the oldest tables, then run every migration.
            db.execute("CREATE TABLE conversations (id TEXT PRIMARY KEY, title TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL)")
            db.commit()
            self.assertEqual(db_migrations.migrate(db), db_migrations.LATEST)
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], db_migrations.LATEST)
            db.close()


if __name__ == "__main__":
    unittest.main()
