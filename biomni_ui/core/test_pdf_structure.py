import io
import tempfile
import unittest
from pathlib import Path

from biomni_ui.core import pdf_structure

try:
    import pymupdf  # noqa: F401
    _HAS_PYMUPDF = True
except ImportError:
    _HAS_PYMUPDF = False

TABLE = [["Group", "N", "Median OS (months)"], ["Treated", "120", "25.1"], ["Control", "118", "16.3"]]
FILLER = ("Patients were followed from the date of diagnosis until death or the last contact. Hazard ratios were estimated with a Cox model "
          "adjusted for age, stage and treatment centre. ")


def make_paper(path: Path, with_caption: bool = True, two_columns: bool = True) -> Path:
    """A two-column paper with a known answer: title, abstract across the page, left column (introduction, Table 1), right column (methods, Figure 1)."""
    from PIL import Image as PILImage, ImageDraw
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import BaseDocTemplate, Frame, FrameBreak, Image, PageTemplate, Paragraph, Spacer, Table, TableStyle

    body = ParagraphStyle("body", fontName="Helvetica", fontSize=9.5, leading=12)
    head = ParagraphStyle("head", fontName="Helvetica-Bold", fontSize=12, leading=15, spaceBefore=8, spaceAfter=3)
    title = ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=18, leading=22)
    cap = ParagraphStyle("cap", fontName="Helvetica", fontSize=8.5, leading=10.5, spaceBefore=3, spaceAfter=6)

    png = io.BytesIO()
    pic = PILImage.new("RGB", (400, 300), "white")
    ImageDraw.Draw(pic).line([(10, 290), (390, 20)], fill="black", width=4)
    pic.save(png, "PNG")
    png.seek(0)

    table = Table(TABLE, colWidths=[80, 40, 90])
    table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.6, colors.black), ("FONTSIZE", (0, 0), (-1, -1), 9), ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey)]))

    top = [Paragraph("Adjusted survival analysis of a retrospective cohort", title), Spacer(1, 8), Paragraph("Abstract", head),
           Paragraph("This study compares overall survival between treated and control patients. " * 3, body), FrameBreak()]
    left = [Paragraph("1. Introduction", head), Paragraph("LEFTCOL-ALPHA " + FILLER * 3, body)]
    if with_caption:
        left.append(Paragraph("Table 1. Survival by treatment group.", cap))
    left += [table, Spacer(1, 8), Paragraph("LEFTCOL-OMEGA " + FILLER * 2, body), FrameBreak()]
    right = [Paragraph("2. Methods", head), Paragraph("RIGHTCOL-ALPHA " + FILLER * 3, body), Image(png, width=200, height=150),
             Paragraph("Figure 1. Kaplan-Meier curves by group.", cap), Paragraph("RIGHTCOL-OMEGA " + FILLER * 2, body)]

    doc = BaseDocTemplate(str(path), pagesize=(595, 842))
    if two_columns:
        frames = [Frame(40, 640, 515, 160, id="top"), Frame(40, 50, 250, 580, id="left"), Frame(305, 50, 250, 580, id="right")]
        flow = top + left + right
    else:
        frames = [Frame(40, 40, 515, 760, id="one")]
        flow = [f for f in top + left + right if not isinstance(f, type(FrameBreak()))]
    doc.addPageTemplates([PageTemplate(id="p", frames=frames)])
    doc.build(flow)
    return path


