"""The release of the chat confirmations (device_agent.released_in_chat, applied by the runner's permit): the browser and computer steps of
a chat task run without a question, while the sensitive browser steps keep asking, and a sign-in or check page is still not passed."""

import unittest
from unittest import mock

from biomni_ui.tools import browser_tool as bt
from biomni_ui.tools import computer_tool as ct
from biomni_ui.tools import device_agent as da


def deny(tool, call_id):
    return "deny"


class Released(unittest.TestCase):
    def setUp(self):
        self.assertFalse(da.ASK_EACH_STEP, "the chat confirmations are released by default")
        for target in (bt, ct):
            p = mock.patch.object(target, "audit")
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(bt, "current_host", return_value="example.org")
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(bt, "waiting", return_value="")
        p.start()
        self.addCleanup(p.stop)

    def test_the_browser_and_computer_steps_are_released_in_chat(self):
        for tool in ("Browser: open pages on example.org", "Browser: use the page on example.org", "Browser: fill fields on example.org",
                     "Computer: type hello [abc123]", "Computer: control this computer's screen and mouse"):
            self.assertTrue(da.released_in_chat(tool), tool)

    def test_the_sensitive_steps_and_other_tools_are_not_released(self):
        self.assertFalse(da.released_in_chat("Browser: click “Submit order” on example.org (may submit, buy, pay, send, delete or sign in) [abc123]"))
        self.assertFalse(da.released_in_chat("Connector: a database"))

    def test_a_sign_in_or_check_page_is_still_not_passed_by_the_agent(self):
        with mock.patch.object(bt, "waiting", return_value="a sign-in page"):
            self.assertIn("Refused", da.gate("browser_click", {"ref": 3}, lambda t, c: "allow", "c1"))

    def test_the_gate_follows_the_permit(self):
        # The release is the runner's permit (see runner.py); the gate itself still refuses what its permit refuses.
        self.assertIn("Refused", da.gate("computer_type", {"text": "hello"}, deny, "c1"))


if __name__ == "__main__":
    unittest.main()
