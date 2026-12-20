"""Full text: the chain of open-access sources, the automatic and batch lookups, the PDF folder, and matching PDFs the person already has."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.agent import refs
from biomni_ui.papers import papers, papers_match
from biomni_ui.store import libraries, notes

try:
    import fitz  # noqa: F401
    _HAS_FITZ = True
except ImportError:
    _HAS_FITZ = False

PDF = b"%PDF-1.4\n%fake\n" + b"x" * 300


class Resolver:
    def __init__(self, records):
        self.records = records

    def resolve(self, items):
        out = {}
        for i in items:
            key = refs.key_of(i["kind"], i["id"])
            if key in self.records:
                out[key] = self.records[key]
        return out


REC = {"title": "In vivo base editing rescues hearing", "authors": "Smith JA, Lee K", "journal": "Nat", "year": "2025", "doi": "10.1000/abc", "kind": "paper"}


def make_pdf(text: str) -> bytes:
    import fitz

    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 100), text)
    data = doc.tobytes()
    doc.close()
    return data


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self._tmp.name)
        self._saved = (notes.STORE, papers.PDF_DIR, papers.CONFIG_FILE, libraries.ROOT_FILE, papers.TEXT_DIR)
        notes.STORE = self.root / "db" / "app.db"
        papers.PDF_DIR = self.root / "pdf"
        papers.TEXT_DIR = self.root / "text"
        papers.CONFIG_FILE = self.root / "cfg.json"
        libraries.ROOT_FILE = self.root / "library_root.json"
        self.pid = papers.add(Resolver({"doi:10.1000/abc": REC}), "10.1000/abc")["paper"]["id"]

    def tearDown(self):
        notes.STORE, papers.PDF_DIR, papers.CONFIG_FILE, libraries.ROOT_FILE, papers.TEXT_DIR = self._saved
        self._tmp.cleanup()

    def fetch(self, json_by_host: dict, pdf_urls: set, email: str = ""):
        calls = []

        def fake_json(url):
            calls.append(url)
            for host, body in json_by_host.items():
                if host in url:
                    return body
            return None

        def fake_bytes(url):
            calls.append(url)
            return (200, PDF, "application/pdf") if url in pdf_urls else (403, b"", "text/html")

        with mock.patch.object(papers, "FETCH_JSON", fake_json), mock.patch.object(papers, "FETCH_BYTES", fake_bytes):
            return papers.fetch_pdf(self.pid, unpaywall_email=email), calls


class Chain(Base):
    def test_openalex_gives_the_publishers_own_open_copy_when_europe_pmc_has_none(self):
        res, calls = self.fetch({"openalex": {"best_oa_location": {"is_oa": True, "pdf_url": "https://pub.example/a.pdf"}}}, {"https://pub.example/a.pdf"})
        self.assertTrue(res["ok"])
        self.assertEqual((res["source"], res["source_name"], res["kind"]), ("openalex", "OpenAlex", "pdf"))
        paper = papers.get(self.pid)
        self.assertTrue(paper["has_pdf"])
        self.assertTrue(paper["pdf_path"].startswith("Smith_2025_") and paper["pdf_path"].endswith("_DOI-abc.pdf"), paper["pdf_path"])  # author, year, identifier (pdf_names.py)
        self.assertTrue((papers.pdf_dir() / paper["pdf_path"]).is_file())

    def test_semantic_scholar_and_preprint_servers_are_tried_after(self):
        res, _ = self.fetch({"semanticscholar": {"openAccessPdf": {"url": "https://s2.example/p.pdf"}, "externalIds": {}}}, {"https://s2.example/p.pdf"})
        self.assertEqual(res["source"], "semanticscholar")
        preprint = {**REC, "doi": "10.1101/2025.01.01.000001", "title": "A preprint"}
        self.pid = papers.add(Resolver({"doi:10.1101/2025.01.01.000001": preprint}), "10.1101/2025.01.01.000001")["paper"]["id"]
        res, _ = self.fetch({}, {"https://www.biorxiv.org/content/10.1101/2025.01.01.000001v1.full.pdf"})
        self.assertEqual(res["source"], "biorxiv")

    def test_a_failure_says_what_each_source_said_and_gives_the_paper_address(self):
        res, _ = self.fetch({"openalex": {"best_oa_location": {"is_oa": True, "pdf_url": "https://pub.example/a.pdf"}}}, set())
        self.assertFalse(res["ok"])
        self.assertIn("OpenAlex: HTTP 403", res["message"])
        self.assertEqual(res["landing_url"], "https://doi.org/10.1000/abc")
        paper = papers.get(self.pid)
        self.assertGreater(paper["ft_checked"], 0)
        self.assertEqual(paper["ft_landing"], "https://doi.org/10.1000/abc")

    def test_unpaywall_is_asked_only_with_an_email(self):
        loc = {"best_oa_location": {"url_for_pdf": "https://oa.example/p.pdf"}}
        _, calls = self.fetch({"unpaywall": loc}, {"https://oa.example/p.pdf"}, email="")
        self.assertFalse(any("unpaywall" in c for c in calls))
        res, calls = self.fetch({"unpaywall": loc}, {"https://oa.example/p.pdf"}, email="reader@example.org")
        self.assertEqual(res["source"], "unpaywall")


class Auto(Base):
    def test_a_saved_paper_gets_its_full_text_looked_for_only_when_the_switch_is_on_and_the_server_is_running(self):
        self.assertFalse(papers.auto_find(self.pid))  # tests and a stopped server: off
        papers.AUTO_DISABLED = False
        try:
            papers.save_config({"auto_fulltext": False})
            self.assertFalse(papers.auto_find(self.pid))
            papers.save_config({"auto_fulltext": True})
            started = []
            with mock.patch("threading.Thread", lambda target, **kw: mock.Mock(start=lambda: started.append(target))):
                self.assertTrue(papers.auto_find(self.pid))
            self.assertEqual(len(started), 1)
        finally:
            papers.AUTO_DISABLED = True

    def test_the_batch_goes_through_the_papers_without_full_text(self):
        papers.save_pdf(self.pid, PDF, "upload")
        other = papers.add(Resolver({"doi:10.1000/def": {**REC, "doi": "10.1000/def", "title": "Another paper on editing"}}), "10.1000/def")["paper"]["id"]
        self.assertEqual(papers.missing_fulltext(), [other])
        seen = []
        with mock.patch.object(papers, "fetch_pdf", side_effect=lambda pid, email: seen.append(pid) or {"ok": False}):
            with mock.patch("threading.Thread", lambda target, **kw: mock.Mock(start=target)):
                papers.start_batch()
        self.assertEqual(seen, [other])
        self.assertEqual((papers.BATCH["done"], papers.BATCH["failed"], papers.BATCH["running"]), (1, 1, False))

    def test_a_pdf_can_be_attached_from_its_address(self):
        with mock.patch.object(papers, "FETCH_BYTES", lambda url: (200, PDF, "application/pdf")):
            self.assertTrue(papers.attach_from_url(self.pid, "https://pub.example/x.pdf")["has_pdf"])
        with mock.patch.object(papers, "FETCH_BYTES", lambda url: (403, b"", "")):
            with self.assertRaises(ValueError):
                papers.attach_from_url(self.pid, "https://pub.example/x.pdf")
        with self.assertRaises(ValueError):
            papers.attach_from_url(self.pid, "not an address")


class Folder(Base):
    def test_the_pdf_folder_can_be_chosen_and_the_pdfs_move_with_it(self):
        default = self.root / "default"
        default.mkdir()
        (default / "a.pdf").write_bytes(PDF)
        with mock.patch.object(papers, "_DEFAULT_PDF_DIR", default), mock.patch.object(papers, "PDF_DIR", default):
            libraries.set_extra_path("paper_pdfs", str(self.root / "chosen"))
            self.assertEqual(papers.pdf_dir(), self.root / "chosen")
            self.assertTrue((self.root / "chosen" / "a.pdf").is_file())  # copied
            self.assertIn("paper_pdfs", [e["id"] for e in libraries.paths()["extras"]])
            libraries.set_extra_path("paper_pdfs", "")  # back to the default
            self.assertEqual(papers.pdf_dir(), default)


@unittest.skipUnless(_HAS_FITZ, "pymupdf/fitz (_extra DLL) cannot load in this environment")
class Match(Base):
    def test_a_pdf_is_matched_by_the_doi_it_carries(self):
        res = papers_match.import_pdf("download (3).pdf", make_pdf("Some article  doi:10.1000/ABC  Nature 2025"), create=False)
        self.assertEqual((res["status"], res["by"]), ("attached", "doi"))
        self.assertTrue(papers.get(self.pid)["has_pdf"])
        again = papers_match.import_pdf("copy.pdf", make_pdf("doi:10.1000/abc"), create=False)
        self.assertEqual(again["status"], "has_pdf")  # a paper that has one keeps it

    def test_a_pdf_is_matched_by_a_title_in_its_name(self):
        res = papers_match.import_pdf("In vivo base editing rescues hearing - Smith 2025.pdf", make_pdf("body text only"), create=False)
        self.assertEqual((res["status"], res["by"]), ("attached", "name"))

    def test_a_pdf_with_a_doi_the_library_lacks_is_added_as_a_paper_when_asked(self):
        other = {"title": "A new paper", "authors": "Wu X", "journal": "Cell", "year": "2024", "doi": "10.2000/new", "kind": "paper"}
        pdf = make_pdf("doi:10.2000/new")
        with mock.patch.object(papers, "default_resolver", return_value=Resolver({"doi:10.2000/new": other})):
            self.assertEqual(papers_match.import_pdf("n.pdf", pdf, create=False)["status"], "unmatched")
            res = papers_match.import_pdf("n.pdf", pdf, create=True)
        self.assertEqual(res["status"], "created")
        self.assertTrue(res["paper"]["has_pdf"])

    def test_a_folder_is_scanned_and_what_matches_nothing_is_listed(self):
        folder = self.root / "mine"
        (folder / "sub").mkdir(parents=True)
        (folder / "sub" / "a.pdf").write_bytes(make_pdf("doi:10.1000/abc"))
        (folder / "b.pdf").write_bytes(make_pdf("a paper about something else entirely, with no identifier"))
        (folder / "c.txt").write_text("not a pdf")
        out = papers_match.scan_folder(str(folder))
        self.assertEqual([m["name"] for m in out["matched"]], ["a.pdf"])
        self.assertEqual([u["name"] for u in out["unmatched"]], ["b.pdf"])
        with self.assertRaises(ValueError):
            papers_match.scan_folder("relative/path")

    def test_not_a_pdf_is_refused(self):
        self.assertEqual(papers_match.import_pdf("x.pdf", b"hello")["status"], "error")


class Links(Base):
    def test_an_article_page_points_to_its_pdf_by_the_publishers_meta_tag_or_a_link(self):
        page = '<html><head><meta name="citation_pdf_url" content="/content/a.pdf"></head></html>'
        self.assertEqual(papers.find_pdf_link(page, "https://pub.example/article/1"), "https://pub.example/content/a.pdf")
        self.assertEqual(papers.find_pdf_link('<a href="files/b.pdf?x=1">PDF</a>', "https://pub.example/article/1"), "https://pub.example/article/files/b.pdf?x=1")
        self.assertEqual(papers.find_pdf_link("<html>nothing</html>", "https://pub.example/"), "")

    def test_a_pdf_address_or_a_page_with_a_pdf_link_is_downloaded_and_a_login_page_says_so(self):
        pages = {"https://pub.example/a.pdf": (200, PDF, "application/pdf"),
                 "https://pub.example/art": (200, b'<meta name="citation_pdf_url" content="https://pub.example/a.pdf">', "text/html"),
                 "https://pub.example/login": (200, b"<html>please sign in</html>", "text/html"),
                 "https://pub.example/locked": (403, b"", "text/html")}
        with mock.patch.object(papers, "FETCH_BYTES", lambda url: pages.get(url, (404, b"", ""))):
            self.assertEqual(papers.download_pdf("https://pub.example/a.pdf"), PDF)
            self.assertEqual(papers.download_pdf("https://pub.example/art"), PDF)
            with self.assertRaisesRegex(ValueError, "no PDF link"):
                papers.download_pdf("https://pub.example/login")
            with self.assertRaisesRegex(ValueError, "HTTP 403"):
                papers.download_pdf("https://pub.example/locked")
            with self.assertRaises(ValueError):
                papers.download_pdf("not an address")

    @unittest.skipUnless(_HAS_FITZ, "pymupdf/fitz (_extra DLL) cannot load in this environment")
    def test_pasted_links_are_attached_to_their_papers_by_the_doi_in_the_pdf(self):
        pdf = make_pdf("Some article  doi:10.1000/abc  Nature 2025")
        text = "see https://pub.example/a.pdf and\nhttps://pub.example/missing.pdf please"
        pages = {"https://pub.example/a.pdf": (200, pdf, "application/pdf")}
        with mock.patch.object(papers, "FETCH_BYTES", lambda url: pages.get(url, (404, b"", ""))):
            out = papers_match.import_links(text)
        self.assertEqual([(r["url"], r["status"]) for r in out], [("https://pub.example/a.pdf", "attached"), ("https://pub.example/missing.pdf", "error")])
        self.assertTrue(papers.get(self.pid)["has_pdf"])
        self.assertEqual(papers_match.import_links("no address here"), [])


if __name__ == "__main__":
    unittest.main()