@unittest.skipUnless(_HAS_PYMUPDF, "pymupdf (_extra DLL) cannot load in this environment")
class OnATwoColumnPaper(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.path = make_paper(Path(cls._tmp.name) / "paper.pdf")
        cls.result = pdf_structure.extract(str(cls.path))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_title_is_the_biggest_text_of_the_first_page(self):
        self.assertEqual(self.result["title"], "Adjusted survival analysis of a retrospective cohort")

    def test_the_headings_are_found_in_order(self):
        titles = [s["title"] for s in self.result["sections"]]
        self.assertEqual([t for t in titles if t != self.result["title"]], ["Abstract", "1. Introduction", "2. Methods"])

    def test_the_left_column_is_read_before_the_right_one(self):
        text = self.result["text"]
        self.assertLess(text.index("LEFTCOL-ALPHA"), text.index("LEFTCOL-OMEGA"))
        self.assertLess(text.index("LEFTCOL-OMEGA"), text.index("RIGHTCOL-ALPHA"))
        self.assertLess(text.index("RIGHTCOL-ALPHA"), text.index("RIGHTCOL-OMEGA"))

    def test_the_abstract_comes_before_both_columns(self):
        text = self.result["text"]
        self.assertLess(text.index("Abstract"), text.index("LEFTCOL-ALPHA"))

    def test_the_table_is_found_with_every_cell_and_its_caption(self):
        self.assertEqual(len(self.result["tables"]), 1)
        t = self.result["tables"][0]
        self.assertEqual(t["rows"], TABLE)
        self.assertEqual((t["label"], t["caption"]), ("Table 1", "Survival by treatment group."))
        self.assertEqual((t["n_rows"], t["n_cols"]), (3, 3))

    def test_the_table_is_written_once_as_markdown_where_its_caption_stands(self):
        text = self.result["text"]
        self.assertEqual(text.count("Median OS"), 1)  # not repeated as loose body text
        self.assertIn("| Group | N | Median OS (months) |", text)
        self.assertIn("| Treated | 120 | 25.1 |", text)
        self.assertLess(text.index("LEFTCOL-ALPHA"), text.index("**Table 1.**"))
        self.assertLess(text.index("**Table 1.**"), text.index("LEFTCOL-OMEGA"))

    def test_the_figure_caption_is_found_with_its_picture(self):
        self.assertEqual(len(self.result["figures"]), 1)
        f = self.result["figures"][0]
        self.assertEqual((f["label"], f["caption"]), ("Figure 1", "Kaplan-Meier curves by group."))
        self.assertIsNotNone(f["bbox"])
        self.assertGreater(f["bbox"][0], 290)  # the picture is in the right column

    def test_no_warning_for_a_clean_paper(self):
        self.assertEqual(self.result["warnings"], [])


@unittest.skipUnless(_HAS_PYMUPDF, "pymupdf (_extra DLL) cannot load in this environment")
class OtherLayouts(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_a_table_without_a_caption_is_kept_and_warned_about(self):
        result = pdf_structure.extract(str(make_paper(self.dir / "p.pdf", with_caption=False)))
        self.assertEqual(len(result["tables"]), 1)
        self.assertEqual(result["tables"][0]["label"], "")
        self.assertTrue(any("no 'Table N' caption" in w for w in result["warnings"]))
        self.assertIn("Table (no caption found)", result["text"])

    def test_a_single_column_page_keeps_the_order_top_to_bottom(self):
        result = pdf_structure.extract(str(make_paper(self.dir / "p.pdf", two_columns=False)))
        text = result["text"]
        self.assertLess(text.index("LEFTCOL-ALPHA"), text.index("RIGHTCOL-ALPHA"))
        self.assertEqual(result["tables"][0]["rows"], TABLE)

    def test_a_scan_with_no_text_says_it_needs_ocr(self):
        import pymupdf

        doc = pymupdf.open()
        page = doc.new_page()
        pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 200, 200), False)
        pix.clear_with(255)
        page.insert_image(page.rect, pixmap=pix)
        path = self.dir / "scan.pdf"
        doc.save(str(path))
        doc.close()
        result = pdf_structure.extract(str(path))
        self.assertEqual((result["text"], result["tables"], result["sections"]), ("", [], []))
        self.assertIn("no text layer", result["warnings"][0])

    def test_a_ruled_box_with_one_row_is_not_a_table(self):
        import pymupdf

        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_text((72, 100), "Body text of a short note that has a boxed remark.", fontsize=11)
        page.draw_rect(pymupdf.Rect(70, 120, 400, 160))
        page.insert_text((80, 145), "Remark inside a box", fontsize=11)
        path = self.dir / "box.pdf"
        doc.save(str(path))
        doc.close()
        self.assertEqual(pdf_structure.extract(str(path))["tables"], [])


