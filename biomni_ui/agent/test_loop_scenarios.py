"""Scenario tests of the agent loop with a scripted model: how it behaves when a tool breaks, when the model's arguments are malformed, when it
repeats itself, and when it keeps asking for tools that are withheld. Each test states what a loop that can be trusted does. The shapes follow
the tool-call discipline of AIPOCH's agent harness (a failed or invalid call is reported back to the model as an error result, never run with
guessed arguments and never allowed to end the task; a budget that has run out cannot be talked around)."""

import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.agent import native_agent as na
from biomni_ui.agent.test_native_agent import fc, msg
from biomni_ui.agent.test_native_agent import scripted as _plain


def scripted(*outputs):
    """The scripted model of test_native_agent, except that the sufficiency judge (a second, tool-free call the loop makes from the third round
    on) is answered "CONTINUE" and does not use up a scripted output."""
    inner = _plain(*outputs)

    def call(model, effort, instructions, items, tools, on_text=None):
        if instructions == na.JUDGE_SYSTEM:
            return [msg("CONTINUE")], {"seconds": 0.0, "usage": {}}
        return inner(model, effort, instructions, items, tools, on_text)

    call.efforts, call.seen = inner.efforts, inner.seen
    return call


class Scenario(unittest.TestCase):
    def run_loop(self, call, **kw):
        events = []
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            params = dict(model="m", effort="low", question="q", history=[], instructions="i", emit=events.append, cancel=lambda: False, cwd=Path(d), call=call)
            out = na.run(**{**params, **kw})
        return out, events

    @staticmethod
    def outputs_of(call, round_):
        return [i for i in call.seen[round_] if i.get("type") == "function_call_output"]


class ToolsThatBreak(Scenario):
    def test_a_shell_step_that_raises_is_reported_to_the_model_and_the_task_goes_on(self):
        call = scripted([fc("bash", title="x", command="echo hi")], [msg("done after the error")])
        with mock.patch.object(na, "run_bash", side_effect=RuntimeError("disk on fire")):
            (answer, items, _), events = self.run_loop(call)
        self.assertEqual(answer, "done after the error")
        out = self.outputs_of(call, 1)
        self.assertEqual(len(out), 1)
        self.assertIn("disk on fire", out[0]["output"])

    def test_a_python_step_that_raises_is_reported_and_the_task_goes_on(self):
        from biomni_ui.tools import pykernel

        call = scripted([fc("python", title="x", code="print(1)")], [msg("ok")])
        with mock.patch.object(pykernel, "run", side_effect=OSError("kernel gone")):
            (answer, _, _), _ = self.run_loop(call)
        self.assertEqual(answer, "ok")
        self.assertIn("kernel gone", self.outputs_of(call, 1)[0]["output"])

    def test_a_skill_that_cannot_be_loaded_is_reported_and_the_task_goes_on(self):
        call = scripted([fc("use_skill", title="x", name="s1")], [msg("fine")])

        def broken(_sid):
            raise ValueError("manual is corrupt")

        (answer, _, _), _ = self.run_loop(call, load_skill=broken)
        self.assertEqual(answer, "fine")
        self.assertIn("manual is corrupt", self.outputs_of(call, 1)[0]["output"])

    def test_every_call_of_a_round_gets_an_output_even_when_one_of_them_breaks(self):
        a, b = fc("bash", title="a", command="echo a"), fc("python", title="b", code="print(2)")
        a["call_id"], b["call_id"] = "ca", "cb"
        call = scripted([a, b], [msg("both answered")])
        with mock.patch.object(na, "run_bash", side_effect=RuntimeError("boom")):
            self.run_loop(call, **{})
        ids = [o["call_id"] for o in self.outputs_of(call, 1)]
        self.assertEqual(sorted(ids), ["ca", "cb"])


