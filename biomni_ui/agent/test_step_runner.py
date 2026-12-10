"""The step executor: steps run in order without the model, stop at the first one that did not happen, and can be resumed or replayed."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from biomni_ui.agent import step_runner as sr
from biomni_ui.tools import outcome
from biomni_ui.tools.outcome import Failed

ALLOWED = {"browser_open", "browser_form", "browser_wait_for", "word_compose", "word_save"}


def step(tool, expect="", **args):
    return {"tool": tool, "args": args, **({"expect": expect} if expect else {})}


class Executor(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.cwd = Path(self.tmp.name)
        self.ran: list[tuple[str, dict]] = []
        self.replies: dict[str, str] = {}
        self.refuse: set[str] = set()
        self.stop_after = 99

    def go(self, args):
        def call(tool, a):
            self.ran.append((tool, a))
            return self.replies.get(tool, f"{tool} ok")

        return sr.execute(self.cwd, args, allowed=ALLOWED, gate=lambda tool, a, n: "Refused: no." if tool in self.refuse else None, call=call,
                          cancel=lambda: len(self.ran) >= self.stop_after)

    def run_id(self):
        return sr.listing(self.cwd)[0]["id"]

    def test_all_steps_run_in_order_and_the_run_is_journaled(self):
        out = self.go({"title": "write", "steps": [step("word_compose", blocks=[]), step("word_save")]})
        self.assertEqual([t for t, _ in self.ran], ["word_compose", "word_save"])
        self.assertIn("2 of 2 steps done", out)
        self.assertFalse(outcome.failed(out))
        self.assertEqual(sr.listing(self.cwd)[0]["status"], "finished")

    def test_it_stops_at_the_first_step_that_fails_and_resumes_there(self):
        self.replies["browser_form"] = "Nothing was done: no field named 标题"
        out = self.go({"steps": [step("browser_open", url="https://e.org"), step("browser_form"), step("browser_wait_for", text="saved")]})
        self.assertTrue(outcome.failed(out))
        self.assertIn("Stopped at step 2 of 3", out)
        self.assertIn("no field named", out)
        self.assertEqual(len(self.ran), 2)
        self.replies.clear()
        out = self.go({"resume": self.run_id()})
        self.assertIn("3 of 3 steps done", out)
        self.assertEqual([t for t, _ in self.ran], ["browser_open", "browser_form", "browser_form", "browser_wait_for"])

    def test_resume_can_replace_what_remains(self):
        self.replies["browser_form"] = Failed("The browser step failed: x")
        self.go({"steps": [step("browser_open", url="u"), step("browser_form")]})
        out = self.go({"resume": self.run_id(), "steps": [step("word_save")]})
        self.assertIn("2 of 2 steps done", out)
        self.assertEqual(self.ran[-1][0], "word_save")

    def test_a_refused_step_is_not_run(self):
        self.refuse.add("word_save")
        out = self.go({"steps": [step("word_compose"), step("word_save")]})
        self.assertEqual([t for t, _ in self.ran], ["word_compose"])
        self.assertIn("it was refused", out)

    def test_a_reply_without_the_expected_text_stops_the_run(self):
        out = self.go({"steps": [step("browser_wait_for", expect="已保存"), step("word_save")]})
        self.assertIn("expected text", out)
        self.assertEqual(len(self.ran), 1)

    def test_a_stopped_task_leaves_the_run_paused_and_resumable(self):
        self.stop_after = 1
        out = self.go({"steps": [step("word_compose"), step("word_save")]})
        self.assertIn("Paused before step 2", out)
        self.assertEqual(sr.listing(self.cwd)[0]["status"], "paused")
        self.stop_after = 99
        self.assertIn("2 of 2 steps done", self.go({"resume": self.run_id()}))

    def test_replay_runs_the_same_steps_with_new_values(self):
        self.go({"steps": [step("browser_form", expect="{{name}}", fields=[{"label": "标题", "text": "{{name}}"}])], "values": {"name": "browser_form"}})
        self.replies["browser_form"] = "filled 周报二"
        out = self.go({"replay": self.run_id(), "values": {"name": "周报二"}})
        self.assertIn("1 of 1 steps done", out)
        self.assertEqual(self.ran[-1][1]["fields"][0]["text"], "周报二")
        self.assertEqual(len(sr.listing(self.cwd)), 2)

    def test_nothing_runs_when_a_value_is_missing_or_a_tool_is_not_allowed(self):
        for args, words in (({"steps": [step("word_save", path="{{where}}")]}, "Give values for: where"),
                            ({"steps": [step("word_save"), step("bash", command="x")]}, "cannot be run here"),
                            ({"steps": []}, "Give steps"), ({"resume": "deadbeef"}, "There is no run"), ({"replay": "../../x"}, "There is no run")):
            out = self.go(args)
            self.assertIn(words, out)
            self.assertTrue(outcome.failed(out))
        self.assertEqual(self.ran, [])

    def test_a_tool_that_raises_is_a_failed_step(self):
        def call(tool, a):
            raise OSError("pipe")

        out = sr.execute(self.cwd, {"steps": [step("word_save")]}, allowed=ALLOWED, gate=lambda *a: None, call=call, cancel=lambda: False)
        self.assertIn("may or may not have taken effect", out)


class Outcomes(unittest.TestCase):
    def test_how_device_replies_are_read(self):
        for text in ("Refused: no", "The browser step failed: x", "Nothing was done: x", "Click failed: x", "Word could not do this: x", "1 of 2 edits done.\n2. not found",
                     "1. fill a: Filled 0 field(s). Not filled (the researcher types these): 7", "1. fill: ok\nStopped at the first failure; the rest was not done.",
                     "No element on the page is named like “x”.", Failed("anything")):
            self.assertTrue(outcome.failed(text), text)
        for text in ("Clicked [3].", "2 of 2 edits done.\n1. Changed", "Filled 2 field(s): 1, 2.", "All 3 actions done.",
                     "Clicked.\nPage now:\nStopped at the first failure is a headline on this page", "Word documents open: a.docx"):
            self.assertFalse(outcome.failed(text), text)


if __name__ == "__main__":
    unittest.main()
