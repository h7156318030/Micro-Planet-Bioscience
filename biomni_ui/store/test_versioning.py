import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.store import versioning


class Schema(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        (self.root / "pyproject.toml").write_text('[project]\nname = "x"\nversion = "2026.11.06.2"\n', encoding="utf-8")
        self.data = self.root / "ui_data"

    def test_the_app_version_is_read_from_pyproject(self):
        self.assertEqual(versioning.app_version(self.root), "2026.11.06.2")
        self.assertEqual(versioning.app_version(self.root / "missing"), "0.0.0")

    def test_an_empty_data_folder_is_new_and_gets_the_current_schema(self):
        self.data.mkdir()
        out = versioning.migrate(self.data)
        self.assertEqual(out["ran"], [])
        self.assertEqual(versioning.read_schema(self.data), versioning.SCHEMA)
        self.assertIsNone(out["backup"])

    def test_data_from_before_versioning_is_schema_one_and_is_recorded(self):
        self.data.mkdir()
        (self.data / "settings.json").write_text("{}", encoding="utf-8")
        self.assertEqual(versioning.stored_schema(self.data), 1)
        versioning.migrate(self.data)
        self.assertEqual(versioning.read_schema(self.data), 1)

    def test_data_from_a_newer_version_is_refused(self):
        self.data.mkdir()
        versioning.write_schema(self.data, versioning.SCHEMA + 5)
        with self.assertRaises(RuntimeError):
            versioning.migrate(self.data)

    def test_a_migration_runs_once_after_a_backup_and_then_is_a_no_op(self):
        self.data.mkdir()
        (self.data / "items.json").write_text(json.dumps({"names": "a,b"}), encoding="utf-8")
        versioning.write_schema(self.data, 1)

        def to_list(data_root: Path) -> None:
            p = data_root / "items.json"
            doc = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(doc.get("names"), str):
                doc["names"] = doc["names"].split(",")
                p.write_text(json.dumps(doc), encoding="utf-8")

        with mock.patch.dict(versioning._MIGRATIONS, {}, clear=True), mock.patch.object(versioning, "SCHEMA", 2):
            versioning.migration(to=2, description="names become a list")(to_list)
            first = versioning.migrate(self.data)
            second = versioning.migrate(self.data)
        self.assertEqual([r["to"] for r in first["ran"]], [2])
        self.assertTrue(Path(first["backup"]).is_dir())
        self.assertEqual(json.loads((self.data / "items.json").read_text(encoding="utf-8")), {"names": ["a", "b"]})
        self.assertEqual(second["ran"], [])
        self.assertEqual(versioning.read_schema(self.data), 2)

    def test_a_failed_migration_restores_the_backup_and_keeps_the_old_schema(self):
        self.data.mkdir()
        (self.data / "keep.json").write_text("original", encoding="utf-8")
        versioning.write_schema(self.data, 1)

        def broken(data_root: Path) -> None:
            (data_root / "keep.json").write_text("half-written", encoding="utf-8")
            raise RuntimeError("disk full")

        with mock.patch.dict(versioning._MIGRATIONS, {}, clear=True), mock.patch.object(versioning, "SCHEMA", 2):
            versioning.migration(to=2, description="broken")(broken)
            with self.assertRaises(RuntimeError):
                versioning.migrate(self.data)
        self.assertEqual((self.data / "keep.json").read_text(encoding="utf-8"), "original")
        self.assertEqual(versioning.read_schema(self.data), 1)

    def test_the_backup_leaves_out_backups_and_short_lived_request_files(self):
        self.data.mkdir()
        (self.data / "settings.json").write_text("{}", encoding="utf-8")
        (self.data / "backups").mkdir()
        (self.data / "permission_requests").mkdir()
        (self.data / "permission_requests" / "r.json").write_text("{}", encoding="utf-8")
        target = versioning.snapshot(self.data, 1, 2, backups=self.data / "backups")
        self.assertTrue((target / "settings.json").is_file())
        self.assertFalse((target / "permission_requests").exists())
        self.assertFalse((target / "backups").exists())

    def test_a_migration_cannot_be_registered_twice(self):
        with mock.patch.dict(versioning._MIGRATIONS, {}, clear=True):
            versioning.migration(to=2, description="a")(lambda d: None)
            with self.assertRaises(ValueError):
                versioning.migration(to=2, description="b")(lambda d: None)


if __name__ == "__main__":
    unittest.main()
