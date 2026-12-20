from __future__ import annotations

import os
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock


class TestA1KnowHowPromptGating(unittest.TestCase):
    def _make_stub_a1(self, body_sentinel: str):
        from biomni.agent.a1 import A1

        agent = A1.__new__(A1)
        agent.path = tempfile.gettempdir()
        agent.module2api = {}
        agent.data_lake_dict = {}
        agent.library_content_dict = {}
        agent.llm = object()
        agent.llm_model_name = "test-model"
        agent.use_tool_retriever = False
        agent.know_how_loader = SimpleNamespace(
            documents={
                "doc_1": {
                    "id": "doc_1",
                    "name": "Single Cell QC",
                    "description": "Concise QC thresholds for scRNA-seq.",
                    "content_without_metadata": body_sentinel,
                    "metadata": {"source": "test"},
                }
            }
        )
        return agent

    def test_configure_uses_lightweight_knowhow_summaries_by_default(self) -> None:
        sentinel = "SENTINEL_FULL_KNOWHOW_BODY_ONLY_WHEN_OPTED_IN"
        agent = self._make_stub_a1(sentinel)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("BIOMNI_A1_FULL_KNOWHOW", None)
            agent.configure()
        self.assertIn("Single Cell QC", agent.system_prompt)
        self.assertIn("Concise QC thresholds for scRNA-seq.", agent.system_prompt)
        self.assertNotIn(sentinel, agent.system_prompt)

    def test_configure_includes_full_knowhow_when_env_opt_in(self) -> None:
        sentinel = "SENTINEL_FULL_KNOWHOW_BODY_ONLY_WHEN_OPTED_IN"
        agent = self._make_stub_a1(sentinel)
        with mock.patch.dict(os.environ, {"BIOMNI_A1_FULL_KNOWHOW": "1"}, clear=False):
            agent.configure()
        self.assertIn("Single Cell QC", agent.system_prompt)
        self.assertIn(sentinel, agent.system_prompt)


class TestRInstallerAndRoutes(unittest.TestCase):
    def setUp(self) -> None:
        from biomni_ui.core import r_installer

        with r_installer._lock:
            r_installer._job.update(
                id=None,
                running=False,
                returncode=None,
                ok=None,
                method="",
                log=[],
                fallback_url=r_installer.CRAN_URL,
            )

    def test_missing_winget_fails_honestly_with_cran_fallback(self) -> None:
        from biomni_ui.core import r_installer

        with (
            mock.patch.object(r_installer.sys, "platform", "win32"),
            mock.patch.object(r_installer.shutil, "which", return_value=None),
        ):
            res = r_installer.start()
        self.assertFalse(res["running"])
        self.assertFalse(res["ok"])
        self.assertEqual(res["returncode"], -1)
        self.assertEqual(res["method"], "manual")
        self.assertEqual(res["fallback_url"], "https://cran.r-project.org/")
        self.assertTrue(any("winget" in line.lower() for line in res["log"]))

    def test_missing_brew_on_darwin_fails_honestly_with_cran_fallback(self) -> None:
        from biomni_ui.core import r_installer

        with (
            mock.patch.object(r_installer.sys, "platform", "darwin"),
            mock.patch.object(r_installer.shutil, "which", return_value=None),
        ):
            res = r_installer.start()
        self.assertFalse(res["running"])
        self.assertFalse(res["ok"])
        self.assertEqual(res["returncode"], -1)
        self.assertEqual(res["fallback_url"], "https://cran.r-project.org/")
        self.assertTrue(any("homebrew" in line.lower() or "brew" in line.lower() for line in res["log"]))

    def test_mocked_winget_install_runs_expected_command_and_refreshes_cache(self) -> None:
        from biomni_ui.core import r_installer

        seen_cmds: list[list[str]] = []

        class FakeProc:
            def __init__(self, cmd, **kwargs) -> None:
                seen_cmds.append(list(cmd))
                self.stdout = iter(["Installing RProject.R...\n", "Successfully installed\n"])

            def wait(self) -> int:
                return 0

        with (
            mock.patch.object(r_installer.sys, "platform", "win32"),
            mock.patch.object(r_installer.shutil, "which", return_value=r"C:\Windows\System32\winget.exe"),
            mock.patch.object(r_installer.subprocess, "Popen", FakeProc),
            mock.patch.object(r_installer, "_refresh_r_cache") as mock_refresh,
        ):
            res = r_installer.start()
            self.assertEqual(res["method"], "winget")
            deadline = time.time() + 5.0
            while time.time() < deadline:
                cur = r_installer.status()
                if not cur["running"]:
                    break
                time.sleep(0.02)

        final = r_installer.status()
        self.assertFalse(final["running"])
        self.assertTrue(final["ok"])
        self.assertEqual(final["returncode"], 0)
        self.assertEqual(
            seen_cmds,
            [
                [
                    r"C:\Windows\System32\winget.exe",
                    "install",
                    "--id",
                    "RProject.R",
                    "--silent",
                    "--accept-package-agreements",
                    "--accept-source-agreements",
                ]
            ],
        )
        self.assertTrue(any("Successfully installed" in line for line in final["log"]))
        mock_refresh.assert_called_once()

    def test_runtime_r_install_routes_get_post_and_conflict(self) -> None:
        from fastapi.testclient import TestClient

        from biomni_ui import server as srv
        from biomni_ui.core import r_installer

        client = TestClient(srv.app)

        with (
            mock.patch.object(r_installer.sys, "platform", "win32"),
            mock.patch.object(r_installer.shutil, "which", return_value=None),
        ):
            r_get = client.get("/api/runtime/r/install")
            self.assertEqual(r_get.status_code, 200)
            self.assertIn("fallback_url", r_get.json())

            r_post = client.post("/api/runtime/r/install")
            self.assertEqual(r_post.status_code, 200)
            data = r_post.json()
            self.assertFalse(data["ok"])
            self.assertEqual(data["returncode"], -1)
            self.assertEqual(data["fallback_url"], "https://cran.r-project.org/")

        with mock.patch.object(r_installer, "start", side_effect=RuntimeError("An R installation is already running.")):
            r_conflict = client.post("/api/runtime/r/install")
            self.assertEqual(r_conflict.status_code, 409)


if __name__ == "__main__":
    unittest.main()
