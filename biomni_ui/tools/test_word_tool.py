"""Word control for the agent: documents are found by name, paragraphs are numbered, an edit must find its text exactly once and is tracked by default, every write reads back,
and a save never overwrites. Word itself is replaced by a small stand-in here (a text with paragraph marks), so nothing starts Word; the same steps were run against a real Word."""

import time
import unittest
from unittest import mock

from biomni_ui.core import permissions
from biomni_ui.tools import device_agent as dev
from biomni_ui.tools import word_tool as wt


class Rng:
    def __init__(self, doc, a, b):
        self.doc, self.Start, self.End = doc, a, b
        self.Revisions = []

    @property
    def Text(self):
        return self.doc.text[self.Start:self.End]

    @Text.setter
    def Text(self, value):
        self.doc.text = self.doc.text[: self.Start] + value + self.doc.text[self.End:]
        self.doc.edits.append(("replace", self.Start, self.End, value, self.doc.TrackRevisions))
        self.End = self.Start + len(value)

    def InsertAfter(self, value):
        self.doc.text = self.doc.text[: self.End] + value + self.doc.text[self.End:]
        self.doc.edits.append(("insert", self.End, self.End, value, self.doc.TrackRevisions))

    def Delete(self):
        self.doc.text = self.doc.text[: self.Start] + self.doc.text[self.End:]
        self.doc.edits.append(("delete", self.Start, self.End, "", self.doc.TrackRevisions))

    @property
    def Paragraphs(self):
        return self.doc.paragraphs_of(self.Start, self.End)


class Paras:
    def __init__(self, items):
        self.items, self.Count = items, len(items)

    def Item(self, i):
        return self.items[i - 1]


class Para:
    def __init__(self, doc, a, b):
        self.Range = Rng(doc, a, b)


class Counted:
    def __init__(self, n=0):
        self.Count = n


class Doc:
    def __init__(self, name, path, text):
        self.Name, self.Path = name, path
        self.FullName = f"{path}\\{name}" if path else name
        self.text = text.replace("\n", "\r") + "\r"
        self.TrackRevisions = False
        self.Saved = True
        self.edits, self.saved, self.saved_as = [], False, None
        self.Revisions, self.Comments, self.InlineShapes = Counted(), Counted(), Counted()

    def _bounds(self):
        out, start = [], 0
        for i, ch in enumerate(self.text):
            if ch == "\r":
                out.append((start, i + 1))
                start = i + 1
        return out

    @property
    def Paragraphs(self):
        return Paras([Para(self, a, b) for a, b in self._bounds()])

    def paragraphs_of(self, a, b):
        return Paras([Para(self, x, y) for x, y in self._bounds() if y > a and (x < b or (a == b and x <= a))] or [Para(self, 0, 1)])

    def Range(self, a, b):
        return Rng(self, a, b)

    @property
    def Content(self):
        return Rng(self, 0, len(self.text) - 1)

    def Save(self):
        self.saved = True

    def SaveAs2(self, path):
        self.saved_as = path


class App:
    def __init__(self, docs):
        self.Documents = docs
        self.ActiveDocument = docs[0] if docs else None


