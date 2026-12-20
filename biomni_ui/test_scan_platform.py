"""The platform scan: the source is free of what it reports as bugs (syntax errors, undefined names, redefinitions), and its helpers read what they should."""

import importlib.util
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

_SCAN_PATH = Path(__file__).resolve().parents[1] / "scripts" / "scan_platform.py"
if _SCAN_PATH.is_file():
    SPEC = importlib.util.spec_from_file_location("scan_platform", _SCAN_PATH)
    scan = importlib.util.module_from_spec(SPEC)
    assert SPEC is not None and SPEC.loader is not None
    SPEC.loader.exec_module(scan)
else:
    scan = None


@unittest.skipUnless(scan is not None, "scripts/scan_platform.py is not present in this checkout")
class Scan(unittest.TestCase):
    def test_the_source_has_no_undefined_names_or_redefinitions(self):
        found = scan.static_checks()
        if found and found[0].startswith("ruff is not installed"):
            self.skipTest("ruff is not installed")
        self.assertEqual(found, [])

    def test_recent_model_errors_are_reported_and_the_test_rows_are_not(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            (root / "ui_data").mkdir()
            now = time.strftime("%Y-%m-%d %H:%M:%S")
            old = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - 3 * 86400))
            rows = [{"time": now, "model": "m", "status": 401, "detail": "bad key"}, {"time": now, "model": "gpt-x", "status": 429, "detail": "slow down"}, {"time": old, "model": "gpt-x", "status": 500, "detail": "old"}]
            (root / "ui_data" / "model_errors.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
            (root / "ui_data" / "server.err.log").write_text("fine\nTraceback (most recent call last):\n  File x\nValueError: boom\n", encoding="utf-8")
            with mock.patch.object(scan, "ROOT", root):
                out = scan.log_findings()
        self.assertEqual(len(out), 2)
        self.assertIn("1 traceback", out[0])
        self.assertIn("ValueError: boom", out[0])
        self.assertIn("1 model error(s)", out[1])
        self.assertIn("429", out[1])


if __name__ == "__main__":
    unittest.main()
