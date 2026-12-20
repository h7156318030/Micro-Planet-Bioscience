import os
import tempfile
import unittest
from pathlib import Path

from biomni_ui import office, report


class Work(unittest.TestCase):
    """Each test runs in its own folder, the way a task's files are written."""

    def setUp(self):
        self._old = os.getcwd()
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        os.chdir(self._tmp.name)

    def tearDown(self):
        os.chdir(self._old)
        self._tmp.cleanup()


class Word(Work):
    def test_a_word_document_keeps_headings_bullets_tables_figures_and_sources(self):
        from docx import Document

        png = report.make_chart("bar", ["甲", "乙"], [3, 5], title="示例")
        msg = office.make_docx("周报 2026-11-12", [
            {"heading": "本周完成", "text": "完成文献整理。\n- 导入 RIS 文件\n- 合并重复条目", "table": [["事项", "状态"], ["导入", "完成"]]},
            {"heading": "图", "level": 2, "figure": png, "caption": "示例图"},
        ], filename="weekly", subtitle="2026-11-12 · 张三", summary="本周进展顺利。", sources=["PMID: 1 | 示例文献"])
        self.assertIn("weekly.docx", msg)
        doc = Document("weekly.docx")
        texts = [p.text for p in doc.paragraphs]
        self.assertIn("周报 2026-11-12", texts)
        self.assertTrue(any(p.style.name == "Heading 1" and p.text == "本周完成" for p in doc.paragraphs))
        self.assertTrue(any(p.style.name == "Heading 2" and p.text == "图" for p in doc.paragraphs))
        self.assertTrue(any(p.style.name == "List Bullet" and p.text == "导入 RIS 文件" for p in doc.paragraphs))
        self.assertEqual(len(doc.tables), 1)
        self.assertEqual([c.text for c in doc.tables[0].rows[1].cells], ["导入", "完成"])
        self.assertEqual(len(doc.inline_shapes), 1)
        self.assertIn("参考来源", texts)
        self.assertIn("PMID: 1 | 示例文献", " ".join(texts) + " " + " ".join(p.text for p in doc.paragraphs))
        footer_xml = doc.sections[0].footer._element.xml
        self.assertIn("PAGE", footer_xml)  # a page number field

    def test_the_read_back_shows_headings_and_tables_in_order(self):
        office.make_docx("纪要", [{"heading": "议题", "text": "讨论预算", "table": [["项目", "金额"], ["设备", "12"]]}], filename="m")
        out = office.read_office("m.docx")
        self.assertIn("# 议题", out)
        self.assertIn("项目 | 金额", out)
        self.assertIn("设备 | 12", out)
        self.assertLess(out.index("# 议题"), out.index("项目 | 金额"))

    def test_the_gov_style_sets_the_chinese_document_fonts_and_margins(self):
        from docx import Document
        from docx.oxml.ns import qn

        office.make_docx("关于开展培训的通知", [{"heading": "一、背景", "text": "为提高能力，现通知如下。"}], filename="gov", style="gov")
        doc = Document("gov.docx")
        normal = doc.styles["Normal"]
        self.assertEqual(normal.element.get_or_add_rPr().get_or_add_rFonts().get(qn("w:eastAsia")), "仿宋_GB2312")
        self.assertEqual(doc.styles["Heading 1"].element.get_or_add_rPr().get_or_add_rFonts().get(qn("w:eastAsia")), "黑体")
        self.assertAlmostEqual(doc.sections[0].top_margin.cm, 3.7, places=1)

    def test_an_existing_file_is_never_overwritten(self):
        office.make_docx("A", [], filename="same")
        msg = office.make_docx("B", [], filename="same")
        self.assertIn("same (2).docx", msg)
        self.assertTrue(Path("same.docx").exists() and Path("same (2).docx").exists())


