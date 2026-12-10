"""The names of the library's PDF files, the renaming of earlier ones and the list kept beside them."""

import csv
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.papers import authors as AU
from biomni_ui.papers import papers, pdf_names
from biomni_ui.store import notes

PDF = b"%PDF-1.4 test"


def row(**kw):
    return {"id": "abcdef123456", "key": "pmid:43020779", "title": "SLITRK2 knockdown rescues axonal and functional neurodegeneration in ALS",
            "authors": "Jongh R, Smith A", "authors_json": "", "journal": "Nature communications", "year": "2026", "doi": "10.1038/s41467-026-1", **kw}


class Names(unittest.TestCase):
    def test_author_year_journal_title_identifier(self):
        self.assertEqual(pdf_names.pdf_name(row()), "Jongh_2026_NatCommun_SLITRK2-knockdown-rescues-axonal_PMID43020779.pdf")

    def test_in_vivo_stays_whole_while_other_filler_words_go(self):
        self.assertEqual(pdf_names.short_title("In vivo base editing in the liver"), "In-vivo-base-editing-liver")

    def test_family_names_with_particles_and_chinese_names(self):
        people = AU.dumps([AU.make("Bovenkamp", "M", particle="van den")])
        self.assertTrue(pdf_names.pdf_name(row(authors_json=people)).startswith("vandenBovenkamp_2026_"))
        chinese = pdf_names.pdf_name(row(authors="张伟, 李娜", title="体内造血干细胞基因编辑研究进展与临床转化", journal="中国科学：生命科学", key="", doi=""))
        self.assertTrue(chinese.startswith("张伟_2026_中国科学"), chinese)
        self.assertIn("体内造血干细胞基因编辑", chinese)
        self.assertTrue(chinese.endswith("_IDabcdef12.pdf"), chinese)

    def test_what_is_unknown_is_said_or_left_out_and_the_identifier_stays(self):
        bare = pdf_names.pdf_name(row(authors="", year="", journal="", title="", key="", doi="10.1101/2026.01.01.123456"))
        self.assertEqual(bare, "Anon_nd_DOI-2026.01.01.123456.pdf")
        long = pdf_names.pdf_name(row(title="word " * 80, journal="Journal of the American Society of Very Long Journal Names and More"))
        self.assertLessEqual(len(long), pdf_names.NAME_LIMIT)
        self.assertTrue(long.endswith("_PMID43020779.pdf"))

    def test_journals_are_abbreviated_the_usual_way(self):
        for full, short in (("Nature biotechnology", "NatBiotechnol"), ("Nature", "Nature"), ("PloS one", "PloSOne"), ("The New England journal of medicine", "NewEnglandJMed"), ("Cell", "Cell")):
            self.assertEqual(pdf_names.journal_short(full), short, full)

    def test_nothing_in_a_title_can_leave_the_folder_or_become_a_formula(self):
        name = pdf_names.pdf_name(row(title='../../x: "y" <i>z</i> | ?*', authors="..\\..\\a"))
        self.assertNotRegex(name, r'[\\/:*?"<>|]')
        self.assertFalse(name.startswith("."))
        text = pdf_names.index_csv([{**row(title="=HYPERLINK(1)"), "pdf_path": "a.pdf"}])
        cells = list(csv.reader(io.StringIO(text.lstrip("﻿"))))[1]
        self.assertEqual(cells[4], "'=HYPERLINK(1)")


class Library(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for target, name, value in ((notes, "STORE", self.root / "app.db"), (papers, "PDF_DIR", self.root / "pdf"), (papers, "TEXT_DIR", self.root / "text")):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def add(self, pmid, title):
        return papers.add_record({"pmid": pmid, "title": title, "authors": ["Hong K"], "journal": "Nature biotechnology", "year": "2026"})["id"] if hasattr(papers, "add_record") else self.insert(pmid, title)

    def insert(self, pmid, title):
        now = 1.0
        pid = f"id{pmid}"
        db = papers._db()
        try:
            db.execute("INSERT INTO papers (id, key, title, authors, journal, year, added, updated) VALUES (?,?,?,?,?,?,?,?)",
                       (pid, f"pmid:{pmid}", title, "Hong K", "Nature biotechnology", "2026", now, now))
            db.commit()
        finally:
            db.close()
        return pid

    def test_a_saved_pdf_gets_the_name_and_a_line_in_the_list(self):
        pid = self.insert("1", "A CD7 targeted variant enables editing")
        saved = papers.save_pdf(pid, PDF, "upload")
        self.assertEqual(saved["pdf_path"], "Hong_2026_NatBiotechnol_CD7-targeted-variant-enables-editing_PMID1.pdf")
        index = (self.root / "pdf" / pdf_names.INDEX_NAME).read_text(encoding="utf-8-sig")
        self.assertIn(saved["pdf_path"], index)
        self.assertIn("A CD7 targeted variant enables editing", index)
        again = papers.save_pdf(pid, PDF + b" 2", "upload")  # replaced under the same name, no second copy
        self.assertEqual(again["pdf_path"], saved["pdf_path"])
        self.assertEqual(len(list((self.root / "pdf").glob("*.pdf"))), 1)

    def test_earlier_files_are_renamed_with_their_records(self):
        pid = self.insert("2", "Therapeutic potential of mesenchymal cells")
        folder = self.root / "pdf"
        folder.mkdir()
        (folder / "old-name.pdf").write_bytes(PDF)
        db = papers._db()
        try:
            db.execute("UPDATE papers SET pdf_path='old-name.pdf' WHERE id=?", (pid,))
            db.commit()
        finally:
            db.close()
        plan = papers.pdf_renames()
        self.assertEqual([(p["old"], p["new"].endswith("_PMID2.pdf")) for p in plan], [("old-name.pdf", True)])
        done = papers.rename_pdfs()
        self.assertEqual((len(done["renamed"]), done["failed"]), (1, []))
        self.assertTrue(papers.pdf_file(pid).is_file())
        self.assertFalse((folder / "old-name.pdf").exists())
        self.assertEqual(papers.pdf_renames(), [])


if __name__ == "__main__":
    unittest.main()
