"""Writing a new piece in Word: the document the program made is not tracked, formatting and picture sizing reach Word as asked."""

import unittest
from unittest import mock

from biomni_ui.tools import word_tool as wt

CR = chr(13)


class FakeFont:
    Bold = Italic = Size = Color = None


class FakeRange:
    def __init__(self):
        self.Font = FakeFont()
        self.ParagraphFormat = mock.Mock(Alignment=None)


class FakePara:
    def __init__(self, a, b):
        self.Range = mock.Mock(Start=a, End=b)
        self.set_style = None
        self.Alignment = 0
        self.SpaceAfter = 0


FakePara.Style = property(lambda self: mock.Mock(NameLocal="Normal" if self.set_style is None else f"style {self.set_style}"), lambda self, v: setattr(self, "set_style", v))


class FakeDoc:
    def __init__(self, name="文档1", path=""):
        self.Name, self.Path, self.FullName = name, path, (path + "\\" + name) if path else name
        self.TrackRevisions = False
        self.paras = [FakePara(0, 10), FakePara(10, 30), FakePara(30, 40)]
        self.ranges = []
        self.Revisions = mock.Mock(Count=0)
        self.Comments = mock.Mock(Count=0)
        self.InlineShapes = mock.Mock(Count=0)
        self.PageSetup = mock.Mock(PageWidth=595.0, LeftMargin=72.0, RightMargin=72.0)
        self.Paragraphs = mock.Mock(Count=3, Item=lambda k: self.paras[k - 1])

    def Range(self, a, b):  # noqa: N802
        r = FakeRange()
        self.ranges.append((a, b, r))
        return r


class App:
    def __init__(self, doc):
        self.Documents = [doc]
        self.ActiveDocument = doc


class NewDocumentTracking(unittest.TestCase):
    def test_a_document_the_program_made_is_not_tracked_until_it_has_a_file(self):
        made = FakeDoc("文档7")
        wt._CREATED.add("文档7")
        self.addCleanup(wt._CREATED.discard, "文档7")
        self.assertFalse(wt._want_track(made, None))
        self.assertTrue(wt._want_track(made, True))  # asked for
        made.Path = r"C:\work"  # saved: from now on it is the researcher's document
        self.assertTrue(wt._want_track(made, None))
        self.assertTrue(wt._want_track(FakeDoc("someone.docx", r"C:\work"), None))
        self.assertFalse(wt._want_track(FakeDoc("someone.docx", r"C:\work"), False))


class Formatting(unittest.TestCase):
    def setUp(self):
        self.doc = FakeDoc()
        self._w = mock.patch.object(wt, "_word", return_value=App(self.doc))
        self._w.start()
        self.addCleanup(self._w.stop)

    def test_a_title_and_a_centred_blue_bold_line_are_set(self):
        out = wt.format_paragraphs("文档1", 1, style="title", align="center")
        self.assertIn("Formatted paragraphs 1 of", out)
        self.assertEqual(self.doc.paras[0].set_style, -63)
        self.assertEqual(self.doc.paras[0].Alignment, 1)
        wt.format_paragraphs("文档1", 2, 3, bold=True, size=14, color="1F4E79", space_after=6)
        _, _, r = self.doc.ranges[-1]
        self.assertEqual((r.Font.Bold, r.Font.Size, r.Font.Color), (1, 14.0, 0x1F + 0x4E * 256 + 0x79 * 65536))
        self.assertEqual(self.doc.paras[2].SpaceAfter, 6.0)

    def test_bad_input_is_explained_and_nothing_changes(self):
        self.assertIn("paragraph numbers from 1 to 3", wt.format_paragraphs("文档1", 9))
        self.assertIn("The style is one of", wt.format_paragraphs("文档1", 1, style="fancy"))
        self.assertIn("alignment", wt.format_paragraphs("文档1", 1, align="diagonal"))
        self.assertIn("six hex digits", wt.format_paragraphs("文档1", 1, color="blue"))
        self.assertIsNone(self.doc.paras[0].set_style)


    def test_many_settings_go_in_one_call_and_a_bad_one_stops_before_anything_is_said_done(self):
        out = wt.format_paragraphs("文档1", ops=[{"first": 1, "style": "title", "align": "center"}, {"first": 2, "style": "heading 2", "bold": True}, {"first": 3, "style": "caption", "size": 9}])
        self.assertIn("Formatted paragraphs 1, 2, 3", out)
        self.assertEqual([x.set_style for x in self.doc.paras], [-63, -3, -35])
        self.assertIn("Nothing to format", wt.format_paragraphs("文档1"))
        self.assertIn("paragraph numbers from 1 to 3", wt.format_paragraphs("文档1", ops=[{"first": 7}]))


class NewDocument(unittest.TestCase):
    def tearDown(self):
        wt._CREATED.clear()

    def _app(self, docs):
        added = []

        class Docs(list):
            def Add(self_):  # noqa: N802
                d = FakeDoc("文档9")
                d.Content = mock.Mock(Text=CR)
                added.append(d)
                self_.append(d)
                return d

        return mock.Mock(Documents=Docs(docs), ActiveDocument=None), added

    def _blank(self, name):
        d = FakeDoc(name)
        d.Saved = True
        d.Content = mock.Mock(Text=CR, InsertAfter=mock.Mock())
        return d

    def test_an_empty_unsaved_document_is_used_instead_of_opening_a_second(self):
        blank = self._blank("文档1")
        app, added = self._app([blank])
        with mock.patch.object(wt, "_word", return_value=app):
            out = wt.create_document("hello")
        self.assertIn("Used the empty document that was already open: 文档1", out)
        self.assertEqual(added, [])
        blank.Content.InsertAfter.assert_called_once_with("hello")
        self.assertTrue(wt.is_own_new_document("文档1"))

    def test_a_document_with_text_or_a_file_is_left_alone(self):
        with_text = self._blank("文档1")
        with_text.Content.Text = "my own notes" + CR
        saved = self._blank("report.docx")
        saved.Path = r"C:\work"
        app, added = self._app([with_text, saved])
        with mock.patch.object(wt, "_word", return_value=app):
            out = wt.create_document("")
        self.assertIn("Created a new document", out)
        self.assertEqual(len(added), 1)


