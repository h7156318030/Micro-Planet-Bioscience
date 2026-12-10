import os
import tempfile
import unittest
from pathlib import Path

from biomni_ui.core import logs, storage


class Usage(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _write(self, rel, n):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x" * n)

    def test_a_missing_folder_reports_zero(self):
        out = storage.usage(self.root / "nope")
        self.assertEqual(out, {"total_bytes": 0, "items": []})

    def test_files_are_grouped_and_sorted_largest_first(self):
        self._write("biomni_ui.db", 100)
        self._write("biomni_ui.db-wal", 50)
        self._write("backend-1.out.log", 30)
        self._write("browser_profile/Default/cache.bin", 900)
        self._write("notes.txt", 10)
        out = storage.usage(self.root)
        by_key = {i["key"]: i for i in out["items"]}
        self.assertEqual(by_key["database"]["bytes"], 150)
        self.assertEqual(by_key["database"]["files"], 2)
        self.assertEqual(by_key["logs"]["bytes"], 30)
        self.assertEqual(by_key["browser"]["bytes"], 900)
        self.assertEqual(by_key["other"]["bytes"], 10)
        self.assertEqual([i["key"] for i in out["items"]], ["browser", "database", "logs", "other"])
        self.assertEqual(out["total_bytes"], 1090)

    def test_unknown_folders_fall_into_other(self):
        self._write("some_new_folder/a.dat", 7)
        out = storage.usage(self.root)
        self.assertEqual(out["items"], [{"key": "other", "label": storage.LABELS["other"], "bytes": 7, "files": 1}])

    @unittest.skipUnless(hasattr(os, "symlink"), "symlinks not available")
    def test_symlinks_are_not_followed(self):
        outside = Path(tempfile.mkdtemp())
        (outside / "big.bin").write_bytes(b"x" * 5000)
        link = self.root / "link"
        try:
            os.symlink(outside, link, target_is_directory=True)
        except OSError:
            self.skipTest("cannot create symlinks here (no privilege)")
        out = storage.usage(self.root)
        self.assertEqual(out["total_bytes"], 0)


class Logs(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_only_log_files_are_listed_newest_first(self):
        (self.root / "old.log").write_text("a\n", encoding="utf-8")
        os.utime(self.root / "old.log", (1000, 1000))
        (self.root / "new.log").write_text("b\n", encoding="utf-8")
        os.utime(self.root / "new.log", (2000, 2000))
        (self.root / "data.json").write_text("{}", encoding="utf-8")
        names = [r["name"] for r in logs.list_logs(self.root)]
        self.assertEqual(names, ["new.log", "old.log"])

    def test_a_missing_folder_lists_nothing(self):
        self.assertEqual(logs.list_logs(self.root / "missing"), [])

    def test_tail_returns_the_last_lines(self):
        (self.root / "app.log").write_text("\n".join(f"line {i}" for i in range(10)), encoding="utf-8")
        out = logs.tail(self.root, "app.log", lines=3)
        self.assertEqual(out["lines"], ["line 7", "line 8", "line 9"])
        self.assertTrue(out["truncated"])

    def test_a_large_file_is_read_from_the_end_only(self):
        big = "\n".join(f"row {i:08d} " + "x" * 80 for i in range(20000))  # about 2 MB
        (self.root / "big.log").write_text(big, encoding="utf-8")
        out = logs.tail(self.root, "big.log", lines=5)
        self.assertEqual(out["lines"][-1], big.splitlines()[-1])
        self.assertTrue(all(line.startswith("row ") for line in out["lines"]))
        self.assertTrue(out["truncated"])

    def test_names_that_point_elsewhere_are_refused(self):
        (self.root / "app.log").write_text("x", encoding="utf-8")
        for bad in ["../secret.log", "..\\secret.log", "sub/app.log", "app.txt", "", ".hidden.log"]:
            with self.subTest(name=bad):
                with self.assertRaises(logs.UnknownLog):
                    logs.tail(self.root, bad)

    def test_a_missing_log_is_refused(self):
        with self.assertRaises(logs.UnknownLog):
            logs.tail(self.root, "absent.log")


if __name__ == "__main__":
    unittest.main()
