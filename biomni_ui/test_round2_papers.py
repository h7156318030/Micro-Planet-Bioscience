"""Round 2, the paper library: key-facts cards (written from the saved full text, editable, searchable), importing RIS, BibTeX and EndNote
XML without saving a paper twice, merging duplicates, and the GB/T 7714 export."""

import json
import tempfile
import unittest
from pathlib import Path

from biomni_ui.store import kb, notes
from biomni_ui.papers import paper_cards, paper_import, papers
from biomni_ui.agent import refs


class FakeResolver:
    def resolve(self, items):
        return {refs.key_of(it["kind"], it["id"]): {"title": f"Study {it['id']}", "authors": "Smith JA, Lee K", "journal": "Nat",
                                                   "year": "2025", "doi": f"10.1000/{it['id']}", "kind": "paper",
                                                   "author_list": ["Smith JA", "Lee K"]} for it in items}


class FakeLLM:
    """Stands in for a chat model: returns a fixed reply and remembers what it was asked."""

    def __init__(self, reply):
        self.reply = reply
        self.asked = []

    def invoke(self, messages):
        self.asked.append(messages)

        class Out:
            content = self.reply
        return Out()


class Isolated(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self._tmp.name)
        self._saved = (notes.STORE, papers.PDF_DIR, papers.TEXT_DIR, papers.CONFIG_FILE)
        notes.STORE = self.root / "db" / "app.db"
        papers.PDF_DIR = self.root / "pdf"
        papers.TEXT_DIR = self.root / "text"
        papers.CONFIG_FILE = self.root / "cfg.json"
        papers.set_context("", "")

    def tearDown(self):
        notes.STORE, papers.PDF_DIR, papers.TEXT_DIR, papers.CONFIG_FILE = self._saved
        self._tmp.cleanup()

    def paper(self, ident, text=None, project_id="", conversation_id=""):
        pid = papers.add(FakeResolver(), ident, conversation_id=conversation_id, project_id=project_id)["paper"]["id"]
        if text:
            papers.save_text(pid, text, "pmc_text")
        return pid


class Cards(Isolated):
    REPLY = json.dumps({"question": "Does X drive Y?", "method": "CRISPR screen in HeLa cells.", "data": "12 cell lines.",
                        "results": "Effect size 0.8 (p = 0.001).", "limitations": "Cell lines only.", "takeaway": "A tool to test X.", "extra": "dropped"})

    def test_a_reply_becomes_six_short_fields_and_extra_keys_are_dropped(self):
        facts = paper_cards.parse("Here you go:\n" + self.REPLY)
        self.assertEqual(set(facts), set(paper_cards.FIELDS))
        self.assertEqual(facts["results"], "Effect size 0.8 (p = 0.001).")

    def test_a_reply_without_json_gives_no_card(self):
        self.assertEqual(paper_cards.parse("I cannot read this paper."), {})

    def test_a_long_field_is_cut_and_a_list_is_joined(self):
        facts = paper_cards.clean_facts({"question": "q " * 1000, "method": ["Step one.", "Step two."]})
        self.assertLessEqual(len(facts["question"]), paper_cards.MAX_FIELD)
        self.assertEqual(facts["method"], "Step one. Step two.")

    def test_a_card_is_written_from_the_full_text_and_saved(self):
        pid = self.paper("11111111", text="Full text of the paper about X and Y. " * 40)
        llm = FakeLLM(self.REPLY)
        card = paper_cards.make(pid, llm)
        self.assertEqual(card["source"], "fulltext")
        self.assertEqual(card["facts"]["takeaway"], "A tool to test X.")
        sent = llm.asked[0][1].content  # the user message the model was given
        self.assertIn("Full text of the paper about X and Y.", sent)
        self.assertEqual(paper_cards.get(pid)["facts"]["question"], "Does X drive Y?")

    def test_a_paper_with_no_full_text_gets_a_reason_not_a_guess(self):
        pid = self.paper("22222222")
        llm = FakeLLM(self.REPLY)
        with self.assertRaises(ValueError) as cm:
            paper_cards.make(pid, llm)
        self.assertIn("No full text", str(cm.exception))
        self.assertEqual(llm.asked, [])  # the model is not asked about a paper it cannot read

    def test_the_user_can_correct_a_field_and_the_card_says_so(self):
        pid = self.paper("33333333", text="Some text. " * 20)
        paper_cards.make(pid, FakeLLM(self.REPLY))
        card = paper_cards.edit(pid, {"limitations": "Only one cell line, as the authors say.", "method": ""})
        self.assertEqual(card["source"], "edited")
        self.assertEqual(card["made_by"], "you")
        self.assertEqual(card["facts"]["limitations"], "Only one cell line, as the authors say.")
        self.assertNotIn("method", card["facts"])  # an empty field is cleared

    def test_the_card_is_searched_and_read_with_the_paper(self):
        pid = self.paper("44444444", text="Body text about protocols. " * 20)
        paper_cards.make(pid, FakeLLM(self.REPLY))
        found = kb.search("Effect size", kind="paper")
        self.assertTrue(any(x["id"] == kb.paper_item(pid) for x in found))
        self.assertIn("Key facts (a saved card", kb.text(kb.paper_item(pid)))

    def test_removing_the_paper_removes_its_card(self):
        pid = self.paper("55555555", text="Text. " * 20)
        paper_cards.make(pid, FakeLLM(self.REPLY))
        papers.remove(pid)
        self.assertIsNone(paper_cards.get(pid))

    def test_deleting_a_card_keeps_the_paper(self):
        pid = self.paper("66666666", text="Text. " * 20)
        paper_cards.make(pid, FakeLLM(self.REPLY))
        self.assertTrue(paper_cards.delete(pid))
        self.assertIsNone(paper_cards.get(pid))
        self.assertIsNotNone(papers.get(pid))


