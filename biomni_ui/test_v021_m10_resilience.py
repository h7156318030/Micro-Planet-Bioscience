"""Chaos, resilience, upgrade preservation & security-guard audit tests for v0.2.1 M10."""

from __future__ import annotations

import concurrent.futures
import json
import os
import re
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import httpx

from biomni_ui.agent import action_rules, code_review
from biomni_ui.core import http_cache, network_policy, secrets_store, updater
from biomni_ui.store import libraries, notes, optional_packages, store as store_mod, versioning
from biomni_ui.tools import os_operator, pykernel

ROOT = Path(__file__).resolve().parent.parent


class TestHttpChaosAndResilience(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_path = Path(self._tmp.name) / "http_cache.db"
        http_cache._HOST_COOLDOWN.clear()

    def tearDown(self) -> None:
        http_cache.close_cache(self.db_path)
        http_cache._HOST_COOLDOWN.clear()
        self._tmp.cleanup()

    def test_429_retry_after_backoff_recovers_and_records_cooldown(self) -> None:
        attempts = {"count": 0}

        def handler(request: httpx.Request) -> httpx.Response:
            attempts["count"] += 1
            if attempts["count"] == 1:
                return httpx.Response(429, headers={"Retry-After": "0"}, text="rate limited")
            return httpx.Response(200, json={"ok": True, "attempt": attempts["count"]})

        client = httpx.Client(transport=httpx.MockTransport(handler))
        try:
            with mock.patch("time.sleep"):
                resp = http_cache.pooled_request("GET", "https://ratelimit.example.test/data", retries=2, client=client)
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json()["attempt"], 2)
            self.assertIn("ratelimit.example.test", http_cache._HOST_COOLDOWN)
        finally:
            client.close()

    def test_offline_connect_error_raises_clean_research_http_error(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("offline", request=request)

        client = httpx.Client(transport=httpx.MockTransport(handler))
        try:
            with mock.patch.object(http_cache, "get_client", return_value=client), mock.patch("time.sleep"):
                with self.assertRaises(http_cache.ResearchHttpError) as ctx:
                    http_cache.fetch("https://offline.example.test/item", retries=1, ttl_seconds=0, db_path=self.db_path)
            self.assertEqual(ctx.exception.status, 503)
            self.assertIn("Network error", str(ctx.exception))
        finally:
            client.close()

    def test_timeout_and_deadline_handling(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timed out", request=request)

        client = httpx.Client(transport=httpx.MockTransport(handler))
        try:
            with mock.patch.object(http_cache, "get_client", return_value=client), mock.patch("time.sleep"):
                with self.assertRaises(http_cache.ResearchHttpError) as ctx:
                    http_cache.fetch("https://slow.example.test/item", retries=1, ttl_seconds=0, db_path=self.db_path)
            self.assertEqual(ctx.exception.status, 503)
            with self.assertRaises(http_cache.ResearchHttpError) as dl_ctx:
                http_cache.fetch("https://slow.example.test/item", total_deadline_s=0.0, ttl_seconds=0, db_path=self.db_path)
            self.assertEqual(dl_ctx.exception.status, 408)
        finally:
            client.close()


class TestSqliteWalConcurrency(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self._tmp.name)
        self._saved_store = notes.STORE
        notes.STORE = self.root / "biomni_ui.db"
        self.cache_db = self.root / "http_cache.db"

    def tearDown(self) -> None:
        http_cache.close_cache(self.cache_db)
        notes.STORE = self._saved_store
        notes._ready.discard(str(self.root / "biomni_ui.db"))
        self._tmp.cleanup()

    def test_wal_mode_and_concurrent_reads_writes_have_no_lock_failures(self) -> None:
        st = store_mod.Store(self.root / "biomni_ui.db")
        try:
            mode_store = st._db.execute("PRAGMA journal_mode").fetchone()[0]
            self.assertEqual(str(mode_store).lower(), "wal")
            mode_cache = http_cache._conn(self.cache_db).execute("PRAGMA journal_mode").fetchone()[0]
            self.assertEqual(str(mode_cache).lower(), "wal")
        finally:
            st.close()

        def write_note(idx: int) -> str:
            rec = notes.add(f"Concurrent WAL note {idx} for TP53", category="General")
            items = notes.list_items()
            assert any(r["id"] == rec["id"] for r in items)
            return rec["id"]

        def write_cache(idx: int) -> bytes:
            k = http_cache.cache_key_for("GET", f"https://wal.test/{idx}")
            payload = f'{{"idx":{idx}}}'.encode("utf-8")
            http_cache.put_cached(k, f"https://wal.test/{idx}", 200, "application/json", payload, 60, db_path=self.cache_db)
            hit = http_cache.get_cached(k, db_path=self.cache_db)
            assert hit is not None
            return hit[2]

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            note_futs = [pool.submit(write_note, i) for i in range(24)]
            cache_futs = [pool.submit(write_cache, i) for i in range(24)]
            note_ids = [f.result(timeout=15) for f in note_futs]
            cache_bodies = [f.result(timeout=15) for f in cache_futs]

        self.assertEqual(len(set(note_ids)), 24)
        self.assertEqual(len(cache_bodies), 24)
        self.assertEqual(len(notes.list_items()), 24)


class TestMissingPackRecovery(unittest.TestCase):
    def test_missing_pack_detection_across_all_packs(self) -> None:
        cases = {
            "seaborn": "analysis",
            "pdfplumber": "office-extra",
            "rdkit": "genomics",
            "tooluniverse": "literature-ai",
            "edge_tts": "literature-ai",
            "playwright": "literature-ai",
            "decoupler": "singlecell-extra",
            "tdc": "singlecell-extra",
            "openbabel": "singlecell-extra",
        }
        for mod, pack in cases.items():
            hit = optional_packages.detect_missing_pack(f"ModuleNotFoundError: No module named '{mod}'")
            self.assertIsNotNone(hit, f"Missing detection for {mod}")
            assert hit is not None
            self.assertEqual(hit["pack_id"], pack)
        self.assertIsNone(optional_packages.detect_missing_pack("ValueError: unrelated error"))

    def test_install_pack_failure_and_recovery(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            pkg_dir = Path(tmp) / "packages"
            pkg_dir.mkdir()
            (pkg_dir / "existing_mod.py").write_text("KEEP = True\n", encoding="utf-8")
            with mock.patch.object(optional_packages, "PACKAGES_DIR", pkg_dir), mock.patch.object(optional_packages, "installed_version", return_value=""):
                fail_job = optional_packages.install_pack("analysis", confirmed=True, pip=lambda args, t: (1, "simulated network failure"), wait=True)
                self.assertEqual(fail_job["state"], "failed")
                self.assertEqual((pkg_dir / "existing_mod.py").read_text(encoding="utf-8"), "KEEP = True\n")
                ok_job = optional_packages.install_pack("analysis", confirmed=True, pip=lambda args, t: (0, "Successfully installed"), wait=True)
                self.assertEqual(ok_job["state"], "done")
                self.assertEqual((pkg_dir / "existing_mod.py").read_text(encoding="utf-8"), "KEEP = True\n")


class TestUpgradeAndRollbackPreservation(unittest.TestCase):
    def _build_release_zip(self, dest_zip: Path, version: str, files: dict[str, str]) -> Path:
        root_name = f"Micro-Planet-Bioscience-{version}"
        base_files = {
            "pyproject.toml": f'[project]\nname = "micro-planet-bioscience"\nversion = "{version}"\n',
            "biomni_ui/server.py": "# server placeholder\n",
            "web/package.json": json.dumps({"name": "mpb-web", "version": version}),
            **files,
        }
        with zipfile.ZipFile(dest_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for rel, content in base_files.items():
                zf.writestr(f"{root_name}/{rel}", content)
        return dest_zip

    def test_stage_rejects_incomplete_or_traversal_archive_cleanly(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            bad_zip = root / "bad.zip"
            with zipfile.ZipFile(bad_zip, "w") as zf:
                zf.writestr("rel/pyproject.toml", 'version = "0.2.1"\n')
            with self.assertRaisesRegex(ValueError, "incomplete"):
                updater.stage(bad_zip, "0.2.1", root=root)
            self.assertFalse((root / "ui_updates" / "staging" / "0.2.1").exists())

            evil_zip = root / "evil.zip"
            with zipfile.ZipFile(evil_zip, "w") as zf:
                zf.writestr("../escape.txt", "boom")
            with self.assertRaisesRegex(ValueError, "unsafe path"):
                updater.stage(evil_zip, "0.2.1", root=root)

    def test_simulated_v020_to_v021_upgrade_and_rollback_preserves_all_user_data(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp) / "install"
            root.mkdir()
            # 1. Seed v0.2.0 code
            (root / "pyproject.toml").write_text('[project]\nversion = "0.2.0"\n', encoding="utf-8")
            (root / "biomni_ui").mkdir(parents=True)
            (root / "biomni_ui" / "server.py").write_text("# v0.2.0\n", encoding="utf-8")
            (root / "biomni_ui" / "legacy_only.py").write_text("# removed in 0.2.1\n", encoding="utf-8")
            (root / "web").mkdir()
            (root / "web" / "package.json").write_text('{"version":"0.2.0"}', encoding="utf-8")

            # 2. Seed rich user state: DB + notes + libraries + skills/custom + ui_data/packages + data/results + secrets
            ui_data = root / "ui_data"
            ui_data.mkdir()
            saved_store = notes.STORE
            notes.STORE = ui_data / "biomni_ui.db"
            try:
                note_rec = notes.add("Always align RNA-seq to GRCh38", category="Habit")
                lib_dir = root / "user_library"
                lib_dir.mkdir()
                (lib_dir / "sop.md").write_text("# SOP\nVerify QC before DESeq2.\n", encoding="utf-8")
                lib_rec = libraries.add(str(lib_dir), name="Lab SOPs", category="regulations")
            finally:
                notes.STORE = saved_store
                notes._ready.discard(str(ui_data / "biomni_ui.db"))

            custom_skill = root / "skills" / "custom" / "my_assay.md"
            custom_skill.parent.mkdir(parents=True)
            custom_skill.write_text("---\ntitle: My Assay\n---\nKeep me.\n", encoding="utf-8")

            pkg_file = ui_data / "packages" / "custom_pkg" / "__init__.py"
            pkg_file.parent.mkdir(parents=True)
            pkg_file.write_text("PKG_VER = '1.0'\n", encoding="utf-8")

            result_csv = root / "data" / "results" / "run1" / "counts.csv"
            result_csv.parent.mkdir(parents=True)
            result_csv.write_text("gene,count\nTP53,42\n", encoding="utf-8")

            (root / "providers.json").write_text('{"provider":"custom"}', encoding="utf-8")
            (root / ".env").write_text("MY_TOKEN=keep-local\n", encoding="utf-8")

            # 3. Stage & pre-upgrade backup & apply v0.2.1
            rel_zip = Path(tmp) / "mpb-0.2.1.zip"
            self._build_release_zip(
                rel_zip,
                "0.2.1",
                {
                    "biomni_ui/server.py": "# v0.2.1\n",
                    "biomni_ui/new_v021.py": "# added in 0.2.1\n",
                },
            )
            staged = updater.stage(rel_zip, "0.2.1", root=root)
            backup = updater.create_pre_upgrade_backup(root)
            self.assertTrue(Path(backup["path"]).is_file())
            with zipfile.ZipFile(backup["path"]) as bzf:
                self.assertIn("biomni_ui.db", bzf.namelist())

            applied = updater.apply(staged, root=root, confirm=True)
            self.assertEqual(applied["to"], "0.2.1")
            self.assertEqual(versioning.app_version(root), "0.2.1")
            self.assertTrue((root / "biomni_ui" / "new_v021.py").is_file())
            self.assertFalse((root / "biomni_ui" / "legacy_only.py").exists())

            # 4. Assert 100% of user data survived v0.2.0 -> v0.2.1
            self.assertEqual(custom_skill.read_text(encoding="utf-8"), "---\ntitle: My Assay\n---\nKeep me.\n")
            self.assertEqual(pkg_file.read_text(encoding="utf-8"), "PKG_VER = '1.0'\n")
            self.assertEqual(result_csv.read_text(encoding="utf-8"), "gene,count\nTP53,42\n")
            self.assertEqual((root / "providers.json").read_text(encoding="utf-8"), '{"provider":"custom"}')
            self.assertEqual((root / ".env").read_text(encoding="utf-8"), "MY_TOKEN=keep-local\n")

            conn = sqlite3.connect(str(ui_data / "biomni_ui.db"))
            conn.row_factory = sqlite3.Row
            try:
                got_notes = conn.execute("SELECT id, text FROM memory_notes").fetchall()
                got_libs = conn.execute("SELECT id, name FROM libraries").fetchall()
            finally:
                conn.close()
            self.assertEqual([(r["id"], r["text"]) for r in got_notes], [(note_rec["id"], "Always align RNA-seq to GRCh38")])
            self.assertEqual([(r["id"], r["name"]) for r in got_libs], [(lib_rec["id"], "Lab SOPs")])

            # 5. Simulate failed update rollback back to v0.2.0 and confirm zero user-data loss
            rb = updater.rollback(root, confirm=True)
            self.assertEqual(rb["version"], "0.2.0")
            self.assertTrue((root / "biomni_ui" / "legacy_only.py").is_file())
            self.assertFalse((root / "biomni_ui" / "new_v021.py").exists())
            self.assertEqual(custom_skill.read_text(encoding="utf-8"), "---\ntitle: My Assay\n---\nKeep me.\n")
            self.assertEqual(pkg_file.read_text(encoding="utf-8"), "PKG_VER = '1.0'\n")
            self.assertTrue((ui_data / "biomni_ui.db").is_file())


class TestCorsAndSubprocessGuardsAudit(unittest.TestCase):
    def test_server_cors_loopback_regex_rejects_external_origins(self) -> None:
        src = (ROOT / "biomni_ui" / "server.py").read_text(encoding="utf-8")
        m = re.search(r'WEB_ORIGIN_REGEX\s*=\s*r"([^"]+)"', src)
        self.assertIsNotNone(m, "WEB_ORIGIN_REGEX not found in server.py")
        pattern = re.compile(m.group(1))
        for ok_origin in ("http://127.0.0.1:13002", "http://localhost:3001", "http://[::1]:8080", "http://localhost"):
            self.assertRegex(ok_origin, pattern)
        for bad_origin in ("https://evil.example", "http://192.168.1.50:3000", "http://localhost.evil.com", "null"):
            self.assertNotRegex(bad_origin, pattern)

    def test_os_operator_pause_and_pid_guards(self) -> None:
        saved = os_operator.is_paused()
        try:
            os_operator.set_paused(True)
            self.assertIn("Paused", os_operator.os_windows("focus", "Notepad")["error"])
            self.assertIn("Paused", os_operator.os_processes("launch", program="notepad")["error"])
            self.assertIn("Paused", os_operator.os_shell("echo hi")["error"])
            os_operator.set_paused(False)
            with mock.patch.object(action_rules, "current_tier", return_value="auto"):
                res = os_operator.os_processes("kill", pid=99999)
                self.assertFalse(res["ok"])
                self.assertIn("requires 'full' or 'system' tier", res["error"])
            with mock.patch.object(action_rules, "current_tier", return_value="system"):
                for protected in (0, 4, os.getpid()):
                    res = os_operator.os_processes("kill", pid=protected)
                    self.assertFalse(res["ok"])
                    self.assertIn("Refused", res["error"])
        finally:
            os_operator.set_paused(saved)

    def test_pykernel_environment_isolation_and_language_guard(self) -> None:
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test-secret-value-123456", "PATH": os.environ.get("PATH", "")}, clear=False):
            env = secrets_store.child_environment()
            self.assertNotIn("OPENAI_API_KEY", env)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            with self.assertRaises(ValueError):
                pykernel.Kernel(Path(tmp), language="ruby")

    def test_code_review_ast_and_r_network_guards(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            cwd = Path(tmp)
            # System directory write must be refused even in full tier
            verdict = code_review.gate('open("C:/Windows/System32/evil.txt", "w").write("x")', cwd, tier="full")
            self.assertIsNotNone(verdict)
            self.assertIn("system", verdict.lower())
            # Permanent delete without permit must be refused in auto/full tiers
            del_verdict = code_review.gate('import os\nos.remove("important.csv")', cwd, tier="full")
            self.assertIsNotNone(del_verdict)
            self.assertIn("Not run", del_verdict)
            # R network call blocked when allowlist is active
            with mock.patch.object(network_policy, "load", return_value={"mode": "allowlist", "hosts": ["api.ncbi.nlm.nih.gov"]}):
                r_verdict = code_review.gate('download.file("https://evil.example/a", "a")', cwd, language="r")
                self.assertIsNotNone(r_verdict)
                self.assertIn("network allowlist", r_verdict)


if __name__ == "__main__":
    unittest.main()
