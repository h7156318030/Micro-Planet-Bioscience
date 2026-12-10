import json
import tempfile
import unittest
from pathlib import Path

from biomni_ui.agent import plan_contract as pc

PLAN = [{"text": "检索文献", "status": "done"}, {"text": "核对数据", "status": "done"}, {"text": "写报告 report.md", "status": "todo"}]


class Plan(unittest.TestCase):
    def test_the_latest_plan_of_a_task_is_the_one_in_force(self):
        events = [{"type": "plan", "steps": [{"text": "a", "status": "todo"}]}, {"type": "code"}, {"type": "plan", "steps": [{"text": "a", "status": "done"}, {"text": "b", "status": "todo"}]}]
        self.assertEqual(pc.last_plan(events), [{"text": "a", "status": "done"}, {"text": "b", "status": "todo"}])
        self.assertEqual(pc.last_plan([{"type": "code"}]), [])

    def test_only_deep_tasks_with_a_real_plan_are_reviewed(self):
        self.assertTrue(pc.needs_review("deep", PLAN))
        self.assertFalse(pc.needs_review("deep", PLAN[:2]))
        self.assertFalse(pc.needs_review("standard", PLAN))
        self.assertTrue(pc.needs_review("standard", PLAN + [{"text": "x", "status": "todo"}, {"text": "y", "status": "todo"}]))

    def test_the_plan_file_lists_the_goal_the_steps_and_the_review(self):
        review = {"steps": [{"text": "检索文献", "status": "met", "note": ""}, {"text": "写报告 report.md", "status": "missing", "note": "没有 report.md"}], "extra": ["附上图"]}
        text = pc.render("请做一件事\n第二行", PLAN, review)
        self.assertIn("Goal: 请做一件事 第二行", text)
        self.assertIn("- [x] 检索文献", text)
        self.assertIn("- [ ] 写报告 report.md", text)
        self.assertIn("- ✗ 写报告 report.md — 没有 report.md", text)
        self.assertIn("(not in the plan) 附上图", text)

    def test_the_goal_line_is_the_question_without_the_settings_background(self):
        question = "请做一件事 The following is background and preferences the user set in Settings. User background: Name X; Institution Y."
        text = pc.render(question, PLAN)
        self.assertIn("Goal: 请做一件事", text)
        self.assertNotIn("Institution", text)

    def test_the_plan_file_is_written_into_the_task_folder(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            path = pc.write(Path(d), "q", PLAN)
            self.assertEqual(path, Path(d) / "plan.md")
            self.assertIn("- [ ] 写报告", path.read_text(encoding="utf-8"))
        self.assertIsNone(pc.write(Path("Z:/no/such/folder/at/all"), "q", PLAN))  # a folder that cannot be written never stops the task


class Review(unittest.TestCase):
    def test_a_review_maps_each_step_and_leaves_an_unjudged_step_alone(self):
        text = json.dumps({"steps": [{"n": 1, "status": "met"}, {"n": 3, "status": "partial", "note": "只有草稿"}], "extra": ["要一张图"]})
        rep = pc.parse_review("看这个：" + text, PLAN)
        self.assertEqual([r["status"] for r in rep["steps"]], ["met", "met", "partial"])  # step 2 was not judged: not held against the answer
        self.assertEqual(pc.counts(rep), (2, 3))
        self.assertEqual(pc.unmet(rep), ["写报告 report.md (只有草稿)", "要一张图"])

    def test_a_review_that_cannot_be_read_does_not_hold_the_answer(self):
        self.assertIsNone(pc.parse_review("不是 JSON", PLAN))
        self.assertIsNone(pc.parse_review('{"steps": "x"}', PLAN))

    def test_a_met_plan_adds_nothing_and_an_open_one_is_said_plainly(self):
        met = {"steps": [{"text": "a", "status": "met", "note": ""}], "extra": []}
        self.assertEqual(pc.final_note(met, True), "")
        self.assertEqual(pc.final_note(None, False), "")
        open_ = {"steps": [{"text": "a", "status": "met", "note": ""}, {"text": "b", "status": "missing", "note": ""}], "extra": []}
        self.assertEqual(pc.final_note(open_, True), "\n\n> 还可继续：b。回复“继续”。")
        self.assertIn("Can continue: b.", pc.final_note(open_, False))
        many = {"steps": [{"text": f"item {i} " + "x" * 60, "status": "missing", "note": ""} for i in range(5)], "extra": []}
        note = pc.final_note(many, True)
        self.assertIn("等 5 项", note)  # the rest is counted, not listed
        self.assertLess(len(note), 140)  # one short line under the answer

    def test_a_partly_done_step_is_not_said_under_the_answer(self):
        partial = {"steps": [{"text": "a", "status": "met", "note": ""}, {"text": "b", "status": "partial", "note": "more proof"}], "extra": []}
        self.assertEqual(pc.final_note(partial, True), "")
        self.assertEqual(pc.unmet(partial), ["b (more proof)"])  # it is still recorded in plan.md and the checks

    def test_the_send_back_lists_what_is_open_in_the_questions_language(self):
        self.assertIn("还可以继续完成", pc.request_text(["b"], True))
        self.assertIn("can still be finished", pc.request_text(["b"], False))
        self.assertTrue(pc.is_zh("请分析数据"))
        self.assertFalse(pc.is_zh("Please analyse the data"))

    def test_the_review_prompt_carries_the_request_the_steps_the_files_and_the_answer(self):
        p = pc.review_prompt("做报告", PLAN, "完成了", ["report.md"])
        for part in ("做报告", "1. 检索文献", "3. 写报告 report.md", "- report.md", "完成了"):
            self.assertIn(part, p)

    def test_the_reviewer_sees_what_ran_and_what_came_back(self):
        events = [{"type": "code", "code": "# 改标题\nedit_file({\"path\": \"s.md\"})"}, {"type": "observation", "text": "Edited s.md: 1 replacement(s)"},
                  {"type": "tool", "tool": "web_search", "query": "q1", "results": [{"url": "https://a.org/1"}]}, {"type": "answer", "text": "x"}]
        p = pc.review_prompt("做", PLAN, "完成了", [], pc.work_record(events))
        for part in ("edit_file", "Edited s.md", "web_search: q1", "https://a.org/1"):
            self.assertIn(part, p)
        long_result = [{"type": "code", "code": "read()"}, {"type": "observation", "text": "x " * 1200 + "THE-LAST-LINE"}]
        self.assertIn("THE-LAST-LINE", pc.work_record(long_result))  # with few results, each is shown whole
        mixed = [{"type": "observation", "text": "a " * 5500 + "MIDDLE-PART " + "b " * 100}] + [{"type": "observation", "text": "ok"}] * 5
        self.assertIn("MIDDLE-PART", pc.work_record(mixed))  # the short ones leave their share to the long one
        many = [e for k in range(500) for e in ({"type": "code", "code": f"step_{k}()"}, {"type": "observation", "text": "r" * 400})]
        record = pc.work_record(many)
        self.assertLessEqual(len(record), pc.RECORD_CHARS + 10)
        self.assertIn("step_0()", record)
        self.assertIn("step_499()", record)
        self.assertNotIn("Record of the steps", pc.review_prompt("做", PLAN, "完成了", []))


if __name__ == "__main__":
    unittest.main()


class Guard(unittest.TestCase):
    def test_a_plan_is_never_written_into_the_apps_own_folder(self):
        root = Path(__file__).resolve().parents[2]
        self.assertTrue((root / "biomni_ui").is_dir())
        self.assertIsNone(pc.write(root, "q", PLAN))
        self.assertFalse((root / "plan.md").exists())
