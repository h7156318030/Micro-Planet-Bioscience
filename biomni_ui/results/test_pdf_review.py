"""Reading and annotating PDFs in the page."""

import tempfile
import unittest
from pathlib import Path

try:
    import pymupdf
    from biomni_ui.results import pdf_review as pr
except ImportError:
    pymupdf = None
    pr = None


@unittest.skipUnless(pymupdf is not None and pr is not None, "pymupdf (_extra DLL) cannot load in this environment")
class Review(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "paper.pdf"
        self.original = Path(tmp.name) / "keep" / "paper.pdf"
        doc = pymupdf.open()
        page = doc.new_page(width=400, height=600)
        page.insert_text((50, 80), "The overall response rate was thirty percent")
        page.insert_text((50, 110), "in the second cohort of patients")
        rotated = doc.new_page(width=400, height=600)
        rotated.insert_text((50, 80), "rotated words here")
        rotated.set_rotation(90)
        doc.save(self.path)
        doc.close()

    def do(self, op="add", **kw):
        return pr.change(self.path, op, original=self.original, author="李四", **kw)

    def test_pages_words_and_a_picture(self):
        info = pr.read(self.path)
        self.assertEqual((info["pages"], info["annotations"]), ([[400, 600], [600, 400]], []))
        words = pr.words(self.path, 0)
        self.assertEqual([w[4] for w in words][:4], ["The", "overall", "response", "rate"])
        self.assertEqual((words[0][5], words[-1][5]), (0, 1))
        self.assertTrue(pr.picture(self.path, 0, 1.0).startswith(b"\x89PNG"))
        for w in pr.words(self.path, 1):  # where the rotated page shows them
            self.assertTrue(0 <= w[0] < w[2] <= 600 and 0 <= w[1] < w[3] <= 400, w)

    def test_a_highlight_over_two_lines_keeps_its_words_comment_and_author(self):
        before = self.path.read_bytes()
        words = [w[4] for w in pr.words(self.path, 0)]
        info = self.do(page=0, first=words.index("rate"), last=words.index("second"), text="核对分母")
        (a,) = info["annotations"]
        self.assertEqual((a["type"], a["author"], a["text"]), ("Highlight", "李四", "核对分母"))
        for word in ("rate", "thirty", "percent", "second"):
            self.assertIn(word, a["quote"])
        self.assertNotIn("overall", a["quote"])
        self.assertEqual(self.original.read_bytes(), before)
        info = self.do(page=0, first=0, last=1, kind="strikeout")
        self.assertEqual(sorted(x["type"] for x in info["annotations"]), ["Highlight", "StrikeOut"])
        self.assertEqual(self.original.read_bytes(), before)  # the first copy stays

    def test_a_note_on_a_rotated_page_lands_where_it_was_clicked_and_can_be_deleted(self):
        info = self.do(page=1, kind="note", text="图注缺单位", point=[100, 200])
        (a,) = info["annotations"]
        self.assertEqual(a["type"], "Text")
        self.assertLess(abs(a["rect"][0] - 100), 25)
        self.assertLess(abs(a["rect"][1] - 200), 25)
        info = self.do("delete", page=1, xref=a["xref"])
        self.assertEqual(info["annotations"], [])

    def test_stale_pages_missing_words_and_other_files_are_refused(self):
        with self.assertRaises(pr.Changed):
            self.do(version="1", page=0, first=0, last=1)
        with self.assertRaises(pr.Changed):
            self.do(page=0, first=3, last=99)
        with self.assertRaises(pr.ReviewError):
            self.do(page=7, first=0, last=1)
        with self.assertRaises(pr.ReviewError):
            self.do(page=0, kind="note", text=" ", point=[1, 1])
        with self.assertRaises(pr.ReviewError):
            pr.change(self.path, "add", original=self.path, page=0, first=0, last=0)
        bad = self.path.with_name("x.pdf")
        bad.write_bytes(b"<html>not found</html>")
        with self.assertRaises(pr.ReviewError):
            pr.read(bad)


if __name__ == "__main__":
    unittest.main()
