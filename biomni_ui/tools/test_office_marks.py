"""Colour marks in Word, Excel and PowerPoint: the agent can tell which sentences or cells a person marked, and in which colour."""

import time
import unittest
from unittest import mock

from biomni_ui.tools import office_colors as oc
from biomni_ui.tools import office_tool as ot
from biomni_ui.tools import word_tool as wt

NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def doc_xml(body: str) -> str:
    return f'<pkg:package xmlns:pkg="http://schemas.microsoft.com/office/2006/xmlPackage"><pkg:part><pkg:xmlData><w:document {NS}><w:body>{body}</w:body></w:document></pkg:xmlData></pkg:part></pkg:package>'


def run(text, props=""):
    return f"<w:r><w:rPr>{props}</w:rPr><w:t>{text}</w:t></w:r>"


class Colours(unittest.TestCase):
    def test_colours_get_plain_names(self):
        self.assertEqual(oc.color_word(255, 0, 0), "red")
        self.assertEqual(oc.color_word(0, 176, 0), "green")
        self.assertEqual(oc.color_word(255, 255, 0), "yellow")
        self.assertEqual(oc.color_word(0, 0, 255), "blue")
        self.assertEqual(oc.color_word(128, 0, 0), "dark red")
        self.assertEqual(oc.color_word(128, 128, 128), "gray")
        self.assertEqual(oc.rgb_name(0x0000FF), "red #FF0000")  # Office stores BGR: 0x0000FF is red
        self.assertEqual(oc.highlight_name(7), "yellow")
        self.assertTrue(oc.is_default_text_color(-16777216) and oc.is_default_text_color(0))
        self.assertFalse(oc.is_default_text_color(255))


class WordXml(unittest.TestCase):
    def table(self, body, kinds=wt.MARK_KINDS):
        return wt._xml_parse(doc_xml(body), kinds)

    def test_each_kind_of_mark_is_named_and_a_plain_paragraph_has_none(self):
        body = ("<w:p>" + run("plain") + "</w:p>" + "<w:p>" + run("lit", '<w:highlight w:val="yellow"/>') + "</w:p>" + "<w:p>" + run("red", '<w:color w:val="FF0000"/>') + "</w:p>"
                + "<w:p>" + run("under", '<w:u w:val="single"/>') + "</w:p>" + "<w:p>" + run("gone", "<w:strike/>") + "</w:p>" + "<w:p>" + run("shaded", '<w:shd w:val="clear" w:fill="00FF00"/>') + "</w:p>")
        paras = self.table(body)["paras"]
        self.assertEqual([m for _, m in paras], [[], [("yellow highlight", "lit")], [("red #FF0000 text", "red")], [("underlined", "under")], [("struck through", "gone")], [("green #00FF00 shading", "shaded")]])
        self.assertEqual([t for t, _ in paras][0], "plain")

    def test_only_the_coloured_words_of_a_paragraph_are_the_passage_and_runs_with_one_mark_are_joined(self):
        red = '<w:color w:val="FF0000"/>'
        body = "<w:p>" + run("Normal ") + run("two ", red) + run("red ", red) + run("words", '<w:b/>' + red) + run(" then normal.") + "</w:p>"
        paras = self.table(body)["paras"]
        self.assertEqual(paras[0][1], [("red #FF0000 text", "two red words")])
        self.assertEqual(paras[0][0], "Normal two red words then normal.")

    def test_automatic_and_black_text_and_a_turned_off_mark_are_not_marks(self):
        body = "<w:p>" + run("a", '<w:color w:val="auto"/>') + run("b", '<w:color w:val="000000"/>') + run("c", '<w:u w:val="none"/>') + run("d", '<w:strike w:val="0"/>') + run("e", '<w:highlight w:val="none"/>') + "</w:p>"
        self.assertEqual(self.table(body)["paras"][0][1], [])

    def test_the_kinds_asked_for_are_the_only_ones_looked_for_and_bold_is_optional(self):
        body = "<w:p>" + run("x", '<w:highlight w:val="yellow"/><w:b/>') + "</w:p>"
        self.assertEqual(self.table(body, ("highlight",))["paras"][0][1], [("yellow highlight", "x")])
        self.assertEqual(self.table(body, ("color",))["paras"][0][1], [])
        self.assertIn(("bold", "x"), self.table(body, ("bold", "highlight"))["paras"][0][1])

    def test_deleted_text_is_not_in_the_paragraph_and_tracked_changes_and_pictures_are_counted(self):
        body = ("<w:p>" + run("kept ") + '<w:del w:id="1"><w:r><w:delText>dropped</w:delText></w:r></w:del>' + '<w:ins w:id="2">' + run("new") + "</w:ins>" + "<w:r><w:drawing/></w:r>" + "</w:p>")
        parsed = self.table(body)
        self.assertEqual(parsed["paras"][0][0], "kept new")
        self.assertEqual((parsed["revisions"], parsed["pictures"]), (2, 1))

    def test_table_cells_are_paragraphs_and_each_row_end_counts_as_one_more_like_word_does(self):
        cell = lambda t: f"<w:tc><w:p>{run(t)}</w:p></w:tc>"
        body = "<w:p>" + run("before") + "</w:p>" + "<w:tbl><w:tr>" + cell("a") + cell("b") + "</w:tr><w:tr>" + cell("c") + "</w:tr></w:tbl>" + "<w:p>" + run("after") + "</w:p>"
        texts = [t for t, _ in self.table(body)["paras"]]
        self.assertEqual(texts, ["before", "a", "b", "", "c", "", "after"])


