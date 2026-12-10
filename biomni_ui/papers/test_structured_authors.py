"""Authors kept as data (family, particle, given) through import, edit, export, Zotero and the CSL engine."""

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from biomni_ui.papers import authors as AU
from biomni_ui.papers import csl_render, paper_import, papers, zotero_sync
from biomni_ui.store import notes

RIS = """TY  - JOUR
TI  - Regulatory perspective on potency assays
AU  - van den Bovenkamp, M
AU  - de Wolf, C
AU  - Le Blanc, K
AU  - The ATLAS Collaboration
JO  - Cytotherapy
PY  - 2017
ER  -
"""


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved = notes.STORE
        self._user_dir = csl_render.USER_DIR
        notes.STORE = Path(self._tmp.name) / "db" / "app.db"
        csl_render.USER_DIR = Path(self._tmp.name) / "csl"
        papers.set_context("", "")

    def tearDown(self):
        notes.STORE = self._saved
        csl_render.USER_DIR = self._user_dir
        self._tmp.cleanup()

    def import_ris(self):
        paper_import.import_records(paper_import.parse("auto", RIS))
        return papers.list_papers()[0]


class Import(Base):
    def test_ris_names_keep_the_particle_and_are_not_guesses(self):
        p = self.import_ris()
        people = p["author_list"]
        self.assertEqual([(a["particle"], a["family"], a["given"]) for a in people[:3]], [("van den", "Bovenkamp", "M"), ("de", "Wolf", "C"), ("", "Le Blanc", "K")])
        self.assertEqual(people[3]["literal"], "The ATLAS Collaboration")
        self.assertEqual(p["authors_unsure"], 0)
        self.assertEqual(p["authors"], "M van den Bovenkamp, C de Wolf, K Le Blanc, The ATLAS Collaboration")

    def test_bibtex_and_csl_json_keep_them_too(self):
        bib = "@article{k, title={T}, author={van den Bovenkamp, M and Smith, John A. and {The Consortium}}, year={2020}}"
        rec = paper_import.parse("bibtex", bib)[0]
        self.assertEqual([(a["particle"], a["family"], a["given"]) for a in rec["author_structs"][:2]], [("van den", "Bovenkamp", "M"), ("", "Smith", "John A.")])
        self.assertEqual(rec["author_structs"][2]["literal"], "The Consortium")
        csl = json.dumps([{"title": "T", "author": [{"family": "Bovenkamp", "given": "M", "non-dropping-particle": "van den"}], "issued": {"date-parts": [[2020]]}}])
        self.assertEqual(paper_import.parse("csljson", csl)[0]["author_structs"][0]["particle"], "van den")

    def test_a_name_without_a_comma_is_stored_as_a_guess(self):
        paper_import.import_records(paper_import.parse("ris", "TY  - JOUR\nTI  - T\nAU  - John Smith\nAU  - Lee, K\nER  - \n"))
        p = papers.list_papers()[0]
        self.assertEqual(p["authors_unsure"], 1)


class ExportAndEdit(Base):
    def test_exports_write_the_particle_with_the_family_name(self):
        p = self.import_ris()
        ris, _, _ = papers.export("ris", ids=[p["id"]])
        self.assertIn("AU  - van den Bovenkamp, M", ris)
        self.assertIn("AU  - Le Blanc, K", ris)
        bib, _, _ = papers.export("bibtex", ids=[p["id"]])
        self.assertIn("van den Bovenkamp, M and de Wolf, C and Le Blanc, K and {The ATLAS Collaboration}", bib)
        csl = json.loads(papers.export("csl", ids=[p["id"]])[0])[0]["author"]
        self.assertEqual(csl[0], {"family": "Bovenkamp", "given": "M", "non-dropping-particle": "van den"})
        self.assertEqual(csl[3], {"literal": "The ATLAS Collaboration"})

    def test_the_native_styles_also_read_the_split_names(self):
        from biomni_ui.papers import citation_styles

        p = self.import_ris()
        self.assertIn("van den Bovenkamp, M.", citation_styles.apa([p]))
        self.assertIn("Le Blanc, K.", citation_styles.apa([p]))

    def test_editing_the_authors_confirms_them_and_rewrites_the_text(self):
        paper_import.import_records(paper_import.parse("ris", "TY  - JOUR\nTI  - T\nAU  - John Smith\nER  - \n"))
        pid = papers.list_papers()[0]["id"]
        edited = papers.update(pid, fields={"authors": "Smith, John\nvan den Bovenkamp, M"})
        self.assertEqual(edited["authors_unsure"], 0)
        self.assertEqual(edited["authors"], "John Smith, M van den Bovenkamp")
        self.assertEqual(edited["author_list"][1]["particle"], "van den")

    def test_an_old_database_gets_the_split_authors_when_it_is_opened(self):
        db = papers._db()
        db.execute("INSERT INTO papers (id, key, title, authors, journal, year, doi, url, status, tags, note, added, updated) "
                   "VALUES ('old1','k1','Old','C de Wolf, Smith JA','J','2010','','','to_read','','',1,1)")
        db.execute("ALTER TABLE papers RENAME TO papers_new")
        db.execute("CREATE TABLE papers AS SELECT id, key, title, authors, journal, year, doi, url, status, tags, note, added, updated, pmcid, pdf_path, pdf_source, "
                   "pdf_note, zotero_key, text_path, trashed, abstract, volume, issue, pages, rating FROM papers_new")
        db.execute("DROP TABLE papers_new")
        db.commit()
        db.close()
        row = papers.get("old1")
        self.assertEqual([(a["particle"], a["family"], a["given"], a["guess"]) for a in row["author_list"]], [("de", "Wolf", "C", False), ("", "Smith", "JA", False)])