class WordTool(unittest.TestCase):
    def setUp(self):
        self.report = Doc("report.docx", r"C:\work", "第一段\nThe cat sat on the mat. The cat is happy.\nThird paragraph.")
        self.draft = Doc("draft.docx", "", "新稿")
        self.app = App([self.report, self.draft])
        self._word = mock.patch.object(wt, "_word", return_value=self.app)
        self._word.start()

    def tearDown(self):
        self._word.stop()

    def test_the_open_documents_are_listed_with_whether_they_have_a_file(self):
        got = wt.list_documents()
        self.assertIn("report.docx (has a file", got)
        self.assertIn("draft.docx (new, no file yet", got)
        self.assertIn("[active]", got)

    def test_without_word_open_the_agent_is_told_and_nothing_is_started(self):
        with mock.patch.object(wt, "_word", return_value=None):
            self.assertIn("Word is not open", wt.list_documents())
            self.assertIn("Word is not open", wt.read_document("report"))
            self.assertIn("Word is not open", wt.edit_text("report", "a", "b"))

    def test_paragraphs_are_numbered_and_a_document_is_found_by_part_of_its_name(self):
        got = wt.read_document("report")
        self.assertIn("[1] 第一段", got)
        self.assertIn("[3] Third paragraph.", got)
        self.app.ActiveDocument = self.draft
        self.assertIn("[1] 新稿", wt.read_document(""))  # no name: the active document
        self.assertIn("No open Word document matches", wt.read_document("budget"))

    def test_two_documents_matching_the_name_are_not_guessed(self):
        self.app.Documents.append(Doc("report-v2.docx", r"C:\work", "x"))
        self.assertIn("More than one open document matches", wt.read_document("report"))
        self.assertIn("[1] 第一段", wt.read_document("report.docx"))  # the exact name wins

    def test_a_long_document_is_cut_at_a_paragraph_and_the_way_on_is_said(self):
        self.report.text = "\r".join(f"para {i} " + "字" * 300 for i in range(200)) + "\r"
        got = wt.read_document("report", max_chars=2000)
        self.assertIn("[Cut at paragraph", got)
        self.assertIn("first=", got)

    def test_an_edit_replaces_only_the_words_that_differ_and_is_tracked(self):
        got = wt.edit_text("report", "The cat sat on the mat.", "The dog sat on the mat.")
        kind, a, b, text, tracked = self.report.edits[-1]
        self.assertEqual((text, self.report.text[a:a + len(text)]), ("dog", "dog"))  # only "cat" → "dog"
        self.assertTrue(tracked)
        self.assertFalse(self.report.TrackRevisions)  # the document's own setting is back
        self.assertIn("as a tracked change", got)
        self.assertIn("Paragraph 2 now reads: The dog sat on the mat. The cat is happy.", got)
        self.assertIn("Not saved yet", got)

    def test_text_found_twice_or_not_at_all_changes_nothing(self):
        before = self.report.text
        self.assertIn("appears 2 times", wt.edit_text("report", "The cat", "A cat"))
        self.assertIn("is not in the document", wt.edit_text("report", "no such words", "x"))
        self.assertIn("Give the exact text", wt.edit_text("report", "", "x"))
        self.assertIn("same", wt.edit_text("report", "Third", "Third"))
        self.assertEqual(self.report.text, before)
        self.assertEqual(self.report.edits, [])
        self.assertNotIn("appears", wt.edit_text("report", "The cat is", "A cat is", paragraph=2))  # the paragraph number narrows it

    def test_an_untracked_edit_is_said_so(self):
        got = wt.edit_text("report", "Third paragraph.", "Third part.", track=False)
        self.assertIn("directly (not tracked)", got)
        self.assertFalse(self.report.edits[-1][4])

    def test_a_tracked_deletion_is_not_part_of_the_text_it_reads(self):
        raw, deleted = "Hello big world.", [(5, 9)]
        self.assertEqual(wt.final_text(raw, deleted)[0], "Hello world.")
        text, keep = wt.final_text(raw, deleted)
        self.assertEqual(raw[keep[text.index("world")]], "w")

    def test_a_revision_mark_never_starts_inside_an_english_word(self):
        self.assertEqual(wt.trim_edit("the cat sat", "the dog sat"), (4, 4, "dog"))
        self.assertEqual(wt.trim_edit("running fast", "runner fast"), (0, 5, "runner"))  # the whole word changes
        self.assertEqual(wt.trim_edit("这是一个测试句子", "这是一个修改后的句子"), (4, 2, "修改后的"))
        self.assertEqual(wt.trim_edit("abc", "abcd"), (0, 0, "abcd"))  # a word that grows is replaced whole

    def test_text_is_added_at_the_end_after_a_sentence_or_as_a_new_paragraph_and_read_back(self):
        self.assertIn("Added 3 characters", wt.insert_text("report", "完毕。"))
        self.assertTrue(self.report.text.endswith("完毕。\r"))
        got = wt.insert_text("report", " Indeed.", where="after_text", after="The cat is happy.")
        self.assertIn("The cat is happy. Indeed.", got)
        got = wt.insert_text("report", "Fourth.", where="after_paragraph", paragraph=1)
        self.assertIn("Paragraph 2 now reads: Fourth.", got)
        self.assertTrue(self.report.edits[-1][4])  # tracked by default
        self.assertIn("Give a paragraph number", wt.insert_text("report", "x", where="paragraph_end"))
        self.assertIn("where must be", wt.insert_text("report", "x", where="middle"))

    def test_a_very_long_insert_is_refused(self):
        got = wt.insert_text("report", "字" * (wt.MAX_INSERT + 1))
        self.assertIn("too long", got)
        self.assertEqual(self.report.edits, [])

    def test_a_picture_must_be_a_picture_file_that_exists(self):
        self.assertIn("not a picture file", wt.picture("report", "notes.txt"))
        self.assertIn("There is no file", wt.picture("report", r"C:\no\such.png"))

    def test_a_document_with_a_file_is_saved_one_without_needs_a_new_path_and_nothing_is_overwritten(self):
        self.assertIn("Saved report.docx", wt.save_document("report"))
        self.assertTrue(self.report.saved)
        self.assertIn("has no file yet", wt.save_document("draft"))
        self.assertIsNone(self.draft.saved_as)
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            target = Path(d) / "new.docx"
            self.assertIn("Saved draft.docx as", wt.save_document("draft", str(target)))
            self.assertEqual(self.draft.saved_as, str(target))
            target.write_text("x")
            self.assertIn("already exists", wt.save_document("draft", str(target)))
            self.assertIn("must end in .docx", wt.save_document("draft", str(Path(d) / "x.exe")))

    def test_a_word_that_does_not_answer_is_reported_instead_of_hanging(self):
        class Stuck:
            @property
            def Documents(self):
                time.sleep(2)
                return []

        with mock.patch.object(wt, "_word", return_value=Stuck()), mock.patch.object(wt, "TIMEOUT", 0.3):
            got = wt.list_documents()
        self.assertIn("did not answer", got)
        self.assertIn("dialog", got)


