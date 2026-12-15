"""Unit tests for v0.2.0 Harness upgrades: deterministic compaction fallback, perf telemetry, and uv path resolution."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from biomni_ui.agent import native_agent as na
from biomni_ui.core import perf_stats
from biomni_ui.store import optional_packages


def _make_long_history(rounds: int = 12) -> list[dict]:
    items: list[dict] = [
        {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Analyze TP53 variants in BRCA1 cohort and save report.csv"}]},
    ]
    for i in range(rounds):
        cid = f"call_{i}"
        items.append({"type": "function_call", "call_id": cid, "name": "pubmed_search", "arguments": f'{{"query": "TP53 round {i}"}}'})
        items.append({
            "type": "function_call_output",
            "call_id": cid,
            "output": (
                f"PMID: 3812345{i} | 10.1038/s41586-024-0000{i} | NCT0512345{i} | Saved ./results/report_{i}.csv\n"
                + ("verbose output line " * 120)
            ),
        })
    return items


class TestHarnessUpgrades(unittest.TestCase):
    def test_deterministic_fallback_compaction_preserves_ids_files_and_saves_tokens(self) -> None:
        items = _make_long_history(12)
        before_tokens = na.view_tokens(items)

        def failing_call(*args, **kwargs):
            raise RuntimeError("Upstream 429 rate limit")

        with tempfile.TemporaryDirectory() as d:
            out = na.compact_items(items, failing_call, "test-model", Path(d), 1)
            self.assertIsNotNone(out)
            assert out is not None
            after_tokens = na.view_tokens(out)
            self.assertLess(after_tokens, before_tokens)

            summary_text = na._any_text(out[0])
            self.assertIn("TP53", summary_text)
            self.assertIn("PMID: 38123450", summary_text)
            self.assertIn("10.1038/s41586-024-00000", summary_text)
            self.assertIn("NCT05123450", summary_text)
            self.assertIn("report_0.csv", summary_text)
            self.assertTrue((Path(d) / "execution_trace" / "compacted-1.json").is_file())

        snap = perf_stats.snapshot()
        self.assertGreaterEqual(snap["compactions"], 1)
        self.assertGreaterEqual(snap["deterministic_compactions"], 1)
        self.assertGreater(snap["compaction_tokens_saved"], 0)
        self.assertTrue(snap["engines"]["auto_compaction"])
        self.assertTrue(snap["engines"]["lazy_startup"])

    def test_uv_path_honors_env_override(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            fake_uv = Path(d) / ("uv.exe" if os.name == "nt" else "uv")
            fake_uv.write_text("stub", encoding="utf-8")
            with patch.dict(os.environ, {"BIOMNI_UV_PATH": str(fake_uv)}):
                self.assertEqual(optional_packages.uv_path(), str(fake_uv))


if __name__ == "__main__":
    unittest.main()
