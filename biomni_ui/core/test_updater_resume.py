"""Unit tests for resumable HTTP Range installer downloads, pause/resume/cancel, and custom-dir Windows upgrade."""

from __future__ import annotations

import hashlib
import http.server
import json
import threading
import time
import unittest
from pathlib import Path
import tempfile

from biomni_ui.core import updater


class _RangeHandler(http.server.BaseHTTPRequestHandler):
    payload: bytes = b""
    drop_after_bytes: int | None = None
    requests_seen: list[str] = []

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return

    def do_GET(self) -> None:  # noqa: N802
        if self.path.endswith(".sha256"):
            digest = hashlib.sha256(self.payload).hexdigest()
            body = f"{digest}  MicroPlanetBioscience-Setup-9.9.9.exe\n".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        rng = self.headers.get("Range")
        self.requests_seen.append(rng or "FULL")
        total = len(self.payload)
        start = 0
        if rng and rng.startswith("bytes="):
            start = int(rng.split("=", 1)[1].split("-", 1)[0])
            if start >= total:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{total}")
                self.end_headers()
                return
            chunk = self.payload[start:]
            self.send_response(206)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Range", f"bytes {start}-{total - 1}/{total}")
            self.send_header("Content-Length", str(len(chunk)))
            self.end_headers()
        else:
            chunk = self.payload
            self.send_response(200)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(total))
            self.end_headers()

        limit = self.drop_after_bytes
        if limit is not None and start == 0:
            self.wfile.write(chunk[:limit])
            self.wfile.flush()
            # Drop connection mid-stream on first request to exercise Range retry
            return
        self.wfile.write(chunk)
        self.wfile.flush()