class Gate(unittest.TestCase):
    def test_a_tracked_edit_runs_without_a_question_and_a_save_is_asked_each_time(self):
        asked = []

        def permit(tool, call_id):
            asked.append(tool)
            return "deny"

        self.assertIn("Refused", dev.gate("word_insert", {"name": "report", "text": "新段落"}, permit, "c1"))
        self.assertIn("Computer: word write into report: 3 characters", asked[0])
        self.assertTrue(dev.released_in_chat(asked[0]))  # tracked: released in a chat task
        self.assertIn("Refused", dev.gate("word_save", {"name": "report"}, permit, "c2"))
        self.assertIn("Computer: word save report", asked[1])
        self.assertFalse(dev.released_in_chat(asked[1]))
        self.assertEqual(permissions.choices_for(asked[1]), ("once", "deny"))

    def test_untracked_overwriting_and_powerpoint_steps_are_asked_each_time(self):
        for name, args in (("word_edit", {"old": "a", "new": "b", "track": False}), ("word_picture", {"path": "p.png", "replace": 1}), ("excel_write", {"cell": "A1", "values": 1, "overwrite": True}),
                           ("ppt_edit", {"old": "a", "new": "b"}), ("excel_save", {}), ("ppt_save", {})):
            self.assertFalse(dev.released_in_chat("Computer: " + dev.office_card(name, args)), name)
        for name, args in (("word_edit", {"old": "a", "new": "b"}), ("word_comment", {"text": "t", "on": "a"}), ("word_create", {}), ("excel_write", {"cell": "A1", "values": 1})):
            self.assertTrue(dev.released_in_chat("Computer: " + dev.office_card(name, args)), name)

    def test_a_read_uses_the_computer_grant_and_runs_when_allowed(self):
        asked = []
        got = dev.gate("word_read", {"name": "report"}, lambda tool, call_id: asked.append(tool) or "allow", "c3")
        self.assertIsNone(got)
        self.assertTrue(asked[0].startswith("Computer: control"))

    def test_the_office_steps_are_offered_with_the_computer_switch_only(self):
        only_computer = dev.offered(lambda key: key == "computer_control")
        for name in ("word_read", "word_edit", "word_selection", "excel_write", "ppt_edit"):
            self.assertIn(name, only_computer)
        self.assertNotIn("browser_open", only_computer)
        self.assertEqual(dev.offered(lambda key: False), ())

    def test_every_office_step_is_dispatched(self):
        for spec in dev.OFFICE_SPECS:
            with mock.patch.object(dev.wt, "_guarded", return_value="ok"), mock.patch.object(dev.ot, "guarded", return_value="ok"):
                self.assertNotIn("No such device step", dev.call(spec["name"], {}), spec["name"])


class View:
    def __init__(self):
        self.ShowRevisionsAndComments = False
        self.RevisionsFilter = mock.Mock(Markup=1, View=0)


class Markup(unittest.TestCase):
    """Word's default "simple markup" view hides tracked deletions from Range.Text while the positions still count them: a read or an edit would then go wrong. The view is All markup while a job runs, and put back."""

    def test_the_view_shows_all_markup_during_the_job_and_is_put_back_after(self):
        doc = Doc("a.docx", "", "x")
        doc.ActiveWindow = mock.Mock(View=View())
        seen = {}
        app = App([doc])

        def job(a):
            d = wt._find(a, "a.docx")
            v = d.ActiveWindow.View
            seen["during"] = (v.RevisionsFilter.Markup, v.ShowRevisionsAndComments)
            return "done"

        with mock.patch.object(wt, "_word", return_value=app):
            self.assertEqual(wt._guarded(job), "done")
        v = doc.ActiveWindow.View
        self.assertEqual(seen["during"], (2, True))
        self.assertEqual((v.RevisionsFilter.Markup, v.ShowRevisionsAndComments), (1, False))