RIS = """TY  - JOUR
AU  - Smith, John A.
AU  - Lee, Kim
TI  - A pooled CRISPR screen in erythroblasts
JO  - Nature
PY  - 2024/03/01/
DO  - https://doi.org/10.1000/ABC.123
UR  - https://example.org/abc
ER  -

TY  - BOOK
TI  - A book with no journal
ER  -
"""

BIB = """@comment{this is ignored}
@article{smith2024,
  title = {A {CRISPR} screen of {erythroblast} enucleation},
  author = {Smith, John A. and Lee, Kim and Chen, Li and Doe, Jane and Roe, Sam},
  journal = "Nature",
  year = 2024,
  doi = {10.1000/xyz.9}
}
@inproceedings{other2020,
  title = {Second paper},
  booktitle = {Proc. Things},
  year = {2020}
}
"""

ENDNOTE = """<?xml version="1.0" encoding="UTF-8"?>
<xml><records>
<record><ref-type name="Journal Article">17</ref-type>
<contributors><authors><author>Smith JA</author><author>Lee K</author></authors></contributors>
<titles><title>Enucleation in erythroblasts</title><secondary-title>Blood</secondary-title></titles>
<dates><year>2023</year></dates>
<electronic-resource-num>10.1000/endnote.1</electronic-resource-num>
<urls><related-urls><url>https://example.org/en</url></related-urls></urls>
</record>
</records></xml>"""


class Parsers(unittest.TestCase):
    def test_ris_reads_authors_title_journal_year_doi_and_keeps_records_with_a_title(self):
        records = paper_import.parse_ris(RIS)
        self.assertEqual(len(records), 2)  # the article and the book, which has a title but no journal
        self.assertEqual(records[1]["title"], "A book with no journal")
        r = records[0]
        self.assertEqual(r["authors"], ["John A. Smith", "Kim Lee"])  # "Family, Given" becomes "Given Family"
        self.assertEqual((r["title"], r["journal"], r["year"]), ("A pooled CRISPR screen in erythroblasts", "Nature", "2024"))
        self.assertEqual(r["doi"], "10.1000/abc.123")
        self.assertEqual(r["url"], "https://example.org/abc")

    def test_bibtex_reads_nested_braces_numbers_and_quoted_values(self):
        records = paper_import.parse_bibtex(BIB)
        self.assertEqual(len(records), 2)
        first = records[0]
        self.assertEqual(first["title"], "A CRISPR screen of erythroblast enucleation")
        self.assertEqual(first["authors"], ["John A. Smith", "Kim Lee", "Li Chen", "Jane Doe", "Sam Roe"])
        self.assertEqual((first["journal"], first["year"], first["doi"]), ("Nature", "2024", "10.1000/xyz.9"))
        self.assertEqual(records[1]["journal"], "Proc. Things")  # booktitle when there is no journal

    def test_endnote_xml_reads_the_common_fields(self):
        r = paper_import.parse_endnote_xml(ENDNOTE)[0]
        self.assertEqual((r["title"], r["journal"], r["year"], r["doi"]), ("Enucleation in erythroblasts", "Blood", "2023", "10.1000/endnote.1"))
        self.assertEqual(r["authors"], ["Smith JA", "Lee K"])
        self.assertEqual(r["url"], "https://example.org/en")

    def test_broken_xml_and_unknown_formats_are_refused_with_a_reason(self):
        with self.assertRaises(ValueError):
            paper_import.parse_endnote_xml("<xml><records><record>")
        with self.assertRaises(ValueError):
            paper_import.parse("csv", "a,b")

    def test_a_file_that_is_too_large_is_refused(self):
        with self.assertRaises(ValueError):
            paper_import.parse("ris", "TI  - " + "x" * (paper_import.MAX_BYTES + 10))


