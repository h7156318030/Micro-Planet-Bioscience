import tempfile
import unittest
import zipfile
from pathlib import Path

from biomni_ui.store import delivery

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def make_docx(path: Path, paragraphs: list[tuple[str | None, str]]) -> Path:
    """paragraphs: (style, text). A style of None means a plain body paragraph."""
    body = []
    for style, text in paragraphs:
        ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
        body.append(f"<w:p>{ppr}<w:r><w:t xml:space=\"preserve\">{text}</w:t></w:r></w:p>")
    xml = f'<?xml version="1.0" encoding="UTF-8"?><w:document {W}><w:body>{"".join(body)}</w:body></w:document>'
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", xml)
    return path


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 20


class Docx(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_headings_only_is_reported_as_empty(self):
        # The defect from the v4 comparison: five headings, no body text.
        p = make_docx(self.dir / "report.docx", [("Heading1", "回顾性队列生存分析结果"), ("Heading2", "结果"), ("Heading2", "图表与解释")])
        problem = delivery.check_file(p)
        self.assertIsNotNone(problem)
        self.assertIn("only headings", problem["problem"])

    def test_a_real_body_passes(self):
        text = "治疗组的校正风险比为0.71，95%置信区间0.47至1.06，差异未达到统计学显著性水平。" * 2
        p = make_docx(self.dir / "report.docx", [("Heading1", "结果"), (None, text)])
        self.assertIsNone(delivery.check_file(p))

    def test_text_in_a_title_does_not_count_as_body(self):
        p = make_docx(self.dir / "t.docx", [("Title", "一个很长的标题" * 20)])
        self.assertIsNotNone(delivery.check_file(p))

    def test_a_damaged_docx_is_reported(self):
        p = self.dir / "bad.docx"
        p.write_bytes(b"not a zip file")
        problem = delivery.check_file(p)
        self.assertIn("cannot be opened", problem["problem"])


class OtherKinds(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_a_missing_file_is_reported(self):
        self.assertIn("missing", delivery.check_file(self.dir / "nope.png")["problem"])

    def test_an_empty_file_is_reported(self):
        p = self.dir / "empty.csv"
        p.write_bytes(b"")
        self.assertIn("0 bytes", delivery.check_file(p)["problem"])

    def test_a_png_without_the_signature_is_reported(self):
        p = self.dir / "fake.png"
        p.write_bytes(b"<html>not an image</html>")
        self.assertIn("not a valid PNG", delivery.check_file(p)["problem"])

    def test_a_real_png_passes(self):
        p = self.dir / "km.png"
        p.write_bytes(PNG)
        self.assertIsNone(delivery.check_file(p))

    def test_a_csv_with_only_a_header_is_reported(self):
        p = self.dir / "summary.csv"
        p.write_text("batch,marker,mean\n", encoding="utf-8")
        self.assertIn("no data rows", delivery.check_file(p)["problem"])

    def test_a_csv_with_rows_passes_and_a_bom_is_fine(self):
        p = self.dir / "merged.csv"
        p.write_text("﻿sample_id,value\nS001,1.2\n", encoding="utf-8")
        self.assertIsNone(delivery.check_file(p))

    def test_other_file_types_are_not_judged(self):
        p = self.dir / "notes.txt"
        p.write_text("", encoding="utf-8")
        self.assertIsNone(delivery.check_file(p))

    def test_check_all_lists_only_the_problems(self):
        good = self.dir / "ok.png"
        good.write_bytes(PNG)
        bad = self.dir / "bad.csv"
        bad.write_text("a,b\n", encoding="utf-8")
        problems = delivery.check_all([good, bad])
        self.assertEqual([p["file"] for p in problems], ["bad.csv"])


def make_xlsx(path: Path, sheet_xml_body: str) -> Path:
    xml = ('<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
           f"<sheetData>{sheet_xml_body}</sheetData></worksheet>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", "<workbook/>")
        z.writestr("xl/worksheets/sheet1.xml", xml)
    return path


def make_pptx(path: Path, slide_texts: list[str]) -> Path:
    with zipfile.ZipFile(path, "w") as z:
        for i, text in enumerate(slide_texts, 1):
            z.writestr(f"ppt/slides/slide{i}.xml",
                       '<?xml version="1.0" encoding="UTF-8"?><p:sld xmlns:p="x" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                       f"<a:t>{text}</a:t></p:sld>")
    return path


def make_docx_with_table(path: Path, body: str, cells: list[list[str]]) -> Path:
    rows = "".join("<w:tr>" + "".join(f"<w:tc><w:p><w:r><w:t>{c}</w:t></w:r></w:p></w:tc>" for c in row) + "</w:tr>" for row in cells)
    xml = (f'<?xml version="1.0" encoding="UTF-8"?><w:document {W}><w:body><w:p><w:r><w:t>{body}</w:t></w:r></w:p>'
           f"<w:tbl>{rows}</w:tbl></w:body></w:document>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", xml)
    return path


BODY = "治疗组的校正风险比为0.71，95%置信区间0.47至1.06，差异未达到统计学显著性水平。" * 2


class TablesAndClaims(unittest.TestCase):
    """P0-1, the rest: a table with no text is empty, and a file much shorter than the answer says is reported."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_a_table_with_no_text_in_any_cell_is_reported(self):
        p = make_docx_with_table(self.dir / "r.docx", BODY, [["", ""], ["", ""]])
        self.assertIn("no text in any cell", delivery.check_file(p)["problem"])

    def test_a_filled_table_passes(self):
        p = make_docx_with_table(self.dir / "r.docx", BODY, [["组", "HR"], ["治疗", "0.71"]])
        self.assertIsNone(delivery.check_file(p))

    def test_a_table_with_only_one_cell_filled_is_not_empty(self):
        p = make_docx_with_table(self.dir / "r.docx", BODY, [["组", ""], ["", ""]])
        self.assertIsNone(delivery.check_file(p))

    def test_the_answer_says_one_page_but_the_file_is_a_few_lines(self):
        p = make_docx(self.dir / "survival_results.docx", [(None, BODY)])  # about 70 characters
        found = delivery.claim_problems("已生成约 1 页中文结果报告 survival_results.docx。", [p])
        self.assertEqual(len(found), 1)
        self.assertIn("1 pages", found[0]["problem"])
        self.assertEqual(found[0]["file"], "survival_results.docx")

    def test_a_file_near_the_size_said_passes(self):
        p = make_docx(self.dir / "r.docx", [(None, "治疗组的校正风险比为0.71。" * 80)])  # about 1000 characters: two thirds of a page
        self.assertEqual(delivery.claim_problems("The report is about 1 page long.", [p]), [])

    def test_words_and_chinese_characters_are_compared_too(self):
        english = make_docx(self.dir / "e.docx", [(None, "The treated group had a lower hazard of death after adjustment. " * 8)])  # about 100 words
        self.assertEqual(len(delivery.claim_problems("The report has 2,000 words.", [english])), 1)
        chinese = make_docx(self.dir / "c.docx", [(None, BODY)])
        self.assertEqual(len(delivery.claim_problems("报告共 800 字。", [chinese])), 1)

    def test_a_file_longer_than_said_is_not_a_problem(self):
        p = make_docx(self.dir / "r.docx", [(None, BODY * 30)])
        self.assertEqual(delivery.claim_problems("A short report of 1 page.", [p]), [])

    def test_with_two_word_files_a_claim_counts_only_for_the_file_it_names(self):
        short = make_docx(self.dir / "summary.docx", [(None, BODY)])
        long = make_docx(self.dir / "full_report.docx", [(None, BODY * 60)])
        found = delivery.claim_problems("full_report.docx is about 3 pages. summary.docx is a short note.", [short, long])
        self.assertEqual(found, [])  # the 3-page claim names the long file, which is long enough
        found = delivery.claim_problems("summary.docx is about 3 pages.", [short, long])
        self.assertEqual([f["file"] for f in found], ["summary.docx"])

    def test_with_two_word_files_an_unnamed_claim_is_not_guessed(self):
        a = make_docx(self.dir / "a.docx", [(None, BODY)])
        b = make_docx(self.dir / "b.docx", [(None, BODY)])
        self.assertEqual(delivery.claim_problems("The report is about 5 pages.", [a, b]), [])

    def test_a_number_that_is_not_about_the_document_is_ignored(self):
        p = make_docx(self.dir / "r.docx", [(None, BODY)])
        self.assertEqual(delivery.claim_problems("The cohort has 2,000 words of metadata? No: 120 patients in 3 pages of the registry.", [p]), [])

    def test_no_claim_means_no_problem(self):
        p = make_docx(self.dir / "r.docx", [(None, BODY)])
        self.assertEqual(delivery.claim_problems("The report is ready.", [p]), [])


class MoreKinds(unittest.TestCase):
    """P0-1: the check reaches workbooks, slide decks, PDFs and plain-text files, not only Word, PNG and CSV."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_a_workbook_with_headers_only_is_reported(self):
        p = make_xlsx(self.dir / "results.xlsx", '<row r="1"><c r="A1" t="inlineStr"><is><t>gene</t></is></c></row>')
        problem = delivery.check_file(p)
        self.assertIsNotNone(problem)
        self.assertIn("no data rows", problem["problem"])

    def test_a_workbook_with_values_passes(self):
        body = ('<row r="1"><c r="A1"><v>0</v></c><c r="B1"><v>1</v></c></row>'
                '<row r="2"><c r="A2"><v>2.5</v></c><c r="B2"><v>3</v></c></row>')
        p = make_xlsx(self.dir / "results.xlsx", body)
        self.assertIsNone(delivery.check_file(p))

    def test_a_slide_deck_with_no_text_is_reported(self):
        p = make_pptx(self.dir / "deck.pptx", ["", ""])
        problem = delivery.check_file(p)
        self.assertIsNotNone(problem)
        self.assertIn("no text", problem["problem"])

    def test_a_slide_deck_with_text_passes(self):
        p = make_pptx(self.dir / "deck.pptx", ["Survival analysis of the treated cohort, hazard ratio 0.71"])
        self.assertIsNone(delivery.check_file(p))

    def test_a_pdf_without_the_header_is_reported(self):
        p = self.dir / "paper.pdf"
        p.write_bytes(b"<html>not a pdf</html>")
        self.assertIn("not a valid PDF", delivery.check_file(p)["problem"])

    def test_a_pdf_with_header_and_end_marker_passes(self):
        p = self.dir / "paper.pdf"
        p.write_bytes(b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF\n")
        self.assertIsNone(delivery.check_file(p))

    def test_a_failed_download_is_removed_not_sent_back_as_unfinished(self):
        bad = self.dir / "potency.pdf"
        bad.write_bytes(b"Not found\n")
        page = self.dir / "cart.pdf"
        page.write_bytes(b"<html><body>404 Not Found</body></html>")
        real = self.dir / "guide.pdf"
        real.write_bytes(b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF\n")
        docx = self.dir / "report.docx"
        docx.write_bytes(b"PK" + bytes([3, 4]) + bytes(20))
        self.assertTrue(delivery.is_failed_download(bad))
        gone = delivery.discard_failed_downloads([bad, page, real, docx])
        self.assertEqual({g.name for g in gone}, {"potency.pdf", "cart.pdf"})
        self.assertFalse(bad.exists() or page.exists())
        self.assertTrue(real.exists() and docx.exists())  # a real file, or a damaged real one, is left to the other checks

    def test_a_large_text_file_with_a_pdf_name_is_not_taken_for_a_failed_download(self):
        big = self.dir / "notes.pdf"
        big.write_bytes(b"x" * 5000)
        self.assertFalse(delivery.is_failed_download(big))
        self.assertFalse(delivery.is_failed_download(self.dir / "missing.pdf"))

    def test_an_empty_markdown_file_is_reported(self):
        p = self.dir / "summary.md"
        p.write_text("   \n", encoding="utf-8")
        self.assertIn("empty", delivery.check_file(p)["problem"])

    def test_a_markdown_file_with_text_passes(self):
        p = self.dir / "summary.md"
        p.write_text("# Summary\n\nThe treated group had fewer events.\n", encoding="utf-8")
        self.assertIsNone(delivery.check_file(p))


if __name__ == "__main__":
    unittest.main()