class Pdf(Work):
    def test_a_pdf_has_the_chinese_text_and_page_numbers(self):
        try:
            import pymupdf
        except ImportError:
            self.skipTest("pymupdf (_extra DLL) cannot load in this environment")

        msg = office.make_pdf("项目进展", [{"heading": "结论", "text": "按计划推进。\n- 第一项\n- 第二项", "table": [["项目", "状态"], ["A", "完成"]]}],
                              filename="report", summary="总体正常。", sources=["https://example.org"])
        self.assertIn("report.pdf", msg)
        raw = Path("report.pdf").read_bytes()
        self.assertTrue(raw.startswith(b"%PDF"))
        pdf = pymupdf.open("report.pdf")
        text = "".join(page.get_text() for page in pdf)
        pdf.close()
        self.assertIn("按计划推进", text)
        self.assertIn("项目进展", text)
        self.assertIn("1", text)


class Excel(Work):
    def test_a_workbook_has_formulas_a_total_row_formats_and_a_chart(self):
        from openpyxl import load_workbook

        msg = office.make_xlsx([{
            "name": "预算", "header": ["项目", "金额", "占比"],
            "rows": [["设备", 1200.5, "=B2/B4"], ["耗材", 300, "=B3/B4"], ["差旅", 500, "=B4/B4"]],
            "formats": {"金额": "#,##0.00", "占比": "0.0%"}, "total": True,
            "chart": {"kind": "bar", "title": "金额", "category": "项目", "values": ["金额"], "anchor": "F2"},
        }], filename="budget")
        self.assertIn("budget.xlsx", msg)
        wb = load_workbook("budget.xlsx")
        ws = wb["预算"]
        self.assertEqual(ws["A1"].value, "项目")
        self.assertEqual(ws.freeze_panes, "A2")
        self.assertEqual(ws["B5"].value, "=SUM(B2:B4)")  # the total row is a formula
        self.assertEqual(ws["A5"].value, "合计")
        self.assertEqual(ws["B2"].number_format, "#,##0.00")
        import zipfile

        with zipfile.ZipFile("budget.xlsx") as z:  # openpyxl does not reload charts, so look in the file
            self.assertTrue(any(n.startswith("xl/charts/chart") for n in z.namelist()))

    def test_read_back_shows_the_formula_when_no_value_is_cached(self):
        office.make_xlsx([{"name": "t", "header": ["a", "b"], "rows": [[1, 2], [3, "=A2+B2"]]}], filename="f")
        out = office.read_office("f.xlsx")
        self.assertIn("## Sheet: t", out)
        self.assertIn("3 | =A2+B2", out)

    def test_cells_passed_under_another_name_make_no_empty_workbook(self):
        msg = office.make_xlsx([{"name": "s", "data": [["a"], [1]]}], filename="wrong")
        self.assertTrue(msg.startswith("Nothing was done"), msg)
        self.assertIn("'data'", msg)
        self.assertEqual(list(Path.cwd().glob("*.xlsx")), [])
        self.assertTrue(office.make_xlsx([{"name": "s"}], filename="blank").startswith("Nothing was done"))
        self.assertIn("blank_template.xlsx", office.make_xlsx([{"name": "s", "header": ["a"]}], filename="blank_template"))  # a header-only template is still made

    def test_a_sheet_name_with_forbidden_characters_is_fixed(self):
        from openpyxl import load_workbook

        office.make_xlsx([{"name": "a/b:c", "header": ["x"], "rows": [[1]]}, {"name": "a/b:c", "header": ["y"], "rows": [[2]]}], filename="names")
        wb = load_workbook("names.xlsx")
        self.assertEqual(wb.sheetnames, ["a b c", "a b c 2"])


class Templates(Work):
    def _template(self):
        from docx import Document

        doc = Document()
        p = doc.add_paragraph()
        p.add_run("尊敬的 {{")
        p.add_run("name}}：")
        doc.add_paragraph("日期 {{date}}，编号 {{missing}}")
        table = doc.add_table(rows=1, cols=1)
        table.cell(0, 0).text = "{{date}}"
        doc.save("letter.docx")

    def test_placeholders_are_filled_in_text_and_tables_and_the_template_stays_as_it_was(self):
        from docx import Document

        self._template()
        before = Path("letter.docx").read_bytes()
        msg = office.fill_docx("letter.docx", {"name": "李伟", "date": "2026-11-12"}, filename="letter_out")
        self.assertIn("letter_out.docx", msg)
        self.assertIn("{{missing}}", msg)  # reported, not silently dropped
        self.assertEqual(Path("letter.docx").read_bytes(), before)
        doc = Document("letter_out.docx")
        self.assertEqual(doc.paragraphs[0].text, "尊敬的 李伟：")
        self.assertEqual(doc.paragraphs[1].text, "日期 2026-11-12，编号 {{missing}}")
        self.assertEqual(doc.tables[0].cell(0, 0).text, "2026-11-12")

    def test_a_missing_template_is_reported(self):
        self.assertIn("not found", office.fill_docx("nope.docx", {}))


