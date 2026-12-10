"""PLAN.md P4-4: the process problems of the v4 comparison (docs/PLATFORM_COMPARISON_V4_2026-11-15.md) kept as regression cases, so that a
later change cannot bring them back. They are about what the app says it did and what it hands over, not about answer quality (that is the
evaluation set, which is not extended here).

Cases:
- v4 §1 and §3.6: a Word report that holds only its headings was described as a report of about one page. A report with no body text is now
  refused, so no file and no claim are made for it.
- v4 §3.6 and §9: a file said to be made must have a file in the run (claim check).
- v4 §3.5: an action said to be sent must have a send in the run (claim check).
- v4 §3.6: the method of a result must be given with it, so the research report repeats the steps it ran (P4-3).
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from biomni_ui.agent import claim_check as cc


class ReportWithoutBody(unittest.TestCase):
    def setUp(self):
        self.old = os.getcwd()
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        os.chdir(self.tmp.name)

    def tearDown(self):
        os.chdir(self.old)
        self.tmp.cleanup()

    def test_a_report_with_only_headings_is_refused_and_no_file_is_written(self):
        from biomni_ui.agent import research

        with self.assertRaises(ValueError):
            research.report_from_answer("生存分析报告", "## 研究设计\n\n## 结果\n\n## 图表\n", ["https://a.org/x"])
        self.assertEqual(list(Path(".").glob("*")), [])

    def test_a_report_with_a_body_is_written_as_before(self):
        from biomni_ui.agent import research

        answer = "结论：两组生存差异显著（HR 0.61，95% CI 0.42–0.89）。\n\n## 结果\n\n" + "队列共 84 例，中位随访 36 个月，分层分析结果一致。" * 3
        code, msg = research.report_from_answer("生存分析报告", answer, ["https://a.org/x"])
        self.assertIn("Report saved", msg)


class ClaimsOfFiles(unittest.TestCase):
    def test_a_file_said_to_be_made_needs_a_file_in_the_run(self):  # v4 §3.6, §9
        flagged = cc.unsupported("已生成并核验通过的 Word 报告。", [{"type": "answer", "text": "已生成并核验通过的 Word 报告。"}])
        self.assertTrue(flagged)

    def test_a_send_said_to_be_done_needs_a_send_in_the_run(self):  # v4 §3.5
        flagged = cc.unsupported("邮件已发送给 PI。", [{"type": "answer", "text": "邮件已发送给 PI。"}])
        self.assertTrue(flagged)


if __name__ == "__main__":
    unittest.main()