@unittest.skipUnless(_HAS_PYMUPDF, "pymupdf (_extra DLL) cannot load in this environment")
class Scoring(unittest.TestCase):
    """The evaluation script scores a paper against a hand-written answer, using the acceptance lines."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.dir = Path(cls._tmp.name)
        make_paper(cls.dir / "paper.pdf")

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    ANSWER = {"tables": [{"label": "Table 1", "cells": ["Group", "Treated", "120", "25.1", "16.3"]}], "figures": ["Figure 1"],
              "sections": ["Abstract", "Introduction", "Methods"], "order": ["LEFTCOL-OMEGA", "RIGHTCOL-ALPHA"]}

    def test_a_correct_extraction_passes_every_line(self):
        from biomni_ui.core import pdf_structure_eval as ev

        row = ev.score_paper(pdf_structure.extract(str(self.dir / "paper.pdf")), self.ANSWER)
        self.assertEqual((row["tables_found"], row["cells_right"], row["captions_right"], row["sections_found"], row["order_ok"]), (1, 5, 2, 3, True))
        summary = ev.total({"paper.pdf": row})
        self.assertTrue(summary["all_pass"], summary)

    def test_a_wrong_answer_fails_the_lines_it_should(self):
        from biomni_ui.core import pdf_structure_eval as ev

        wrong = {**self.ANSWER, "tables": [{"label": "Table 1", "cells": ["not there"] * 5}, {"label": "Table 2", "cells": ["x"]}],
                 "order": ["RIGHTCOL-ALPHA", "LEFTCOL-OMEGA"]}
        summary = ev.total({"paper.pdf": ev.score_paper(pdf_structure.extract(str(self.dir / "paper.pdf")), wrong)})
        self.assertFalse(summary["pass"]["table_recall"])  # one of two expected tables found
        self.assertFalse(summary["pass"]["cell_accuracy"])
        self.assertFalse(summary["pass"]["reading_order"])
        self.assertFalse(summary["all_pass"])

    def test_the_command_line_runs_and_reports(self):
        import json
        from biomni_ui.core import pdf_structure_eval as ev

        answers = self.dir / "answers.json"
        answers.write_text(json.dumps({"paper.pdf": self.ANSWER}), encoding="utf-8")
        self.assertEqual(ev.main([str(self.dir), str(answers)]), 0)
        self.assertEqual(ev.main([]), 2)


class Pieces(unittest.TestCase):
    def test_a_word_split_at_the_end_of_a_line_is_joined(self):
        self.assertEqual(pdf_structure._join_lines(["The treat-", "ment arm", "was larger."]), "The treatment arm was larger.")

    def test_a_hyphen_before_a_capital_is_kept(self):
        self.assertEqual(pdf_structure._join_lines(["a Kaplan-", "Meier curve"]), "a Kaplan- Meier curve")

    def test_caption_patterns(self):
        for text, label in (("Table 2. Results", "2"), ("TABLE II: Results", "II"), ("Table S1. Extra", "S1"), ("表 3 结果", "3")):
            self.assertEqual(pdf_structure._TABLE_CAP.match(text).group("num"), label, text)
        for text, label in (("Figure 4. Curves", "4"), ("Fig. 5 Curves", "5"), ("图 6 曲线", "6")):
            self.assertEqual(pdf_structure._FIGURE_CAP.match(text).group("num"), label, text)
        self.assertIsNone(pdf_structure._TABLE_CAP.match("Tables are useful"))

    def test_markdown_table_escapes_pipes_and_pads_short_rows(self):
        md = pdf_structure._markdown_table([["a|b", "c"], ["d"]])
        self.assertEqual(md, "| a\\|b | c |\n|---|---|\n| d |  |")


if __name__ == "__main__":
    unittest.main()
