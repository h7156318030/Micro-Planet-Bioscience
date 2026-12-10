"""The private-data guard: commands and readers that name the application's own files are refused. This is a weak text
check (documented in docs/SANDBOX_EVALUATION.md); the tests show what it does and does not stop."""

import tempfile
import unittest
from pathlib import Path

from biomni_ui.agent import native_agent as na
from biomni_ui import office


class ShellGuard(unittest.TestCase):
    def test_commands_naming_private_files_are_refused_before_running(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            for cmd in ["cat ui_data/providers.json", "ls ui_data/secrets/", "cp .env out.txt", "head ui_data/chatgpt_auth.json"]:
                with self.subTest(cmd=cmd):
                    self.assertTrue(na.run_bash(cmd, Path(d)).startswith("Refused"))

    def test_ordinary_commands_are_not_refused(self):
        self.assertIsNone(na.PRIVATE_PATH.search("python analyse.py data.csv"))
        self.assertIsNone(na.PRIVATE_PATH.search("ls -la results/"))


class OfficeGuard(unittest.TestCase):
    def test_reading_a_private_file_is_refused(self):
        root = Path(office.__file__).resolve().parent.parent
        private = root / "ui_data" / "secrets" / "chatgpt_auth.bin"
        self.assertTrue(office.read_office(str(private)).startswith("Refused"))

    def test_reading_an_ordinary_missing_file_still_says_not_found(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            self.assertTrue(office.read_office(str(Path(d) / "missing.docx")).startswith("File not found"))


if __name__ == "__main__":
    unittest.main()
