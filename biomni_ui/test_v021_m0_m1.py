"""Unit tests for M0 (Zero-Facade Truth Matrix, MCP probe, biomni_tools quarantine) & M1 (elastic workers)."""

from __future__ import annotations

import os
import unittest
from pathlib import Path

from biomni_ui.connect import app_store
from biomni_ui.store import optional_packages
from biomni_ui.tools import biomni_tools


class TestM0ZeroFacadeAndM1Slim(unittest.TestCase):
    def test_biomni_tools_quarantines_unimportable(self) -> None:
        self.assertIn("unimportable", biomni_tools._BAD)
        summary = biomni_tools.health_summary()
        self.assertEqual(summary["total"], summary["usable"] + summary["quarantined"])
        self.assertGreater(summary["usable"], 200)
        # Ensure unimportable tools are never returned by _find_local
        usable_names = {t["name"] for t in biomni_tools.catalog() if not any(b in t["status"] for b in biomni_tools._BAD)}
        for q in summary["quarantined_sample"]:
            self.assertNotIn(q["name"], usable_names)

    def test_ffmpeg_cli_entry_present(self) -> None:
        ids = {c["id"] for c in optional_packages.CLI}
        self.assertIn("ffmpeg", ids)

    def test_app_store_zero_auth_catalog_and_helpers(self) -> None:
        free = [e["id"] for e in app_store.catalog()["entries"] if e.get("auth") == "none"]
        self.assertEqual(len(free), 5)
        self.assertTrue(callable(app_store.probe_all))
        self.assertTrue(callable(app_store.connect_zero_auth_all))

    def test_system_v2_routes_registered(self) -> None:
        from fastapi.testclient import TestClient
        from biomni_ui import server

        client = TestClient(server.app)
        r1 = client.get("/api/tools/health-summary")
        self.assertEqual(r1.status_code, 200)
        self.assertIn("quarantined", r1.json())

        r2 = client.get("/api/system/truth-matrix")
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()["fast_connectors"]["count"], 38)

        r3 = client.get("/api/system/runtime-info")
        self.assertEqual(r3.status_code, 200)
        self.assertIn("elastic_workers_configured", r3.json())

    def test_elastic_worker_default_is_zero(self) -> None:
        srv = Path(__file__).resolve().parent / "server.py"
        txt = srv.read_text(encoding="utf-8", errors="ignore")
        self.assertIn('os.getenv("BIOMNI_UI_WORKERS", "0")', txt)

    def test_compute_removed_from_primary_nav_and_video_deleted(self) -> None:
        root = Path(__file__).resolve().parent.parent
        wb = (root / "web/src/components/shell/workspace-bar.tsx").read_text(encoding="utf-8")
        sb = (root / "web/src/components/session/session-sidebar.tsx").read_text(encoding="utf-8")
        self.assertNotIn('id: "compute"', wb)
        self.assertNotIn('id: "compute"', sb)
        self.assertFalse((root / "web/src/components/conversation/research-video-dialog.tsx").exists())


if __name__ == "__main__":
    unittest.main()
