import tempfile
import unittest
from pathlib import Path

from biomni_ui.store import notes
from biomni_ui.papers import papers, zotero_sync
from biomni_ui.agent import refs

PDF = b"%PDF-1.4\n" + b"x" * 100


class FakeResolver:
    def resolve(self, items):
        out = {}
        for it in items:
            if it["kind"] == "pmid" and it["id"] == "11111111":
                out[refs.key_of("pmid", "11111111")] = {"title": "tLNP stability", "authors": "Smith JA, Lee K", "journal": "Nat",
                                                       "year": "2025", "doi": "10.1000/one", "kind": "paper", "author_list": ["Smith JA", "Lee K"]}
        return out


class FakeZotero:
    def __init__(self, fail_create=False, fail_attach=False):
        self.created, self.attached = [], []
        self.fail_create, self.fail_attach = fail_create, fail_attach

    def key_info(self):
        return {"userID": 123, "access": {"user": {"library": True, "write": True}}}

    def item_template(self, kind):
        return {"itemType": kind, "title": "", "creators": [], "tags": []}

    def create_items(self, items):
        if self.fail_create:
            return {"successful": {}, "failed": {"0": {"code": 400, "message": "Invalid DOI"}}}
        self.created.extend(items)
        return {"successful": {"0": {"key": "ABCD1234", "data": {"key": "ABCD1234"}}}, "failed": {}}

    def attachment_simple(self, files, parentid=None):
        if self.fail_attach:
            raise RuntimeError("upload refused")
        self.attached.append((files, parentid))
        return {"success": [{"key": "ATTACH01"}]}


class ZoteroSync(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved = notes.STORE
        self._pdf, self._cfg = papers.PDF_DIR, papers.CONFIG_FILE
        notes.STORE = Path(self._tmp.name) / "db" / "app.db"
        papers.PDF_DIR = Path(self._tmp.name) / "pdf"
        papers.CONFIG_FILE = Path(self._tmp.name) / "cfg.json"
        papers.save_config({"zotero": {"library_id": "123456", "library_type": "user", "api_key": "KEY0000000000001234"}})
        self.pid = papers.add(FakeResolver(), "11111111")["paper"]["id"]

    def tearDown(self):
        notes.STORE = self._saved
        papers.PDF_DIR, papers.CONFIG_FILE = self._pdf, self._cfg
        self._tmp.cleanup()

    def test_a_paper_is_pushed_with_its_authors_and_its_key_is_kept(self):
        zot = FakeZotero()
        out = zotero_sync.push([self.pid], factory=lambda cfg: zot)
        self.assertEqual(out[0]["status"], "pushed")
        item = zot.created[0]
        self.assertEqual(item["title"], "tLNP stability")
        self.assertEqual(item["DOI"], "10.1000/one")
        self.assertEqual(item["date"], "2025")
        self.assertIn({"creatorType": "author", "firstName": "JA", "lastName": "Smith"}, item["creators"])
        self.assertEqual(papers.get(self.pid)["zotero_key"], "ABCD1234")

    def test_a_paper_already_pushed_is_not_pushed_again(self):
        zot = FakeZotero()
        zotero_sync.push([self.pid], factory=lambda cfg: zot)
        again = zotero_sync.push([self.pid], factory=lambda cfg: zot)
        self.assertEqual(again[0]["status"], "exists")
        self.assertEqual(len(zot.created), 1)

    def test_a_refused_item_is_reported_with_zoteros_reason(self):
        out = zotero_sync.push([self.pid], factory=lambda cfg: FakeZotero(fail_create=True))
        self.assertEqual(out[0]["status"], "failed")
        self.assertIn("Invalid DOI", out[0]["message"])
        self.assertEqual(papers.get(self.pid)["zotero_key"], "")

    def test_a_saved_pdf_is_attached_to_the_item(self):
        papers.save_pdf(self.pid, PDF, "upload")
        zot = FakeZotero()
        out = zotero_sync.push([self.pid], factory=lambda cfg: zot)
        self.assertIn("PDF is attached", out[0]["message"])
        self.assertEqual(zot.attached[0][1], "ABCD1234")
        self.assertTrue(zot.attached[0][0][0].endswith(".pdf"))

    def test_a_failed_attachment_does_not_undo_the_push(self):
        papers.save_pdf(self.pid, PDF, "upload")
        out = zotero_sync.push([self.pid], factory=lambda cfg: FakeZotero(fail_attach=True))
        self.assertEqual(out[0]["status"], "pushed")
        self.assertIn("could not be attached", out[0]["message"])

    def test_nothing_is_pushed_without_a_key(self):
        papers.save_config({"zotero": {"library_id": "", "api_key": ""}})
        with self.assertRaises(ValueError):
            zotero_sync.push([self.pid], factory=lambda cfg: FakeZotero())

    def test_the_connection_test_reports_a_refused_key(self):
        class Refusing(FakeZotero):
            def key_info(self):
                raise RuntimeError("403 Forbidden")

        with self.assertRaises(ValueError) as cm:
            zotero_sync.test_connection(factory=lambda cfg: Refusing())
        self.assertIn("403", str(cm.exception))
        self.assertTrue(zotero_sync.test_connection(factory=lambda cfg: FakeZotero())["ok"])


if __name__ == "__main__":
    unittest.main()
