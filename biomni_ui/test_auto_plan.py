import unittest

from biomni_ui.agent import assist


class FullyAutomatic(unittest.TestCase):
    def test_a_plain_short_question_needs_no_plan(self):
        for q in ("TP53 是什么？", "gnomAD 中 TP53 的 pLI 是多少", "what is the pLI of TP53?"):
            self.assertTrue(assist.looks_simple(q), q)

    def test_comparisons_documents_and_several_steps_are_still_planned(self):
        for q in ("比较 TP53 和 BRCA1 的表达", "写一份综述", "Analyze TP53 across TCGA", "build a deck about EGFR"):
            self.assertFalse(assist.looks_simple(q), q)

    def test_long_or_multi_line_or_two_questions_are_planned(self):
        self.assertFalse(assist.looks_simple("x" * 61))
        self.assertFalse(assist.looks_simple("line one\nline two"))
        self.assertFalse(assist.looks_simple("What is TP53? And BRCA1?"))
        self.assertFalse(assist.looks_simple(""))


if __name__ == "__main__":
    unittest.main()