class Importing(Isolated):
    def test_records_are_saved_once_and_an_existing_paper_is_linked_not_copied(self):
        existing = self.paper("77777777", project_id="p1")
        recs = [
            {"title": "Enucleation in erythroblasts", "authors": ["A B"], "journal": "Blood", "year": "2023", "doi": "10.1000/77777777", "url": "", "pmid": ""},
            {"title": "A brand new paper about tLNP", "authors": ["C D"], "journal": "Cell", "year": "2025", "doi": "10.1000/new.1", "url": "", "pmid": ""},
            {"title": "", "authors": [], "journal": "", "year": "", "doi": "10.1000/nothing", "url": "", "pmid": ""},
        ]
        out = paper_import.import_records(recs, label="NoteExpress export", project_id="p2")
        self.assertEqual((out["added"], out["existed"], out["skipped"]), (1, 1, 1))  # the record with no title is skipped and said so
        self.assertEqual(papers.find_duplicate("10.1000/77777777", "", ""), existing)
        self.assertIn("p2", [l["ref_id"] for l in papers.links_of(existing)])  # the existing paper is linked to the project
        new = next(r["paper_id"] for r in out["results"] if r["status"] == "added")
        self.assertEqual(papers.get(new)["note"], "Imported from NoteExpress export")

    def test_a_record_without_a_doi_is_matched_by_its_title_and_year(self):
        pid = papers.add(FakeResolver(), "99999999")["paper"]["id"]
        db = papers._db()
        try:
            db.execute("UPDATE papers SET title = ?, doi = '' WHERE id = ?", ("A long title about tLNP formulations", pid))
            db.commit()
        finally:
            db.close()
        out = paper_import.import_records([{"title": "A long title about tLNP formulations!", "authors": [], "journal": "", "year": "2025",
                                            "doi": "", "url": "", "pmid": ""}])
        self.assertEqual(out["existed"], 1)

    def test_the_same_record_twice_in_one_file_is_saved_once(self):
        rec = {"title": "Twice in one file, a long enough title", "authors": [], "journal": "", "year": "2022", "doi": "", "url": "", "pmid": ""}
        out = paper_import.import_records([rec, dict(rec)])
        self.assertEqual((out["added"], out["existed"]), (1, 1))


class Duplicates(Isolated):
    def test_groups_are_found_by_doi_and_by_title(self):
        a = self.paper("12121212")
        b = self.paper("13131313")
        db = papers._db()
        try:
            db.execute("UPDATE papers SET doi = '10.1000/same' WHERE id IN (?, ?)", (a, b))
            db.commit()
        finally:
            db.close()
        groups = papers.duplicate_groups()
        self.assertEqual(len(groups), 1)
        self.assertEqual({p["id"] for p in groups[0]}, {a, b})

    def test_merge_keeps_one_record_with_the_links_tags_and_the_text_of_both(self):
        keep = self.paper("14141414", project_id="pA")
        drop = self.paper("15151515", project_id="pB", text="Only the dropped record has this text. " * 10)
        papers.update(keep, status="to_read", tags="alpha")
        papers.update(drop, status="done", tags="beta", note="from the other copy")
        merged = papers.merge(keep, drop)
        self.assertIsNone(papers.get(drop))
        self.assertEqual(merged["status"], "done")  # the more advanced status wins
        self.assertEqual(set(merged["tags"]), {"alpha", "beta"})
        self.assertEqual(merged["note"], "from the other copy")
        self.assertTrue(merged["has_text"])  # the text came with the record that had it
        self.assertEqual({l["ref_id"] for l in papers.links_of(keep)}, {"pA", "pB"})

    def test_a_merge_of_a_paper_with_itself_is_refused(self):
        a = self.paper("16161616")
        with self.assertRaises(ValueError):
            papers.merge(a, a)


class GBT(Isolated):
    def test_a_numbered_gbt_list_with_et_al_after_three_authors(self):
        out = papers.to_gbt([
            {"title": "Enucleation in erythroblasts", "authors": "John A Smith, Kim Lee, Li Chen, Jane Doe", "journal": "Blood", "year": "2023",
             "doi": "10.1000/e.1"},
            {"title": "Short author list", "authors": "Lee K", "journal": "Cell", "year": "2025", "doi": ""},
        ])
        lines = out.strip().splitlines()
        self.assertEqual(lines[0], "[1] Smith J A, Lee K, Chen L, et al. Enucleation in erythroblasts[J]. Blood, 2023. DOI: 10.1000/e.1.")
        self.assertEqual(lines[1], "[2] Lee K. Short author list[J]. Cell, 2025.")

    def test_the_export_route_takes_gbt(self):
        a = self.paper("17171717")
        text, media, ext = papers.export("gbt", None, None, None)
        self.assertTrue(text.startswith("[1] "))
        self.assertEqual(ext, "txt")
        self.assertIn(a, [p["id"] for p in papers.list_papers(limit=10)])
        with self.assertRaises(ValueError) as cm:
            papers.export("nope")
        self.assertIn("gbt", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
