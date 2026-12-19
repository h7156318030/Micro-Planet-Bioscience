"""Comprehensive unit & integration tests for v0.2.1 Phase A:
- 180-day (6-month) offline authorization grace period
- Autonomous auto-updater (OS installer matching, SHA-256 verification, pre-upgrade WAL checkpoint + backup rotation)
- Full-ecosystem unified tool cache gateway (Biomni + ToolUniverse + Read-Only MCP safety!)
- 5 scientific packs + silent background bootstrap + auto-downloadable CLI metadata + restored Office skills
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path

from biomni_ui.core import account, perf_stats, tool_cache, updater
from biomni_ui.store import optional_packages


class TestOfflineGrace180Days(unittest.TestCase):
    def test_six_month_offline_grace(self) -> None:
        self.assertEqual(account.OFFLINE_GRACE_DAYS, 180)
        self.assertEqual(account.APP_VERSION, "0.2.1")


class TestAutonomousUpdaterAndZeroLoss(unittest.TestCase):
    def test_os_installer_asset_selection(self) -> None:
        assets = {
            "MicroPlanetBioscience-Setup-0.2.2.exe": {"name": "MicroPlanetBioscience-Setup-0.2.2.exe", "browser_download_url": "https://example/win.exe", "size": 12345},
            "MicroPlanetBioscience-Setup-0.2.2.exe.sha256": {"name": "MicroPlanetBioscience-Setup-0.2.2.exe.sha256", "browser_download_url": "https://example/win.exe.sha256"},
            "MicroPlanetBioscience-0.2.2-macOS-arm64.dmg": {"name": "MicroPlanetBioscience-0.2.2-macOS-arm64.dmg", "browser_download_url": "https://example/arm.dmg", "size": 23456},
            "MicroPlanetBioscience-0.2.2-macOS-arm64.dmg.sha256": {"name": "MicroPlanetBioscience-0.2.2-macOS-arm64.dmg.sha256", "browser_download_url": "https://example/arm.dmg.sha256"},
        }
        w_inst, w_sha = updater._pick_os_installer_asset(assets, system_name="Windows", machine="AMD64")
        self.assertIsNotNone(w_inst)
        self.assertIsNotNone(w_sha)
        assert w_inst is not None and w_sha is not None
        self.assertTrue(w_inst["name"].endswith(".exe"))
        self.assertTrue(w_sha["name"].endswith(".exe.sha256"))

        m_inst, m_sha = updater._pick_os_installer_asset(assets, system_name="Darwin", machine="arm64")
        self.assertIsNotNone(m_inst)
        self.assertIsNotNone(m_sha)
        assert m_inst is not None and m_sha is not None
        self.assertIn("arm64.dmg", m_inst["name"])

    def test_download_installer_sha256_verify_and_corrupt_reject(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "pyproject.toml").write_text('version = "0.2.1"\n', encoding="utf-8")
            payload = b"FAKE_NSIS_INSTALLER_PAYLOAD_V022" * 64
            good_sha = hashlib.sha256(payload).hexdigest()

            def fake_stream(url: str, dest: Path, cb) -> tuple[str, int]:
                dest.write_bytes(payload)
                cb(len(payload), len(payload))
                return good_sha, len(payload)

            info = {
                "latest": "0.2.2",
                "name": "v0.2.2",
                "installer_name": "MicroPlanetBioscience-Setup-0.2.2.exe",
                "installer_url": "https://example/setup.exe",
                "installer_size": len(payload),
                "installer_sha256_url": "https://example/setup.exe.sha256",
            }
            got = updater.download_installer(
                info,
                root,
                fetch_text=lambda _u: f"{good_sha}  MicroPlanetBioscience-Setup-0.2.2.exe\n",
                stream_to_file=fake_stream,
            )
            self.assertTrue(got["verified"])
            self.assertTrue(Path(got["path"]).is_file())

            # Tampered checksum MUST raise and discard the file!
            with self.assertRaises(ValueError):
                updater.download_installer(
                    {**info, "installer_name": "MicroPlanetBioscience-Setup-0.2.3.exe", "latest": "0.2.3"},
                    root,
                    fetch_text=lambda _u: "0" * 64,
                    stream_to_file=fake_stream,
                )

    def test_pre_upgrade_wal_checkpoint_and_backup_rotation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "pyproject.toml").write_text('version = "0.2.1"\n', encoding="utf-8")
            ui_data = root / "ui_data"
            ui_data.mkdir(parents=True)
            db = ui_data / "biomni.db"
            conn = sqlite3.connect(str(db))
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT)")
            conn.execute("INSERT INTO notes (body) VALUES ('important research memory')")
            conn.commit()
            conn.close()
            (ui_data / "settings.json").write_text('{"lang": "zh"}', encoding="utf-8")

            b = updater.create_pre_upgrade_backup(root, max_keep=2)
            self.assertGreaterEqual(b["files_count"], 2)
            self.assertIn("biomni.db", b["wal_flushed"])
            zpath = Path(b["path"])
            self.assertTrue(zpath.is_file())
            with zipfile.ZipFile(zpath) as zf:
                names = set(zf.namelist())
                self.assertIn("biomni.db", names)
                self.assertIn("settings.json", names)


class TestFullEcosystemToolCacheGateway(unittest.TestCase):
    def test_readonly_cached_and_mutating_never_cached(self) -> None:
        self.assertTrue(tool_cache.is_cacheable_tool("biomni", "query_uniprot"))
        self.assertTrue(tool_cache.is_cacheable_tool("tooluniverse", "PubMed_search_articles"))
        self.assertFalse(tool_cache.is_cacheable_tool("biomni", "write_file"))
        self.assertFalse(tool_cache.is_cacheable_tool("tooluniverse", "delete_record"))
        # External MCP: STRICT readOnlyHint=True required
        self.assertTrue(tool_cache.is_cacheable_tool("mcp", "notion:search_pages", read_only_hint=True))
        self.assertFalse(tool_cache.is_cacheable_tool("mcp", "notion:search_pages", read_only_hint=False))
        self.assertFalse(tool_cache.is_cacheable_tool("mcp", "notion:search_pages", read_only_hint=None))

    def test_sqlite_tool_cache_hit_and_error_skip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "tool_cache.db"
            try:
                calls = {"n": 0}

                def ok_run() -> str:
                    calls["n"] += 1
                    return '{"gene": "TP53", "accession": "P04637"}'

                r1 = tool_cache.get_or_run("biomni", "query_uniprot", {"gene": "TP53"}, ok_run, db_path=db)
                r2 = tool_cache.get_or_run("biomni", "query_uniprot", {"gene": "TP53"}, ok_run, db_path=db)
                self.assertEqual(r1, r2)
                self.assertEqual(calls["n"], 1)  # 2nd call served 100% from SQLite cache!

                # Errors must NEVER be cached
                err_calls = {"n": 0}

                def bad_run() -> str:
                    err_calls["n"] += 1
                    return "Tool query_uniprot failed: TimeoutError"

                tool_cache.get_or_run("biomni", "query_uniprot", {"gene": "FAIL"}, bad_run, db_path=db)
                tool_cache.get_or_run("biomni", "query_uniprot", {"gene": "FAIL"}, bad_run, db_path=db)
                self.assertEqual(err_calls["n"], 2)

                st = tool_cache.cache_stats(db_path=db)
                self.assertEqual(st["entries"], 1)
                self.assertEqual(st["by_source"].get("biomni"), 1)
            finally:
                tool_cache.close_tool_cache(db)


class TestPacksBootstrapCliAndOfficeSkills(unittest.TestCase):
    def test_five_packs_and_runtime_module_detection(self) -> None:
        self.assertGreaterEqual(len(optional_packages.PACKS), 5)
        auto_ids = [p["id"] for p in optional_packages.PACKS if p.get("auto_background")]
        self.assertIn("analysis", auto_ids)
        self.assertIn("office-extra", auto_ids)

        for mod, expected_pack in (
            ("seaborn", "analysis"),
            ("plotly", "analysis"),
            ("pdfplumber", "office-extra"),
            ("rdkit", "genomics"),
            ("tooluniverse", "literature-ai"),
            ("decoupler", "singlecell-extra"),
        ):
            hit = optional_packages.detect_missing_pack(f"ModuleNotFoundError: No module named '{mod}'")
            self.assertIsNotNone(hit, f"Expected pack detection for {mod}")
            assert hit is not None
            self.assertEqual(hit["pack_id"], expected_pack)

    def test_cli_auto_download_urls_present(self) -> None:
        auto_cli = [c["id"] for c in optional_packages.CLI if c.get("auto_url")]
        for must in ("plink2", "iqtree2", "muscle", "diamond", "vina"):
            self.assertIn(must, auto_cli)

    def test_restored_office_builtin_skills(self) -> None:
        skills_dir = Path(__file__).resolve().parent / "skills" / "builtin_skills"
        for fname in ("office-docx-pro.md", "office-pptx-pro.md", "office-xlsx-pro.md"):
            p = skills_dir / fname
            self.assertTrue(p.is_file(), f"Missing Office skill: {fname}")
            txt = p.read_text(encoding="utf-8")
            self.assertNotIn("F:/Biomni-Lite", txt)
            self.assertIn("category: Office", txt)

    def test_fastapi_phase_a_endpoints(self) -> None:
        from fastapi.testclient import TestClient
        from biomni_ui import server

        client = TestClient(server.app)

        r_auto = client.get("/api/update/auto")
        self.assertEqual(r_auto.status_code, 200)
        self.assertIn("prefs", r_auto.json())
        self.assertTrue(r_auto.json()["prefs"]["auto_check"])
        self.assertTrue(r_auto.json()["prefs"]["auto_download"])

        r_opt = client.get("/api/optional")
        self.assertEqual(r_opt.status_code, 200)
        opt = r_opt.json()
        self.assertGreaterEqual(len(opt["packs"]), 5)
        self.assertIn("bootstrap", opt)

        r_perf = client.get("/api/perf")
        self.assertEqual(r_perf.status_code, 200)
        self.assertIn("tool_cache_entries", r_perf.json())


if __name__ == "__main__":
    unittest.main()
