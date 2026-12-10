"""A task's files: the app's own tools write into the task's folder, a background job's files are registered when it ends, the plan file is part of the result, a file the text only
mentions is a result only when it is in the task's folder; and sub-agents are few."""

from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.agent import jobs, native_agent as na, plan_contract


def fc(tool, call_id, **args):
    return {"type": "function_call", "name": tool, "call_id": call_id, "arguments": json.dumps({"title": "t", **args})}


def said(text):
    return {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]}


class Anchoring(unittest.TestCase):
    def setUp(self):
        self.cwd = Path("C:/tasks/abc") if __import__("os").name == "nt" else Path("/tasks/abc")

    def test_figures_and_decks_go_to_the_task_folder(self):
        got = na.anchor_paths("run_tool", {"name": "paper_figures", "arguments": {"paper": "PMC1", "out_dir": "assets/lv"}}, self.cwd)
        self.assertEqual(Path(got["arguments"]["out_dir"]), self.cwd / "assets/lv")
        got = na.anchor_paths("run_tool", {"name": "paper_figures", "arguments": {"paper": "PMC1"}}, self.cwd)
        self.assertEqual(Path(got["arguments"]["out_dir"]), self.cwd / "work/figures")
        self.assertEqual(Path(na.anchor_paths("make_deck", {"title": "周报", "slides": []}, self.cwd)["filename"]).parent, self.cwd)

    def test_an_absolute_name_and_other_tools_are_left_alone(self):
        absolute = str(self.cwd / "x.png")
        self.assertEqual(na.anchor_paths("make_chart", {"filename": absolute}, self.cwd)["filename"], absolute)
        call = fc("pubmed_search", "c", query="a")
        self.assertIs(na.anchored_call(call, self.cwd), call)

    def test_the_loop_runs_the_tool_with_the_anchored_names(self):
        seen = []
        turns = [[fc("run_tool", "c1", name="paper_figures", arguments={"paper": "PMC1"})], [said("done")]]

        def model(m, e, i, items, tools, on_text=None):
            return (turns.pop(0), {}) if tools else ([said("CONTINUE")], {})

        from biomni_ui.tools import biomni_tools

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, mock.patch.object(biomni_tools, "run_tool", lambda name, args, *a: seen.append(args) or "ok"):
            _, items, _ = na.run(model="m", effort="medium", question="q", history=[], instructions="i", emit=lambda e: None, cancel=lambda: False, cwd=Path(tmp), call=model,
                                 tools_fn=lambda: [])
        self.assertEqual(Path(seen[0]["out_dir"]), Path(tmp) / "work/figures")
        asked = next(i for i in items if i.get("type") == "function_call")
        self.assertNotIn("work", asked["arguments"])  # the record of what the model asked is unchanged


class PlanAndJobs(unittest.TestCase):
    def test_the_plan_event_carries_its_file(self):
        events = []
        turns = [[fc("todo", "c1", items=[{"content": "read", "status": "pending"}])], [said("done")]]

        def model(m, e, i, items, tools, on_text=None):
            return (turns.pop(0), {}) if tools else ([said("CONTINUE")], {})

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            na.run(model="m", effort="medium", question="q", history=[], instructions="i", emit=events.append, cancel=lambda: False, cwd=Path(tmp), call=model, tools_fn=lambda: [])
            plan = next(e for e in events if e["type"] == "plan")
            self.assertEqual(Path(plan["file"]).name, plan_contract.PLAN_FILE)

    def test_files_a_background_job_wrote_are_registered(self):
        events, state = [], {"status": "running"}
        turns = [[fc("job_start", "c1", command="export")], [fc("job_status", "c2", id="j1")], [said("done")]]

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            def model(m, e, i, items, tools, on_text=None):
                return (turns.pop(0), {}) if tools else ([said("CONTINUE")], {})

            def status(*a, **k):
                (Path(tmp) / "deck.pdf").write_bytes(b"%PDF-1.4 x")
                time.sleep(0.01)
                state["status"] = "done"
                return "done"

            with mock.patch.object(jobs, "start", lambda *a: {"id": "j1", "title": "export PDF", "log": "l"}), mock.patch.object(jobs, "status_text", status), \
                    mock.patch.object(jobs, "get", lambda job_id: dict(state)), mock.patch.object(jobs, "take_finished", lambda s: []):
                na.run(model="m", effort="medium", question="q", history=[], instructions="i", emit=events.append, cancel=lambda: False, cwd=Path(tmp), call=model, tools_fn=lambda: [])
        made = [e for e in events if e["type"] == "observation" and "background job" in e["text"]]
        self.assertEqual([Path(f).name for f in made[0]["files"]], ["deck.pdf"])


class FewSubAgents(unittest.TestCase):
    def test_automatic_mode_starts_at_most_two_big_ones(self):
        ok = {"task": "t", "expected_steps": 12, "expected_minutes": 8}
        self.assertIsNone(na.delegation_refusal(ok, 0))
        self.assertIsNone(na.delegation_refusal(ok, 1))
        self.assertIn("already has 2", na.delegation_refusal(ok, 2))
        self.assertIn("costs more to hand off", na.delegation_refusal({**ok, "expected_steps": 5}, 0))
        self.assertIn("default is to do the work yourself", na.delegation_rules("auto", 6))
        self.assertIn("At most 2", na.delegation_rules("auto", 6))


if __name__ == "__main__":
    unittest.main()