class TestUpdaterResumableDownload(unittest.TestCase):
    def setUp(self) -> None:
        self._orig_state = dict(updater._AUTO_STATE)
        updater._PAUSE_EVENT.clear()
        updater._CANCEL_EVENT.clear()
        with updater._AUTO_LOCK:
            updater._DOWNLOAD_ACTIVE = False
            updater._AUTO_STATE.update({
                "phase": "idle",
                "installer_name": "",
                "installer_path": "",
                "downloaded_bytes": 0,
                "total_bytes": 0,
                "percent": 0.0,
                "speed_bps": 0.0,
                "eta_seconds": None,
                "resumable": False,
                "retries": 0,
                "error": "",
            })

    def tearDown(self) -> None:
        updater._PAUSE_EVENT.clear()
        updater._CANCEL_EVENT.clear()
        with updater._AUTO_LOCK:
            updater._DOWNLOAD_ACTIVE = False
            updater._AUTO_STATE.clear()
            updater._AUTO_STATE.update(self._orig_state)

    def test_http_range_resume_after_midstream_drop_and_sha256_verify(self) -> None:
        payload = (b"MPB_INSTALLER_BLOCK_" * 60000)  # ~1.2 MB
        _RangeHandler.payload = payload
        _RangeHandler.drop_after_bytes = 300000
        _RangeHandler.requests_seen = []

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _RangeHandler)
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            port = server.server_address[1]
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                info = {
                    "latest": "9.9.9",
                    "name": "v9.9.9",
                    "notes": "Test release",
                    "installer_name": "MicroPlanetBioscience-Setup-9.9.9.exe",
                    "installer_url": f"http://127.0.0.1:{port}/MicroPlanetBioscience-Setup-9.9.9.exe",
                    "installer_size": len(payload),
                    "installer_sha256_url": f"http://127.0.0.1:{port}/MicroPlanetBioscience-Setup-9.9.9.exe.sha256",
                }
                res = updater.download_installer(info, root=root, max_retries=3)
                self.assertTrue(res["verified"])
                self.assertEqual(res["bytes"], len(payload))
                self.assertEqual(res["sha256"], hashlib.sha256(payload).hexdigest())
                self.assertTrue(Path(res["path"]).is_file())
                # First call was FULL, second call resumed via HTTP Range from flushed bytes on disk
                self.assertGreaterEqual(len(_RangeHandler.requests_seen), 2)
                self.assertEqual(_RangeHandler.requests_seen[0], "FULL")
                self.assertTrue(_RangeHandler.requests_seen[1].startswith("bytes="))
                resumed_offset = int(_RangeHandler.requests_seen[1].split("=", 1)[1].split("-", 1)[0])
                self.assertGreater(resumed_offset, 0)
                self.assertLessEqual(resumed_offset, 300000)
                st = updater.get_auto_state(root)
                self.assertEqual(st["phase"], "ready_to_install")
                self.assertEqual(st["percent"], 100.0)
        finally:
            server.shutdown()
            server.server_close()

    def test_rehydrate_paused_partial_download_and_cancel_cleanup(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "pyproject.toml").write_text('[project]\nname="x"\nversion="0.2.1"\n', encoding="utf-8")
            (root / "ui_updates" / "downloads").mkdir(parents=True, exist_ok=True)
            (root / "ui_updates" / "last_check.json").write_text(
                json.dumps({
                    "available": True,
                    "latest": "0.2.2",
                    "name": "v0.2.2",
                    "installer_name": "MicroPlanetBioscience-Setup-0.2.2.exe",
                    "installer_size": 1000,
                }),
                encoding="utf-8",
            )
            part = root / "ui_updates" / "downloads" / "MicroPlanetBioscience-Setup-0.2.2.exe.part"
            part.write_bytes(b"x" * 400)

            st = updater.get_auto_state(root)
            self.assertEqual(st["phase"], "paused")
            self.assertEqual(st["downloaded_bytes"], 400)
            self.assertEqual(st["total_bytes"], 1000)
            self.assertEqual(st["percent"], 40.0)
            self.assertTrue(st["resumable"])

            # Cancel removes partial file cleanly
            with updater._AUTO_LOCK:
                updater._AUTO_STATE["installer_name"] = "MicroPlanetBioscience-Setup-0.2.2.exe"
                updater._AUTO_STATE["latest"] = "0.2.2"
            st2 = updater.cancel_installer_download(root)
            self.assertFalse(part.exists())
            self.assertEqual(st2["phase"], "available")
            self.assertEqual(st2["downloaded_bytes"], 0)

    def test_status_clears_stale_pending_after_restart_only(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "pyproject.toml").write_text('[project]\nname="x"\nversion="0.2.2"\n', encoding="utf-8")
            pdir = root / "ui_updates"
            pdir.mkdir(parents=True, exist_ok=True)
            pending_file = pdir / "pending.json"
            # Current-session pending (at >= _BOOT_AT) is preserved
            pending_file.write_text(json.dumps({"from": "0.2.1", "to": "0.2.2", "state": "applied", "at": updater._BOOT_AT + 10}), encoding="utf-8")
            self.assertIsNotNone(updater.status(root)["pending"])
            self.assertTrue(pending_file.exists())
            # Previous-boot pending (at < _BOOT_AT) is automatically cleared
            pending_file.write_text(json.dumps({"from": "0.2.1", "to": "0.2.2", "state": "applied", "at": updater._BOOT_AT - 10}), encoding="utf-8")
            self.assertIsNone(updater.status(root)["pending"])
            self.assertFalse(pending_file.exists())

    def test_apply_refuses_source_zip_on_packaged_desktop(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            parent = Path(td)
            root = parent / "app"
            staged = parent / "staged"
            root.mkdir()
            staged.mkdir()
            (parent / "Micro-Planet-Bioscience.exe").write_bytes(b"exe")
            (root / "pyproject.toml").write_text('[project]\nname="x"\nversion="0.2.1"\n', encoding="utf-8")
            (staged / "pyproject.toml").write_text('[project]\nname="x"\nversion="0.2.2"\n', encoding="utf-8")
            with self.assertRaises(RuntimeError):
                updater.apply(staged, root=root, confirm=True)

    def test_install_and_restart_stops_electron_before_nsis_on_windows(self) -> None:
        from unittest import mock

        with tempfile.TemporaryDirectory() as td:
            parent = Path(td)
            root = parent / "app"
            dl = root / "ui_updates" / "downloads"
            dl.mkdir(parents=True)
            inst = dl / "MicroPlanetBioscience-Setup-0.2.2.exe"
            inst.write_bytes(b"MZ" + b"0" * 16)
            (parent / "Micro-Planet-Bioscience.exe").write_bytes(b"MZ")
            (root / "pyproject.toml").write_text('[project]\nname="x"\nversion="0.2.1"\n', encoding="utf-8")
            (root / "ui_updates" / "pending.json").write_text(json.dumps({"from": "0.2.1", "to": "0.2.2", "state": "applied", "at": updater._BOOT_AT + 1}), encoding="utf-8")
            (root / "ui_updates" / "last_check.json").write_text(json.dumps({"available": True, "latest": "0.2.2", "installer_name": inst.name}), encoding="utf-8")
            (dl / f"{inst.name}.verified.json").write_text(json.dumps({"verified": True, "sha256": "0" * 64}), encoding="utf-8")

            captured_scripts: list[str] = []

            def fake_popen(cmd, **kw):
                ps_path = Path(cmd[-1])
                if ps_path.exists():
                    captured_scripts.append(ps_path.read_text(encoding="utf-8"))
                return mock.Mock()

            with updater._AUTO_LOCK:
                updater._AUTO_STATE["phase"] = "idle"
                updater._AUTO_STATE["installer_path"] = ""
            with mock.patch.object(updater.platform, "system", return_value="Windows"), \
                 mock.patch.object(updater.subprocess, "Popen", side_effect=fake_popen), \
                 mock.patch.object(updater.threading, "Thread", return_value=mock.Mock()):
                res = updater.install_and_restart(root=root, confirm=True)
            self.assertEqual(res["mode"], "windows_silent_relaunch")
            self.assertFalse((root / "ui_updates" / "pending.json").exists())
            self.assertTrue(captured_scripts)
            script = captured_scripts[0]
            self.assertIn("Stop-Process -Force", script)
            self.assertLess(script.index("Stop-Process"), script.index("cmd.exe /c $cmdLine"))
            self.assertIsNone(res["backup"])

    def test_parallel_chunks_reassemble_exact_file_and_sha256(self) -> None:
        payload = (b"MicroPlanetBioscience-ParallelChunk-" * 5000) + b"TAIL"
        expected_sha = hashlib.sha256(payload).hexdigest()

        class _FakeResp:
            def __init__(self, start: int, end: int) -> None:
                self.status_code = 206
                self._slice = payload[start : end + 1]

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def iter_bytes(self, chunk_size: int = 1024):
                for i in range(0, len(self._slice), chunk_size):
                    yield self._slice[i : i + chunk_size]

        class _FakeClient:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def stream(self, method: str, url: str, headers: dict[str, str]):
                rng = headers["Range"].removeprefix("bytes=")
                s, e = (int(x) for x in rng.split("-", 1))
                return _FakeResp(s, e)

        with tempfile.TemporaryDirectory() as tmp:
            part = Path(tmp) / "setup.exe.part"
            updater._CANCEL_EVENT.clear()
            updater._PAUSE_EVENT.clear()
            seen: list[tuple[int, int]] = []
            ok = updater._download_parallel_chunks(
                "https://example.invalid/setup.exe",
                part,
                len(payload),
                {"User-Agent": "test"},
                lambda d, t: seen.append((d, t)),
                workers=6,
                client_factory=_FakeClient,
            )
            self.assertTrue(ok)
            self.assertEqual(part.read_bytes(), payload)
            self.assertEqual(hashlib.sha256(part.read_bytes()).hexdigest(), expected_sha)
            self.assertEqual(seen[-1], (len(payload), len(payload)))


if __name__ == "__main__":
    unittest.main()
