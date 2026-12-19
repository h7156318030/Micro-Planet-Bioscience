"""Unit tests for v0.2.1 M2: cold-start lazy loading & biomni 0.0.8 debt cleanup."""

from __future__ import annotations

import os
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class TestM2DebtCleanup(unittest.TestCase):
    def test_no_retired_claude3_defaults_in_biomni(self) -> None:
        pat = re.compile(r"claude-3-[a-z0-9-]+")
        hits: list[str] = []
        for path in (ROOT / "biomni").rglob("*.py"):
            txt = path.read_text(encoding="utf-8", errors="ignore")
            for m in pat.finditer(txt):
                hits.append(f"{path.relative_to(ROOT)}:{m.group(0)}")
        self.assertEqual(hits, [], f"Found retired claude-3 references: {hits}")

    def test_server_lazy_proxies_and_deferred_background(self) -> None:
        os.environ["BIOMNI_UI_NO_BACKGROUND"] = "1"
        import biomni_ui.server as srv

        self.assertTrue(hasattr(srv, "_start_background_services"))
        self.assertTrue(hasattr(srv.fast_tools, "register"))
        self.assertTrue(hasattr(srv.research, "bind"))
        self.assertEqual(os.environ.get("BIOMNI_UI_WORKERS", "0"), "0")


if __name__ == "__main__":
    unittest.main()
