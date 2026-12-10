"""Reading and reviewing Word files in the page."""

import tempfile
import unittest
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn

from biomni_ui.results import docx_review as dr


def texts(doc_view, kind=None):
    """Each paragraph's text as the page shows it: all, or without one kind of change."""
    out = []
    for block in doc_view["blocks"]:
        if block["type"] == "p":
            out.append("".join(r.get("t", "") for r in block["runs"] if kind is None or r.get("change") != kind))
    return out


class Review(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "报告.docx"
        d = Document()
        d.add_heading("临床数据复核", level=1)
        p = d.add_paragraph()
        p.add_run("总缓解率为 ")
        p.add_run("30.4%").bold = True
        p.add_run("，中位随访 9 个月。")
        p2 = d.add_paragraph("第二段 H")
        p2.add_run("2").font.subscript = True
        p2.add_run("O 与 30.4% 再次出现。")
        table = d.add_table(rows=1, cols=2)
        table.cell(0, 0).text = "药物"
        table.cell(0, 1).text = "ORR"
        d.save(self.path)

    def view(self):
        return dr.read(self.path)

    def do(self, op, **kw):
        return dr.change(self.path, op, author="张三", **kw)

    def test_the_document_is_read_with_headings_looks_and_tables(self):
        v = self.view()
        self.assertEqual(texts(v)[:3], ["临床数据复核", "总缓解率为 30.4%，中位随访 9 个月。", "第二段 H2O 与 30.4% 再次出现。"])
        self.assertEqual(v["blocks"][0]["heading"], 1)
        self.assertTrue(any(r.get("b") and r["t"] == "30.4%" for r in v["blocks"][1]["runs"]))
        self.assertTrue(any(r.get("v") == "sub" for r in v["blocks"][2]["runs"]))
        table = next(b for b in v["blocks"] if b["type"] == "table")
        self.assertEqual([c["blocks"][0]["runs"][0]["t"] for c in table["rows"][0]], ["药物", "ORR"])

    def test_a_comment_covers_exactly_the_selected_words_and_the_original_is_kept(self):
        before = self.path.read_bytes()
        v = self.do("comment", para=1, start=4, quote="为 30.4%，中", text="请核对分母")
        self.assertEqual([(c["author"], c["text"]) for c in v["comments"]], [("张三", "请核对分母")])
        marked = "".join(r["t"] for r in v["blocks"][1]["runs"] if r.get("c"))
        self.assertEqual(marked, "为 30.4%，中")
        self.assertEqual(texts(v)[1], "总缓解率为 30.4%，中位随访 9 个月。")
        self.assertEqual(dr.backup_path(self.path).read_bytes(), before)
        Document(str(self.path))  # still a document

    def test_a_tracked_replacement_shows_both_and_can_be_accepted_or_rejected(self):
        start = "总缓解率为 30.4%，中位随访 9 个月。".index("9 个月")
        v = self.do("replace", para=1, start=start, quote="9 个月", text="12 个月")
        self.assertEqual([(c["type"], c["text"]) for c in v["changes"]], [("del", "9 个月"), ("ins", "12 个月")])
        self.assertEqual(texts(v, "ins")[1], "总缓解率为 30.4%，中位随访 9 个月。")
        self.assertEqual(texts(v, "del")[1], "总缓解率为 30.4%，中位随访 12 个月。")
        body = Document(str(self.path)).element.body
        self.assertEqual("".join(t.text for t in body.iter(qn("w:delText"))), "9 个月")
        removed, added = v["changes"]
        v = self.do("reject", ident=added["id"])
        v = self.do("accept", ident=removed["id"])
        self.assertEqual((texts(v)[1], v["changes"]), ("总缓解率为 30.4%，中位随访 。", []))

    def test_all_changes_at_once_either_way(self):
        self.do("replace", para=1, start=6, quote="30.4%", text="31.0%")
        self.do("replace", para=2, start=0, quote="第二段 ", text="")
        v = self.do("replace", para=0, quote="", text="（修订稿）")
        self.assertEqual(len(v["changes"]), 4)
        saved = self.path.read_bytes()
        v = self.do("accept_all")
        self.assertEqual(texts(v)[:3], ["临床数据复核（修订稿）", "总缓解率为 31.0%，中位随访 9 个月。", "H2O 与 30.4% 再次出现。"])
        self.path.write_bytes(saved)
        v = self.do("reject_all")
        self.assertEqual(texts(v)[:3], ["临床数据复核", "总缓解率为 30.4%，中位随访 9 个月。", "第二段 H2O 与 30.4% 再次出现。"])
        self.assertEqual(v["changes"], [])

    def test_the_second_of_two_equal_words_is_the_one_changed(self):
        text = "第二段 H2O 与 30.4% 再次出现。"
        v = self.do("replace", para=2, start=text.index("30.4%"), quote="30.4%", text="30%")
        self.assertEqual(v["changes"][0]["para"], 2)
        self.assertEqual(texts(v)[1], "总缓解率为 30.4%，中位随访 9 个月。")

    def test_text_deleted_before_is_not_counted_when_a_place_is_found_again(self):
        self.do("replace", para=1, start=0, quote="总缓解率", text="ORR ")
        shown = texts(self.view(), "del")[1]
        v = self.do("comment", para=1, start=shown.index("中位"), quote="中位", text="x")
        self.assertEqual("".join(r["t"] for r in v["blocks"][1]["runs"] if r.get("c")), "中位")

    def test_words_changed_inside_an_earlier_insertion_stay_in_their_place(self):
        self.do("replace", para=2, quote="", text="甲乙丙丁")
        shown = texts(self.view(), "del")[2]
        v = self.do("replace", para=2, start=shown.index("乙丙"), quote="乙丙", text="XY")
        self.assertEqual(texts(v, "del")[2], "第二段 H2O 与 30.4% 再次出现。甲XY丁")
        ids = [c["id"] for c in v["changes"]]
        self.assertEqual(len(ids), len(set(ids)))
        v = self.do("accept_all")
        self.assertEqual(texts(v)[2], "第二段 H2O 与 30.4% 再次出现。甲XY丁")

    def test_a_comment_is_removed_with_its_marks(self):
        v = self.do("comment", para=2, quote="", text="整段")
        v = self.do("delete_comment", ident=v["comments"][0]["id"])
        self.assertEqual(v["comments"], [])
        body = Document(str(self.path)).element.body
        self.assertEqual(list(body.iter(qn("w:commentRangeStart"), qn("w:commentReference"))), [])
        self.assertEqual(texts(v)[2], "第二段 H2O 与 30.4% 再次出现。")

    def test_a_stale_page_a_missing_selection_and_the_kept_original_are_refused(self):
        with self.assertRaises(dr.Changed):
            self.do("comment", version="1", para=1, quote="随访", text="x")
        with self.assertRaises(dr.Changed):
            self.do("replace", para=1, start=0, quote="没有这些字", text="x")
        with self.assertRaises(dr.ReviewError):
            self.do("comment", para=1, quote="随访", text="  ")
        self.do("comment", para=1, quote="随访", start=14, text="ok")
        with self.assertRaises(dr.ReviewError):
            dr.change(dr.backup_path(self.path), "comment", para=1, quote="", text="x")
        old = self.path.with_suffix(".doc")
        old.write_bytes(b"x")
        with self.assertRaises(dr.ReviewError):
            dr.read(old)


if __name__ == "__main__":
    unittest.main()
