"""Unit tests for v0.1.9 Kilo Auto-Best selector, batch software installer, and persisted UI language."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from biomni_ui.core import prefs
from biomni_ui.models import kilo_selector
from biomni_ui.store import availability


class TestV019Upgrades(unittest.TestCase):
    def test_kilo_curated_defaults_to_fast_1m_free_model(self) -> None:
        curated = kilo_selector.list_curated()
        self.assertGreaterEqual(len(curated), 3)
        self.assertEqual(curated[0]["model"], "nvidia/nemotron-3.5-lightning:free")
        self.assertTrue(all(m["model"].endswith(":free") for m in curated))

    def test_ui_lang_persists_in_prefs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            st = prefs.PrefsStore(Path(td) / "prefs.json")
            self.assertEqual(st.load()["prefs"]["ui_lang"], "en")
            st.save({"profile": {}, "prefs": {"ui_lang": "zh"}})
            self.assertEqual(st.load()["prefs"]["ui_lang"], "zh")
            # Invalid value falls back to default "en"
            st.save({"profile": {}, "prefs": {"ui_lang": "xx"}})
            self.assertEqual(st.load()["prefs"]["ui_lang"], "en")

    def test_batch_install_validation_and_mirror_cmd(self) -> None:
        with self.assertRaises(ValueError):
            availability.install_batch([])
        with self.assertRaises(ValueError):
            availability.install_batch([f"pkg{i}" for i in range(35)])
        cmd = availability._pip_install_cmd(["scanpy"], mirror="tuna")
        self.assertIn("scanpy", cmd)
        self.assertTrue(any("tuna.tsinghua.edu.cn" in part for part in cmd))


if __name__ == "__main__":
    unittest.main()
