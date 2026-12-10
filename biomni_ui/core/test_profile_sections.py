"""The profile's own sections: a research area the user types in is kept, the modules the user adds are saved and shown to the agent, and an
unknown colour palette falls back to the original look."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.core import prefs, profile


class Sections(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        patch = mock.patch.object(profile, "STORE", Path(tmp.name) / "prefs.json")
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_research_area_the_user_typed_in_is_kept(self):
        saved = profile.save({"areas": ["Immunology", "Soil microbiology"]})
        self.assertEqual(saved["areas"], ["Immunology", "Soil microbiology"])

    def test_the_modules_the_user_adds_are_saved_without_empty_entries(self):
        saved = profile.save({"custom_sections": [{"title": "Awards", "items": ["Prize A", "  ", "Prize B"]}]})
        self.assertEqual(saved["custom_sections"], [{"title": "Awards", "items": ["Prize A", "Prize B"]}])

    def test_a_module_without_a_title_is_dropped_and_a_bad_value_is_refused(self):
        saved = profile.save({"custom_sections": [{"title": "  ", "items": ["x"]}, {"title": "Grants", "items": []}]})
        self.assertEqual(saved["custom_sections"], [{"title": "Grants", "items": []}])
        with self.assertRaises(ValueError):
            profile.save({"custom_sections": "not a list"})

    def test_the_modules_reach_the_agent_briefing(self):
        profile.save({"custom_sections": [{"title": "Teaching", "items": ["Cell biology, 2025"]}]})
        text = prefs.briefing(profile._store().load())
        self.assertIn("Teaching: Cell biology, 2025", text)


class Palette(unittest.TestCase):
    def test_a_known_palette_is_kept_and_an_unknown_one_is_the_original_look(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            store = prefs.PrefsStore(Path(d) / "prefs.json")
            self.assertEqual(store.load()["prefs"]["palette"], "default")
            store.save({"prefs": {"palette": "sage"}})
            self.assertEqual(store.load()["prefs"]["palette"], "sage")
            store.save({"prefs": {"palette": "neon-pink"}})
            self.assertEqual(store.load()["prefs"]["palette"], "default")


if __name__ == "__main__":
    unittest.main()
