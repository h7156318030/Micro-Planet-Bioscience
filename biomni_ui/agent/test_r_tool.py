import unittest
from unittest import mock

from biomni_ui.agent import native_agent


class RToolListing(unittest.TestCase):
    def names(self) -> list[str]:
        return [t.get("name") for t in native_agent.active_tools()]

    def test_the_r_tool_is_offered_when_r_is_installed(self):
        with mock.patch.object(native_agent, "_r_on", return_value=True):
            self.assertIn("r", self.names())

    def test_the_r_tool_is_not_offered_without_r(self):
        with mock.patch.object(native_agent, "_r_on", return_value=False):
            self.assertNotIn("r", self.names())

    def test_the_python_tool_is_always_there(self):
        with mock.patch.object(native_agent, "_r_on", return_value=False):
            self.assertIn("python", self.names())

    def test_the_r_spec_asks_for_a_title_and_code(self):
        self.assertEqual(native_agent.R_SPEC["parameters"]["required"], ["title", "code"])

    def test_the_extra_tools_listing_also_hides_r_without_r(self):
        with mock.patch.dict("os.environ", {"BIOMNI_UI_EXTRA_TOOLS": "1"}), mock.patch.object(native_agent, "_r_on", return_value=False):
            self.assertNotIn("r", self.names())


if __name__ == "__main__":
    unittest.main()