class Mark:
    """A comment or a revision of the stand-in document."""

    def __init__(self, author, kind=1, text="x"):
        self.Author, self.Type, self.Done = author, kind, False
        self.Range = mock.Mock(Text=text, Start=0)
        self.Scope = mock.Mock(Text=text, Start=0)
        self.state = "open"
        self.replies = []
        self.Replies = mock.Mock(Add=lambda scope, text: self.replies.append(text))

    def Accept(self):
        self.state = "accepted"

    def Reject(self):
        self.state = "rejected"


class Marks:
    def __init__(self, items):
        self.items = items

    @property
    def Count(self):
        return len(self.items)

    def Item(self, i):
        return self.items[i - 1]

    def __iter__(self):
        return iter(self.items)


class Review(unittest.TestCase):
    def setUp(self):
        self.doc = Doc("paper.docx", r"C:\work", "First.\nSecond.")
        self.doc.Comments = Marks([Mark("Lee", text="check this"), Mark("Wu", text="and this")])
        self.doc.Revisions = Marks([Mark("Lee", 1, "new"), Mark("Wu", 2, "old"), Mark("Lee", 2, "gone")])
        self.app = App([self.doc])
        self._word = mock.patch.object(wt, "_word", return_value=self.app)
        self._word.start()

    def tearDown(self):
        self._word.stop()

    def test_the_reading_numbers_the_comments_and_the_revisions(self):
        got = wt.read_document("paper")
        self.assertIn("- #1 (paragraph", got)
        self.assertIn("Lee: “check this”", got)
        self.assertIn("- #3 (paragraph", got)

    def test_a_comment_is_answered_and_then_resolved(self):
        self.assertIn("Replied to comment #2 by Wu", wt.review_marks("paper", "reply", 2, "Done, see paragraph 2."))
        self.assertEqual(self.doc.Comments.Item(2).replies, ["Done, see paragraph 2."])
        self.assertIn("resolved", wt.review_marks("paper", "resolve", 2))
        self.assertTrue(self.doc.Comments.Item(2).Done)
        self.assertIn("no comment #9", wt.review_marks("paper", "reply", 9, "x"))
        self.assertIn("reply is empty", wt.review_marks("paper", "reply", 1, "  "))

    def test_a_reply_does_not_move_the_numbers_of_the_comments_after_it(self):
        # Word lists a reply right after its comment: [A, reply to A, B]. B is still comment #2 (a thread), and answering #2 answers B, not the reply.
        a, b = Mark("Lee", text="first"), Mark("Wu", text="second")
        rep = Mark("Claude", text="done")
        rep.Ancestor = a
        a.Index, rep.Index, b.Index = 1, 2, 3
        self.doc.Comments = Marks([a, rep, b])
        got = wt.read_document("paper")
        self.assertIn("- #1 (paragraph", got)
        self.assertIn("- #2 (paragraph", got)
        self.assertNotIn("- #3 (paragraph 1) Wu", got)
        self.assertIn("↳ reply by Claude: “done”", got)
        self.assertIn("Replied to comment #2 by Wu", wt.review_marks("paper", "reply", 2, "answer to the second"))
        self.assertEqual(b.replies, ["answer to the second"])
        self.assertEqual(rep.replies, [])
        self.assertIn("no comment #3", wt.review_marks("paper", "reply", 3, "x"))

    def test_one_revision_or_every_revision_of_an_author_is_accepted_or_rejected(self):
        self.assertIn("Accepted 1", wt.review_marks("paper", "accept", 1))
        self.assertEqual(self.doc.Revisions.Item(1).state, "accepted")
        self.assertIn("Rejected 1", wt.review_marks("paper", "reject", 0, author="wu"))
        self.assertEqual(self.doc.Revisions.Item(2).state, "rejected")
        self.assertEqual(self.doc.Revisions.Item(3).state, "open")
        self.assertIn("No tracked revision by nobody", wt.review_marks("paper", "accept", 0, author="nobody"))
        self.assertIn("reply, resolve, accept or reject", wt.review_marks("paper", "burn", 1))

    def test_accepting_is_asked_each_time_and_a_reply_is_not(self):
        self.assertIn(dev.CONFIRM_NOTE, dev.office_card("word_review", {"action": "accept", "number": 1}))
        self.assertIn(dev.CONFIRM_NOTE, dev.office_card("word_review", {"action": "reject"}))
        self.assertNotIn(dev.CONFIRM_NOTE, dev.office_card("word_review", {"action": "reply", "number": 1, "text": "ok"}))
        self.assertIn("word_review", [s["name"] for s in dev.WORD_SPECS])


if __name__ == "__main__":
    unittest.main()