class Calendar(Work):
    def test_an_ics_file_has_timed_and_all_day_events_with_a_reminder(self):
        msg = office.make_ics([
            {"summary": "项目例会, 第一季", "start": "2026-11-15 09:30", "end": "2026-11-15 10:30", "location": "303 室", "alarm_minutes": 15},
            {"summary": "提交报告", "start": "2026-12-01"},
        ], filename="plan")
        self.assertIn("2 event(s)", msg)
        raw = Path("plan.ics").read_bytes().decode("utf-8")
        self.assertNotIn("\r\r", raw)
        text = raw
        self.assertIn("BEGIN:VCALENDAR", text)
        self.assertIn("DTSTART:20261115T093000", text)
        self.assertIn("DTSTART;VALUE=DATE:20261201", text)
        self.assertIn("SUMMARY:项目例会\\, 第一季", text)  # the comma is escaped
        self.assertIn("TRIGGER:-PT15M", text)
        self.assertEqual(text.count("BEGIN:VEVENT"), 2)
        self.assertEqual(text.count("BEGIN:VALARM"), 1)  # the all-day event has no reminder
        for line in text.split("\r\n"):
            self.assertLessEqual(len(line.encode("utf-8")), 75, line)

    def test_a_bad_date_is_refused_with_the_expected_format(self):
        with self.assertRaises(ValueError):
            office.make_ics([{"summary": "x", "start": "15/11/2026"}])


class Reading(Work):
    def test_a_long_file_comes_back_in_parts(self):
        Path("notes.md").write_text("一二三四五六七八九十" * 10, encoding="utf-8")
        first = office.read_office("notes.md", max_chars=30)
        self.assertIn("start=30", first)
        second = office.read_office("notes.md", start=30, max_chars=300)
        self.assertNotIn("start=", second)

    def test_a_csv_and_a_pptx_are_read(self):
        from pptx import Presentation

        Path("t.csv").write_text("基因,表达\nTP53,8.1\n", encoding="utf-8")
        self.assertIn("TP53 | 8.1", office.read_office("t.csv"))
        report.make_deck("标题页", [{"heading": "第一页", "bullets": ["要点甲"], "notes": "讲稿乙"}], filename="d")
        out = office.read_office("d.pptx")
        self.assertIn("## Slide 2", out)
        self.assertIn("要点甲", out)
        self.assertIn("Notes: 讲稿乙", out)
        self.assertIsNotNone(Presentation("d.pptx"))

    def test_an_unsupported_or_missing_file_gets_a_clear_message(self):
        Path("old.doc").write_bytes(b"x")
        self.assertIn("save them as .docx", office.read_office("old.doc"))
        self.assertIn("not found", office.read_office("absent.docx"))


class Registration(unittest.TestCase):
    def test_the_office_tools_are_in_the_registry_and_the_catalog(self):
        from biomni_ui.tools import biomni_tools
        from biomni_ui.agent import fast_tools
        from biomni_ui.store import files

        names = {s["name"] for s in fast_tools.SCHEMAS}
        for name in ("make_docx", "make_pdf", "make_xlsx", "read_office", "fill_docx", "make_ics"):
            self.assertIn(name, names)
            self.assertTrue(callable(getattr(office, name)))
        self.assertIn("make_docx", {t["name"] for t in biomni_tools.catalog()})
        self.assertIn(".ics", files.ALLOWED_EXT)


if __name__ == "__main__":
    unittest.main()
