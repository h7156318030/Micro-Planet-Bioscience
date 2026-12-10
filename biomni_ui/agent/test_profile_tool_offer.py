"""The profile tool is one the model is offered in every run, with a spec that asks for one JSON object, and a sub-agent never gets it."""

import unittest

from biomni_ui.agent import native_agent


class ProfileToolOffer(unittest.TestCase):
    def test_the_profile_tool_is_offered_in_every_run(self):
        names = {t.get("name") for t in native_agent.active_tools()}
        self.assertIn("update_profile", names)

    def test_a_sub_agent_does_not_get_it(self):
        self.assertIn("update_profile", native_agent.SUB_EXCLUDED)

    def test_its_spec_takes_a_title_and_one_json_object_of_fields(self):
        spec = native_agent.UPDATE_PROFILE_SPEC
        self.assertEqual(spec["name"], "update_profile")
        self.assertEqual(spec["parameters"]["required"], ["title", "fields"])
        self.assertEqual(spec["parameters"]["properties"]["fields"]["type"], "string")


if __name__ == "__main__":
    unittest.main()
