"""The fast-path rule for short fact questions: which questions qualify, and the switch."""

import os
import unittest
from unittest import mock

from biomni_ui.agent import fast_path as fp


class Qualifies(unittest.TestCase):
    def test_short_lookups_qualify(self):
        self.assertTrue(fp.is_simple("PIK3CA 的 gnomAD 约束指标"))
        self.assertTrue(fp.is_simple("BRCA1 在 Reactome 中表达的通路"))

    def test_work_words_disqualify_even_short_questions(self):
        for q in ["找个最新的论文，做个组会文献分享汇报PPT", "查本导基因公司", "给我画一张图", "compare two trials", "design a primer"]:
            with self.subTest(q=q):
                self.assertFalse(fp.is_simple(q))

    def test_long_questions_do_not_qualify(self):
        self.assertFalse(fp.is_simple("x" * 80))

    def test_empty_or_greeting_does_not_qualify(self):
        self.assertFalse(fp.is_simple(""))
        self.assertFalse(fp.is_simple("你好啊"))


class Switch(unittest.TestCase):
    def test_on_by_default_and_off_with_zero(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("BIOMNI_UI_FAST_PATH", None)
            self.assertTrue(fp.enabled())
        with mock.patch.dict(os.environ, {"BIOMNI_UI_FAST_PATH": "0"}):
            self.assertFalse(fp.enabled())

    def test_the_hint_names_one_round_and_the_source(self):
        self.assertIn("one round", fp.HINT)
        self.assertIn("source", fp.HINT)


if __name__ == "__main__":
    unittest.main()
