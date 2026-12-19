"""Security, CSP & resilience verification tests for v0.2.1 M10."""

from __future__ import annotations

import json
import re
import unittest
from collections import defaultdict
from pathlib import Path

from biomni_ui.core import http_cache, updater
from biomni_ui.export import rocrate

ROOT = Path(__file__).resolve().parent.parent


class TestM10SecurityAndResilience(unittest.TestCase):
    def test_tauri_config_version_and_strict_csp(self) -> None:
        cfg = json.loads((ROOT / "src-tauri" / "tauri.conf.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg["version"], "0.2.1")
        csp = cfg["app"]["security"]["csp"]
        self.assertIsInstance(csp, str)
        self.assertIn("default-src 'self'", csp)
        self.assertIn("object-src 'none'", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        cargo = (ROOT / "src-tauri" / "Cargo.toml").read_text(encoding="utf-8")
        self.assertIn('version = "0.2.1"', cargo)

    def test_retry_after_backoff_parsing(self) -> None:
        self.assertEqual(http_cache.parse_retry_after_ms("2", attempt=0), 2000)
        self.assertGreaterEqual(http_cache.parse_retry_after_ms(None, attempt=2, base_ms=200), 800)

    def test_mcp_ui_sandbox_rejects_http_scheme(self) -> None:
        with self.assertRaises(ValueError):
            rocrate.mcp_app_sandbox_policy("https://evil.example/payload")

    def test_updater_protects_all_user_data_dirs(self) -> None:
        for rel in ("ui_data/biomni_ui.db", "data/results/out.csv", "skills/custom/my_skill.md"):
            self.assertTrue(updater.is_protected(Path(rel)), f"Expected protected path: {rel}")

    def test_zh_ts_zero_duplicate_keys(self) -> None:
        lines = (ROOT / "web" / "src" / "lib" / "messages" / "zh.ts").read_text(encoding="utf-8").splitlines()
        seen: dict[str, list[int]] = defaultdict(list)
        for i, line in enumerate(lines, 1):
            m = re.match(r'\s*"((?:\\.|[^"\\])*)"\s*:', line)
            if m:
                seen[m.group(1)].append(i)
        dups = {k: v for k, v in seen.items() if len(v) > 1}
        self.assertEqual(dups, {}, f"Duplicate keys in zh.ts: {dups}")


if __name__ == "__main__":
    unittest.main()
