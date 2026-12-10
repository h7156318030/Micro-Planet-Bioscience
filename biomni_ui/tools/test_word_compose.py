"""word_compose: a whole new piece in one call. The blocks become paragraphs with their styles, the pictures are fitted and centred, nothing is tracked, and a bad block stops it before Word is touched."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.tools import word_tool as wt


class FakeRange:
    def __init__(self):
        self.Font = mock.Mock(Bold=None, Size=None, Color=None)


class FakePara:
    def __init__(self, doc, i):
        self.doc, self.i = doc, i
        self.Style = None
        self.Alignment = None

    @property
    def Range(self):
        start = sum(len(t) + 1 for t in self.doc.texts[: self.i])
        return mock.Mock(Start=start, End=start + len(self.doc.texts[self.i]) + 1)


class FakeContent:
    def __init__(self, doc):
        self.doc = doc

    @property
    def Text(self):
        return "\r".join(self.doc.texts) + "\r"

    @Text.setter
    def Text(self, value):
        self.doc.texts = value.split("\r")
        self.doc.paras = [FakePara(self.doc, i) for i in range(len(self.doc.texts))]


class FakeShapes:
    def __init__(self, doc):
        self.doc, self.added = doc, []

    @property
    def Count(self):
        return len(self.added)

    def AddPicture(self, path, link, save, rng):
        shape = mock.Mock(Width=84.0, Height=111.0)
        self.added.append((path, rng))
        return shape


class FakeDoc:
    def __init__(self, name="文档1"):
        self.Name, self.Path, self.Saved = name, "", True
        self.texts, self.paras = [""], []
        self.paras = [FakePara(self, 0)]
        self.Content = FakeContent(self)
        self.InlineShapes = FakeShapes(self)
        self.Comments = mock.Mock(Count=0)
        self.TrackRevisions = True
        self.PageSetup = mock.Mock(PageWidth=595.0, LeftMargin=72.0, RightMargin=72.0)
        self.Paragraphs = mock.Mock(Item=lambda k: self.paras[k - 1])
        type(self.Paragraphs).Count = mock.PropertyMock(side_effect=lambda: len(self.texts))

    def Range(self, a, b):  # noqa: N802
        return FakeRange()

    def ComputeStatistics(self, kind):  # noqa: N802
        return 2

    def Activate(self):  # noqa: N802
        pass


class Compose(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.png = Path(self.tmp.name) / "fig.png"
        self.png.write_bytes(b"\x89PNG")
        self.doc = FakeDoc()
        self.app = mock.Mock(Documents=[self.doc], ActiveDocument=self.doc)
        self.app.Documents = mock.MagicMock()
        self.app.Documents.__iter__ = lambda s: iter([self.doc])
        p = mock.patch.object(wt, "_word", return_value=self.app)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(wt._CREATED.clear)

    def blocks(self):
        return [{"type": "title", "text": "标题"}, {"type": "subtitle", "text": "副标题"}, {"type": "heading", "text": "第一节"}, {"type": "paragraph", "text": "正文一。"},
                {"type": "picture", "path": str(self.png)}, {"type": "caption", "text": "图 1 示意"}, {"type": "bullet", "text": "要点"}]

    def test_the_blocks_become_paragraphs_with_styles_and_the_picture_goes_in_its_own_paragraph(self):
        out = wt.compose_document(self.blocks())
        self.assertIn("Composed 文档1: 7 blocks, 1 pictures", out)
        self.assertEqual(self.doc.texts, ["标题", "副标题", "第一节", "正文一。", "", "图 1 示意", "要点"])
        self.assertEqual([p.Style for p in self.doc.paras], [-63, -75, -3, -1, None, -35, -49])  # the picture paragraph keeps the body style
        self.assertEqual([p.Alignment for p in self.doc.paras][:2], [1, 1])  # title and subtitle centred
        self.assertEqual(self.doc.paras[5].Alignment, 1)  # caption centred
        self.assertEqual(len(self.doc.InlineShapes.added), 1)
        self.assertFalse(self.doc.TrackRevisions)  # a new draft is not a revision of anything
        self.assertIn("文档1", wt._CREATED)  # so a later edit of it is not asked about either

    def test_a_picture_that_is_not_a_picture_or_a_missing_file_stops_it_before_word_is_touched(self):
        self.assertIn("not a picture file", wt.compose_document([{"type": "picture", "path": str(self.png.with_suffix(".txt"))}]))
        self.assertIn("There is no file", wt.compose_document([{"type": "picture", "path": str(self.png.with_name("nope.png"))}]))
        self.assertIn("is not one of", wt.compose_document([{"type": "banner", "text": "x"}]))
        self.assertIn("Give blocks", wt.compose_document([]))
        self.assertEqual(self.doc.texts, [""])  # nothing was written

    def test_line_breaks_inside_a_block_do_not_split_it_and_pictures_are_numbered_from_the_end(self):
        two = [{"type": "paragraph", "text": "a\nb"}, {"type": "picture", "path": str(self.png)}, {"type": "paragraph", "text": "c"}, {"type": "picture", "path": str(self.png)}]
        out = wt.compose_document(two)
        self.assertIn("4 blocks, 2 pictures", out)
        self.assertEqual(self.doc.texts, ["a b", "", "c", ""])

    def test_the_agent_tool_takes_the_blocks_and_a_new_document_is_not_asked(self):
        from biomni_ui.tools import device_agent as dev

        self.assertIn("word_compose", dev.OFFICE_WRITES)
        self.assertNotIn(dev.CONFIRM_NOTE, dev.office_card("word_compose", {"blocks": self.blocks()}))
        with mock.patch.object(dev.wt, "compose_document", return_value="Composed") as m:
            self.assertEqual(dev.call("word_compose", {"blocks": [{"type": "title", "text": "x"}]}), "Composed")
        m.assert_called_once()


if __name__ == "__main__":
    unittest.main()
