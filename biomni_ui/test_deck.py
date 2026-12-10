import os
import tempfile
import unittest

from biomni_ui import report
from biomni_ui.tools import biomni_tools
from biomni_ui.store import files


class Deck(unittest.TestCase):
    def test_a_deck_is_written_with_a_cover_and_the_given_slides(self):
        from pptx import Presentation

        old = os.getcwd()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            os.chdir(d)
            try:
                png = report.make_chart("bar", ["甲", "乙"], [3, 5], title="示例")
                msg = report.make_deck("药物概览", [
                    {"heading": "已上市", "bullets": ["甲", "乙"], "table": [["药物", "类型"], ["甲", "单抗"]], "source": "https://example.org/a", "notes": "讲稿"},
                    {"heading": "图", "figure": png, "bullets": ["要点"]},
                ], filename="t", subtitle="日期")
                self.assertIn("3 slides", msg)
                prs = Presentation("t.pptx")
                self.assertEqual(len(prs.slides), 3)
                self.assertEqual(prs.slides[1].notes_slide.notes_text_frame.text, "讲稿")
            finally:
                os.chdir(old)

    def test_the_deck_tool_is_in_the_index_and_the_file_type_is_served(self):
        self.assertIn("make_deck", {t["name"] for t in biomni_tools.catalog()})
        self.assertIn(".pptx", files.ALLOWED_EXT)


if __name__ == "__main__":
    unittest.main()


class FigurePages(unittest.TestCase):
    """Layout "figure": the picture is the main content and stays inside the page; WebP pictures are accepted."""

    def _png(self, d, size=(1600, 1641), name="fig.png"):
        from PIL import Image

        path = os.path.join(d, name)
        Image.new("RGB", size, (30, 120, 90)).save(path)
        return path

    def _pictures(self, slide):
        from pptx.enum.shapes import MSO_SHAPE_TYPE

        return [s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE]

    def test_tall_figure_stays_inside_the_page_with_caption_and_bullets(self):
        from pptx import Presentation
        from pptx.util import Inches

        old = os.getcwd()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            os.chdir(d)
            try:
                tall = self._png(d, size=(800, 2400))
                report.make_deck("论文", [
                    {"heading": "关键图", "figure": tall, "layout": "figure", "caption": "Fig. 2 说明文字 " * 8,
                     "bullets": ["看什么", "说明什么", "证据强度"], "source": "PMC1"},
                ], filename="fig")
                prs = Presentation("fig.pptx")
                pics = self._pictures(prs.slides[1])
                self.assertEqual(len(pics), 1)
                p = pics[0]
                self.assertLessEqual(p.top + p.height, Inches(6.8))
                self.assertLessEqual(p.left + p.width, Inches(12.8))
                self.assertGreaterEqual(p.left, Inches(0.5))
            finally:
                os.chdir(old)

    def test_wide_figure_fills_the_width(self):
        from pptx import Presentation
        from pptx.util import Inches

        old = os.getcwd()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            os.chdir(d)
            try:
                wide = self._png(d, size=(1600, 600), name="wide.png")
                report.make_deck("论文", [{"heading": "图", "figure": wide, "layout": "figure"}], filename="wide")
                p = self._pictures(Presentation("wide.pptx").slides[1])[0]
                self.assertAlmostEqual(p.width / Inches(1), 12.1, places=1)
                self.assertLessEqual(p.top + p.height, Inches(6.8))
            finally:
                os.chdir(old)

    def test_webp_is_accepted_and_embedded_as_png(self):
        from PIL import Image
        from pptx import Presentation

        old = os.getcwd()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            os.chdir(d)
            try:
                webp = os.path.join(d, "gr1.webp")
                Image.new("RGB", (300, 200), (10, 10, 10)).save(webp, format="WEBP")
                report.make_deck("论文", [{"heading": "图", "figure": webp, "layout": "figure"}], filename="webp")
                self.assertEqual(len(self._pictures(Presentation("webp.pptx").slides[1])), 1)
            finally:
                os.chdir(old)

    def test_pages_without_the_figure_layout_keep_the_old_box(self):
        from pptx import Presentation
        from pptx.util import Inches

        old = os.getcwd()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            os.chdir(d)
            try:
                png = self._png(d, size=(1000, 1000), name="sq.png")
                report.make_deck("论文", [{"heading": "旧版式", "figure": png, "bullets": ["甲"]}], filename="old")
                p = self._pictures(Presentation("old.pptx").slides[1])[0]
                self.assertLessEqual(p.height, Inches(5.2) + 1)
                self.assertLessEqual(p.width, Inches(5.7) + 1)
            finally:
                os.chdir(old)
