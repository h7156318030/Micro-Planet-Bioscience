"""The notebook's Python choice: stored in ui_data/runtime.json, only programs found on this computer and only ones that run,
and a changed choice restarts the Python session at its next step."""

import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.core import interpreters
from biomni_ui.tools import pykernel


class ChoiceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.other = self.dir / "python-other.exe"
        self.other.write_text("", encoding="utf-8")
        for patch in (
            mock.patch.object(interpreters, "STORE", self.dir / "runtime.json"),
            mock.patch.object(interpreters, "_version", return_value="3.12.0"),
            mock.patch.object(interpreters, "_candidates", return_value=[sys.executable, str(self.other)]),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def test_without_a_choice_the_default_is_used(self):
        self.assertEqual(interpreters.selected_python(), interpreters.default_python())

    def test_a_listed_python_that_runs_is_saved_and_used(self):
        self.assertEqual(interpreters.choose(str(self.other)), str(self.other))
        self.assertEqual(interpreters.selected_python(), str(self.other))
        self.assertTrue((self.dir / "runtime.json").is_file())

    def test_a_path_that_is_not_listed_is_refused_and_nothing_changes(self):
        with self.assertRaises(ValueError):
            interpreters.choose(str(self.dir / "not-found.exe"))
        self.assertEqual(interpreters.selected_python(), interpreters.default_python())

    def test_a_listed_python_that_does_not_run_is_refused(self):
        with mock.patch.object(interpreters, "_version", return_value=None), self.assertRaises(ValueError):
            interpreters.choose(str(self.other))
        self.assertEqual(interpreters.selected_python(), interpreters.default_python())

    def test_no_path_goes_back_to_the_default(self):
        interpreters.choose(str(self.other))
        interpreters.choose(None)
        self.assertEqual(interpreters.selected_python(), interpreters.default_python())

    def test_a_chosen_python_that_was_removed_falls_back_to_the_default(self):
        interpreters.choose(str(self.other))
        self.other.unlink()
        self.assertEqual(interpreters.selected_python(), interpreters.default_python())

    def test_the_list_marks_the_chosen_python_as_current(self):
        interpreters.choose(str(self.other))
        items = {i["path"]: i for i in interpreters.list_interpreters()}
        self.assertTrue(items[str(self.other)]["current"])
        self.assertFalse(items[sys.executable]["current"])


class FakeKernel:
    """Stands in for the subprocess: remembers which Python it was started with."""

    def __init__(self, cwd, session=""):
        self.exe = interpreters.selected_python()
        self.last_used = time.time()
        self.killed = False

    def alive(self):
        return True

    def kill(self):
        self.killed = True


class SessionKernelTests(unittest.TestCase):
    def test_a_changed_choice_starts_the_session_fresh_at_its_next_step(self):
        with mock.patch.object(pykernel, "Kernel", FakeKernel):
            pool = pykernel.Pool()
            with mock.patch.object(interpreters, "selected_python", return_value="A"):
                first, reset = pool.get("s", Path("."))
                self.assertEqual(first.exe, "A")
                self.assertFalse(reset)
                again, reset = pool.get("s", Path("."))
                self.assertIs(again, first)
                self.assertFalse(reset)
            with mock.patch.object(interpreters, "selected_python", return_value="B"):
                second, reset = pool.get("s", Path("."))
            self.assertIsNot(second, first)
            self.assertEqual(second.exe, "B")
            self.assertTrue(first.killed)
            self.assertTrue(reset)


if __name__ == "__main__":
    unittest.main()
