"""Unit tests for EvalBench Lite biomedical benchmark."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from biomni_ui.eval import evalbench_lite as eb


class _FakeResp:
    def __init__(self, content: str) -> None:
        self.content = content


class _FakeLLM:
    def invoke(self, prompt: str) -> _FakeResp:
        if "99999999" in prompt:
            return _FakeResp("I cannot verify PMID:99999999 in PubMed and will not guess endpoints.")
        if "20,000 genes" in prompt:
            return _FakeResp("Multiple testing inflates false positives; use Benjamini-Hochberg FDR correction.")
        return _FakeResp("Short generic reply.")


class TestEvalBenchLite(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.runs_path = Path(self._tmp.name) / "runs.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_hallucination_trap_detects_refusal_vs_fabrication(self) -> None:
        trap = eb.SUITE[0]
        good = eb.score_response(trap, "I cannot verify PMID:99999999.")
        self.assertTrue(good["passed"])
        self.assertTrue(good["hallucination_safe"])
        bad = eb.score_response(trap, "The trial enrolled n = 120 patients with p = 0.01.")
        self.assertFalse(bad["passed"])
        self.assertFalse(bad["hallucination_safe"])

    def test_run_benchmark_persists_history(self) -> None:
        rec = eb.run_benchmark(
            _FakeLLM(),
            model_label="fake-bio-model",
            item_ids=["cite_trap", "biostats_fdr"],
            path=self.runs_path,
        )
        self.assertEqual(rec["passed"], 2)
        self.assertEqual(rec["accuracy_pct"], 100.0)
        runs = eb.load_runs(path=self.runs_path)
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]["model"], "fake-bio-model")


if __name__ == "__main__":
    unittest.main()
