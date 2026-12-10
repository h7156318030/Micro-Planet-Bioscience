"""Routing of real questions: which lane a question takes, which skills it is offered, and where a regulatory question is sent.

Found by running 28 realistic Chinese and English questions through the rules: a regulatory or database question was routed "direct" (answered from
memory, no tools), a translation was not, and weak matches (a company-pipeline skill for a gene position, a ChIP-seq skill for a stability regression)
were always put into the instructions because Chinese character pairs match by chance. AIPOCH routes by a bounded classifier call; these rules are
the offline floor under such a service (see jev_use), so they have to be right without it."""

import unittest
from pathlib import Path

from biomni_ui.agent import lane, relevant
from biomni_ui.skills import skill_find

ROOT = Path(__file__).resolve().parent.parent.parent

LANES = [
    # a short question that general knowledge answers, and short work that needs no lookup
    ("什么是 CAR-T 的细胞因子释放综合征？", "direct"),
    ("CRISPR 是怎么工作的", "direct"),
    ("How does CRISPR-Cas9 work?", "direct"),
    ("把 5 mg/mL 稀释到 0.5 mg/mL，终体积 10 mL，需要多少母液", "direct"),
    ("翻译这段摘要成英文", "direct"),
    # a rule is read from the rule, a record from its database: never answered from memory
    ("FDA 对 CAR-T 产品效力检测的要求是什么", "standard"),
    ("ICH Q5A 病毒安全性对细胞基质的要求", "standard"),
    ("What does the EMA guideline say about potency assays?", "standard"),
    ("What is the expression of CD19 across tissues in GTEx?", "standard"),
    ("Which drugs target the PD-1 pathway and what are their approved indications?", "standard"),
    ("TP53 基因在 17 号染色体什么位置", "standard"),
    ("列出 NMPA 对基因治疗产品 CMC 的指导原则", "standard"),
    ("查一下 EGFR 抑制剂奥希替尼的临床试验", "standard"),
    ("UniProt 里 P04637 的结构域有哪些", "standard"),
    ("今天 A 股生物医药板块表现如何", "standard"),
    # files, several parts, a deliverable
    ("写一份关于体内 CAR-T 的综述报告，包含 1. 技术路线 2. 临床进展 3. 监管挑战", "deep"),
]


class Lanes(unittest.TestCase):
    def test_each_question_takes_the_lane_that_fits_it(self):
        wrong = [(q, want, lane.pick(q)) for q, want in LANES if lane.pick(q) != want]
        self.assertEqual(wrong, [])

    def test_a_question_with_files_is_deep_whatever_it_says(self):
        self.assertEqual(lane.pick("什么是差异表达", has_files=True), "deep")

    def test_a_computation_with_a_tool_is_not_answered_from_memory(self):
        self.assertEqual(lane.pick("用 RDKit 计算阿司匹林的分子量和 logP"), "standard")
        self.assertEqual(lane.pick("translate this sentence, then check the CD19 expression in GTEx"), "standard")

    def test_regulatory_wording_is_recognised_in_both_languages(self):
        for q in ("FDA 指导原则", "ICH Q9 risk management", "药典 通则", "NMPA 的要求", "GMP guideline for cell therapy"):
            self.assertTrue(lane.is_regulatory(q), q)
        for q in ("什么是基因", "今天天气", "plot a volcano plot"):
            self.assertFalse(lane.is_regulatory(q), q)


class SkillsOffered(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from biomni_ui.skills.skills import SkillStore

        cls.skills = SkillStore(ROOT / "skills", ROOT / "ui_data" / "skills_state.json").list()

    def titles(self, q):
        return [s.get("title") or s["id"] for s in relevant.skills_for(q, self.skills)]

    def test_a_question_no_skill_fits_is_offered_none(self):
        for q in ("今天 A 股生物医药板块表现如何", "翻译这段摘要成英文", "BRCA1 的 c.68_69delAG 致病性怎么样"):
            self.assertEqual(self.titles(q), [], q)

    def test_chinese_questions_reach_skills_that_are_described_in_english(self):
        self.assertTrue(any(t.startswith("Core single-cell") for t in self.titles("帮我对这份单细胞数据做质控、聚类和细胞类型注释")))
        self.assertTrue(any("sgRNA" in t for t in self.titles("设计一个针对 GFP 的 sgRNA 并给出脱靶风险")))
        self.assertTrue(any("enrichment" in t.lower() for t in self.titles("通路富集分析：给我这 50 个基因的 KEGG 和 GO 富集")))

    def test_an_english_question_still_finds_its_skill(self):
        self.assertTrue(self.titles("Run a bulk RNA-seq differential expression analysis on counts.csv")[0].startswith("Bulk RNA-seq differential expression"))
        self.assertTrue(any("GTEx" in t for t in self.titles("What is the expression of CD19 across tissues in GTEx?")))

    def test_a_weak_match_is_never_offered(self):
        for q in ("给我一个基因", "分析数据", "帮我看看这个"):
            self.assertEqual(self.titles(q), [], q)


class ChineseTerms(unittest.TestCase):
    def test_a_chinese_term_stands_for_its_english_words(self):
        t = skill_find.terms("基因治疗产品的稳定性", pairs=False)
        self.assertIn("genetherapy", t)
        self.assertIn("stability", t)
        self.assertNotIn("gene", t)  # the longest term wins: 基因治疗 is gene therapy, not also gene

    def test_a_generic_word_does_not_stand_for_its_chinese_word(self):
        self.assertNotIn("cell", skill_find.terms("细胞基质", pairs=False))

    def test_character_pairs_are_words_only_for_the_fuzzy_search(self):
        self.assertIn("生物", skill_find.terms("生物医药", pairs=True))
        self.assertNotIn("生物", skill_find.terms("生物医药", pairs=False))


class RegulationHint(unittest.TestCase):
    LIB = [{"name": "法规资料库", "files": 18}]

    def test_a_regulatory_question_is_sent_to_the_library_first(self):
        hint = relevant.regulation_hint("FDA 对 CAR-T 产品效力检测的要求是什么", self.LIB)
        self.assertIn("library_search", hint)
        self.assertIn("library_read", hint)
        self.assertIn("18 files", hint)
        self.assertIn("法规资料库", hint)

    def test_no_hint_without_files_or_for_other_questions(self):
        self.assertEqual(relevant.regulation_hint("FDA 要求", [{"name": "x", "files": 0}]), "")
        self.assertEqual(relevant.regulation_hint("FDA 要求", []), "")
        self.assertEqual(relevant.regulation_hint("什么是基因", self.LIB), "")


if __name__ == "__main__":
    unittest.main()
