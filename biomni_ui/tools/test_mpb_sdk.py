"""Unit tests for Code Mode mpb_sdk, Warm PyKernel Pool, Prompt Caching, and Rust ripgrep search."""

from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from biomni_ui.agent import file_tools, messages_api
from biomni_ui.core import fast_json
from biomni_ui.tools import mpb_sdk, pykernel


class TestPerformanceArchitecture(unittest.TestCase):
    def test_mpb_sdk_parallel_runs_concurrently_and_isolates_errors(self) -> None:
        t0 = time.perf_counter()

        def slow(val: str) -> str:
            time.sleep(0.15)
            return val

        def boom() -> str:
            raise RuntimeError("transient error")

        res = mpb_sdk.parallel(
            {
                "a": lambda: slow("ok_a"),
                "b": lambda: slow("ok_b"),
                "c": lambda: slow("ok_c"),
                "bad": boom,
            }
        )
        dt = time.perf_counter() - t0
        self.assertEqual(res["a"], "ok_a")
        self.assertEqual(res["b"], "ok_b")
        self.assertEqual(res["c"], "ok_c")
        self.assertIn("RuntimeError", res["bad"])
        # 3 x 0.15s in parallel must finish well under 0.40s
        self.assertLess(dt, 0.42)
        self.assertEqual(list(res.keys()), ["a", "b", "c", "bad"])

    def test_anthropic_prompt_cache_breakpoints_strict_hierarchy(self) -> None:
        tools = [
            {"name": "python", "description": "run", "input_schema": {"type": "object"}},
            {"name": "read_file", "description": "read", "input_schema": {"type": "object"}},
        ]
        msgs = [
            {"role": "user", "content": [{"type": "text", "text": "turn 1"}]},
            {"role": "assistant", "content": [{"type": "text", "text": "reply 1"}]},
            {"role": "user", "content": [{"type": "text", "text": "turn 2"}]},
        ]
        sys_out, msgs_out, tools_out = messages_api.apply_cache_breakpoints("You are a bio agent.", msgs, tools)
        # 1. Last tool has cache_control
        self.assertNotIn("cache_control", tools_out[0])
        self.assertEqual(tools_out[-1]["cache_control"], {"type": "ephemeral"})
        # 2. System block has cache_control
        self.assertEqual(sys_out[0]["cache_control"], {"type": "ephemeral"})
        # 3. Penultimate message has cache_control, final message does not
        self.assertEqual(msgs_out[-2]["content"][-1]["cache_control"], {"type": "ephemeral"})
        self.assertNotIn("cache_control", msgs_out[-1]["content"][-1])

    def test_fast_json_roundtrip(self) -> None:
        obj = {"k": [1, 2.5, "中文", True, None]}
        raw = fast_json.dumps(obj)
        self.assertEqual(fast_json.loads(raw), obj)

    def test_warm_pykernel_pool_and_mpb_preinjection(self) -> None:
        pykernel.ensure_warm_ready(timeout=10.0)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            cwd = Path(td)
            sid = f"test_warm_{int(time.time() * 1000)}"
            try:
                out = pykernel.run(sid, "import os; print(os.getcwd()); print(hasattr(mpb, 'parallel'))", cwd, timeout=20)
                self.assertIn("True", out)
                self.assertIn(cwd.name, out)
            finally:
                pykernel.POOL.close(sid)

    def test_file_tools_search_finds_hits_and_respects_privacy(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.tsv").write_text("gene\tscore\nKRAS_G12D\t0.99\n", encoding="utf-8")
            (root / ".env").write_text("SECRET_KEY=KRAS_G12D\n", encoding="utf-8")
            out = file_tools.search_files(root, pattern="KRAS_G12D")
            self.assertIn("a.tsv", out)
            self.assertNotIn(".env", out)

    def test_seq_helpers_and_round3_exports(self) -> None:
        for fn_name in ("hpo_term", "hpo_match_genes", "rare_disease_diagnose", "chip_atlas_targets", "chip_atlas_target_genes", "crispr_screen_search", "msigdb_geneset", "web_search", "seq_digest", "seq_orfs"):
            self.assertTrue(callable(getattr(mpb_sdk, fn_name, None)), f"missing {fn_name}")
        # EcoRI GAATTC cut site test
        dig = mpb_sdk.seq_digest("AAAAAAGAATTCBBBBBB".replace("B", "C"), "EcoRI", circular=False)
        self.assertEqual(dig["num_cuts"], 1)
        self.assertEqual(sum(dig["fragment_lengths"]), 18)
        # Nested ATG test: ATG + ATG + 30*GCT + TAA -> NCBI counts 1 (longest), all_atg counts 2
        orf = mpb_sdk.seq_orfs("ATG" + "ATG" + "GCT" * 30 + "TAA", min_aa=30)
        self.assertEqual(orf["ncbi_total_orfs"], 1)
        self.assertEqual(orf["all_atg_total_orfs"], 2)
        self.assertEqual(orf["orfs"][0]["aa_len"], 32)
        # dbtools convenience re-exports for Round 6
        from biomni_ui import dbtools
        for fn_name in ("rare_disease_diagnose", "hpo_match_genes", "hpo_term", "crispr_screen_search"):
            self.assertTrue(callable(getattr(dbtools, fn_name, None)), f"dbtools missing {fn_name}")
        # Flexible alias check (empty inputs return structured dict, never TypeError)
        self.assertEqual(mpb_sdk.rare_disease_diagnose(phenotypes=[], genes=[])["ranked_diseases"], [])
        self.assertEqual(mpb_sdk.crispr_screen_search(context="test", genes=[])["ranked"], [])


if __name__ == "__main__":
    unittest.main()
