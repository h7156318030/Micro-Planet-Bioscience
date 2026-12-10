import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.store import notes
from biomni_ui.papers import papers
from biomni_ui.agent import refs

PDF = b"%PDF-1.4\n%fake\n" + b"x" * 200


class FakeResolver:
    def __init__(self, records):
        self.records = records

    def resolve(self, items):
        out = {}
        for it in items:
            k = refs.key_of(it["kind"], it["id"])
            if k in self.records:
                out[k] = self.records[k]
        return out


ONE = {"title": "tLNP stability", "authors": "Smith JA, Lee K", "journal": "Nat", "year": "2025", "doi": "10.1000/one", "kind": "paper"}
TWO = {"title": "Lipid nanoparticle dosing", "authors": "Park M", "journal": "Cell", "year": "2024", "doi": "10.1000/two", "kind": "paper"}


class Levels(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved = notes.STORE
        self._pdf, self._cfg = papers.PDF_DIR, papers.CONFIG_FILE
        notes.STORE = Path(self._tmp.name) / "db" / "app.db"
        papers.PDF_DIR = Path(self._tmp.name) / "pdf"
        papers.CONFIG_FILE = Path(self._tmp.name) / "cfg.json"
        self.resolver = FakeResolver({"pmid:11111111": ONE, "doi:10.1000/two": TWO})

    def tearDown(self):
        notes.STORE = self._saved
        papers.PDF_DIR, papers.CONFIG_FILE = self._pdf, self._cfg
        self._tmp.cleanup()

    def test_a_paper_saved_in_a_conversation_is_in_the_library_and_in_that_conversation_only(self):
        pid = papers.add(self.resolver, "11111111", conversation_id="c1", project_id="p1")["paper"]["id"]
        papers.add(self.resolver, "doi:10.1000/two", conversation_id="c2", project_id="p1")
        self.assertEqual(papers.counts()["all"], 2)  # the whole library has both
        self.assertEqual([p["id"] for p in papers.list_papers(level="conversation", ref_id="c1")], [pid])
        self.assertEqual(len(papers.list_papers(level="project", ref_id="p1")), 2)  # both were saved in project p1
        self.assertEqual(papers.list_papers(level="project", ref_id="p2"), [])
        self.assertEqual(papers.counts(level="conversation", ref_id="c2")["all"], 1)
        self.assertEqual(sorted((x["level"], x["ref_id"]) for x in papers.links_of(pid)), [("conversation", "c1"), ("project", "p1")])

    def test_saving_again_from_another_conversation_links_it_without_duplicating(self):
        papers.add(self.resolver, "11111111", conversation_id="c1")
        again = papers.add(self.resolver, "11111111", conversation_id="c9")
        self.assertTrue(again["existed"])
        self.assertEqual(papers.counts()["all"], 1)
        self.assertEqual(papers.counts(level="conversation", ref_id="c9")["all"], 1)

    def test_unlink_removes_only_the_link(self):
        pid = papers.add(self.resolver, "11111111", conversation_id="c1")["paper"]["id"]
        self.assertTrue(papers.unlink(pid, "conversation", "c1"))
        self.assertEqual(papers.list_papers(level="conversation", ref_id="c1"), [])
        self.assertIsNotNone(papers.get(pid))

    def test_a_link_must_name_a_project_or_a_conversation(self):
        pid = papers.add(self.resolver, "11111111")["paper"]["id"]
        with self.assertRaises(ValueError):
            papers.link(pid, "folder", "x")

    def test_the_agent_saves_several_identifiers_at_once_and_reports_each(self):
        papers.set_context("c7", "p7")
        try:
            out = papers.agent_save(self.resolver, "11111111\n10.1000/two\n10.9999/missing")
        finally:
            papers.set_context("", "")
        self.assertIn("2 of 3 saved", out)
        self.assertIn("linked to this conversation and project", out)
        self.assertIn("not saved, 10.9999/missing", out)
        self.assertEqual(len(papers.list_papers(level="conversation", ref_id="c7")), 2)

    def test_the_agent_lists_this_conversation_first(self):
        papers.add(self.resolver, "11111111", conversation_id="c1")
        papers.add(self.resolver, "doi:10.1000/two")
        papers.set_context("c1", "")
        try:
            listed = papers.agent_list("", "")
        finally:
            papers.set_context("", "")
        self.assertIn("tLNP stability", listed)
        self.assertNotIn("Lipid nanoparticle dosing", listed)
        papers.set_context("c1", "")
        try:
            self.assertNotIn("Lipid nanoparticle dosing", papers.agent_list("", "", scope="conversation"))
        finally:
            papers.set_context("", "")
        self.assertIn("no conversation", papers.agent_list("", "", scope="conversation"))

    def test_batch_import_gives_one_result_per_identifier_and_keeps_going(self):
        res = papers.add_many(self.resolver, ["11111111", "not an id", "10.1000/two", "11111111"], conversation_id="c3")
        self.assertEqual([r["status"] for r in res], ["added", "error", "added", "existed"])
        self.assertIn("not a PMID", res[1]["error"])
        self.assertEqual(papers.counts(level="conversation", ref_id="c3")["all"], 2)

    def test_a_pasted_list_is_split_into_identifiers(self):
        self.assertEqual(papers.split_identifiers("11111111, 10.1/x\n10.1000/two; 11111111"), ["11111111", "10.1/x", "10.1000/two"])


class FullText(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved = notes.STORE
        self._pdf, self._cfg = papers.PDF_DIR, papers.CONFIG_FILE
        notes.STORE = Path(self._tmp.name) / "db" / "app.db"
        papers.PDF_DIR = Path(self._tmp.name) / "pdf"
        papers.CONFIG_FILE = Path(self._tmp.name) / "cfg.json"
        self.resolver = FakeResolver({"pmid:11111111": ONE})
        self.pid = papers.add(self.resolver, "11111111")["paper"]["id"]

    def tearDown(self):
        notes.STORE = self._saved
        papers.PDF_DIR, papers.CONFIG_FILE = self._pdf, self._cfg
        self._tmp.cleanup()

    def test_europe_pmc_open_access_pdf_is_saved_and_linked_to_the_paper(self):
        def fake_json(url):
            return {"resultList": {"result": [{"pmcid": "PMC123456"}]}}

        def fake_bytes(url):
            self.assertIn("PMC123456", url)
            return 200, PDF, "application/pdf"

        with mock.patch.object(papers, "FETCH_JSON", fake_json), mock.patch.object(papers, "FETCH_BYTES", fake_bytes):
            res = papers.fetch_pdf(self.pid)
        self.assertTrue(res["ok"])
        self.assertEqual(res["source"], "europepmc")
        p = papers.get(self.pid)
        self.assertTrue(p["has_pdf"])
        self.assertEqual(p["pdf_source"], "europepmc")
        self.assertEqual(p["pmcid"], "PMC123456")
        self.assertEqual(papers.pdf_file(self.pid).read_bytes(), PDF)

    def test_unpaywall_is_used_only_with_an_email_address(self):
        calls = []

        def fake_json(url):
            calls.append(url)
            if "unpaywall" in url:
                return {"best_oa_location": {"url_for_pdf": "https://oa.example/paper.pdf"}}
            return {"resultList": {"result": []}}

        def fake_bytes(url):
            return (200, PDF, "application/pdf") if url.endswith(".pdf") else (404, b"", "")

        with mock.patch.object(papers, "FETCH_JSON", fake_json), mock.patch.object(papers, "FETCH_BYTES", fake_bytes):
            without = papers.fetch_pdf(self.pid, unpaywall_email="")
            self.assertFalse(without["ok"])
            self.assertIn("needs your email address", without["message"])
            self.assertFalse(any("unpaywall" in c for c in calls))  # no email, no call
            with_email = papers.fetch_pdf(self.pid, unpaywall_email="reader@example.org")
        self.assertTrue(with_email["ok"])
        self.assertEqual(with_email["source"], "unpaywall")
        self.assertTrue(any("email=reader%40example.org" in c for c in calls))

    def test_a_paper_with_a_pdf_is_not_fetched_again(self):
        papers.save_pdf(self.pid, PDF, "upload")
        with mock.patch.object(papers, "FETCH_JSON") as j:
            res = papers.fetch_pdf(self.pid)
        self.assertTrue(res["ok"])
        j.assert_not_called()

    def test_a_failed_attempt_keeps_the_reason_on_the_paper(self):
        with mock.patch.object(papers, "FETCH_JSON", lambda url: {"resultList": {"result": []}}), \
                mock.patch.object(papers, "FETCH_BYTES", lambda url: (404, b"", "")):
            res = papers.fetch_pdf(self.pid)
        self.assertFalse(res["ok"])
        self.assertIn("not in PubMed Central", res["message"])
        self.assertIn("not in PubMed Central", papers.get(self.pid)["pdf_note"])

    def test_without_a_pdf_the_article_text_from_pubmed_central_is_kept(self):
        xml = (b'<?xml version="1.0"?><article><front><article-meta><title-group><article-title>In vivo editing</article-title>'
               b'</title-group><abstract><p>' + b"Abstract text about editing outcomes in patients with keratitis. " * 3 +
               b'</p></abstract></article-meta></front><body><sec><p>' + b"Body paragraph describing the three treated patients and follow up. " * 3 +
               b'</p></sec></body></article>')

        def fake_json(url):
            return {"resultList": {"result": [{"pmcid": "PMC777"}]}}

        def fake_bytes(url):
            if "efetch" in url:
                self.assertIn("id=777", url)
                return 200, xml, "text/xml"
            return 403, b"", "text/html"  # the PDF endpoint refuses automated clients

        with mock.patch.object(papers, "FETCH_JSON", fake_json), mock.patch.object(papers, "FETCH_BYTES", fake_bytes):
            res = papers.fetch_pdf(self.pid)
        self.assertTrue(res["ok"])
        self.assertEqual(res["source"], "pmc_text")
        p = papers.get(self.pid)
        self.assertTrue(p["has_text"])
        self.assertFalse(p["has_pdf"])
        self.assertIn("In vivo editing", papers.text_file(self.pid).read_text(encoding="utf-8"))

    def test_an_upload_must_be_a_pdf(self):
        with self.assertRaises(ValueError):
            papers.save_pdf(self.pid, b"<html>not a pdf</html>", "upload")
        self.assertIsNone(papers.pdf_file(self.pid))
        papers.save_pdf(self.pid, PDF, "upload")
        self.assertTrue(papers.get(self.pid)["has_pdf"])

    def test_removing_a_paper_removes_its_pdf_and_its_text(self):
        papers.save_pdf(self.pid, PDF, "upload")
        papers.save_text(self.pid, "Some article text. " * 20, "pmc_text")
        path, text = papers.pdf_file(self.pid), papers.text_file(self.pid)
        self.assertTrue(papers.remove(self.pid))
        self.assertFalse(path.exists())
        self.assertFalse(text.exists())


class Config(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._cfg = papers.CONFIG_FILE
        papers.CONFIG_FILE = Path(self._tmp.name) / "cfg.json"

    def tearDown(self):
        papers.CONFIG_FILE = self._cfg
        self._tmp.cleanup()

    def test_the_zotero_key_is_never_returned_only_its_last_characters(self):
        papers.save_config({"zotero": {"library_id": "123456", "library_type": "user", "api_key": "SECRETKEY1234"}})
        view = papers.public_config()
        self.assertNotIn("SECRETKEY", json.dumps(view))
        self.assertTrue(view["zotero"]["api_key_set"])
        self.assertEqual(view["zotero"]["api_key_hint"], "…1234")
        papers.save_config({"zotero": {"library_id": "123456", "api_key": ""}})  # an empty key keeps the saved one
        self.assertEqual(papers.load_config()["zotero"]["api_key"], "SECRETKEY1234")

    def test_bad_values_are_refused(self):
        with self.assertRaises(ValueError):
            papers.save_config({"unpaywall_email": "not-an-email"})
        with self.assertRaises(ValueError):
            papers.save_config({"zotero": {"library_type": "team"}})
        with self.assertRaises(ValueError):
            papers.save_config({"zotero": {"library_id": "abc"}})


if __name__ == "__main__":
    unittest.main()
