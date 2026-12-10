"""A page that waits for the researcher (a sign-in, a one-time code, a check) stops the agent until the researcher finishes it, and a
page's captions are read from its subtitle file. No browser is started: the page is a stand-in."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.tools import browser_tool as bt
from biomni_ui.tools import device_agent as da


class FakePage:
    def __init__(self, kind: str = "", url: str = "https://example.org/login"):
        self.kind = kind
        self.url = url

    def evaluate(self, script, *args):
        return self.kind


class Captions(unittest.TestCase):
    def test_webvtt_cues_are_read_with_their_start_times(self):
        raw = "WEBVTT\n\nNOTE a comment\n\n00:00:01.000 --> 00:00:03.000\nHello there.\n\n00:00:04.000 --> 00:00:06.500\nLine one\nline two\n"
        self.assertEqual(bt._vtt_lines(raw), ["00:00:01 Hello there.", "00:00:04 Line one line two"])

    def test_srt_cues_with_commas_are_read_too(self):
        raw = "1\n00:00:02,000 --> 00:00:04,000\nThe first cue.\n\n2\n00:00:05,000 --> 00:00:07,000\nThe second."
        self.assertEqual(bt._vtt_lines(raw), ["00:00:02 The first cue.", "00:00:05 The second."])

    def test_an_empty_caption_file_gives_nothing(self):
        self.assertEqual(bt._vtt_lines(""), [])


class Handoff(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._patches = [
            mock.patch.object(bt, "AUDIT", Path(self._tmp.name) / "audit.jsonl"),
            mock.patch.object(bt, "current_host", lambda: "example.org"),
            mock.patch.object(bt, "element_name", lambda ref: "Continue"),
        ]
        for p in self._patches:
            p.start()
        bt._WAIT.update(kind="", url="")

    def tearDown(self):
        bt._WAIT.update(kind="", url="")
        for p in self._patches:
            p.stop()
        self._tmp.cleanup()

    def test_a_page_with_a_password_field_is_seen_as_waiting_for_the_sign_in(self):
        self.assertEqual(bt.check_handoff(FakePage("sign_in")), "sign_in")
        self.assertEqual(bt.waiting(), "sign_in")

    def test_a_page_with_no_such_field_is_not_waiting_and_clears_the_wait(self):
        bt.check_handoff(FakePage("sign_in"))
        self.assertEqual(bt.check_handoff(FakePage("")), "")
        self.assertEqual(bt.waiting(), "")

    def test_while_waiting_the_agent_may_only_read_and_resume(self):
        bt._WAIT.update(kind="check", url="https://example.org/x")
        permit = mock.Mock(return_value="allow")
        refused = da.gate("browser_click", {"ref": 3}, permit, "c1")
        self.assertIn("waits for the researcher", refused)
        permit.assert_not_called()  # the step is refused before anyone is asked
        self.assertIsNone(da.gate("browser_read", {}, permit, "c2"))
        self.assertIsNone(da.gate("browser_media", {}, permit, "c3"))

    def test_resuming_asks_the_researcher_and_checks_the_page_again(self):
        bt._WAIT.update(kind="sign_in", url="https://example.org/login")
        asked = []

        def permit(tool, call_id):
            asked.append(tool)
            return "allow"

        self.assertIsNone(da.gate("browser_resume", {}, permit, "c1"))
        self.assertIn("continue", asked[0])
        self.assertIn("finished", asked[0])

    def test_resuming_is_refused_when_the_researcher_does_not_allow_it(self):
        bt._WAIT.update(kind="sign_in", url="https://example.org/login")
        self.assertIn("Refused", da.gate("browser_resume", {}, lambda t, c: "deny", "c1"))

    def test_the_handoff_is_in_the_tool_list_and_the_media_step_is_there_too(self):
        names = set(da.BROWSER_NAMES)
        self.assertIn("browser_resume", names)
        self.assertIn("browser_media", names)
        self.assertTrue(set(da.WAIT_OK) <= names)

    def test_a_handoff_is_written_to_the_audit_trail(self):
        bt.check_handoff(FakePage("code"))
        text = (Path(self._tmp.name) / "audit.jsonl").read_text(encoding="utf-8")
        self.assertIn('"action": "handoff"', text)
        self.assertIn('"decision": "waiting for the researcher"', text)


if __name__ == "__main__":
    unittest.main()
