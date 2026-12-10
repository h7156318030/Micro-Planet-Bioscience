"""browser_batch: a form is one call, a click only at the end, every action checked on its own, the batch stops at the first failure."""

import unittest
from unittest import mock

from biomni_ui.tools import device_agent as dev


def allow(tool, call_id):
    return "allow"


class Batch(unittest.TestCase):
    def test_the_actions_are_checked_for_shape_and_for_clicks_in_the_middle(self):
        ok, why = dev.batch_actions({"actions": [{"tool": "browser_fill", "args": {"fields": []}}, {"tool": "browser_click", "args": {"ref": 3}}]})
        self.assertEqual((len(ok), why), (2, ""))
        self.assertIn("only be the last", dev.batch_actions({"actions": [{"tool": "browser_click", "args": {"ref": 3}}, {"tool": "browser_fill", "args": {}}]})[1])
        self.assertIn("cannot be in a batch", dev.batch_actions({"actions": [{"tool": "bash", "args": {}}]})[1])
        self.assertIn("cannot be in a batch", dev.batch_actions({"actions": [{"tool": "browser_open", "args": {"url": "x"}}]})[1])  # a new page ends the batch too
        self.assertIn("Give actions", dev.batch_actions({})[1])
        self.assertIn("At most", dev.batch_actions({"actions": [{"tool": "browser_press", "args": {}}] * 13})[1])

    def test_one_action_that_is_not_allowed_stops_the_whole_batch_before_anything_runs(self):
        seen = []

        def permit(tool, call_id):
            seen.append(tool)
            return "deny" if "attach a file" in tool else "allow"

        with mock.patch.object(dev.bt, "waiting", return_value=""), mock.patch.object(dev.bt, "audit"), mock.patch.object(dev.bt, "current_host", return_value="example.com", create=True):
            out = dev.gate("browser_batch", {"actions": [{"tool": "browser_fill", "args": {"fields": [{"ref": 1, "text": "a"}]}}, {"tool": "browser_upload", "args": {"ref": 2, "path": "cv.txt"}}]}, permit, "c1")
        self.assertIn("Refused", out)
        self.assertIn("nothing of the batch was run", out)

    def test_a_batch_runs_in_order_and_stops_at_the_first_failure(self):
        # call itself is under test, so patch only what it dispatches to
        with mock.patch.object(dev.bt, "fill_many", return_value="Filled 2"), mock.patch.object(dev.bt, "choose", return_value="The browser step failed: boom"), mock.patch.object(dev.bt, "check") as chk:
            out = dev.call("browser_batch", {"actions": [{"tool": "browser_fill", "args": {"fields": [{"ref": 1, "text": "a"}]}}, {"tool": "browser_choose", "args": {"ref": 4, "option": "x"}},
                                                         {"tool": "browser_check", "args": {"ref": 7, "checked": True}}]})
        self.assertIn("1. browser_fill: Filled 2", out)
        self.assertIn("Stopped at action 2 of 3", out)
        chk.assert_not_called()  # nothing after the failure ran

    def test_a_finished_batch_says_so(self):
        with mock.patch.object(dev.bt, "fill_many", return_value="Filled 1"), mock.patch.object(dev.bt, "choose", return_value="Chose x"):
            out = dev.call("browser_batch", {"actions": [{"tool": "browser_fill", "args": {"fields": [{"ref": 1, "text": "a"}]}}, {"tool": "browser_choose", "args": {"ref": 4, "option": "x"}}]})
        self.assertIn("All 2 actions done", out)

    def test_the_agent_is_offered_the_tool(self):
        self.assertIn("browser_batch", dev.BROWSER_NAMES)


if __name__ == "__main__":
    unittest.main()


class ReadAfter(unittest.TestCase):
    """The check goes with the step: one call, not a call and then a read."""

    def test_a_batch_and_a_click_can_read_the_page_when_done(self):
        with mock.patch.object(dev.bt, "fill_many", return_value="Filled 1"), mock.patch.object(dev.bt, "read_page", return_value="Title: Saved page") as rd:
            out = dev.call("browser_batch", {"read_after": True, "actions": [{"tool": "browser_fill", "args": {"fields": [{"ref": 1, "text": "a"}]}}]})
        self.assertIn("Page now:\nTitle: Saved page", out)
        self.assertNotIn("Read the page to check it", out)
        self.assertEqual(rd.call_args.args[1], "tree")
        with mock.patch.object(dev.bt, "click", return_value="Clicked 7."), mock.patch.object(dev.bt, "read_page", return_value="Title: Drafts"):
            out2 = dev.call("browser_click", {"ref": 7, "read_after": True})
        self.assertIn("Clicked 7.", out2)
        self.assertIn("Page now:\nTitle: Drafts", out2)
        with mock.patch.object(dev.bt, "click", return_value="Clicked 7."), mock.patch.object(dev.bt, "read_page") as rd2:
            self.assertEqual(dev.call("browser_click", {"ref": 7}), "Clicked 7.")  # without it nothing is read
        rd2.assert_not_called()

    def test_a_failed_batch_shows_the_page_too(self):
        with mock.patch.object(dev.bt, "choose", return_value="The browser step failed: boom"), mock.patch.object(dev.bt, "read_page", return_value="PAGE") as rd:
            out = dev.call("browser_batch", {"read_after": True, "actions": [{"tool": "browser_choose", "args": {"ref": 4, "option": "x"}}]})
        self.assertIn("Stopped at action 1", out)
        rd.assert_called_once()  # a failure is shown with the page too, so the next step does not need a read
