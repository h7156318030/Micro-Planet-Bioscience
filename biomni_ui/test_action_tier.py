"""T19, phase 1: the action tier is stored with the other preferences, defaults to auto, and an unknown value falls back to the default.
Nothing else changes yet: the tiers do not alter behaviour until the rule step of the design."""

import tempfile
import unittest
from pathlib import Path

from biomni_ui.core import prefs


class ActionTier(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.store = prefs.PrefsStore(Path(self._tmp.name) / "prefs.json")

    def test_the_default_is_auto(self):
        self.assertEqual(self.store.load()["prefs"]["action_tier"], "auto")
        self.assertEqual(prefs.DEFAULTS["prefs"]["action_tier"], "auto")

    def test_a_chosen_tier_is_kept(self):
        for tier in prefs.TIERS:
            saved = self.store.save({"prefs": {"action_tier": tier}})
            self.assertEqual(saved["prefs"]["action_tier"], tier)
            self.assertEqual(self.store.load()["prefs"]["action_tier"], tier)

    def test_an_unknown_value_falls_back_to_the_default(self):
        self.assertEqual(prefs.clean({"prefs": {"action_tier": "root"}})["prefs"]["action_tier"], "auto")
        self.assertEqual(prefs.clean({"prefs": {"action_tier": "MANUAL"}})["prefs"]["action_tier"], "manual")

    def test_saving_other_preferences_keeps_the_tier(self):
        self.store.save({"prefs": {"action_tier": "manual"}})
        self.store.save({"prefs": {"language": "python"}})
        self.assertEqual(self.store.load()["prefs"]["action_tier"], "manual")


if __name__ == "__main__":
    unittest.main()
