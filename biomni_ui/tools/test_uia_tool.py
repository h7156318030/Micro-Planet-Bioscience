"""Operating any app through UI Automation: what the agent reads of a window, a control taken by name, an ambiguous name refused with the list, and the gate in front of a click.
PowerShell is replaced by a stand-in here; the same steps were run against a real Calculator."""

import subprocess
import unittest
from unittest import mock

from biomni_ui.tools import device_agent as dev
from biomni_ui.tools import uia_tool as ut

SEVEN = {"i": 50, "depth": 3, "name": "Seven", "type": "Button", "id": "num7Button", "enabled": True, "x": 112, "y": 430}


class Uia(unittest.TestCase):
    def test_the_tree_lists_controls_with_name_type_id_and_nesting(self):
        got = {"window": "Calculator", "count": 2, "items": [{**SEVEN}, {"i": 51, "depth": 1, "name": "Display is 12", "type": "Text", "id": "CalculatorResults", "enabled": True, "value": "12"}]}
        with mock.patch.object(ut, "_run", return_value=got):
            text = ut.tree("Calculator")
        self.assertIn("Window “Calculator” (2 controls shown)", text)
        self.assertIn("[50] Button “Seven” id=num7Button at 112,430", text)
        self.assertIn("value=“12”", text)

    def test_a_missing_window_lists_the_windows_that_are_open(self):
        with mock.patch.object(ut, "_run", return_value={"error": "No window has that title.", "windows": ["Calculator", "Notepad"]}):
            text = ut.tree("x")
        self.assertIn("Visible windows: Calculator; Notepad", text)

    def test_a_name_that_matches_several_controls_is_refused_with_the_list(self):
        with mock.patch.object(ut, "_run", return_value={"error": "More than one control matches (2). Give the type or the index.", "matches": [SEVEN, {**SEVEN, "i": 51}]}):
            text = ut.click("Calculator", "Seven")
        self.assertIn("More than one control matches", text)
        self.assertIn("[51]", text)

    def test_a_click_says_how_it_was_done_and_a_fill_reads_the_control_back(self):
        with mock.patch.object(ut, "_run", return_value={"done": "invoked", "control": SEVEN}):
            self.assertIn("invoked", ut.click("Calculator", "Seven"))
        box = {"i": 3, "depth": 1, "name": "Search", "type": "Edit", "value": "FDA", "enabled": True}
        with mock.patch.object(ut, "_run", return_value={"done": "set", "before": "", "control": box}):
            text = ut.set_text("App", "Search", "FDA")
        self.assertIn("now reads “FDA”", text)

    def test_an_app_that_does_not_answer_is_reported(self):
        with mock.patch.object(ut.subprocess, "run", side_effect=subprocess.TimeoutExpired("powershell", 1)):
            self.assertIn("did not answer", ut._run({"action": "tree", "window": "x"})["error"])

    def test_a_click_that_may_send_or_delete_is_asked_each_time_and_an_ordinary_one_is_not(self):
        asked = []
        dev.gate("ui_click", {"window": "Mail", "name": "Send"}, lambda t, c: asked.append(t) or "deny", "1")
        dev.gate("ui_click", {"window": "Calculator", "name": "Seven"}, lambda t, c: asked.append(t) or "allow", "2")
        self.assertFalse(dev.released_in_chat(asked[0]))
        self.assertTrue(dev.released_in_chat(asked[1]))

    def test_the_ui_steps_are_dispatched(self):
        for name in dev.UI_NAMES:
            with mock.patch.object(ut, "_run", return_value={"error": "x"}):
                self.assertNotIn("No such device step", dev.call(name, {"window": "w", "name": "n"}))


if __name__ == "__main__":
    unittest.main()
