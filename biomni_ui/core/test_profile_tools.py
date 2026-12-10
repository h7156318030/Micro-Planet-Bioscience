"""The agent's profile tool: a change the user asked for is saved and reported, a value the form would refuse is not saved, and the app's
own fields and unknown fields are left alone."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.core import profile, profile_tools


class UpdateProfile(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        patch = mock.patch.object(profile, "STORE", Path(tmp.name) / "prefs.json")
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_changed_field_is_saved_and_the_reply_shows_before_and_after(self):
        profile.save({"position": "Lecturer"})
        reply = profile_tools.update_profile(json.dumps({"position": "Associate Professor"}))
        self.assertEqual(profile.load()["position"], "Associate Professor")
        self.assertIn("position: Lecturer -> Associate Professor", reply)

    def test_a_list_field_is_replaced_and_the_reply_counts_its_entries(self):
        profile.save({"publications": ["Paper A"]})
        reply = profile_tools.update_profile(json.dumps({"publications": ["Paper A", "Paper B"]}))
        self.assertEqual(profile.load()["publications"], ["Paper A", "Paper B"])
        self.assertIn("publications: 1 entry: Paper A -> 2 entries: Paper A; Paper B", reply)

    def test_a_value_the_form_would_refuse_is_not_saved(self):
        profile.save({"position": "Lecturer"})
        reply = profile_tools.update_profile(json.dumps({"position": "x" * 5000}))
        self.assertTrue(reply.startswith("Not saved"), reply)
        self.assertEqual(profile.load()["position"], "Lecturer")

    def test_app_fields_and_unknown_fields_are_left_alone(self):
        before = profile.load()
        reply = profile_tools.update_profile(json.dumps({"learned": [{"topic": "x"}], "brief": {"cap": 3}, "position": "Dean"}))
        after = profile.load()
        self.assertEqual(after["position"], "Dean")
        self.assertEqual(after["learned"], before["learned"])
        self.assertEqual(after["brief"], before["brief"])
        self.assertIn("Not changed (not profile fields): brief, learned", reply)

    def test_text_that_is_not_json_is_explained_and_saves_nothing(self):
        before = profile.load()
        reply = profile_tools.update_profile("{not json")
        self.assertIn("could not be read as JSON", reply)
        self.assertEqual(profile.load(), before)

    def test_a_value_that_is_already_saved_reports_no_change(self):
        profile.save({"position": "Dean"})
        reply = profile_tools.update_profile(json.dumps({"position": "Dean"}))
        self.assertIn("nothing changed", reply)

    def test_a_dict_is_accepted_as_well_as_text(self):
        profile_tools.update_profile({"institution": "Lab A"})
        self.assertEqual(profile.load()["institution"], "Lab A")

    def test_the_tool_is_offered_to_the_agent(self):
        from biomni_ui.agent import fast_tools

        schemas = {s["name"]: s for s in fast_tools.SCHEMAS}
        self.assertEqual(schemas["update_profile"]["module"], "biomni_ui.core.profile_tools")


if __name__ == "__main__":
    unittest.main()