class MalformedArguments(Scenario):
    def test_arguments_that_are_not_json_are_not_run_as_an_empty_call(self):
        bad = {"type": "function_call", "name": "bash", "call_id": "c1", "arguments": '{"command": "echo should-not-run'}
        call = scripted([bad], [msg("fixed")])
        with mock.patch.object(na, "run_bash", return_value="ran") as ran:
            (answer, _, _), events = self.run_loop(call)
        ran.assert_not_called()
        out = self.outputs_of(call, 1)[0]["output"]
        self.assertIn("not valid JSON", out)
        self.assertEqual(answer, "fixed")

    def test_a_missing_required_argument_is_named_to_the_model(self):
        call = scripted([fc("bash", title="x")], [msg("ok")])  # no command at all
        with mock.patch.object(na, "run_bash", return_value="ran") as ran:
            self.run_loop(call)
        ran.assert_not_called()
        self.assertIn("command", self.outputs_of(call, 1)[0]["output"])

    def test_an_unknown_tool_is_answered_with_the_names_it_may_use(self):
        call = scripted([fc("nope", title="x")], [msg("ok")])
        self.run_loop(call)
        out = self.outputs_of(call, 1)[0]["output"]
        self.assertIn("No such tool: nope", out)
        self.assertIn("bash", out)  # the model is told what exists instead of being left to guess


class GoingRoundInCircles(Scenario):
    def test_the_same_call_with_a_different_title_is_still_the_same_call(self):
        calls = [[fc("bash", title=f"try {n}", command="echo same")] for n in range(5)] + [[msg("gave up")]]
        call = scripted(*calls)
        with mock.patch.object(na, "run_bash", return_value="same output") as ran:
            self.run_loop(call)
        self.assertLessEqual(ran.call_count, 3)  # the fourth identical call is refused, whatever its title says


class ToolsThatAreWithheld(Scenario):
    def test_a_model_that_keeps_calling_withheld_tools_does_not_run_forever(self):
        """After the step budget (max_steps) the loop offers no tools. A model that ignores that and keeps asking must not run them, and the
        loop must end with an answer in a few rounds."""
        rounds = {"n": 0}

        def stubborn(model, effort, instructions, items, tools, on_text=None):
            rounds["n"] += 1
            if rounds["n"] > 40:
                raise AssertionError("the loop is still running after 40 model calls")
            return [msg(f"working on it {rounds['n']}"), fc("bash", title=str(rounds["n"]), command=f"echo {rounds['n']}")], {"seconds": 0.1, "usage": {}}

        with mock.patch.object(na, "run_bash", return_value="out") as ran:
            (answer, _, steps), _ = self.run_loop(stubborn, max_steps=2)
        self.assertLessEqual(rounds["n"], 8)
        self.assertLessEqual(ran.call_count, 3)  # two steps were allowed; the withheld ones are not run
        self.assertTrue(answer)  # the task still ends with something for the user

    def test_a_capped_sub_agent_style_run_answers_when_its_steps_are_used_up(self):
        call = scripted([fc("bash", title="a", command="echo 1")], [fc("bash", title="b", command="echo 2")], [msg("final from the capped run")])
        with mock.patch.object(na, "run_bash", return_value="out"):
            (answer, _, steps), _ = self.run_loop(call, max_steps=1)
        self.assertEqual(answer, "final from the capped run")


