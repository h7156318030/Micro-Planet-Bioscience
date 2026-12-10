import sqlite3
import tempfile
import unittest
from pathlib import Path

from biomni_ui.store import db_migrations as m


class PaperMigrations(unittest.TestCase):
    def test_a_fresh_database_has_every_paper_column_and_the_latest_version(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            db = sqlite3.connect(Path(d) / "app.db")
            self.assertEqual(m.migrate(db), m.LATEST)
            cols = m._columns(db, "papers")
            for name in ("pmcid", "pdf_path", "pdf_source", "pdf_note", "zotero_key", "text_path"):
                self.assertIn(name, cols)
            self.assertTrue(db.execute("SELECT 1 FROM sqlite_master WHERE name = 'paper_links'").fetchone())
            db.close()

    def test_the_text_column_can_be_added_to_a_database_that_is_already_at_version_10(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            db = sqlite3.connect(Path(d) / "app.db")
            m.migrate(db)
            db.execute("ALTER TABLE papers DROP COLUMN text_path")  # what a database that ran version 10 without it looks like
            db.execute("PRAGMA user_version = 10")
            self.assertEqual(m.migrate(db), m.LATEST)
            self.assertIn("text_path", m._columns(db, "papers"))
            db.close()


if __name__ == "__main__":
    unittest.main()
