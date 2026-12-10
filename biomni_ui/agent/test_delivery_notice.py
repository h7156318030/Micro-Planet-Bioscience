import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from biomni_ui.agent.runner import Manager
from biomni_ui.store import delivery


class FakeTask:
    def __init__(self, events):
        self.events = events
        self.said = []

    def emit(self, event):
        self.said.append(event)


class DeliveryProblems(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self._tmp.name)
        self.stub = SimpleNamespace(roots=[self.root])

    def tearDown(self):
        self._tmp.cleanup()

    def _headings_only_docx(self, name):
        p = self.root / name
        xml = ('<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
               '<w:body><w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>结果</w:t></w:r></w:p></w:body></w:document>')
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("word/document.xml", xml)
        return p

    def test_an_empty_word_report_made_by_the_task_is_a_problem(self):
        self._headings_only_docx("survival_results.docx")
        task = FakeTask([{"type": "observation", "files": ["survival_results.docx"]}])
        problems = Manager._delivery_problems(self.stub, task)
        self.assertEqual(len(problems), 1)
        self.assertEqual(problems[0]["file"], "survival_results.docx")
        self.assertIn("only headings", problems[0]["problem"])

    def test_a_good_file_is_not_a_problem(self):
        (self.root / "merged.csv").write_text("a,b\n1,2\n", encoding="utf-8")
        task = FakeTask([{"type": "observation", "files": ["merged.csv"]}])
        self.assertEqual(Manager._delivery_problems(self.stub, task), [])

    def test_a_file_named_twice_is_checked_once(self):
        self._headings_only_docx("r.docx")
        task = FakeTask([{"type": "observation", "files": ["r.docx"]}, {"type": "observation", "files": ["r.docx"]}])
        self.assertEqual(len(Manager._delivery_problems(self.stub, task)), 1)

    def test_a_file_outside_the_workspace_is_not_opened(self):
        outside = Path(tempfile.mkdtemp()) / "x.csv"
        outside.write_text("h\n", encoding="utf-8")
        task = FakeTask([{"type": "observation", "files": [str(outside)]}])
        self.assertEqual(Manager._delivery_problems(self.stub, task), [])

    def test_a_failed_download_is_kept_by_default_and_does_not_send_the_task_back(self):
        page = self.root / "guide.pdf"
        page.write_bytes(b"Not found")
        task = FakeTask([{"type": "observation", "files": ["guide.pdf"]}])
        with mock.patch.object(delivery, "remove_failed_downloads_chosen", return_value=False):
            self.assertEqual(Manager._delivery_problems(self.stub, task), [])
        self.assertTrue(page.exists())  # nothing the agent downloaded is deleted unless the user chose that
        self.assertIn("Kept guide.pdf", task.said[0]["text"])

    def test_a_failed_download_is_deleted_when_the_user_chose_that(self):
        page = self.root / "guide.pdf"
        page.write_bytes(b"Not found")
        real = self.root / "real.pdf"
        real.write_bytes(b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF\n")
        task = FakeTask([{"type": "observation", "files": ["guide.pdf", "real.pdf"]}])
        with mock.patch.object(delivery, "remove_failed_downloads_chosen", return_value=True):
            self.assertEqual(Manager._delivery_problems(self.stub, task), [])
        self.assertFalse(page.exists())
        self.assertTrue(real.exists())  # a real file is never removed
        self.assertIn("Removed failed downloads", task.said[0]["text"])

    def test_with_a_hand_over_only_the_handed_files_are_checked(self):
        self._headings_only_docx("abandoned_draft.docx")
        (self.root / "result.csv").write_text("a,b\n1,2\n", encoding="utf-8")
        made = {"type": "observation", "files": ["abandoned_draft.docx", "result.csv"]}
        task = FakeTask([made, {"type": "deliver", "files": [str(self.root / "result.csv")]}])
        self.assertEqual(Manager._delivery_problems(self.stub, task), [])  # the draft it left behind does not send the task back
        again = FakeTask([made, {"type": "deliver", "files": [str(self.root / "result.csv")]}, {"type": "deliver", "files": [str(self.root / "abandoned_draft.docx")]}])
        self.assertEqual([p["file"] for p in Manager._delivery_problems(self.stub, again)], ["abandoned_draft.docx"])  # the last hand-over counts

    def test_a_failing_check_never_stops_the_answer(self):
        task = FakeTask([{"type": "observation", "files": ["x.docx"]}])
        bad = SimpleNamespace(roots=None)  # resolve() cannot run; the check must return nothing, not raise
        self.assertEqual(Manager._delivery_problems(bad, task), [])


class SendBackRequest(unittest.TestCase):
    def test_the_request_names_each_file_and_asks_for_the_body_text(self):
        text = delivery.request_text([{"file": "survival_results.docx", "problem": "The Word file has only headings and no body text (0 characters of text)."}])
        self.assertIn("survival_results.docx", text)
        self.assertIn("body text", text)
        self.assertIn("complete answer again", text)


if __name__ == "__main__":
    unittest.main()