class CallProblems(unittest.TestCase):
    SPECS = {t["name"]: t for t in na.active_tools()}

    def check(self, name, args):
        return na.call_problem({"name": name, "call_id": "c", "arguments": args if isinstance(args, str) else json.dumps(args)}, self.SPECS)

    def test_a_good_call_has_no_problem_and_the_title_is_never_required(self):
        self.assertEqual(self.check("bash", {"command": "ls"}), ({"command": "ls"}, None))
        self.assertIsNone(self.check("python", {"code": "print(1)"})[1])

    def test_broken_json_a_non_object_and_a_missing_argument_are_each_named(self):
        self.assertIn("not valid JSON", self.check("bash", '{"command": "x')[1])
        self.assertIn("JSON object", self.check("bash", "[1, 2]")[1])
        self.assertIn("command", self.check("bash", {"title": "t"})[1])
        self.assertIn("command", self.check("bash", {"command": "   "})[1])  # an empty string is as missing as no key

    def test_arguments_the_loop_copes_with_are_not_required(self):
        self.assertIsNone(self.check("delegate_task", {"task": "look it up"})[1])  # the estimates may be left out (the refusal then says what is missing)
        self.assertIsNone(self.check("list_papers", {})[1])  # an empty status and query list everything
        self.assertIsNone(self.check("todo", {})[1])
        self.assertIn("task", self.check("delegate_task", {})[1])  # but the task itself is needed

    def test_a_tool_the_model_may_not_have_is_not_checked_against_a_schema(self):
        self.assertEqual(self.check("some_other_tool", {"anything": 1}), ({"anything": 1}, None))

    def test_two_calls_differing_only_in_their_title_have_one_signature(self):
        self.assertEqual(na.call_signature("bash", {"title": "a", "command": "ls"}), na.call_signature("bash", {"title": "b", "command": "ls"}))
        self.assertNotEqual(na.call_signature("bash", {"command": "ls"}), na.call_signature("bash", {"command": "ls -l"}))

    def test_a_failure_of_a_tool_with_effects_says_the_effect_is_unknown(self):
        self.assertIn("may or may not have taken effect", na.failure_text("bash", OSError("x")))
        self.assertNotIn("may or may not", na.failure_text("web_search", OSError("x")))


class BrokenCallsInTheLoop(Scenario):
    def test_a_lookup_with_broken_arguments_does_not_start_a_request(self):
        bad = {"type": "function_call", "name": "web_search", "call_id": "w1", "arguments": "{not json"}
        call = scripted([bad], [msg("retried")])
        from biomni_ui import web

        with mock.patch.object(web, "search_rows", return_value=([], [], [])) as searched:
            (answer, _, steps), _ = self.run_loop(call)
        searched.assert_not_called()
        self.assertEqual(answer, "retried")
        self.assertEqual(steps, 0)  # a call that could not run is not a step the answer rests on
        self.assertIn("not valid JSON", self.outputs_of(call, 1)[0]["output"])

    def test_a_model_that_keeps_sending_broken_arguments_is_made_to_answer(self):
        rounds = {"n": 0}

        def broken(model, effort, instructions, items, tools, on_text=None):
            if instructions == na.JUDGE_SYSTEM:  # the sufficiency judge is a separate call, not a round of the loop
                return [msg("CONTINUE")], {"seconds": 0, "usage": {}}
            rounds["n"] += 1
            if rounds["n"] > 30:
                raise AssertionError("still going after 30 model calls")
            if not tools:
                return [msg("answer from what I have")], {"seconds": 0, "usage": {}}
            return [{"type": "function_call", "name": "bash", "call_id": f"b{rounds['n']}", "arguments": "{broken"}], {"seconds": 0, "usage": {}}

        with mock.patch.object(na, "run_bash", return_value="x") as ran:
            (answer, _, _), events = self.run_loop(broken)
        ran.assert_not_called()
        self.assertEqual(answer, "answer from what I have")
        self.assertLessEqual(rounds["n"], na.MAX_INVALID_IN_A_ROW + 2)

    def test_a_valid_call_after_broken_ones_resets_the_count(self):
        bad = {"type": "function_call", "name": "bash", "call_id": "b", "arguments": "{x"}
        good = fc("bash", title="ok", command="echo fine")
        call = scripted([bad], [bad], [good], [bad], [bad], [msg("done")])
        with mock.patch.object(na, "run_bash", return_value="fine"):
            (answer, _, _), _ = self.run_loop(call)
        self.assertEqual(answer, "done")  # never five broken calls in a row, so the model kept its tools throughout


