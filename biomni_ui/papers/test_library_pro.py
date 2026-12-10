"""The reference-manager features of the paper library: editing fields, ratings, CSL-JSON and auto-detected import, selected-paper export with
volume/issue/pages in the styles, search across abstract and saved text, and pulling a Zotero library in."""

import json
import tempfile
import unittest
from pathlib import Path

from biomni_ui.papers import citation_styles, paper_import, papers, zotero_sync
from biomni_ui.store import notes

CSL = json.dumps([
    {"id": "a", "type": "article-journal", "title": "Stability of tLNP", "author": [{"family": "Smith", "given": "John A"}, {"family": "Lee", "given": "K"}],
     "container-title": "Nature Biotechnology", "issued": {"date-parts": [[2025]]}, "volume": "43", "issue": "2", "page": "100-110",
     "DOI": "10.1000/Abc.1", "abstract": "We show that the particles keep potency for thirty days."},
    {"id": "b", "type": "article-journal", "title": "A second paper", "author": [{"literal": "The Consortium"}], "issued": {"date-parts": [[2024]]}},
])


class FakeZotero:
    def __init__(self, items):
        self.items = items
        self.calls = []

    def top(self, limit=100, start=0, **_):
        self.calls.append((limit, start))
        return self.items[start:start + limit]


class FakeZoteroFiles:
    """A Zotero library with one article, a PDF stored in Zotero for it, and a linked file Zotero does not store."""

    def __init__(self, pdf=b"%PDF-1.4 fake"):
        self.pdf = pdf
        self.article = {"key": "ART00001", "data": {"itemType": "journalArticle", "title": "With a PDF", "creators": [], "DOI": "10.5678/pdf"}}
        self.attachments = [
            {"key": "ATT00001", "data": {"itemType": "attachment", "contentType": "application/pdf", "linkMode": "imported_file", "parentItem": "ART00001"}},
            {"key": "ATT00002", "data": {"itemType": "attachment", "contentType": "application/pdf", "linkMode": "linked_file", "parentItem": "OTHER000"}},
        ]
        self.downloaded = []

    def top(self, limit=100, start=0, **_):
        return [self.article][start:start + limit]

    def items(self, itemType="", limit=100, start=0, **_):
        return self.attachments[start:start + limit] if itemType == "attachment" else []

    def file(self, key):
        self.downloaded.append(key)
        return self.pdf


