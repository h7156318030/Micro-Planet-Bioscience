"""A short question about facts is looked up, not answered from memory; writing, arithmetic, the conversation itself and what the app's own checks already say need no lookup."""

from __future__ import annotations

import unittest

from biomni_ui.agent import lane


class NeedsLookup(unittest.TestCase):
    def test_questions_about_facts(self):
        for q in ("Y5细胞是个什么细胞？", "Nfl是什么", "什么是 p 值", "How does CRISPR-Cas9 work?", "氧化损伤后的细胞，一般用什么细胞呢", "ALS的一线药物有哪些"):
            self.assertTrue(lane.needs_lookup(q), q)

    def test_what_needs_none(self):
        for q in ("你好", "你是谁", "翻译这段摘要成英文", "帮我把这段话润色一下", "把 5 mg/mL 稀释到 0.5 mg/mL，终体积 10 mL，需要多少母液", "上面的结果是什么意思",
                  "不用搜索，解释一下PCR", "用 Python 计算 1 到 100 的和", "继续", "在 Word 里把黄色高亮的句子改写",
                  # these are checked another way: app_inventory (lane.about_this_app)
                  "我们系统有这个工具吗？", "我们系统有 PaperQA2 这个工具吗？", "电脑上装了 samtools 没有", "我们的PaperQA2工具可以干什么", "PaperQA2，在系统有什么作用？"):
            self.assertFalse(lane.needs_lookup(q), q)

    def test_files_and_long_requests_follow_their_own_rules(self):
        self.assertFalse(lane.needs_lookup("这是什么", has_files=True))
        self.assertFalse(lane.needs_lookup("什么是" + "很长的要求" * 60))


if __name__ == "__main__":
    unittest.main()
