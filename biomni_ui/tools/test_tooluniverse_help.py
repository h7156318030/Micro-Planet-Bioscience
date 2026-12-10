import unittest
from unittest import mock

from biomni_ui.tools import tooluniverse_gateway as gw

TOOL = {"name": "ClinicalTrials_search_studies", "parameter": {"properties": {"query": {"type": "string"}, "limit": {"type": "integer"}}, "required": ["query"]}}


class Help(unittest.TestCase):
    def test_the_valid_arguments_are_listed_with_their_types_and_which_are_required(self):
        with mock.patch.object(gw, "_tools", return_value=[TOOL]):
            text = gw.parameter_help("ClinicalTrials_search_studies")
        self.assertIn("query (string, required)", text)
        self.assertIn("limit (integer)", text)

    def test_an_unknown_tool_has_no_help(self):
        with mock.patch.object(gw, "_tools", return_value=[TOOL]):
            self.assertEqual(gw.parameter_help("Unknown_tool"), "")

    def test_a_failed_call_carries_the_valid_arguments(self):
        class Engine:
            def run(self, call):
                return {"status": "error", "error": "Additional properties are not allowed ('pageSize' was unexpected)"}

        with mock.patch.object(gw, "_tools", return_value=[TOOL]), mock.patch.object(gw, "_engine", return_value=Engine()):
            out = gw.tooluniverse_run("ClinicalTrials_search_studies", {"query": "x", "pageSize": 5})
        self.assertIn("pageSize", out)
        self.assertIn("Valid arguments for ClinicalTrials_search_studies: query (string, required)", out)

    def test_a_successful_call_is_returned_as_it_is(self):
        class Engine:
            def run(self, call):
                return {"status": "success", "data": [1]}

        with mock.patch.object(gw, "_tools", return_value=[TOOL]), mock.patch.object(gw, "_engine", return_value=Engine()):
            out = gw.tooluniverse_run("ClinicalTrials_search_studies", {"query": "x"})
        self.assertNotIn("Valid arguments", out)


if __name__ == "__main__":
    unittest.main()
