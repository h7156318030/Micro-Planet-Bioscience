import unittest
from unittest import mock

from biomni_ui.tools import browser_tool as bt
from biomni_ui.tools import device_agent as da


class Switches(unittest.TestCase):
    def test_nothing_is_offered_until_the_switch_is_on(self):
        self.assertEqual(da.offered(lambda k: False), ())
        self.assertEqual(da.offered(lambda k: k == "browser_control"), da.BROWSER_NAMES)
        self.assertEqual(da.offered(lambda k: k == "computer_control"), da.COMPUTER_NAMES)


class Sensitive(unittest.TestCase):
    def test_actions_that_can_submit_pay_send_delete_or_sign_in_are_sensitive(self):
        for label in ("Submit order", "Pay now", "Delete account", "Sign in", "Send message", "购买", "提交", "删除"):
            self.assertTrue(bt.sensitive(label), label)
        for label in ("Read more", "Next page", "Search", "Abstract"):
            self.assertFalse(bt.sensitive(label), label)


class Gate(unittest.TestCase):
    def setUp(self):
        self.asked = []
        self._audit = mock.patch.object(bt, "audit")
        self._caudit = mock.patch.object(da.ct, "audit")
        self._audit.start()
        self._caudit.start()
        self.addCleanup(self._audit.stop)
        self.addCleanup(self._caudit.stop)

    def permit(self, answer):
        def decide(tool, call_id):
            self.asked.append(tool)
            return answer
        return decide

    def test_a_site_the_user_denies_is_refused(self):
        out = da.gate("browser_open", {"url": "https://example.org/x"}, self.permit("deny"), "c1")
        self.assertIn("Refused", out)
        self.assertIn("Browser: open pages on example.org", self.asked[0])

    def test_a_site_the_user_allows_runs(self):
        self.assertIsNone(da.gate("browser_open", {"url": "https://example.org/x"}, self.permit("allow"), "c1"))

    def test_a_sensitive_click_is_asked_every_time_with_a_new_key(self):
        with mock.patch.object(bt, "element_name", return_value="Place order"), mock.patch.object(bt, "current_host", return_value="shop.example"):
            da.gate("browser_click", {"ref": 3}, self.permit("allow"), "c1")
            da.gate("browser_click", {"ref": 3}, self.permit("allow"), "c2")
        self.assertEqual(len(self.asked), 2)
        self.assertNotEqual(self.asked[0], self.asked[1])  # the tool name differs, so a grant for one call cannot cover the next
        self.assertIn("may submit, buy, pay", self.asked[0])

    def test_an_ordinary_click_uses_the_site_permission(self):
        with mock.patch.object(bt, "element_name", return_value="Next page"), mock.patch.object(bt, "current_host", return_value="lit.example"):
            self.assertIsNone(da.gate("browser_click", {"ref": 1}, self.permit("allow"), "c1"))
        self.assertEqual(self.asked, ["Browser: use the page on lit.example"])

    def test_typing_into_the_computer_is_asked_each_time(self):
        da.gate("computer_type", {"text": "hello"}, self.permit("allow"), "c1")
        da.gate("computer_type", {"text": "hello"}, self.permit("allow"), "c2")
        self.assertEqual(len(self.asked), 2)

    def test_the_computer_grant_covers_the_other_computer_actions(self):
        da.gate("computer_click", {"x": 1, "y": 2}, self.permit("allow"), "c1")
        self.assertEqual(self.asked, ["Computer: control this computer's screen and mouse"])

    def test_without_a_permit_hook_nothing_runs(self):
        self.assertIn("Refused", da.gate("computer_click", {"x": 1, "y": 2}, None, "c1"))


class Automatic(unittest.TestCase):
    """The automatic mode cannot ask: browsing is allowed (the switch is the consent), sensitive steps and the computer are not (unless in `system` tier)."""

    def setUp(self):
        from biomni_ui.agent import action_rules

        p = mock.patch.object(action_rules, "current_tier", return_value="auto")
        p.start()
        self.addCleanup(p.stop)

    def test_opening_reading_and_ordinary_clicks_are_allowed_without_asking(self):
        for tool in ("Browser: open pages on www.baidu.com", "Browser: use the page on www.baidu.com"):
            self.assertTrue(da.automatic_allowed(tool), tool)

    def test_sensitive_clicks_and_typing_are_not_automatic(self):
        for tool in ("Browser: click “Place order” on shop.example (may submit, buy, pay, send, delete or sign in) [a1b2c3]",
                     "Browser: type “Password” on shop.example (may submit, buy, pay, send, delete or sign in) [d4e5f6]"):
            self.assertFalse(da.automatic_allowed(tool), tool)

    def test_computer_control_and_database_connectors_are_not_automatic(self):
        self.assertFalse(da.automatic_allowed("Computer: control this computer's screen and mouse"))
        self.assertFalse(da.automatic_allowed("Computer: type hello [a1b2c3]"))
        self.assertFalse(da.automatic_allowed("ChEMBL"))

    def test_a_site_refusal_in_the_gate_still_works_when_not_automatic(self):
        # The interactive path is unchanged: the gate asks, and a refusal is still a refusal.
        with mock.patch.object(bt, "audit"):
            self.assertIn("Refused", da.gate("browser_open", {"url": "https://example.org/"}, lambda t, c: "deny", "c1"))


if __name__ == "__main__":
    unittest.main()
