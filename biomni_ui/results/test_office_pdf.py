"""Office files drawn as pages: converted once and kept; refused for other kinds; a clear error when LibreOffice is missing (the page then shows the text)."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from biomni_ui.results import office_pdf


class Convert(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.docx = self.root / "report.docx"
        self.docx.write_bytes(b"not really a docx: the converter is a stand-in")
        self.cache = self.root / "cache"

    def fake_soffice(self, calls):
        def run(cmd, **kw):
            calls.append(cmd)
            outdir = Path(cmd[cmd.index("--outdir") + 1])
            (outdir / (Path(cmd[-1]).stem + ".pdf")).write_bytes(b"%PDF-1.4 pages")
            return SimpleNamespace(returncode=0)

        return run

    def test_a_file_is_converted_once_and_the_pdf_is_kept(self):
        calls = []
        with mock.patch.object(office_pdf.deck_render, "find_soffice", return_value="soffice"), mock.patch.object(subprocess, "run", self.fake_soffice(calls)):
            first = office_pdf.to_pdf(self.docx, self.cache)
            second = office_pdf.to_pdf(self.docx, self.cache)
        self.assertEqual(first, second)
        self.assertEqual(first.read_bytes()[:4], b"%PDF")
        self.assertEqual(len(calls), 1)

    def test_a_changed_file_is_converted_again(self):
        calls = []
        with mock.patch.object(office_pdf.deck_render, "find_soffice", return_value="soffice"), mock.patch.object(subprocess, "run", self.fake_soffice(calls)):
            a = office_pdf.to_pdf(self.docx, self.cache)
            self.docx.write_bytes(b"edited, and longer than before")
            b = office_pdf.to_pdf(self.docx, self.cache)
        self.assertNotEqual(a, b)
        self.assertEqual(len(calls), 2)

    def test_other_kinds_and_missing_files_are_refused(self):
        (self.root / "notes.txt").write_text("hi")
        with self.assertRaises(ValueError):
            office_pdf.to_pdf(self.root / "notes.txt", self.cache)
        with self.assertRaises(ValueError):
            office_pdf.to_pdf(self.root / "gone.docx", self.cache)

    def test_without_libreoffice_the_error_says_what_is_shown_instead(self):
        with mock.patch.object(office_pdf.deck_render, "find_soffice", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "text of the file"):
                office_pdf.to_pdf(self.docx, self.cache)

    def test_a_failed_conversion_is_an_error_not_an_empty_file(self):
        with mock.patch.object(office_pdf.deck_render, "find_soffice", return_value="soffice"), mock.patch.object(subprocess, "run", return_value=SimpleNamespace(returncode=1)):
            with self.assertRaises(RuntimeError):
                office_pdf.to_pdf(self.docx, self.cache)
        self.assertFalse(list(self.cache.glob("*.pdf")))


if __name__ == "__main__":
    unittest.main()
