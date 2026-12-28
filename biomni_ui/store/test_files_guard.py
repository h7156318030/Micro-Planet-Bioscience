"""The file serving guard: the app's own data (keys, login, settings, the database) is never served as a result, while the screenshots the
agent took are, and a normal result file inside the workspace still is."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.store import files


class AppDataGuard(unittest.TestCase):
    def test_settings_keys_and_database_are_app_data(self):
        for name in ("prefs.json", "providers.json", "secrets/chatgpt_auth.bin", "biomni_ui.db"):
            with self.subTest(name=name):
                self.assertTrue(files.is_app_data(files.APP_DATA / name))

    def test_the_agents_screenshots_are_not_app_data(self):
        self.assertFalse(files.is_app_data(files.APP_DATA / "computer_shots" / "screen-1.png"))
        self.assertFalse(files.is_app_data(files.APP_DATA / "browser_shots" / "page-1.png"))

    def test_resolve_serves_results_and_screenshots_but_not_app_data(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            root = Path(d).resolve()
            app_data = root / "ui_data"
            (app_data / "computer_shots").mkdir(parents=True)
            (app_data / "uploads" / "conv1").mkdir(parents=True)
            (app_data / "results" / "conv1").mkdir(parents=True)
            (app_data / "secrets").mkdir(parents=True)
            (root / "table.csv").write_text("a,b\n1,2\n", encoding="utf-8")
            (app_data / "prefs.json").write_text("{}", encoding="utf-8")
            (app_data / "secrets" / "key.txt").write_text("secret", encoding="utf-8")
            (app_data / "computer_shots" / "screen-1.png").write_bytes(b"png")
            (app_data / "uploads" / "conv1" / "script.py").write_text("print(1)\n", encoding="utf-8")
            (app_data / "uploads" / "conv1" / "variants.vcf").write_text("##fileformat=VCFv4.2\n", encoding="utf-8")
            (app_data / "results" / "conv1" / "out.csv").write_text("x\n1\n", encoding="utf-8")
            with mock.patch.object(files, "APP_DATA", app_data):
                self.assertIsNotNone(files.resolve("table.csv", [root]))
                self.assertIsNotNone(files.resolve("ui_data/computer_shots/screen-1.png", [root]))
                self.assertIsNotNone(files.resolve("ui_data/uploads/conv1/script.py", [root]))
                self.assertIsNotNone(files.resolve("ui_data/uploads/conv1/variants.vcf", [root]))
                self.assertIsNotNone(files.resolve("ui_data/results/conv1/out.csv", [root]))
                self.assertIsNone(files.resolve("ui_data/prefs.json", [root]))
                self.assertIsNone(files.resolve("ui_data/secrets/key.txt", [root]))


if __name__ == "__main__":
    unittest.main()