class WordTool(unittest.TestCase):
    def test_marked_passages_lists_by_mark_with_paragraph_numbers_and_word_read_flags_them(self):
        xml = doc_xml("<w:p>" + run("plain") + "</w:p><w:p>" + run("lit", '<w:highlight w:val="yellow"/>') + "</w:p><w:p>" + run("a ") + run("hot", '<w:color w:val="FF0000"/>') + "</w:p>")

        class Doc:
            Name = "d.docx"
            FullName = "d.docx"
            Path = ""
            Content = mock.Mock(WordOpenXML=xml)
            Paragraphs = mock.Mock(Count=3)
            Comments = mock.Mock(Count=0)
            TrackRevisions = False

        doc = Doc()
        app = mock.Mock(Documents=[doc], ActiveDocument=doc)
        with mock.patch.object(wt, "_word", return_value=app):
            out = wt.marked_passages("d.docx")
            read = wt.read_document("d.docx")
        self.assertIn("yellow highlight (1):", out)
        self.assertIn("paragraph 2: “lit”", out)
        self.assertIn("red #FF0000 text (1):", out)
        self.assertIn("paragraph 3: “hot”", out)
        self.assertIn("[1] plain", read)
        self.assertIn("[2] ⚑ lit", read)
        self.assertIn("[3] ⚑ a hot", read)
        self.assertIn("⚑ marks 2 paragraph(s)", read)

    def test_a_document_with_no_marks_says_so(self):
        xml = doc_xml("<w:p>" + run("plain") + "</w:p>")
        doc = mock.Mock(Name="d.docx", FullName="d.docx", Path="", Content=mock.Mock(WordOpenXML=xml), Paragraphs=mock.Mock(Count=1))
        with mock.patch.object(wt, "_word", return_value=mock.Mock(Documents=[doc], ActiveDocument=doc)):
            self.assertIn("none", wt.marked_passages("d.docx"))


class FakeSheet:
    """A grid of cells with a fill, a text colour and a strikethrough each; a block answers None for a property that differs inside it, like Excel."""

    def __init__(self, rows, cols, marks):
        self.rows, self.cols, self.marks = rows, cols, marks  # marks: {(r, c): {"fill": 65535, "color": 255, "strike": True}}
        self.calls = 0

    def Cells(self, r, c):  # noqa: N802
        return (r, c)

    def Range(self, a, b):  # noqa: N802
        return FakeBlock(self, a[0], a[1], b[0], b[1])


