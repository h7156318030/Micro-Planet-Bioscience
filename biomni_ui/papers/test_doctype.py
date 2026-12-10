"""The kind of a reference (book, chapter, thesis, conference paper, preprint) is kept, exported and cited as that kind."""

import json
import tempfile
import unittest
from pathlib import Path

from biomni_ui.agent import refs
from biomni_ui.papers import csl_render, doctype, paper_import, papers, zotero_sync
from biomni_ui.store import notes

RIS = """TY  - BOOK
TI  - Cell Therapy Manufacturing
AU  - Smith, John A.
PB  - Academic Press
PY  - 2019
ER  -

TY  - CHAP
TI  - Potency assays
AU  - Lee, K
T2  - Handbook of Cell Therapy
PB  - Elsevier
PY  - 2020
SP  - 11
EP  - 30
ER  -

TY  - CONF
TI  - A fast assay
AU  - Wu, H
T2  - Proceedings of the Cell Therapy Society
PY  - 2021
ER  -

TY  - THES
TI  - Viral vectors
AU  - Zhang, Wei
T2  - University of Oxford
PY  - 2018
ER  -
"""


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved = notes.STORE
        notes.STORE = Path(self._tmp.name) / "db" / "app.db"
        papers.set_context("", "")

    def tearDown(self):
        notes.STORE = self._saved
        self._tmp.cleanup()

    def import_ris(self):
        paper_import.import_records(paper_import.parse("ris", RIS))
        return {p["title"]: p for p in papers.list_papers()}


class Mapping(unittest.TestCase):
    def test_every_format_names_the_same_kinds(self):
        self.assertEqual([doctype.from_ris(x) for x in ("JOUR", "BOOK", "CHAP", "CONF", "THES", "RPRT", "ELEC", "PAT", "GEN")],
                         ["article-journal", "book", "chapter", "paper-conference", "thesis", "report", "webpage", "patent", "article-journal"])
        self.assertEqual([doctype.from_bibtex(x) for x in ("article", "inproceedings", "book", "incollection", "phdthesis", "techreport", "misc")],
                         ["article-journal", "paper-conference", "book", "chapter", "thesis", "report", "article-journal"])
        self.assertEqual(doctype.from_crossref("proceedings-article"), "paper-conference")
        self.assertEqual(doctype.from_crossref("posted-content"), "article")
        self.assertEqual(doctype.from_pubmed(["Journal Article", "Preprint"]), "article")
        self.assertEqual(doctype.from_pubmed(["Journal Article"]), "article-journal")
        self.assertEqual(doctype.from_zotero("bookSection"), "chapter")
        self.assertEqual(doctype.normal("nonsense"), "article-journal")

    def test_endnote_reference_types(self):
        import xml.etree.ElementTree as ET

        self.assertEqual(doctype.from_endnote(ET.fromstring('<ref-type name="Book">6</ref-type>')), "book")
        self.assertEqual(doctype.from_endnote(ET.fromstring('<ref-type name="Conference Proceedings">99</ref-type>')), "paper-conference")
        self.assertEqual(doctype.from_endnote(None), "article-journal")


class Lookup(unittest.TestCase):
    def test_crossref_brings_the_volume_pages_publisher_and_kind(self):
        rec = refs.parse_crossref({"message": {"title": ["T"], "author": [{"family": "Lee", "given": "K"}], "container-title": ["Handbook"], "issued": {"date-parts": [[2020]]},
                                               "DOI": "10.1/x", "volume": "3", "issue": "2", "page": "11-30", "publisher": "Elsevier", "type": "book-chapter"}})
        self.assertEqual((rec["doc_type"], rec["volume"], rec["issue"], rec["pages"], rec["publisher"]), ("chapter", "3", "2", "11-30", "Elsevier"))

    def test_pubmed_brings_the_volume_issue_and_pages(self):
        data = {"result": {"1": {"title": "T.", "authors": [{"name": "Smith JA"}], "fulljournalname": "J", "pubdate": "2020 Jan", "volume": "12", "issue": "4", "pages": "100-9",
                                 "pubtype": ["Journal Article"], "articleids": []}}}
        rec = refs.parse_pubmed(data, ["1"])[refs.key_of("pmid", "1")]
        self.assertEqual((rec["volume"], rec["issue"], rec["pages"], rec["doc_type"]), ("12", "4", "100-9", "article-journal"))


class Stored(Base):
    def test_import_keeps_the_kind_and_the_publisher(self):
        by = self.import_ris()
        self.assertEqual([by[t]["doc_type"] for t in ("Cell Therapy Manufacturing", "Potency assays", "A fast assay", "Viral vectors")],
                         ["book", "chapter", "paper-conference", "thesis"])
        self.assertEqual(by["Potency assays"]["publisher"], "Elsevier")
        self.assertEqual(by["Potency assays"]["journal"], "Handbook of Cell Therapy")

    def test_exports_write_the_kind(self):
        self.import_ris()
        bib = papers.export("bibtex")[0]
        for entry in ("@book{", "@incollection{", "@inproceedings{", "@phdthesis{"):
            self.assertIn(entry, bib)
        self.assertIn("booktitle = {Handbook of Cell Therapy}", bib)
        self.assertIn("school = {University of Oxford}", bib)
        ris = papers.export("ris")[0]
        for ty in ("TY  - BOOK", "TY  - CHAP", "TY  - CONF", "TY  - THES"):
            self.assertIn(ty, ris)
        csl = {i["title"]: i for i in json.loads(papers.export("csl")[0])}
        self.assertEqual(csl["Potency assays"]["type"], "chapter")
        self.assertEqual(csl["Cell Therapy Manufacturing"]["publisher"], "Academic Press")
        gbt = papers.export("gbt")[0]
        self.assertIn("[M]", gbt)
        self.assertIn("[D]", gbt)

    def test_the_type_can_be_corrected(self):
        pid = papers.list_papers()[0]["id"] if papers.list_papers() else None
        self.assertIsNone(pid)
        by = self.import_ris()
        pid = by["A fast assay"]["id"]
        self.assertEqual(papers.update(pid, fields={"doc_type": "report"})["doc_type"], "report")
        with self.assertRaises(ValueError):
            papers.update(pid, fields={"doc_type": "nonsense"})

    def test_zotero_items_take_the_type_and_the_container_field(self):
        by = self.import_ris()
        template = type("Z", (), {"item_template": staticmethod(lambda k: {"itemType": k, "creators": [], "tags": [], "publisher": "", "pages": "", "bookTitle": ""})})()
        item = zotero_sync.item_for(by["Potency assays"], template)
        self.assertEqual((item["itemType"], item["bookTitle"], item["publisher"], item["pages"]), ("bookSection", "Handbook of Cell Therapy", "Elsevier", "11-30"))
        record = zotero_sync._record_of({"key": "K", "data": {"itemType": "thesis", "title": "T", "university": "Oxford", "creators": []}})
        self.assertEqual((record["doc_type"], record["journal"]), ("thesis", "Oxford"))


@unittest.skipUnless(csl_render.available(), "citeproc-py is not installed")
class Citation(Base):
    def test_a_book_and_a_chapter_are_cited_as_such(self):
        by = self.import_ris()
        book = csl_render.render([by["Cell Therapy Manufacturing"]], "apa")[0]
        self.assertIn("Academic Press", book)
        self.assertNotIn("<i>", book)
        chapter = csl_render.render([by["Potency assays"]], "apa")[0]
        self.assertIn("In ", chapter)
        self.assertIn("Handbook of Cell Therapy", chapter)
        self.assertIn("Elsevier", chapter)


if __name__ == "__main__":
    unittest.main()
