import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.agent import lane
from biomni_ui.agent import native_agent as na
from biomni_ui.agent.test_native_agent import fc, flaky, msg


class SubAgentLimit(unittest.TestCase):
    def test_a_sub_agent_past_the_hard_limit_is_given_up_on_and_the_main_agent_goes_on(self):
        pool = na.SubPool(1, hard_seconds=0.3)
        pool.start(lambda: (time.sleep(2), "late")[1], "slow task", "slow")
        t0 = time.time()
        got = pool.wait(None, lambda: False)
        self.assertLess(time.time() - t0, 1.5)
        self.assertEqual(len(got), 1)
        self.assertIn("timed out", got[0][2])
        pool.close()

    def test_a_sub_agent_that_finishes_in_time_hands_over_its_result(self):
        pool = na.SubPool(1, hard_seconds=5)
        pool.start(lambda: "found it", "quick task", "quick")
        got = pool.wait(None, lambda: False)
        self.assertEqual(got[0][2], "found it")
        pool.close()


class TaskBudget(unittest.TestCase):
    def run_loop(self, call, **kw):
        events = []
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            out = na.run(model="m", effort="low", question="q", history=[], instructions="i", emit=events.append, cancel=lambda: False, cwd=Path(d), call=call, **kw)
        return out, events

    def test_when_the_time_budget_is_used_up_the_next_round_has_no_tools_and_the_agent_answers(self):
        call = flaky(set(), [msg("先看看。"), fc("bash", title="a", command="echo 1")], [msg("基于已查到的内容：结果如下。")])
        (answer, _, _), events = self.run_loop(call, deadline_soft=0.000001)
        self.assertIn("基于已查到", answer)
        self.assertTrue(call.tools[0])
        self.assertEqual(call.tools[-1], [])  # the second call had no tools
        self.assertTrue(any(e["type"] == "notice" and "time budget" in e["text"] for e in events))
        texts = ["".join(p.get("text", "") for p in i.get("content", [])) for i in call.views[-1] if i.get("type") == "message"]
        self.assertTrue(any(na.HINT_MARK in t and "Write the answer now" in t for t in texts))

    def test_no_time_budget_means_no_change(self):
        call = flaky(set(), [fc("bash", title="a", command="echo 1")], [msg("好")])
        _, events = self.run_loop(call)
        self.assertTrue(call.tools[-1])
        self.assertFalse(any(e["type"] == "notice" for e in events))

    @mock.patch.dict(os.environ, {"BIOMNI_UI_PACING": "1"})  # the lane budgets are pacing rules, off unless switched on
    def test_each_lane_has_its_budget_and_the_environment_can_change_it(self):
        self.assertEqual(lane.task_seconds("standard"), 420)
        self.assertIsNone(lane.task_seconds("deep"))  # a complex task has no clock: its plan says when it is done
        self.assertIsNone(lane.task_seconds("medium"))
        self.assertIsNone(lane.task_seconds("direct"))
        os.environ["BIOMNI_UI_TASK_SECONDS"] = "0"
        try:
            self.assertIsNone(lane.task_seconds("standard"))
            os.environ["BIOMNI_UI_TASK_SECONDS"] = "100"
            self.assertEqual(lane.task_seconds("deep"), 100)
        finally:
            del os.environ["BIOMNI_UI_TASK_SECONDS"]


if __name__ == "__main__":
    unittest.main()