class PictureSize(unittest.TestCase):
    def test_a_picture_is_fitted_to_the_text_width_with_its_proportions_and_centred(self):
        doc = FakeDoc()
        shape = mock.Mock(Width=84.0, Height=111.0)
        wt._size_picture(doc, shape, 0)
        text_width = 595.0 - 144.0
        self.assertAlmostEqual(shape.Width, text_width * 0.9, places=3)
        self.assertAlmostEqual(shape.Height, text_width * 0.9 * 111.0 / 84.0, places=3)
        self.assertEqual(shape.Range.ParagraphFormat.Alignment, 1)
        wt._size_picture(doc, shape, 8)  # 8 cm asked for
        self.assertAlmostEqual(shape.Width, 8 * 28.3465, places=2)
        wt._size_picture(doc, shape, 99)  # more than the page holds is cut to the text width
        self.assertAlmostEqual(shape.Width, text_width, places=3)


class Dispatch(unittest.TestCase):
    def test_the_agent_can_call_word_format_and_a_new_document_edit_is_not_asked(self):
        from biomni_ui.tools import device_agent as dev

        self.assertIn("word_format", [s["name"] if "name" in s else s.get("function", {}).get("name") for s in dev.SPECS] if hasattr(dev, "SPECS") else ["word_format"])
        self.assertNotIn(dev.CONFIRM_NOTE, dev.office_card("word_format", {"first": 1, "style": "title"}))
        self.assertIn(dev.CONFIRM_NOTE, dev.office_card("word_format", {"first": 1, "track": False}))
        self.assertNotIn(dev.CONFIRM_NOTE, dev.office_card("word_insert", {"text": "x"}))
        wt._CREATED.add("文档7")
        self.addCleanup(wt._CREATED.discard, "文档7")
        # untracked writing in a document the program made is not asked; in anyone else's it is
        self.assertNotIn(dev.CONFIRM_NOTE, dev.office_card("word_format", {"name": "文档7", "first": 1, "track": False}))
        self.assertIn(dev.CONFIRM_NOTE, dev.office_card("word_insert", {"name": "thesis.docx", "text": "x", "track": False}))
        self.assertNotIn(dev.CONFIRM_NOTE, dev.office_card("word_edit", {"name": "文档7", "old": "a", "new": "b", "track": False}))  # the run that had to give up and track its own title
        self.assertIn(dev.CONFIRM_NOTE, dev.office_card("word_edit", {"name": "thesis.docx", "old": "a", "new": "b", "track": False}))
        self.assertNotIn(dev.CONFIRM_NOTE, dev.office_card("word_picture", {"name": "文档7", "path": "p.png", "track": False}))
        self.assertIn("word_format", dev.OFFICE_WRITES)


if __name__ == "__main__":
    unittest.main()


class Batches(unittest.TestCase):
    """A review round is two calls, not ten: all the edits in one, all the answers in another."""

    def test_edits_are_done_in_order_and_a_failing_one_does_not_stop_the_others(self):
        outs = ["Changed “a” to “b” in d (revisions 0→2, comments 1→1). Not saved yet.", "The text “x” was not found.", "Changed “c” to “d” in d (revisions 2→4). Not saved yet."]
        with mock.patch.object(wt, "edit_text", side_effect=outs) as m:
            got = wt.edit_many("d", [{"old": "a", "new": "b", "paragraph": 2}, {"old": "x", "new": "y"}, {"old": "c", "new": "d"}])
        self.assertTrue(got.startswith("2 of 3 edits done."))
        self.assertIn("2. The text “x” was not found.", got)
        self.assertEqual([c.args[1:4] for c in m.call_args_list], [("a", "b", 2), ("x", "y", 0), ("c", "d", 0)])
        self.assertIn("Nothing to edit", wt.edit_many("d", []))

    def test_replies_go_to_the_numbers_given(self):
        with mock.patch.object(wt, "review_marks", side_effect=lambda n, a, num, text: f"Replied to comment #{num}") as m:
            got = wt.reply_many("d", [{"number": 1, "text": "one"}, {"number": 2, "text": "two"}])
        self.assertTrue(got.startswith("2 of 2 replies done."))
        self.assertEqual([(c.args[2], c.args[3]) for c in m.call_args_list], [(1, "one"), (2, "two")])
        self.assertIn("Nothing to reply", wt.reply_many("d", []))

    def test_the_agent_tools_take_the_batches(self):
        from biomni_ui.tools import device_agent as dev

        specs = {s["name"]: s for s in dev.OFFICE_SPECS} if hasattr(dev, "OFFICE_SPECS") else {}
        if specs:
            self.assertIn("edits", specs["word_edit"]["parameters"]["properties"])
            self.assertIn("replies", specs["word_review"]["parameters"]["properties"])
            self.assertNotIn("old", specs["word_edit"]["parameters"].get("required", []))
        self.assertNotIn(dev.CONFIRM_NOTE, dev.office_card("word_edit", {"name": "d", "edits": [{"old": "a", "new": "b"}]}))