class Zotero(Base):
    def test_zotero_names_keep_the_particle_both_ways(self):
        item = {"key": "K1", "data": {"itemType": "journalArticle", "title": "T", "creators": [{"creatorType": "author", "firstName": "M", "lastName": "van den Bovenkamp"}]}}
        rec = zotero_sync._record_of(item)
        self.assertEqual(rec["author_structs"][0]["particle"], "van den")
        paper_import.import_records([rec])
        pushed = zotero_sync.item_for(papers.list_papers()[0], type("Z", (), {"item_template": staticmethod(lambda k: {"itemType": k, "creators": [], "tags": []})})())
        self.assertEqual(pushed["creators"], [{"creatorType": "author", "firstName": "M", "lastName": "van den Bovenkamp"}])


@unittest.skipUnless(csl_render.available(), "citeproc-py is not installed")
class Csl(Base):
    def test_a_style_places_the_particle_as_its_language_does(self):
        p = self.import_ris()
        apa = csl_render.render([p], "apa")[0]
        self.assertTrue(apa.startswith("van den Bovenkamp, M., de Wolf, C., Le Blanc, K."), apa)
        self.assertIn("ATLAS Collaboration", apa)
        ama = csl_render.render([p], "american-medical-association")[0]
        self.assertIn("van den Bovenkamp M", ama)

    def test_numbered_styles_keep_the_order_given_and_have_a_space_after_the_number(self):
        a = {"title": "Zebra", "authors_json": AU.dumps([AU.make("Zed", "A")]), "journal": "J", "year": "2020"}
        b = {"title": "Apple", "authors_json": AU.dumps([AU.make("Abe", "B")]), "journal": "J", "year": "2021"}
        lines = csl_render.render([a, b], "ieee")
        self.assertTrue(lines[0].startswith("[1] A. Zed"), lines)
        self.assertTrue(lines[1].startswith("[2] B. Abe"), lines)

    def test_html_keeps_the_italics_and_text_does_not(self):
        p = self.import_ris()
        self.assertIn("<i>Cytotherapy</i>", csl_render.render([p], "apa", html=True)[0])
        self.assertNotIn("<i>", csl_render.render([p], "apa")[0])

    def test_the_export_takes_any_style_id_and_unknown_ones_are_refused(self):
        p = self.import_ris()
        text, _, ext = papers.export("csl:nature", ids=[p["id"]])
        self.assertEqual(ext, "txt")
        self.assertIn("Cytotherapy", text)
        with self.assertRaises(ValueError):
            papers.export("csl:no-such-style-at-all", ids=[p["id"]])
        with self.assertRaises(ValueError):
            csl_render.style_path("../etc/passwd")

    def test_the_catalog_lists_common_styles_and_searches_journal_styles(self):
        self.assertIn("apa", [c["id"] for c in csl_render.common()])
        self.assertGreater(len(csl_render.catalog()), 5000)
        self.assertTrue(any("nature" in r["id"] for r in csl_render.search("nature", 10)))
        self.assertEqual(csl_render.search("zzzzqqq"), [])

    def test_a_style_of_the_users_own_is_checked_kept_listed_and_removed(self):
        base = Path(csl_render.style_path("apa"))
        xml = base.read_text(encoding="utf-8").replace("<id>http://www.zotero.org/styles/apa</id>", "<id>http://example.org/styles/my-journal</id>")
        info = csl_render.add_style(xml)
        self.assertEqual(info["id"], "my-journal")
        self.assertIn("my-journal", [m["id"] for m in csl_render.mine()])
        self.assertTrue(csl_render.render([{"title": "T", "authors_json": AU.dumps([AU.make("Smith", "J")]), "year": "2020"}], "my-journal"))
        self.assertTrue(csl_render.remove_style("my-journal"))
        self.assertFalse(csl_render.remove_style("my-journal"))
        for bad in ("not xml at all", "<style xmlns='http://purl.org/net/xbiblio/csl'><info><id>x</id></info></style>", "<root/>"):
            with self.assertRaises(ValueError):
                csl_render.add_style(bad)
        self.assertEqual(csl_render.mine(), [])


if __name__ == "__main__":
    unittest.main()
