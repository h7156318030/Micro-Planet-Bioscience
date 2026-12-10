"""The company-dossier field check: which fields are missing, the registry column, and when the check applies."""

import unittest

from biomni_ui.agent import dossier_check as dc

FULL = """
五句摘要……
## 基本信息
## 创始人与核心团队
## 融资
## 技术平台
## 管线
| 产品 | 靶点 | 登记号 | 阶段 |
## 合作与授权
## 近期重大事项
## 信息缺口
## 来源
"""


class Missing(unittest.TestCase):
    def test_a_complete_dossier_has_nothing_missing(self):
        self.assertEqual(dc.missing(FULL), [])

    def test_absent_fields_are_named_in_order(self):
        text = FULL.replace("## 融资", "").replace("## 技术平台", "")
        self.assertEqual(dc.missing(text), ["financing", "technology platform"])

    def test_pipeline_without_a_registry_column_is_flagged(self):
        text = FULL.replace("| 产品 | 靶点 | 登记号 | 阶段 |", "| 产品 | 靶点 | 阶段 |")
        self.assertEqual(dc.missing(text), ["pipeline registry column"])

    def test_english_headings_count(self):
        text = "\n".join(["## Basic information", "## Founders", "## Financing", "## Technology platform", "## Pipeline (NCT01234567)",
                          "## Partnerships", "## Recent events", "## Information gaps", "## Sources"])
        self.assertEqual(dc.missing(text), [])

    def test_empty_answer_misses_everything(self):
        self.assertEqual(dc.missing(""), [name for name, _ in dc.FIELDS])  # the registry check is skipped when the pipeline itself is missing


class WhenItApplies(unittest.TestCase):
    def test_the_skill_is_detected_in_code_or_tool_events(self):
        self.assertTrue(dc.uses_dossier([{"type": "code", "code": "use_skill('company-dossier')"}]))
        self.assertTrue(dc.uses_dossier([{"type": "tool", "tool": "use_skill", "text": "company-dossier"}]))

    def test_other_tasks_are_not_checked(self):
        self.assertFalse(dc.uses_dossier([{"type": "code", "code": "print(1)"}, {"type": "answer", "text": "ok"}]))

    def test_the_request_names_the_missing_fields(self):
        msg = dc.request_text(["financing", "sources"])
        self.assertIn("financing, sources", msg)
        self.assertIn("not found", msg)


if __name__ == "__main__":
    unittest.main()