class Pro(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved = notes.STORE
        self._cfg = papers.CONFIG_FILE
        notes.STORE = Path(self._tmp.name) / "db" / "app.db"
        papers.CONFIG_FILE = Path(self._tmp.name) / "cfg.json"
        papers.set_context("", "")

    def tearDown(self):
        notes.STORE = self._saved
        papers.CONFIG_FILE = self._cfg
        self._tmp.cleanup()

    def _import(self):
        out = paper_import.import_records(paper_import.parse("auto", CSL), label="test.json")
        return out, papers.list_papers()

    def test_csl_json_is_detected_and_keeps_every_field(self):
        out, rows = self._import()
        self.assertEqual((out["added"], out["total"]), (2, 2))
        first = next(r for r in rows if r["title"] == "Stability of tLNP")
        self.assertEqual((first["volume"], first["issue"], first["pages"], first["year"], first["doi"]), ("43", "2", "100-110", "2025", "10.1000/abc.1"))
        self.assertIn("potency", first["abstract"])
        self.assertIn("John A Smith", first["authors"])

    def test_importing_the_same_file_twice_saves_nothing_new(self):
        self._import()
        out = paper_import.import_records(paper_import.parse("csljson", CSL))
        self.assertEqual((out["added"], out["existed"]), (0, 2))
        self.assertEqual(len(papers.list_papers()), 2)

    def test_format_that_cannot_be_told_is_refused(self):
        with self.assertRaises(ValueError):
            paper_import.parse("auto", "just some words")

    def test_ris_and_bibtex_bring_the_abstract_pages_and_keywords(self):
        ris = "TY  - JOUR\nTI  - A title\nAU  - Smith, John\nJO  - Cell\nPY  - 2020\nVL  - 7\nIS  - 3\nSP  - 11\nEP  - 19\nAB  - The abstract.\nKW  - alpha\nKW  - beta\nER  - \n"
        rec = paper_import.parse("ris", ris)[0]
        self.assertEqual((rec["volume"], rec["issue"], rec["pages"], rec["abstract"], rec["tags"]), ("7", "3", "11-19", "The abstract.", ["alpha", "beta"]))
        bib = "@article{k, title={T}, author={Smith, J}, journal={Cell}, year={2020}, volume={7}, number={3}, pages={11--19}, abstract={An abstract}, keywords={a; b}}"
        rec = paper_import.parse("bibtex", bib)[0]
        self.assertEqual((rec["volume"], rec["issue"], rec["pages"], rec["tags"]), ("7", "3", "11-19", ["a", "b"]))
        saved = paper_import.import_records([rec])
        self.assertEqual(saved["added"], 1)
        self.assertEqual(papers.list_papers()[0]["tags"], ["a", "b"])

    def test_fields_and_rating_can_be_edited_and_are_checked(self):
        _, rows = self._import()
        pid = rows[0]["id"]
        edited = papers.update(pid, fields={"title": "  New   title ", "year": "2021", "doi": "https://doi.org/10.1/X", "pages": "5-9"}, rating=4)
        self.assertEqual((edited["title"], edited["year"], edited["doi"], edited["pages"], edited["rating"]), ("New title", "2021", "10.1/x", "5-9", 4))
        for bad in ({"year": "21"}, {"title": " "}, {"id": "x"}):
            with self.assertRaises(ValueError):
                papers.update(pid, fields=bad)
        with self.assertRaises(ValueError):
            papers.update(pid, rating=6)
        with self.assertRaises(ValueError):
            papers.update(pid, rating=True)

    def test_search_reads_the_abstract_and_the_doi_and_the_year(self):
        self._import()
        self.assertEqual([p["title"] for p in papers.list_papers(query="thirty days")], ["Stability of tLNP"])
        self.assertEqual(len(papers.list_papers(query="10.1000/abc")), 1)
        self.assertEqual([p["title"] for p in papers.list_papers(query="2024")], ["A second paper"])

    def test_full_text_search_goes_through_the_knowledge_base_index(self):
        _, rows = self._import()
        pid = next(r["id"] for r in rows if r["title"] == "Stability of tLNP")
        papers.update(pid, note="remember the lyophilisation protocol")
        found = papers.list_papers(query="lyophilisation", fulltext=True)
        self.assertEqual([p["id"] for p in found], [pid])
        self.assertEqual(papers.list_papers(query="nothingmatches", fulltext=True), [])

    def test_export_of_the_chosen_papers_keeps_their_order_and_the_new_fields(self):
        _, rows = self._import()
        a = next(r["id"] for r in rows if r["title"] == "Stability of tLNP")
        b = next(r["id"] for r in rows if r["title"] == "A second paper")
        text, _, _ = papers.export("ris", ids=[b, a])
        self.assertLess(text.index("A second paper"), text.index("Stability of tLNP"))
        self.assertIn("VL  - 43", text)
        self.assertIn("SP  - 100", text)
        bib, _, _ = papers.export("bibtex", ids=[a])
        self.assertIn("pages = {100--110}", bib)
        self.assertNotIn("A second paper", bib)
        self.assertEqual(papers.export("ris", ids=[])[0], "")
        csl = json.loads(papers.export("csl", ids=[a])[0])
        self.assertEqual((csl[0]["volume"], csl[0]["page"]), ("43", "100-110"))

    def test_styles_write_volume_issue_and_pages_when_the_library_has_them(self):
        _, rows = self._import()
        p = next(r for r in rows if r["title"] == "Stability of tLNP")
        self.assertIn("Nature Biotechnology, 43(2), 100", citation_styles.apa([p]))
        self.assertIn("vol. 43, no. 2, pp. 100-110, 2025", citation_styles.ieee([p]))
        self.assertIn("2025;43(2):100-110.", citation_styles.vancouver([p]))
        self.assertIn("Nature Biotechnology, 43(2), pp. 100-110.", citation_styles.harvard([p]))
        bare = dict(p, volume="", issue="", pages="")
        self.assertIn("Nature Biotechnology.", citation_styles.apa([bare]))

    def test_zotero_pull_saves_new_items_keeps_the_key_and_skips_attachments(self):
        papers.save_config({"zotero": {"library_id": "123456", "library_type": "user", "api_key": "KEY0000000000001234"}})
        items = [
            {"key": "AAAA1111", "data": {"itemType": "journalArticle", "title": "From Zotero", "creators": [{"creatorType": "author", "firstName": "Ann", "lastName": "Roe"}],
                                           "publicationTitle": "Science", "date": "2022-05-01", "DOI": "10.5/z", "abstractNote": "An abstract", "volume": "9",
                                           "issue": "1", "pages": "3-4", "tags": [{"tag": "tLNP"}]}},
            {"key": "BBBB2222", "data": {"itemType": "attachment", "title": "snapshot.pdf"}},
            {"key": "CCCC3333", "data": {"itemType": "note", "note": "x"}},
        ]
        zot = FakeZotero(items)
        out = zotero_sync.pull(50, factory=lambda cfg: zot)
        self.assertEqual((out["added"], out["total"]), (1, 1))
        row = papers.list_papers()[0]
        self.assertEqual((row["title"], row["zotero_key"], row["journal"], row["year"], row["tags"], row["volume"]), ("From Zotero", "AAAA1111", "Science", "2022", ["tLNP"], "9"))
        again = zotero_sync.pull(50, factory=lambda cfg: zot)
        self.assertEqual((again["added"], again["existed"]), (0, 1))
        self.assertEqual(len(papers.list_papers()), 1)

    def test_zotero_pull_can_bring_the_pdfs_zotero_stores(self):
        papers.save_config({"zotero": {"library_id": "123456", "library_type": "user", "api_key": "KEY0000000000001234"}})
        zot = FakeZoteroFiles()
        out = zotero_sync.pull(10, factory=lambda cfg: zot)
        self.assertNotIn("pdfs", out)  # not asked for: nothing is downloaded
        self.assertEqual(zot.downloaded, [])
        out = zotero_sync.pull(10, factory=lambda cfg: zot, with_pdfs=True)
        self.assertEqual(out["pdfs"], {"saved": 1, "failed": 0})
        self.assertEqual(zot.downloaded, ["ATT00001"])  # the linked file is not downloaded
        self.assertTrue(papers.list_papers()[0]["has_pdf"])
        again = zotero_sync.pull(10, factory=lambda cfg: zot, with_pdfs=True)
        self.assertEqual(again["pdfs"], {"saved": 0, "failed": 0})  # a paper that has its PDF is left alone
        self.assertEqual(zot.downloaded, ["ATT00001"])

    def test_a_download_that_is_not_a_pdf_is_counted_and_the_paper_is_kept(self):
        papers.save_config({"zotero": {"library_id": "123456", "library_type": "user", "api_key": "KEY0000000000001234"}})
        out = zotero_sync.pull(10, factory=lambda cfg: FakeZoteroFiles(pdf=b"<html>"), with_pdfs=True)
        self.assertEqual((out["added"], out["pdfs"]), (1, {"saved": 0, "failed": 1}))
        self.assertFalse(papers.list_papers()[0]["has_pdf"])

    def test_zotero_pull_needs_the_key_and_reports_a_failing_library(self):
        with self.assertRaises(ValueError):
            zotero_sync.pull(10, factory=lambda cfg: FakeZotero([]))
        papers.save_config({"zotero": {"library_id": "1", "library_type": "user", "api_key": "KEY0000000000001234"}})

        class Broken:
            def top(self, **_):
                raise RuntimeError("403 forbidden")

        with self.assertRaises(ValueError) as ctx:
            zotero_sync.pull(10, factory=lambda cfg: Broken())
        self.assertIn("403", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
