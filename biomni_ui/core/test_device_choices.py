"""The answers a card offers for a device step, and the scopes that may be stored: a computer step is never allowed for everywhere, and
typing, keys and a sensitive browser click are asked each time."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.core import permissions as p


class Choices(unittest.TestCase):
    def test_computer_control_offers_once_or_this_conversation_only(self):
        self.assertEqual(p.choices_for("Computer: control this computer's screen and mouse"), ("once", "conversation", "deny"))

    def test_computer_typing_keys_and_programs_are_asked_each_time(self):
        for tool in ("Computer: type Word [3f31c9]", "Computer: key ENTER [2731a8]", "Computer: paste hello [aa1111]",
                     "Computer: open Word [bb2222]"):
            self.assertEqual(p.choices_for(tool), ("once", "deny"), tool)

    def test_a_sensitive_browser_step_is_asked_each_time(self):
        self.assertEqual(p.choices_for("Browser: click “Submit” on example.org (may submit) [ab12cd]"), ("once", "deny"))
        self.assertEqual(p.choices_for("Browser: continue on example.org after the researcher finished the sign-in"), ("once", "deny"))

    def test_a_browser_site_and_a_database_connector_keep_every_answer(self):
        for tool in ("Browser: open pages on www.baidu.com", "pubmed_search"):
            self.assertEqual(p.choices_for(tool), p.CHOICES, tool)


class Grants(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._patch = mock.patch.object(p, "GRANTS", Path(self._tmp.name) / "tool_grants.json")
        self._patch.start()
        self.asked = []

    def tearDown(self):
        self._patch.stop()
        self._tmp.cleanup()

    def emit(self, event):
        self.asked.append(event)

    def test_an_everywhere_grant_does_not_allow_computer_control(self):
        p.add("global", "Computer: control this computer's screen and mouse", None, None)
        with mock.patch.object(p, "_wait_answer", return_value="deny") as wait:
            got = p.decide("Computer: control this computer's screen and mouse", "Computer", "c1", None, True, self.emit, lambda: False)
        self.assertEqual(got, "deny")
        wait.assert_called_once()  # the card is shown: the old grant does not answer for it

    def test_the_card_offers_only_the_answers_the_step_allows(self):
        with mock.patch.object(p, "_wait_answer", return_value="deny"):
            p.decide("Computer: type Word [1]", "Computer", "c1", None, True, self.emit, lambda: False)
        self.assertEqual(self.asked[0]["choices"], ["once", "deny"])

    def test_an_everywhere_answer_to_a_computer_step_is_taken_as_once_and_not_stored(self):
        with mock.patch.object(p, "_wait_answer", return_value="global"):
            got = p.decide("Computer: control this computer's screen and mouse", "Computer", "c1", None, True, self.emit, lambda: False)
        self.assertEqual(got, "allow")
        self.assertNotIn("Computer: control this computer's screen and mouse", p._read_grants()["global"])

    def test_a_conversation_answer_to_computer_control_is_stored_for_that_conversation_only(self):
        with mock.patch.object(p, "_wait_answer", return_value="conversation"):
            p.decide("Computer: control this computer's screen and mouse", "Computer", "c1", None, True, self.emit, lambda: False)
        data = json.loads(p.GRANTS.read_text(encoding="utf-8"))
        self.assertEqual(data["conversations"]["c1"], ["Computer: control this computer's screen and mouse"])
        self.assertEqual(data.get("global", []), [])

    def test_a_database_connector_still_offers_and_stores_every_answer(self):
        with mock.patch.object(p, "_wait_answer", return_value="global"):
            got = p.decide("pubmed_search", "PubMed", "c1", None, True, self.emit, lambda: False)
        self.assertEqual(got, "allow")
        self.assertEqual(self.asked[0]["choices"], list(p.CHOICES))
        self.assertIn("pubmed_search", json.loads(p.GRANTS.read_text(encoding="utf-8"))["global"])


if __name__ == "__main__":
    unittest.main()
