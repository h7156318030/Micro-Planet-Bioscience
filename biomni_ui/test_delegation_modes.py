import json
import tempfile
import unittest
from pathlib import Path

from biomni_ui.agent import native_agent as na
from biomni_ui.agent.runner import Task


def msg(text):
    return {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]}


class TaskSettings(unittest.TestCase):
    def test_defaults_and_bounds(self):
        t = Task("q", "c1")
        self.assertEqual((t.delegation, t.delegate_count), ("auto", None))
        self.assertEqual(Task("q", "c2", delegation="nonsense").delegation, "auto")
        self.assertEqual(Task("q", "c3", delegation="auto", delegate_count=9).delegate_count, 6)
        self.assertEqual(Task("q", "c4", delegation="auto", delegate_count=0).delegate_count, None)
        self.assertEqual(Task("q", "c6", delegation="full").delegation, "auto")  # the removed full mode runs as automatic
        self.assertEqual(Task("q", "c7", delegation="fast").delegation, "fast")  # full speed: the split must make the task three times faster
        self.assertEqual(Task("q", "c5", delegation="off", delegate_count=3).delegate_count, 3)


class ToolsOffered(unittest.TestCase):
    def offered_names(self, **kw):
        seen = []

        def call(model, effort, instructions, items, tools, on_text=None):
            seen.append({t.get("name") or t.get("type") for t in tools})
            return [msg("done")], {"seconds": 0.1, "usage": {}}

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            na.run(model="m", effort="low", question="q", history=[], instructions="i", emit=lambda e: None, cancel=lambda: False,
                   cwd=Path(d), call=call, **kw)
        return seen[0]

    def test_auto_offers_the_sub_agent_tools_with_the_rest(self):
        names = self.offered_names(allow_subagents=True, max_parallel=3)
        self.assertIn("delegate_task", names)
        self.assertIn("wait_subagents", names)
        self.assertIn("bash", names)

    def test_off_offers_no_sub_agent_tools(self):
        names = self.offered_names(allow_subagents=False)
        self.assertNotIn("delegate_task", names)
        self.assertNotIn("wait_subagents", names)

    def test_the_stage_check_comes_back_while_work_goes_on_without_sub_agents(self):
        """In full-speed mode, every few rounds of own tool work the model gets a stage check; it is not kept in the returned history."""
        seen_inputs = []
        rounds = {"n": 0}

        def call(model, effort, instructions, items, tools, on_text=None):
            seen_inputs.append(items)
            rounds["n"] += 1
            if rounds["n"] <= 7:  # seven rounds of bash, then an answer
                # a different command each round: the same call repeated would end the run early (the repeat guard), before any stage check
                return [{"type": "function_call", "name": "bash", "call_id": f"c{rounds['n']}", "arguments": json.dumps({"title": "t", "command": f"echo hi {rounds['n']}"})}], {"seconds": 0.1, "usage": {}}
            return [msg("final")], {"seconds": 0.1, "usage": {}}

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            answer, items, _steps = na.run(model="m", effort="low", question="q", history=[], instructions="i", emit=lambda e: None,
                                           cancel=lambda: False, cwd=Path(d), call=call, allow_subagents=True, max_parallel=3, delegation_mode="fast")
        self.assertEqual(answer, "final")
        hints = [i for inp in seen_inputs for i in inp if na.HINT_MARK in na._any_text(i)]
        self.assertTrue(hints, "a stage check was expected after several rounds of own work")
        self.assertFalse([i for i in items if na.HINT_MARK in na._any_text(i)], "hints must not stay in the conversation history")

    def test_automatic_mode_never_nags_about_sub_agents(self):
        seen_inputs = []
        rounds = {"n": 0}

        def call(model, effort, instructions, items, tools, on_text=None):
            seen_inputs.append(items)
            rounds["n"] += 1
            if rounds["n"] <= 7:
                return [{"type": "function_call", "name": "bash", "call_id": f"c{rounds['n']}", "arguments": json.dumps({"title": "t", "command": f"echo hi {rounds['n']}"})}], {"seconds": 0.1, "usage": {}}
            return [msg("final")], {"seconds": 0.1, "usage": {}}

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            na.run(model="m", effort="low", question="q", history=[], instructions="i", emit=lambda e: None, cancel=lambda: False, cwd=Path(d), call=call,
                   allow_subagents=True, max_parallel=3, delegation_mode="auto")
        self.assertFalse([i for inp in seen_inputs for i in inp if na.HINT_MARK in na._any_text(i) and "Stage check" in na._any_text(i)])

    def test_a_refused_call_is_answered_with_the_reason_and_starts_nothing(self):
        answers = []
        calls = {"n": 0}

        def call(model, effort, instructions, items, tools, on_text=None):
            calls["n"] += 1
            if calls["n"] == 1:
                return [{"type": "function_call", "name": "delegate_task", "call_id": "d1", "arguments": json.dumps(
                    {"title": "t", "task": "look up one gene", "expected_steps": 12, "expected_minutes": 1})}], {"seconds": 0.1, "usage": {}}
            answers.extend(i.get("output") for i in items if i.get("type") == "function_call_output")
            return [msg("done")], {"seconds": 0.1, "usage": {}}

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            na.run(model="m", effort="low", question="q", history=[], instructions="i", emit=lambda e: None, cancel=lambda: False, cwd=Path(d), call=call,
                   allow_subagents=True, max_parallel=3, delegation_mode="auto")
        self.assertTrue(any("more than 5 minutes" in str(a) for a in answers), answers)


if __name__ == "__main__":
    unittest.main()