class SubAgentBoundary(Scenario):
    """A sub-agent is an isolated pass of the same loop (AIPOCH: explicit capabilities and budgets, parent history never copied, only the final
    result returns). These check the parts that can be checked without a provider."""

    def delegate(self, call, task="look up X", context="", **kw):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            return na._delegate(task, context, model="m", effort="low", instructions="parent instructions", cancel=lambda: False, cwd=Path(d),
                                load_skill=None, find_skill=None, call=call, **kw)

    def test_a_sub_agent_that_ignores_its_step_cap_still_ends_and_reports(self):
        rounds = {"n": 0}

        def stubborn(model, effort, instructions, items, tools, on_text=None):
            if instructions == na.JUDGE_SYSTEM:
                return [msg("CONTINUE")], {"seconds": 0, "usage": {}}
            rounds["n"] += 1
            if rounds["n"] > na.SUB_STEPS + 20:
                raise AssertionError("the sub-agent never ended")
            return [msg(f"partial finding {rounds['n']}"), fc("bash", title=str(rounds["n"]), command=f"echo {rounds['n']}")], {"seconds": 0, "usage": {}}

        with mock.patch.object(na, "run_bash", return_value="out"):
            result = self.delegate(stubborn)
        self.assertTrue(result.startswith("[sub-agent finished"))
        self.assertIn("partial finding", result)  # what it had found comes back to the main agent

    def test_a_sub_agent_whose_tool_breaks_still_answers(self):
        call = scripted([fc("bash", title="x", command="echo hi")], [msg("found it despite the error")])
        with mock.patch.object(na, "run_bash", side_effect=RuntimeError("tool exploded")):
            result = self.delegate(call)
        self.assertIn("found it despite the error", result)

    def test_a_sub_agent_starts_from_its_task_alone_and_cannot_ask_or_delegate(self):
        seen = {}

        def probe(model, effort, instructions, items, tools, on_text=None):
            if instructions == na.JUDGE_SYSTEM:
                return [msg("CONTINUE")], {"seconds": 0, "usage": {}}
            seen["items"], seen["tools"] = items, [t.get("name") for t in tools]
            return [msg("done")], {"seconds": 0, "usage": {}}

        self.delegate(probe, task="check the database", context="the gene is TP53")
        first = [i for i in seen["items"] if i.get("type") == "message"]
        self.assertEqual(len(first), 1)  # its own history is only the task: nothing of the main agent's conversation
        text = first[0]["content"][0]["text"]
        self.assertIn("check the database", text)
        self.assertIn("the gene is TP53", text)
        self.assertNotIn("ask_user", seen["tools"])  # it cannot put a question to the user
        self.assertNotIn("delegate_task", seen["tools"])  # and cannot start sub-agents of its own


