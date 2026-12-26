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


if __name__ == "__main__":
    unittest.main()
