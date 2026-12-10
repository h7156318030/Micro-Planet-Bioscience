import unittest

from biomni_ui.agent import context_brief as cb


def ex(prompt, answer="", status="done"):
    return {"prompt": prompt, "answer": answer, "status": status}


class Brief(unittest.TestCase):
    def test_a_conversation_with_no_earlier_exchange_has_no_brief(self):
        self.assertEqual(cb.block([]), "")

    def test_the_original_request_is_always_there_word_for_word(self):
        text = cb.block([ex("查一下达尔文生物公司的临床产品、文献、报道等", "找到 3 个产品。"), ex("继续", "好")])
        self.assertIn("Original request: 查一下达尔文生物公司的临床产品、文献、报道等", text)
        self.assertIn("1. Q: 查一下达尔文生物公司的临床产品、文献、报道等 → A: 找到 3 个产品。", text)
        self.assertIn("2. Q: 继续 → A: 好", text)
        self.assertIn("refer to THIS conversation", text)

    def test_an_unfinished_task_is_named_because_that_is_what_continue_means(self):
        text = cb.block([ex("做调研", "", "error"), ex("做总结", "", "cancelled"), ex("还在跑", "", "running"), ex("没答案", "", "done")])
        self.assertIn("[unfinished: it stopped with an error]", text)
        self.assertIn("[unfinished: it was stopped]", text)
        self.assertIn("[still running]", text)
        self.assertIn("[no answer was given]", text)

    def test_a_long_conversation_keeps_the_first_and_the_latest_and_says_what_is_left_out(self):
        rows = [ex(f"问题{i}", f"答案{i}") for i in range(1, 41)]
        text = cb.block(rows)
        self.assertIn("1. Q: 问题1", text)
        self.assertIn("3. Q: 问题3", text)
        self.assertIn("40. Q: 问题40", text)
        self.assertNotIn("10. Q: 问题10", text)
        self.assertIn("25 exchanges in between are left out", text)

    def test_long_text_is_shortened_but_the_original_keeps_more(self):
        text = cb.block([ex("长" * 1000, "答" * 1000)])
        self.assertIn("长" * 600, text.split("Exchanges")[0])
        self.assertLess(len(text), 2200)

    def test_it_can_be_switched_off(self):
        import os

        os.environ["BIOMNI_UI_CONTEXT_BRIEF"] = "0"
        try:
            self.assertEqual(cb.block([ex("a", "b")]), "")
        finally:
            del os.environ["BIOMNI_UI_CONTEXT_BRIEF"]


class Followup(unittest.TestCase):
    def test_short_messages_that_lean_on_the_conversation_are_follow_ups(self):
        for m in ["继续", "你看不到我们任务的上下文吗，我们任务的最初始问题是什么", "刚才的结果再列一下", "try again", "what was the original question", "重试一次"]:
            self.assertTrue(cb.is_followup(m), m)

    def test_a_new_question_or_a_long_message_is_not(self):
        for m in ["用一句话说明 CAR-T 的作用", "查一下达尔文生物公司的临床产品", "", "继续" + "，请详细说明" * 20]:
            self.assertFalse(cb.is_followup(m), m)


if __name__ == "__main__":
    unittest.main()
