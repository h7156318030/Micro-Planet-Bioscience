"""The browser and the computer's screen are offered to a task that talks about them, not to every task; a task that finds out later it needs them gets them with use_tools or by loading a skill."""

import unittest
from unittest import mock

from biomni_ui.agent import native_agent as na


def names(tools):
    return {t.get("name") for t in tools}


class Lazy(unittest.TestCase):
    def setUp(self):
        orig = na._switch
        p = mock.patch.object(na, "_switch", side_effect=lambda key: True if key in ("browser_control", "computer_control", "office_control") else orig(key))
        p.start()
        self.addCleanup(p.stop)
        na.reset_intent()
        self.addCleanup(na.reset_intent)
        self.base = na.active_tools()

    def test_a_question_about_a_paper_does_not_carry_the_browser_or_the_screen(self):
        got = names(na.gate_tools(self.base, "FDA 对 CAR-T 产品效力检测的要求是什么？"))
        self.assertFalse({n for n in got if n.startswith("browser_")})
        self.assertFalse({n for n in got if n.startswith("computer_")})

    def test_a_question_about_a_web_page_a_form_or_a_job_site_keeps_the_browser(self):
        for q in ("帮我在公众号后台存一篇草稿", "去 BOSS 直聘投简历", "open https://example.com and read the table", "打开这个网站把表单填好"):
            self.assertIn("browser_open", names(na.gate_tools(self.base, q)), q)
        self.assertNotIn("computer_screenshot", names(na.gate_tools(self.base, "去 BOSS 直聘搜岗位")))

    def test_a_question_about_the_screen_or_a_program_keeps_the_computer_tools(self):
        self.assertIn("computer_screenshot", names(na.gate_tools(self.base, "截个屏看看桌面上有什么")))

    def test_a_group_that_was_left_out_can_be_asked_for_and_then_arrives(self):
        question = "总结一下这篇论文"
        offered = na.gate_tools(self.base, question)
        self.assertEqual(na.lazy_missing(offered)[:2], ["browser", "computer"])
        out = na.activate_group("browser", question)
        self.assertIn("browser tools are offered", out)
        self.assertIn("Working in the browser", out)  # the how-to comes with the answer
        self.assertIn("browser_open", names(na.gate_tools(self.base, question)))
        self.assertNotIn("browser", na.lazy_missing(na.gate_tools(self.base, question)))
        self.assertIn("Unknown group", na.activate_group("kitchen", question))

    def test_a_skill_that_works_in_the_browser_brings_the_browser_with_it(self):
        question = "帮我做一下上次那件事"
        note = na.activate_from_manual("1. `browser_open` the site. 2. `browser_form` ...", question)
        self.assertIn("browser tools are offered", note)
        self.assertIn("browser_open", names(na.gate_tools(self.base, question)))
        self.assertEqual(na.activate_from_manual("Use bash and python only.", question), "")

    def test_the_extra_intent_is_forgotten_by_the_next_task(self):
        na.add_intent("browser website")
        na.reset_intent()
        self.assertNotIn("browser_open", names(na.gate_tools(self.base, "总结一下这篇论文")))

    def test_the_weight_saved_is_most_of_the_device_tools(self):
        import json

        def size(tools):
            return sum(len(json.dumps(t, ensure_ascii=False)) for t in tools)

        plain = na.gate_tools(self.base, "总结一下这篇论文")
        self.assertLess(size(plain), size(self.base) * 0.6)  # a task that needs none of them carries well under 60% of the definitions


if __name__ == "__main__":
    unittest.main()
