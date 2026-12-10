"""P7: the data folder is the program's ui_data folder until a folder is chosen; a chosen folder is split into data, library and work."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.core import paths


class Layout(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.pointer = Path(self._tmp.name) / "ui_data" / "data_root.json"
        self._patch = mock.patch.object(paths, "POINTER", self.pointer)
        self._patch.start()

    def tearDown(self):
        self._patch.stop()
        self._tmp.cleanup()

    def test_with_no_pointer_everything_stays_where_it_always_was(self):
        self.assertTrue(paths.is_default())
        self.assertEqual(paths.data_root(), paths.PROGRAM / "ui_data")
        self.assertEqual(paths.data_dir(), paths.PROGRAM / "ui_data")
        self.assertEqual(paths.library_dir(), paths.PROGRAM / "ui_data")
        self.assertEqual(paths.work_dir(), paths.PROGRAM.parent / "workspace")

    def test_a_chosen_folder_is_split_into_data_library_and_work(self):
        chosen = Path(self._tmp.name) / "Biomni-Data"
        paths.set_root(str(chosen))
        self.assertFalse(paths.is_default())
        self.assertEqual(paths.data_root(), chosen)
        self.assertEqual(paths.data_dir(), chosen / "data")
        self.assertEqual(paths.library_dir(), chosen / "library")
        self.assertEqual(paths.work_dir(), chosen / "work")

    def test_recording_a_folder_moves_nothing(self):
        old = paths.PROGRAM / "ui_data"
        before = sorted(p.name for p in old.iterdir()) if old.exists() else []
        paths.set_root(str(Path(self._tmp.name) / "Biomni-Data"))
        after = sorted(p.name for p in old.iterdir()) if old.exists() else []
        self.assertEqual(before, after)

    def test_a_relative_folder_or_one_inside_the_program_is_refused(self):
        with self.assertRaises(ValueError):
            paths.set_root("relative/folder")
        with self.assertRaises(ValueError):
            paths.set_root(str(paths.PROGRAM / "inside-the-program"))

    def test_a_broken_pointer_falls_back_to_the_default(self):
        self.pointer.parent.mkdir(parents=True, exist_ok=True)
        self.pointer.write_text("{not json", encoding="utf-8")
        self.assertTrue(paths.is_default())
        self.pointer.write_text(json.dumps({"root": "relative"}), encoding="utf-8")
        self.assertTrue(paths.is_default())

    def test_clearing_returns_to_the_default(self):
        paths.set_root(str(Path(self._tmp.name) / "Biomni-Data"))
        paths.clear_root()
        self.assertTrue(paths.is_default())


if __name__ == "__main__":
    unittest.main()
