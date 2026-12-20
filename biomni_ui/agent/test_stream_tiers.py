"""Stage 3 of the new architecture: read-only lookups start while the model is still writing its turn, and a chosen "step model" takes the turn
after mechanical steps. Everything the loop talks to is scripted: no model, no network, no browser."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.agent import native_agent as na
from biomni_ui.agent import runner
from biomni_ui.tools.outcome import Failed


def fc(name: str, call_id: str, **args):
    return {"type": "function_call", "name": name, "call_id": call_id, "arguments": json.dumps({"title": "t", **args})}


def said(text: str):
    return {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]}


def spec(name: str):
    return {"type": "function", "name": name, "parameters": {"type": "object", "properties": {}, "required": []}}


class Scripted:
    """A model call that answers from a list of turns; a turn may be a function that is run during the call (as a stream would)."""

    def __init__(self, *turns):
        self.turns, self.seen = list(turns), []

    def __call__(self, model, effort, instructions, items, tools, on_text=None):
        if not tools:  # the judge
            return [said("CONTINUE")], {}
        self.seen.append((model, effort, [t.get("name") for t in tools]))
        turn = self.turns.pop(0)
        return (turn() if callable(turn) else turn), {"seconds": 0, "usage": {}}


def run(call, folder, tools, **kw):
    events: list[dict] = []
    out = na.run(model="main", effort="high", question="q", history=[], instructions="i", emit=events.append, cancel=lambda: False, cwd=Path(folder),
                 call=call, tools_fn=lambda: [spec(n) for n in tools], **kw)
    return out, events


class Streaming(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)

    def test_a_lookup_starts_before_the_turn_is_complete_and_runs_once(self):
        started, calls = threading.Event(), []

        def fetch(item):
            calls.append(item["call_id"])
            started.set()
            return "found"

        seen_during_the_turn = []

        def turn():
            item = fc("library_search", "c1", query="x")
            na.ON_CALL.get()(item)  # the call is written; the model is still writing
            seen_during_the_turn.append(started.wait(3))
            return [item]

        with mock.patch.object(na, "_fetch_one", fetch):
            (answer, items, _), events = run(Scripted(turn, [said("done")]), self.tmp.name, ["library_search"])
        self.assertEqual(seen_during_the_turn, [True])
        self.assertEqual(calls, ["c1"])
        self.assertIn("found", [i.get("output") for i in items if i.get("type") == "function_call_output"])
        first = next(e for e in events if e["type"] == "llm")
        self.assertEqual(first["early"], 1)
        self.assertEqual(answer, "done")

    def test_several_queries_in_one_call_start_early_under_the_ids_the_loop_uses(self):
        early = na.EarlyStarts({}, None, None)
        with mock.patch.object(na, "_fetch_one", lambda item: "r"):
            early({"type": "function_call", "name": "web_search", "call_id": "c9", "arguments": json.dumps({"queries": ["a", "b"]})})
        self.assertEqual(sorted(early.started), ["c9-0", "c9-1"])

    def test_commands_and_actions_never_start_early(self):
        early = na.EarlyStarts({}, None, None)
        with mock.patch.object(na, "_fetch_one", side_effect=AssertionError("must not run")):
            for name in ("bash", "python", "r", "browser_click", "word_edit", "mcp_call", "run_tool", "tooluniverse_run", "delegate_task", "run_steps"):
                early(fc(name, name))
        self.assertEqual(early.started, {})

    def test_a_database_that_would_ask_waits_and_one_with_a_standing_grant_does_not(self):
        with mock.patch.object(na, "_gated_tool", lambda item: "PubMed"), mock.patch.object(na, "_fetch_one", lambda item: "r"):
            asks = na.EarlyStarts({}, lambda *a: "allow", lambda tool: False)
            asks(fc("pubmed_search", "c1"))
            allowed = na.EarlyStarts({}, lambda *a: "allow", lambda tool: True)
            allowed(fc("pubmed_search", "c1"))
        self.assertEqual((list(asks.started), list(allowed.started)), ([], ["c1"]))

    def test_the_switch_turns_early_starts_off(self):
        def turn():
            self.assertIsNone(na.ON_CALL.get())
            return [said("done")]

        with mock.patch.dict("os.environ", {"BIOMNI_UI_STREAM_TOOLS": "0"}):
            run(Scripted(turn), self.tmp.name, ["library_search"])

    def test_the_stream_reader_reports_each_finished_call(self):
        events = [{"type": "response.output_item.done", "item": fc("web_search", "c1", query="a")},
                  {"type": "response.output_item.done", "item": said("x")}, {"type": "response.completed", "response": {"usage": {}}}]

        class Reply:
            status_code = 200

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def iter_lines(self):
                return iter(())

        class Client(Reply):
            def __init__(self, **kw):
                pass

            def stream(self, *a, **kw):
                return Reply()

        heard = []
        token = na.ON_CALL.set(lambda item: heard.append(item["call_id"]))
        try:
            with mock.patch.object(na.httpx, "Client", Client), mock.patch("biomni_ui.models.chatgpt_api.iter_sse", lambda lines: iter(events)), \
                    mock.patch.object(na, "_headers", lambda: {}):
                out, _ = na.call_model("m", "medium", "i", [], [])
        finally:
            na.ON_CALL.reset(token)
        self.assertEqual((heard, len(out)), (["c1"], 2))


class StepModel(unittest.TestCase):
    def setUp(self):
        from biomni_ui.store import mounts

        token = mounts._active.set(None)
        self.addCleanup(mounts._active.reset, token)
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)

    def go(self, replies, *turns, **kw):
        model = Scripted(*turns)
        answers = iter(replies)
        with mock.patch.object(na, "_device_call", lambda *a: next(answers)), mock.patch.object(na._device, "gate", lambda *a: None):
            run(model, self.tmp.name, ["browser_click", "browser_read"], **kw)
        return [(m, e) for m, e, _ in model.seen]

    def test_the_turn_after_a_mechanical_step_goes_to_the_step_model_and_back(self):
        used = self.go(["Clicked.", "The page."], [fc("browser_click", "c1", ref=1)], [fc("browser_read", "c2")], [said("done")], step_model="quick", step_effort="medium")
        self.assertEqual(used, [("main", "high"), ("quick", "medium"), ("main", "high")])

    def test_a_failed_step_stays_on_the_main_model(self):
        used = self.go([Failed("The browser step failed: gone")], [fc("browser_click", "c1", ref=1)], [said("done")], step_model="quick")
        self.assertEqual([m for m, _ in used], ["main", "main"])

    def test_without_a_step_model_nothing_changes(self):
        used = self.go(["Clicked."], [fc("browser_click", "c1", ref=1)], [said("done")])
        self.assertEqual([m for m, _ in used], ["main", "main"])

    def test_a_step_model_that_cannot_answer_hands_back_to_the_main_model(self):
        def broken():
            raise RuntimeError("model not available")

        used = self.go(["Clicked."], [fc("browser_click", "c1", ref=1)], broken, [said("done")], step_model="quick")
        self.assertEqual([m for m, _ in used], ["main", "quick", "main"])

    def test_what_counts_as_a_mechanical_round(self):
        ok = [{"type": "function_call_output", "output": "Changed it."}]
        self.assertTrue(na.mechanical_round([{"name": "word_edit"}, {"name": "todo"}], ok))
        self.assertFalse(na.mechanical_round([{"name": "todo"}], ok))
        self.assertFalse(na.mechanical_round([{"name": "word_edit"}, {"name": "web_search"}], ok))
        self.assertFalse(na.mechanical_round([{"name": "word_edit"}], [{"type": "function_call_output", "output": "Refused: the user did not allow this."}]))

    def test_run_steps_is_offered_only_where_steps_that_act_are_offered(self):
        for tools, expected in ((["browser_click"], True), (["library_search", "word_list"], False)):
            model = Scripted([said("done")])
            run(model, self.tmp.name, tools)
            self.assertEqual("run_steps" in model.seen[0][2], expected, tools)

    def test_the_loop_runs_a_list_of_steps_through_the_gate(self):
        done, gated = [], []

        def device(name, args, cwd=None):
            done.append(name)
            return "OK."

        model = Scripted([fc("run_steps", "c1", steps=[{"tool": "browser_click", "args": {"ref": 1}}, {"tool": "browser_click", "args": {"ref": 2}}])], [said("done")])
        with mock.patch.object(na, "_device_call", device), mock.patch.object(na._device, "gate", lambda name, args, permit, cid: gated.append(cid)):
            (_, items, _), _ = run(model, self.tmp.name, ["browser_click"])
        self.assertEqual((done, gated), (["browser_click", "browser_click"], ["c1-s1", "c1-s2"]))
        self.assertIn("2 of 2 steps done", next(i["output"] for i in items if i.get("type") == "function_call_output"))

    def test_a_list_of_steps_reaches_only_the_tools_the_task_was_offered(self):
        model = Scripted([fc("run_steps", "c1", steps=[{"tool": "browser_open", "args": {"url": "https://e.org"}}])], [said("done")])
        with mock.patch.object(na, "_device_call", side_effect=AssertionError("must not run")):
            (_, items, _), _ = run(model, self.tmp.name, ["browser_click"])
        self.assertIn("cannot be run here", next(i["output"] for i in items if i.get("type") == "function_call_output"))


class RoleModels(unittest.TestCase):
    def test_a_call_that_names_another_model_is_made_on_that_model(self):
        asked = []
        failover = runner.ModelFailover("main", [], lambda text: None)
        call = runner.with_failover(failover, lambda model, *a: asked.append(model))
        call("main", "high", "i", [], [])
        call("quick", "medium", "i", [], [])
        self.assertEqual(asked, ["main", "quick"])

    def test_after_a_replacement_the_task_model_means_the_replacement(self):
        asked = []
        failover = runner.ModelFailover("main", ["spare"], lambda text: None)
        failover.current = "spare"
        runner.with_failover(runner.ModelFailover("main", [], lambda t: None), lambda model, *a: asked.append(model))("main", "high", "i", [], [])
        call = runner.with_failover(failover, lambda model, *a: asked.append(model))
        call("spare", "high", "i", [], [])
        self.assertEqual(asked, ["main", "spare"])


if __name__ == "__main__":
    unittest.main()