class FakeBlock:
    def __init__(self, sheet, r1, c1, r2, c2):
        self.sheet, self.r1, self.c1, self.r2, self.c2 = sheet, r1, c1, r2, c2

    def _values(self, key, default):
        vals = {self.sheet.marks.get((r, c), {}).get(key, default) for r in range(self.r1, self.r2 + 1) for c in range(self.c1, self.c2 + 1)}
        self.sheet.calls += 1
        return vals.pop() if len(vals) == 1 else None

    @property
    def Interior(self):  # noqa: N802
        outer = self
        return mock.Mock(ColorIndex=-4142 if outer._values("fill", None) is None and not any(("fill" in m) for (r, c), m in outer.sheet.marks.items() if outer.r1 <= r <= outer.r2 and outer.c1 <= c <= outer.c2)
                         else (None if len({outer.sheet.marks.get((r, c), {}).get("fill", "none") for r in range(outer.r1, outer.r2 + 1) for c in range(outer.c1, outer.c2 + 1)}) > 1 else 3),
                         Color=outer._values("fill", 0))

    @property
    def Font(self):  # noqa: N802
        return mock.Mock(Color=self._values("color", 0), Strikethrough=self._values("strike", False), Bold=False)

    @property
    def Address(self):  # noqa: N802
        a = f"${chr(64 + self.c1)}${self.r1}"
        return a if (self.r1, self.c1) == (self.r2, self.c2) else a + f":${chr(64 + self.c2)}${self.r2}"


class ExcelScan(unittest.TestCase):
    def scan(self, rows, cols, marks, kinds=ot.EXCEL_KINDS):
        sheet = FakeSheet(rows, cols, marks)
        found = {}
        done = ot._scan_marks(sheet, (1, 1, rows, cols), kinds, found, time.time() + 30, [0])
        return found, done, sheet.calls

    def test_marked_cells_are_found_by_halving_and_unmarked_blocks_are_judged_at_once(self):
        found, done, calls = self.scan(200, 5, {(7, 3): {"color": 255}, (150, 2): {"strike": True}})
        self.assertTrue(done)
        self.assertEqual(found["red #FF0000 text"], [("C7", 1)])
        self.assertEqual(found["struck through"], [("B150", 1)])
        self.assertLess(calls, 400)  # 1000 cells x 4 properties = 4000 calls one by one; the halving needs a tenth of that

    def test_a_whole_coloured_row_is_one_block_not_a_list_of_cells(self):
        marks = {(1, c): {"color": 255} for c in range(1, 6)}
        found, _, _ = self.scan(20, 5, marks)
        self.assertEqual(found["red #FF0000 text"], [("A1:E1", 5)])

    def test_it_stops_for_time_and_says_so(self):
        sheet = FakeSheet(50, 5, {(3, 3): {"color": 255}})
        done = ot._scan_marks(sheet, (1, 1, 50, 5), ot.EXCEL_KINDS, {}, time.time() - 1, [0])
        self.assertFalse(done)


class Wiring(unittest.TestCase):
    def test_the_agent_has_the_three_tools_and_a_question_about_colours_brings_the_office_tools(self):
        from biomni_ui.agent import native_agent as na
        from biomni_ui.tools import device_agent as dev

        for tool in ("word_marked", "excel_marked", "ppt_marked"):
            self.assertIn(tool, dev.OFFICE_NAMES_GATED)
            self.assertIn(tool, [s["name"] for s in dev.OFFICE_SPECS])
            self.assertTrue(na.INTENT_TOOLS[tool].search("我用颜色标记了几个句子，帮我看看"), tool)
            self.assertTrue(na.INTENT_TOOLS[tool].search("把标红的单元格列出来"), tool)
        self.assertFalse(na.INTENT_TOOLS["word_marked"].search("FDA 对 CAR-T 产品效力检测的要求是什么？"))

    def test_the_tools_are_read_only_so_they_are_never_asked(self):
        from biomni_ui.tools import device_agent as dev

        for tool in ("word_marked", "excel_marked", "ppt_marked"):
            self.assertNotIn(tool, dev.OFFICE_WRITES)


if __name__ == "__main__":
    unittest.main()
