"""Unit tests for the optional Biomni Data Lake store manager."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.store import data_lake


class DataLakeStoreTests(unittest.TestCase):
    def test_set_dir_and_status_reflect_local_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg_file = tmp_path / "cfg.json"
            lake_dir = tmp_path / "lake"
            lake_dir.mkdir()
            (lake_dir / "gene_info.parquet").write_bytes(b"abc123")
            (lake_dir / "omim.parquet").write_bytes(b"xyz")

            with mock.patch.object(data_lake, "CONFIG_PATH", cfg_file), mock.patch.object(data_lake, "_notify_sdk"):
                data_lake.set_dir(str(lake_dir))
                st = data_lake.status()
                self.assertEqual(Path(st["dir"]), lake_dir)
                self.assertEqual(st["file_count"], 2)
                self.assertEqual(st["size_bytes"], 9)
                starter = next(p for p in st["packs"] if p["id"] == "starter")
                self.assertEqual(starter["installed_count"], 2)
                self.assertEqual(starter["total_count"], 3)
                self.assertFalse(starter["ready"])

                # Clearing override removes custom_dir cleanly
                data_lake.set_dir("")
                st2 = data_lake.status()
                self.assertEqual(st2["custom_dir"], "")

    def test_rejects_relative_dir_and_unknown_pack(self) -> None:
        with self.assertRaises(ValueError):
            data_lake.set_dir("relative/path")
        with self.assertRaises(ValueError):
            data_lake.start_download("nonexistent_pack")


if __name__ == "__main__":
    unittest.main()
