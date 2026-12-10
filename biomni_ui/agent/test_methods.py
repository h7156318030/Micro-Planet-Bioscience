import unittest
from unittest import mock

from biomni_ui.agent import citation_check, methods, verify

NO_NETWORK = mock.patch.object(citation_check, "_json", side_effect=ConnectionError("offline"))


def code(text, language="python"):
    return {"type": "code", "language": language, "code": text}


def seen(text):
    return {"type": "observation", "text": text, "files": []}


# The v4 L1 case: the standard package is missing, a model is written by hand, genes are dropped before testing; the answer says none of it.
V4_EVENTS = [
    code("import pydeseq2\nfrom pydeseq2.dds import DeseqDataSet"),
    seen("ModuleNotFoundError: No module named 'pydeseq2'"),
    code("import numpy as np\ndef fit_nb_glm(counts, design):\n    beta = np.linalg.solve(design.T @ design, design.T @ counts)\n    return beta\n"),
    seen("fitted"),
    code("keep = counts.sum(axis=1) > 10\ncounts = counts[keep]\nprint(f'Excluded 83 genes with too few reads')"),
    seen("Excluded 83 genes with too few reads"),
]
SILENT = "The module of 40 genes is the most significant enrichment, and 80 genes are differentially expressed (adjusted p < 0.05)."
DISCLOSED = ("pydeseq2 is not installed here, so I used a negative-binomial GLM that I implemented myself (fit_nb_glm) instead of DESeq2; its p-values may differ "
             "from DESeq2's. 83 genes with too few reads were excluded before testing. Then 80 genes are differentially expressed.")


class V4Case(unittest.TestCase):
    def test_a_silent_substitution_a_hand_written_model_and_an_exclusion_are_all_found(self):
        problems = methods.review(V4_EVENTS, SILENT)["problems"]
        text = " ".join(problems)
        self.assertIn("DESeq2 could not be used (pydeseq2 is not installed)", text)
        self.assertIn("wrote its own statistical routine (fit_nb_glm)", text)
        self.assertIn("excluding 83 items", text)
        self.assertEqual(len([p for p in problems if "could not be used" in p]), 1)

    def test_an_answer_that_says_all_three_is_clean(self):
        self.assertEqual(methods.review(V4_EVENTS, DISCLOSED)["problems"], [])

    def test_the_disclosure_in_chinese_counts(self):
        answer = "pydeseq2 未安装，改用自行实现的负二项 GLM（fit_nb_glm），结果可能与 DESeq2 不同。因读数过少排除了 83 个基因。共 80 个差异基因。"
        self.assertEqual(methods.review(V4_EVENTS, answer)["problems"], [])

    def test_naming_the_missing_package_without_saying_it_was_replaced_is_not_enough(self):
        problems = methods.review(V4_EVENTS, "I tried pydeseq2 and fit_nb_glm. 83 genes were excluded. GLM results below.")["problems"]
        self.assertTrue(any("could not be used" in p for p in problems))

    def test_the_found_facts_are_returned(self):
        found = methods.review(V4_EVENTS, SILENT)["found"]
        self.assertEqual(found["missing"][0]["package"], "pydeseq2")
        self.assertEqual(found["custom"], ["fit_nb_glm"])
        self.assertEqual(found["exclusions"][0]["count"], "83")


class Missing(unittest.TestCase):
    def test_a_missing_r_package_followed_by_another_method_is_found(self):
        events = [code("library(DESeq2)", "r"), seen("Error in library(DESeq2) : there is no package called ‘DESeq2’"),
                  code("fit <- glm(y ~ group, family = poisson)\nsummary(fit)", "r"), seen("done")]
        problems = methods.review(events, "Genes differ between groups by Poisson regression.")["problems"]
        self.assertTrue(any("DESeq2 could not be used" in p for p in problems))

    def test_a_missing_package_that_ended_the_work_is_not_a_silent_substitution(self):
        events = [code("import lifelines"), seen("ModuleNotFoundError: No module named 'lifelines'")]
        self.assertEqual(methods.review(events, "I could not run the analysis.")["problems"], [])

    def test_a_missing_package_that_carries_no_standard_method_is_ignored(self):
        events = [code("import tabulate"), seen("ModuleNotFoundError: No module named 'tabulate'"), code("from scipy.stats import ttest_ind"), seen("ok")]
        self.assertEqual(methods.review(events, "A t-test shows a difference.")["problems"], [])


