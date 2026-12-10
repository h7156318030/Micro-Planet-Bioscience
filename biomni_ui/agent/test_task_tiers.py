"""Simple, medium and complex tasks, and the one measure of "finished" for the last two: the plan.

A simple task (one thing to find or explain) is answered when it is answered. A medium task (a few parts) writes a checklist first; a complex task writes a detailed
plan (what each step produces and the check that proves it), kept as plan.md. For both, the task ends when every step of the plan is done or marked blocked with
the reason: not after a number of rounds, not after a number of minutes, and not when the agent first gives an answer."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from biomni_ui.agent import lane, plan_contract
from biomni_ui.agent import native_agent as na


def todo(call_id, *steps):
    items = [{"content": c, "status": s, **extra} for c, s, extra in (st if len(st) == 3 else (*st, {}) for st in steps)]
    return {"type": "function_call", "name": "todo", "call_id": call_id, "arguments": json.dumps({"items": items}, ensure_ascii=False)}


def say(text):
    return {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]}


class Sizes(unittest.TestCase):
    def test_a_few_parts_make_a_medium_task_and_one_question_does_not(self):
        for q in ("分析这批数据并总结要点", "对比 FDA 和 EMA 对效力检测的要求", "查 TP53 的功能，然后整理成表格", "1. 查 A\n2. 查 B", "x" * 80):
            self.assertTrue(lane.is_medium(q), q)
        for q in ("FDA 对 CAR-T 产品效力检测的要求是什么？", "TP53 是什么基因？", "查一下 TP53 的位置", "查公司临床进展和获批产品", ""):
            self.assertFalse(lane.is_medium(q), q)

    def test_the_names_the_user_sees(self):
        self.assertEqual(lane.tier_of("q", "deep"), "complex")
        self.assertEqual(lane.tier_of("q", "medium"), "medium")
        self.assertEqual(lane.tier_of("q", "standard"), "simple")
        self.assertEqual(lane.tier_of("q", "direct"), "simple")

    def test_a_medium_and_a_complex_task_have_no_clock_and_a_simple_one_keeps_its_own(self):
        self.assertEqual(lane.PLAN_TIERS, ("medium", "deep"))
        self.assertIsNone(lane.task_seconds("medium"))
        self.assertIsNone(lane.task_seconds("deep"))
        with mock.patch.dict("os.environ", {"BIOMNI_UI_PACING": "1"}):  # the clock of a simple task is a pacing rule, off unless switched on
            self.assertEqual(lane.task_seconds("standard"), 420)

    def test_continue_keeps_the_size_of_the_task_it_continues(self):
        self.assertEqual(lane.inherited_lane("继续", ["对比 FDA 和 EMA 对效力检测的要求", "继续"]), "medium")
        self.assertIsNone(lane.inherited_lane("继续", ["TP53 是什么基因？"]))

    def test_the_hints_say_that_the_plan_is_the_measure(self):
        for tier in ("medium", "deep"):
            text = lane.HINTS[tier]
            self.assertIn("not after a number of rounds", text)
            self.assertIn("blocked", text)
        self.assertIn("done_when", lane.HINTS["deep"])
        self.assertNotIn("time budget", lane.HINTS["deep"])


class Finished(unittest.TestCase):
    """The loop with a scripted model."""

    def run_task(self, rounds, **kw):
        seen, script = [], iter(rounds)
        judged = []

        def call(model, effort, instructions, items, tools, on_text=None):
            if instructions == na.JUDGE_SYSTEM:
                judged.append(1)
                return [say("ENOUGH")], {}
            seen.append(list(items))
            return next(script), {"seconds": 0, "usage": {}}

        events = []
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            out = na.run(model="m", effort="low", question="分析并总结", history=[], instructions="i", emit=events.append, cancel=lambda: False, cwd=Path(d), call=call,
                         finish_by_plan=True, **kw)
            plan_file = (Path(d) / "plan.md").read_text(encoding="utf-8") if (Path(d) / "plan.md").exists() else ""
        return out, seen, events, judged, plan_file

    def test_an_answer_with_steps_left_is_not_the_end(self):
        rounds = [[todo("t1", ("查来源", "completed"), ("做对比", "pending"), ("写结论", "pending"))], [say("答案 A")],
                  [todo("t2", ("查来源", "completed"), ("做对比", "completed"), ("写结论", "completed"))], [say("答案 B")]]
        (answer, _, _), seen, events, judged, _ = self.run_task(rounds)
        self.assertEqual(answer, "答案 B")
        self.assertTrue(any("plan still has 2 step" in str(e.get("text")) for e in events if e.get("type") == "notice"))
        back = [i for i in seen[2] if i.get("type") == "message" and na.HINT_MARK in na._any_text(i)]
        self.assertTrue(back and "做对比" in na._any_text(back[-1]) and "写结论" in na._any_text(back[-1]))
        self.assertEqual(judged, [], "the sufficiency judge does not decide when a plan-driven task is enough")

    def test_a_blocked_step_with_its_reason_settles_the_plan(self):
        rounds = [[todo("t1", ("查来源", "completed"), ("读专利全文", "blocked", {"detail": "全文需要付费"}))], [say("答案（专利全文未取得）")]]
        (answer, _, _), _, events, _, plan_file = self.run_task(rounds)
        self.assertEqual(answer, "答案（专利全文未取得）")
        self.assertFalse(any("plan still has" in str(e.get("text")) for e in events))
        self.assertIn("(blocked)", plan_file)
        self.assertIn("Why blocked: 全文需要付费", plan_file)

    def test_a_task_that_closes_no_step_is_let_go_after_a_few_tries_and_says_so(self):
        rounds = [[todo("t1", ("甲", "pending"), ("乙", "pending"))]] + [[say(f"我已经做完了 {n}")] for n in range(10)]
        (answer, _, _), seen, events, _, _ = self.run_task(rounds)
        self.assertTrue(answer.startswith("我已经做完了"))
        sent_back = [e for e in events if e.get("type") == "notice" and "plan still has" in str(e.get("text"))]
        self.assertEqual(len(sent_back), plan_contract.FINISH_STALLS)  # kept at work this many times without a step closed; then the answer goes out and the plan check names what is open

    def test_rounds_and_time_never_end_a_plan_driven_task(self):
        """Thirty rounds of work with a plan still open, and a time budget that is long past: the task is still not ended by either."""
        rounds = [[todo("t0", ("甲", "pending"), ("乙", "pending"), ("丙", "pending"))]]
        rounds += [[{"type": "function_call", "name": "bash", "call_id": f"b{n}", "arguments": json.dumps({"title": "t", "command": f"echo {n}"})}] for n in range(30)]
        rounds += [[todo("t9", ("甲", "completed"), ("乙", "completed"), ("丙", "completed"))], [say("全部完成")]]
        from unittest import mock

        with mock.patch.object(na, "run_bash", side_effect=lambda cmd, cwd, cancel: f"out {cmd}"):
            (answer, _, _), _, events, _, _ = self.run_task(rounds, deadline_soft=0.000001, soft_rounds=2)
        self.assertEqual(answer, "全部完成")
        self.assertFalse(any("rounds of tool work so far" in str(e.get("text")) for e in events))  # the lookup reminder is for lookups

    def test_a_complex_plan_must_be_detailed_and_is_kept_as_a_file(self):
        thin = todo("t1", ("查", "pending"), ("写", "pending"))
        rich = todo("t2", ("查来源", "completed", {"done_when": "至少 3 个官方来源，每条有链接", "detail": "FDA、EMA 官网"}), ("做对比表", "completed", {"done_when": "表格每行都有来源"}),
                    ("写结论", "completed", {"done_when": "结论覆盖用户问的每一项"}))
        (answer, _, _), seen, events, _, plan_file = self.run_task([[thin], [rich], [say("完成")]], detailed_plan=True)
        self.assertEqual(answer, "完成")
        refused = [i for i in seen[1] if i.get("type") == "function_call_output" and plan_contract.DETAIL_TEXT[:40] in str(i.get("output"))]
        self.assertTrue(refused, "the thin plan was not accepted")
        self.assertIn("Done when: 至少 3 个官方来源，每条有链接", plan_file)
        self.assertIn("Detail: FDA、EMA 官网", plan_file)

    def test_the_todo_tool_offers_what_the_plan_needs(self):
        spec = next(t for t in na.TOOLS if t.get("name") == "todo")
        props = spec["parameters"]["properties"]["items"]["items"]["properties"]
        self.assertIn("blocked", props["status"]["enum"])
        self.assertIn("done_when", props)
        self.assertIn("detail", props)


class PlanCheckRounds(unittest.TestCase):
    """After the answer, the plan is checked against it. A simple task is sent back once; a medium or complex one again and again for as long as each round closes a step."""

    def review_json(self, statuses):
        return json.dumps({"steps": [{"n": i, "status": st, "note": "" if st == "met" else "不够"} for i, st in enumerate(statuses, 1)], "extra": []}, ensure_ascii=False)

    def run_check(self, lane, reviews):
        from biomni_ui.agent.runner import Manager

        plan = [{"type": "plan", "steps": [{"text": f"步骤{i}", "status": "done"} for i in range(1, 4)]}]
        task = SimpleNamespace(events=list(plan), prompt="对比 FDA 和 EMA", cancel_requested=False, emit=lambda e: None)
        script = iter(reviews)
        sent = []

        def call(model, effort, instructions, items, tools, on_text=None):
            return [say(self.review_json(next(script)))], {}

        def run_round(question, items):
            sent.append(question)
            return "新的答案", items, 1

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            answer, _, _, report = Manager._plan_check(SimpleNamespace(), task, run_round, "答案", [], 0, lane, call, "m", "low", Path(d))
        return sent, report

    def test_a_medium_task_is_sent_back_while_each_round_closes_a_step(self):
        sent, report = self.run_check("medium", [["met", "missing", "missing"], ["met", "met", "missing"], ["met", "met", "met"]])
        self.assertEqual(len(sent), 2)
        self.assertEqual(plan_contract.unmet(report), [])

    def test_a_round_that_closes_nothing_ends_it(self):
        sent, report = self.run_check("deep", [["met", "missing", "missing"], ["met", "missing", "missing"]])
        self.assertEqual(len(sent), 1)
        self.assertEqual(len(plan_contract.unmet(report)), 2)

    def test_a_partly_done_step_is_said_under_the_answer_but_does_not_send_the_task_back(self):
        sent, report = self.run_check("medium", [["met", "partial", "partial"]])
        self.assertEqual(sent, [])  # no round: the reviewer only wanted more proof
        self.assertEqual(len(plan_contract.unmet(report)), 2)  # but it is in the note
        self.assertEqual(plan_contract.must_resend(report), [])

    def test_a_step_not_done_at_all_still_sends_it_back(self):
        sent, _ = self.run_check("medium", [["met", "partial", "missing"], ["met", "partial", "met"]])
        self.assertEqual(len(sent), 1)
        self.assertIn("步骤3", sent[0])
        self.assertNotIn("步骤2", sent[0])

    def test_it_stops_at_the_limit(self):
        many = [["met", "missing", "missing"], ["met", "met", "missing"], ["met", "met", "missing"]]
        sent, _ = self.run_check("medium", many)
        self.assertLessEqual(len(sent), plan_contract.REVIEW_ROUNDS)


if __name__ == "__main__":
    unittest.main()
