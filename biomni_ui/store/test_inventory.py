"""A question about what this app has is answered from one checked report: every line says how it was checked, one broken check does not lose the rest, and such a question is recognised."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.agent import lane
from biomni_ui.agent import native_agent as na
from biomni_ui.store import inventory


class Collect(unittest.TestCase):
    def test_the_report_keeps_the_other_sections_when_one_check_breaks(self):
        def good():
            return ["[tested] Python 3.12"]

        def broken():
            raise OSError("no pipe")

        with mock.patch.object(inventory, "SECTIONS", (("Code", good), ("Add-ons", broken))):
            text = inventory.collect()
        self.assertIn("## Code\n- [tested] Python 3.12", text)
        self.assertIn("[failed] broken: OSError: no pipe", text)
        self.assertIn("Do not check these again", text)

    def test_a_report_is_reused_until_asked_again(self):
        made = []
        self.addCleanup(inventory._cache.clear)
        inventory._cache.clear()
        with mock.patch.object(inventory, "collect", lambda: made.append(1) or f"report {len(made)}"):
            self.assertEqual((inventory.report(), inventory.report(), inventory.report(refresh=True)), ("report 1", "report 1", "report 2"))

    def test_connected_apps_are_tested_by_connecting(self):
        from biomni_ui.tools import mcp_client

        def answer(sid):
            if sid == "b":
                raise RuntimeError("401 Unauthorized")
            return {"ok": True, "tools": [{}, {}]}

        rows = [{"id": "a", "name": "A", "enabled": True}, {"id": "b", "name": "B", "enabled": True}, {"id": "c", "name": "C", "enabled": False}]
        with mock.patch.object(mcp_client, "listing", lambda: rows), mock.patch.object(mcp_client, "test_server", answer):
            lines = inventory.connected_apps()
        self.assertEqual(lines[0], "[tested] A: connected, 2 tools")
        self.assertTrue(lines[1].startswith("[failed] B: "))
        self.assertEqual(lines[2], "[off] C")


class AboutTheApp(unittest.TestCase):
    def test_questions_about_this_app(self):
        for q in ("我们系统有什么工具", "我们系统有 PaperQA2 这个工具吗？samtools 呢？", "我们系统有这个工具吗？", "PaperQA2，在系统有什么作用？", "这个应用能自动发公众号吗",
                  "有哪些工具？", "电脑上装了 samtools 没有", "我们的系统有哪些功能", "What tools do you have installed?", "Is samtools installed?", "我们的PaperQA2工具可以干什么"):
            self.assertTrue(lane.about_this_app(q), q)
            self.assertFalse(lane.needs_lookup(q), q)

    def test_biology_and_work_are_not_about_the_app(self):
        for q in ("免疫系统有哪些细胞", "补体系统有哪些功能", "这个系统发育树怎么画", "在系统里帮我整理这个 Excel", "NfL有什么功能", "泛素蛋白酶体系统是什么", "有哪些工具酶用于基因编辑"):
            self.assertFalse(lane.about_this_app(q), q)

    def test_the_tool_is_offered_when_preferences_follow_the_users_words(self):
        seen = []

        def model(model_name, effort, instructions, items, tools, on_text=None):
            seen.append([t.get("name") for t in tools])
            return [{"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "done"}]}], {}

        question = "我们系统有什么工具\n\n" + "用户偏好说明。" * 80
        self.assertFalse(lane.about_this_app(question))  # too long to be recognised from this text
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            na.run(model="m", effort="medium", question=question, history=[], instructions="i", emit=lambda e: None, cancel=lambda: False, cwd=Path(tmp), call=model,
                   tools_fn=lambda: [], app_question=True)
        self.assertIn("app_inventory", seen[0])

    def test_the_tool_is_offered_for_such_a_question_and_runs_in_one_step(self):
        seen = []

        def model(model_name, effort, instructions, items, tools, on_text=None):
            if not tools:
                return [{"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "CONTINUE"}]}], {}
            seen.append([t.get("name") for t in tools])
            if len(seen) == 1:
                return [{"type": "function_call", "name": "app_inventory", "call_id": "c1", "arguments": '{"title": "t"}'}], {}
            return [{"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "done"}]}], {}

        for question, expected in (("我们系统有什么工具", True), ("免疫系统有哪些细胞", False)):
            seen.clear()
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, mock.patch.object(inventory, "report", lambda refresh=False: "THE REPORT"):
                _, items, _ = na.run(model="m", effort="medium", question=question, history=[], instructions="i", emit=lambda e: None, cancel=lambda: False, cwd=Path(tmp),
                                     call=model, tools_fn=lambda: [])
            self.assertEqual("app_inventory" in seen[0], expected, question)
            self.assertIn("THE REPORT", [i.get("output") for i in items if i.get("type") == "function_call_output"])


if __name__ == "__main__":
    unittest.main()