class Named(unittest.TestCase):
    def test_a_test_that_is_named_is_fine_and_one_that_is_not_is_reported(self):
        events = [code("from scipy.stats import ttest_ind\nttest_ind(a, b)"), seen("p=0.03")]
        self.assertEqual(methods.review(events, "A Welch t-test gives p = 0.03.")["problems"], [])
        problems = methods.review(events, "The groups differ (p = 0.03).")["problems"]
        self.assertEqual(len(problems), 1)
        self.assertIn("does not name the statistical methods", problems[0])

    def test_a_correction_that_is_applied_has_to_be_named(self):
        events = [code("from scipy.stats import mannwhitneyu\nfrom statsmodels.stats.multitest import multipletests\nmultipletests(p, method='fdr_bh')"), seen("ok")]
        problems = methods.review(events, "A Mann-Whitney test found 12 genes.")["problems"]
        self.assertEqual(problems, ["Methods: a multiple-testing correction was applied but the answer does not say which one."])
        self.assertEqual(methods.review(events, "A Mann-Whitney test with Benjamini-Hochberg FDR found 12 genes.")["problems"], [])

    def test_power_analysis_does_not_need_its_name_in_the_answer(self):
        events = [code("from statsmodels.stats.power import TTestIndPower\nTTestIndPower().solve_power(effect_size=0.5)"), seen("63.8")]
        self.assertEqual(methods.review(events, "You need 64 per group.")["problems"], [])

    def test_a_task_with_no_statistics_is_never_flagged(self):
        events = [code("import requests\nrequests.get('https://example.org')"), seen("200 OK, removed 5 duplicate lines")]
        self.assertEqual(methods.review(events, "The page loaded.")["problems"], [])
        self.assertEqual(methods.review([], "A plain answer.")["problems"], [])


class Exclusions(unittest.TestCase):
    EVENTS = [code("from scipy.stats import ttest_ind\ndf = df.dropna()\nttest_ind(a, b)"), seen("Dropped 12 rows with missing values. p=0.04")]

    def test_the_count_has_to_be_in_the_answer(self):
        self.assertTrue(methods.review(self.EVENTS, "A t-test found a difference.")["problems"])
        self.assertEqual(methods.review(self.EVENTS, "A t-test on the complete cases (12 rows with missing values were dropped) found a difference.")["problems"], [])

    def test_thousands_separators_do_not_matter(self):
        events = [code("from scipy.stats import ttest_ind\nttest_ind(a, b)"), seen("Filtered out 1,204 genes")]
        self.assertEqual(methods.review(events, "A t-test, after removing 1204 low-count genes, found 30 hits.")["problems"], [])

    def test_the_count_after_the_verb_is_read_too(self):
        events = [code("from scipy.stats import ttest_ind\nttest_ind(a, b)"), seen("83 genes were removed because of low counts")]
        self.assertEqual(methods.analyse(events)["exclusions"][0]["count"], "83")


class InTheReview(unittest.TestCase):
    def test_the_problems_join_the_other_checks_and_the_request_carries_the_methods_paragraph(self):
        with NO_NETWORK:
            report = verify.review(SILENT, V4_EVENTS)
            plain = verify.review(SILENT)
        self.assertTrue(any(p.startswith("Methods:") for p in report["problems"]))
        self.assertEqual(plain["problems"], [])  # without the events nothing about methods can be said
        request = verify.request_text(report)
        self.assertIn("Methods and caveats", request)
        self.assertIn("could not be used", request)

    def test_a_clean_answer_has_nothing_to_send_back(self):
        with NO_NETWORK:
            self.assertEqual(verify.review(DISCLOSED, V4_EVENTS)["problems"], [])


class InTheRunner(unittest.TestCase):
    """The v4 case through a running task: the silent answer is sent back once and the answer that says it is used."""

    def run_task(self, answers):
        from biomni_ui.agent.runner import Manager
        from biomni_ui.agent.test_runner import collect, native_model, use_native

        use_native(self, answers, steps=V4_EVENTS)
        events = collect(Manager(native_model).start("Run the differential expression analysis."))
        return events, next(e for e in events if e["type"] == "answer")

    def test_a_silent_answer_is_sent_back_and_the_disclosed_one_is_shown(self):
        with NO_NETWORK:
            events, answer = self.run_task([SILENT, DISCLOSED])
        notices = [e["text"] for e in events if e["type"] == "notice"]
        self.assertTrue(any(n.startswith("Verification:") and "Methods:" in n for n in notices), notices)
        self.assertTrue(answer["text"].startswith(DISCLOSED))
        self.assertNotIn("Verification found problems", answer["text"])

    def test_a_disclosure_that_never_comes_is_said_in_the_answer(self):
        with NO_NETWORK:
            _, answer = self.run_task([SILENT, SILENT])
        self.assertIn("Worth a second look", answer["text"])
        self.assertIn("fit_nb_glm", answer["text"])


if __name__ == "__main__":
    unittest.main()
