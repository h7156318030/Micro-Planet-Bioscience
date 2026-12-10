"""The context breakdown recorded with each model call: the parts are counted apart, tool results separately, a missing tokenizer falls back to
the length of the text, the full history shows what the shortened view saves, and a failure in the count never stops a task. Also: a stopped
task does not wait for a model call that is still answering."""

import threading
import time
import unittest
from unittest import mock

from biomni_ui.agent import native_agent as na


class Breakdown(unittest.TestCase):
    def test_each_part_is_counted_apart_and_tool_results_are_their_own_part(self):
        view = [
            {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "What is TP53?"}]},
            {"type": "function_call", "call_id": "a", "name": "find_skills", "arguments": "{}"},
            {"type": "function_call_output", "call_id": "a", "output": "x" * 4000},
        ]
        tools = [{"type": "function", "name": "find_skills", "description": "find skills", "parameters": {}}]
        b = na.context_breakdown("You are a research assistant.", view, tools)
        self.assertGreater(b["system"], 0)
        self.assertGreater(b["tools"], 0)
        self.assertGreater(b["tool_results"], b["messages"])
        self.assertGreater(b["tool_calls"], 0)
        self.assertIn(b["tokenizer"], ("o200k_base", "length"))

    def test_the_full_history_is_larger_than_a_shortened_view(self):
        full = [{"type": "function_call_output", "call_id": "a", "output": "y" * 9000}]
        view = [{"type": "function_call_output", "call_id": "a", "output": "y" * 300}]
        b = na.context_breakdown("sys", view, [], full)
        self.assertGreater(b["full_history"], b["tool_results"] + b["system"])

    def test_without_a_tokenizer_the_length_of_the_text_is_used(self):
        with mock.patch.dict(na._ENCODING, {"enc": None}):
            b = na.context_breakdown("abc" * 30, [], [])
        self.assertEqual((b["system"], b["tools"], b["messages"], b["tool_calls"], b["tokenizer"]), (30, 0, 0, 0, "length"))
        self.assertEqual(b["full_history"], 30)

    def test_a_failure_gives_none_rather_than_stopping_the_task(self):
        with mock.patch.object(na, "context_breakdown", side_effect=RuntimeError("boom")):
            self.assertIsNone(na._breakdown_or_none("x", [], []))


class Stopping(unittest.TestCase):
    def test_a_stopped_task_does_not_wait_for_a_model_call_still_answering(self):
        release = threading.Event()

        def slow_call(*_args):
            release.wait(30)  # a model call that takes a long time
            return [], {}

        stop = {"now": False}
        threading.Timer(0.3, lambda: stop.__setitem__("now", True)).start()
        started = time.time()
        try:
            output, meta = na._call_until_cancelled(lambda: stop["now"], slow_call, "m")
        finally:
            release.set()
        self.assertLess(time.time() - started, 5)
        self.assertEqual((output, meta), ([], {"cancelled": True}))

    def test_an_answer_that_arrives_is_returned_and_an_error_is_raised(self):
        output, meta = na._call_until_cancelled(lambda: False, lambda: ([{"type": "message"}], {"usage": {}}))
        self.assertEqual(len(output), 1)
        with self.assertRaises(RuntimeError):
            na._call_until_cancelled(lambda: False, mock.Mock(side_effect=RuntimeError("no answer")))


if __name__ == "__main__":
    unittest.main()