class DecisionsTested(Scenario):
    def test_a_sub_agent_is_given_the_stable_core_and_not_the_main_agents_memory(self):
        seen = {}

        def sub_call(model, effort, instructions, items, tools, on_text=None):
            if instructions == na.JUDGE_SYSTEM:
                return [msg("CONTINUE")], {"seconds": 0, "usage": {}}
            seen["instructions"] = instructions
            return [msg("sub result")], {"seconds": 0, "usage": {}}

        delegate = fc("delegate_task", title="d", task="check a database", expected_steps=12, expected_minutes=8)
        main = scripted([delegate], [msg("waiting")], [msg("final answer")])
        (answer, _, _), _ = self.run_loop(main, instructions="CORE + MEMORY of the user + BRIEF", sub_instructions="CORE only", delegate_call=sub_call, delegate_model="dm")
        self.assertEqual(answer, "final answer")
        self.assertEqual(seen["instructions"], "CORE only")
        self.assertNotIn("MEMORY", seen["instructions"])

    def test_without_separate_sub_instructions_a_sub_agent_gets_the_task_instructions_as_before(self):
        seen = {}

        def sub_call(model, effort, instructions, items, tools, on_text=None):
            if instructions == na.JUDGE_SYSTEM:
                return [msg("CONTINUE")], {"seconds": 0, "usage": {}}
            seen["instructions"] = instructions
            return [msg("sub result")], {"seconds": 0, "usage": {}}

        main = scripted([fc("delegate_task", title="d", task="x", expected_steps=12, expected_minutes=8)], [msg("waiting")], [msg("done")])
        self.run_loop(main, instructions="the only instructions", delegate_call=sub_call, delegate_model="dm")
        self.assertEqual(seen["instructions"], "the only instructions")

    def test_a_run_that_reaches_the_round_cap_is_made_to_answer(self):
        rounds = {"n": 0}

        def busy(model, effort, instructions, items, tools, on_text=None):
            if instructions == na.JUDGE_SYSTEM:
                return [msg("CONTINUE")], {"seconds": 0, "usage": {}}
            rounds["n"] += 1
            if rounds["n"] > 30:
                raise AssertionError("no end")
            if not tools:
                return [msg("answer from what was found")], {"seconds": 0, "usage": {}}
            return [fc("bash", title=str(rounds["n"]), command=f"echo {rounds['n']}")], {"seconds": 0, "usage": {}}

        with mock.patch.object(na, "MAX_ROUNDS", 3), mock.patch.object(na, "run_bash", return_value="ok"):
            (answer, _, _), events = self.run_loop(busy)
        self.assertEqual(answer, "answer from what was found")
        self.assertTrue(any(e["type"] == "notice" and "3 rounds" in e["text"] for e in events))

    def test_a_cut_off_step_with_effects_is_kept_with_a_note_and_a_cut_off_lookup_is_dropped(self):
        items = [
            {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "q"}]},
            {"type": "function_call", "call_id": "a", "name": "python", "arguments": "{}"},
            {"type": "function_call", "call_id": "b", "name": "web_search", "arguments": "{}"},
            {"type": "function_call", "call_id": "c", "name": "bash", "arguments": "{}"},
            {"type": "function_call_output", "call_id": "c", "output": "done"},
        ]
        kept = na.complete_exchange(items)
        calls = [i["call_id"] for i in kept if i.get("type") == "function_call"]
        self.assertEqual(calls, ["a", "c"])  # the lookup is gone, the code step stays
        note = next(i for i in kept if i.get("type") == "function_call_output" and i["call_id"] == "a")
        self.assertIn("may not have run", note["output"])
        self.assertLess(kept.index(next(i for i in kept if i.get("call_id") == "a" and i["type"] == "function_call")), kept.index(note))  # the note follows its call


class FailedDownloads(Scenario):
    def test_a_download_that_is_not_a_pdf_is_flagged_by_the_step_that_made_it(self):
        def download(command, cwd, cancel=None, timeout=None):
            (Path(cwd) / "guidance.pdf").write_bytes(b"Not Found\n")  # an error page saved under a document name
            return "saved"

        call = scripted([fc("bash", title="get the guidance", command="curl -o guidance.pdf https://example.org/x")], [msg("done")])
        with mock.patch.object(na, "run_bash", side_effect=download):
            self.run_loop(call)
        note = self.outputs_of(call, 1)[0]["output"]
        self.assertIn("File check: guidance.pdf: The file is not a valid PDF", note)
        self.assertIn("fetch it again with `curl -L", note)
        self.assertNotIn("delete it", note)  # what to do with a failed download is the user's choice (Settings), not an instruction to the model

    def test_a_good_file_and_a_plain_text_file_are_not_flagged(self):
        def make(command, cwd, cancel=None, timeout=None):
            (Path(cwd) / "notes.txt").write_text("a plain result\n", encoding="utf-8")
            return "ok"

        call = scripted([fc("bash", title="write", command="echo a plain result > notes.txt")], [msg("done")])
        with mock.patch.object(na, "run_bash", side_effect=make):
            self.run_loop(call)
        self.assertNotIn("File check", self.outputs_of(call, 1)[0]["output"])

    def test_the_regulation_hint_says_a_failed_redownload_does_not_cancel_the_library_copy(self):
        from biomni_ui.agent import relevant

        hint = relevant.regulation_hint("FDA 对 CAR-T 产品效力检测的要求", [{"name": "法规资料库", "files": 18}])
        self.assertIn("library copy still stands", hint)
        self.assertIn("failed download is deleted", hint)
        self.assertIn("not downloaded again", hint)  # a document already in the library is not fetched or copied again


if __name__ == "__main__":
    unittest.main()
