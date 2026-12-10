"""Listed software is marked installed only when it is, a missing one is offered only what can be done, and nothing is installed that was not looked up first."""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest import mock

from biomni_ui.store import availability as av

SOFTWARE = {"scanpy": "[Python Package] x", "pysam": "[Python Package] x", "pymzml": "x", "DESeq2": "[R Package] x", "WGCNA": "[R Package] x", "samtools": "[CLI Tool] x"}
DATA = {"here.parquet": "d", "gone.pkl": "d"}


class Measure(unittest.TestCase):
    def setUp(self):
        saved = dict(av._cache)
        self.addCleanup(lambda: av._cache.update(saved))
        av._cache.update(rows=None, at=0.0)
        patches = [mock.patch.object(av, "_lists", lambda: (SOFTWARE, DATA)), mock.patch.object(av, "_python_have", lambda names: {"scanpy"}),
                   mock.patch.object(av, "_r_have", lambda names: {"DESeq2"}), mock.patch.object(av.shutil, "which", lambda name: None),
                   mock.patch.object(av, "data_folder", lambda: mock.MagicMock(__truediv__=lambda s, n: SimpleNamespace(exists=lambda: n == "here.parquet")))]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.rows = {r["name"]: r for r in av.rows()}

    def test_installed_and_missing_are_told_apart(self):
        self.assertEqual({n for n, r in self.rows.items() if r["installed"]}, {"scanpy", "DESeq2", "here.parquet"})

    def test_each_missing_one_gets_only_what_can_be_done(self):
        self.assertEqual(self.rows["pymzml"]["method"], "pip")
        self.assertEqual(self.rows["WGCNA"]["method"], "r")
        self.assertEqual((self.rows["samtools"]["method"], self.rows["samtools"]["platform"]), ("link", "linux"))
        self.assertEqual(self.rows["gone.pkl"]["method"], "download")
        if av.os.name == "nt":
            self.assertEqual((self.rows["pysam"]["method"], self.rows["pysam"]["platform"]), ("", "linux"))

    def test_the_instructions_name_what_is_missing_and_not_what_is_there(self):
        with mock.patch.object(av, "app_parts", lambda: ["PaperQA2: installed"]):
            text = av.facts()
        self.assertIn("PaperQA2: installed.", text)
        self.assertIn("Python: pysam, pymzml", text)
        self.assertIn("R: WGCNA", text)
        self.assertIn("command-line: samtools", text)
        self.assertNotIn("scanpy", text)

    def test_nothing_is_claimed_before_the_measurement(self):
        av._cache.update(rows=None)
        self.assertEqual(av.facts(), "")

    def report(self, *packages):
        return SimpleNamespace(returncode=0, stderr="", stdout=json.dumps({"install": [{"metadata": {"name": n, "version": v}} for n, v in packages]}))

    def test_a_preview_lists_what_would_be_added(self):
        with mock.patch.object(av, "_versions", lambda: {"numpy": "2.0"}):
            plan = av.preview("pymzml", run=lambda *a, **k: self.report(("pymzml", "2.6.1")))
        self.assertEqual((plan["ok"], plan["adds"], plan["changes"]), (True, ["pymzml==2.6.1"], []))

    def test_an_install_that_would_change_a_package_in_use_is_refused(self):
        with mock.patch.object(av, "_versions", lambda: {"numpy": "2.0"}):
            plan = av.preview("pymzml", run=lambda *a, **k: self.report(("pymzml", "2.6.1"), ("numpy", "1.26")))
            self.assertFalse(plan["ok"])
            self.assertEqual(plan["changes"], ["numpy 2.0 → 1.26"])
            with mock.patch.object(av, "preview", lambda name: plan), self.assertRaises(ValueError):
                av.install("pymzml")

    def test_only_listed_missing_entries_with_a_way_can_be_looked_up(self):
        for name in ("requests", "scanpy", "samtools"):
            with self.assertRaises(ValueError):
                av.preview(name, run=lambda *a, **k: self.fail("pip must not run"))

    def test_a_package_with_no_fitting_files_says_so(self):
        plan = av.preview("pymzml", run=lambda *a, **k: SimpleNamespace(returncode=1, stdout="", stderr="ERROR: no matching distribution"))
        self.assertFalse(plan["ok"])
        self.assertIn("no matching distribution", plan["why"])


if __name__ == "__main__":
    unittest.main()
