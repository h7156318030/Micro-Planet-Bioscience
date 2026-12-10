"""Retraction check, author verification, preview before saving, CSV export and smart collections."""

import csv
import io
import json
import tempfile
import unittest
from pathlib import Path

from biomni_ui.agent import refs
from biomni_ui.papers import authors as AU
from biomni_ui.papers import checks, collections, paper_import, papers
from biomni_ui.store import notes


class FakeResponse:
    def __init__(self, payload, status=200):
        self.status_code = status
        self.ok = status < 400
        self.content = json.dumps(payload).encode("utf-8")


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved = notes.STORE
        notes.STORE = Path(self._tmp.name) / "db" / "app.db"
        papers.set_context("", "")

    def tearDown(self):
        notes.STORE = self._saved
        self._tmp.cleanup()

    def add(self, title, doi="", authors="", year="2020", journal="J", tags="", status="to_read"):
        records = [dict(paper_import._record(title=title, doi=doi, year=year, journal=journal, tags=[t for t in tags.split(",") if t]), authors=[authors] if authors else [])]
        if authors:
            for a in AU.parse_list(authors):
                records[0]["author_structs"].append(a)
        paper_import.import_records(records)
        pid = next(p["id"] for p in papers.list_papers() if p["title"] == title)
        if status != "to_read":
            papers.update(pid, status=status)
        return pid


class Retractions(Base):
    def test_a_retraction_notice_marks_the_paper_and_is_kept(self):
        pid = self.add("Ileal-lymphoid hyperplasia", doi="10.1016/s0140-6736(97)11096-0")

        def get(url, **kw):
            if kw.get("params"):
                return FakeResponse({"message": {"items": [{"DOI": "10.1016/notice", "type": "journal-article", "update-to": [{"DOI": "10.1016/s0140-6736(97)11096-0", "type": "retraction", "source": "retraction-watch"}]}]}})
            return FakeResponse({"message": {"DOI": "10.1016/s0140-6736(97)11096-0"}})

        result = checks.check_retractions([pid], get)[0]
        self.assertEqual((result["status"], result["state"]), ("checked", "retracted"))
        paper = papers.get(pid)
        self.assertEqual(paper["retraction"]["state"], "retracted")
        self.assertEqual(paper["retraction"]["notices"][0]["doi"], "10.1016/notice")
        self.assertGreater(paper["retraction_checked"], 0)

    def test_a_correction_and_a_clean_paper(self):
        a, b = self.add("Corrected", doi="10.1234/a"), self.add("Clean", doi="10.1234/b")

        def get(url, **kw):
            if kw.get("params"):
                return FakeResponse({"message": {"items": []}})
            if url.endswith("10.1234/a"):
                return FakeResponse({"message": {"updated-by": [{"DOI": "10.1234/e", "type": "correction", "source": "publisher"}]}})
            return FakeResponse({"message": {}})

        out = {r["id"]: r for r in checks.check_retractions([a, b], get)}
        self.assertEqual(out[a]["state"], "corrected")
        self.assertEqual(out[b]["state"], "")
        self.assertIsNone(papers.get(b)["retraction"])
        self.assertGreater(papers.get(b)["retraction_checked"], 0)

    def test_a_paper_without_a_doi_or_with_an_unreachable_crossref_is_reported(self):
        no_doi, with_doi = self.add("No DOI"), self.add("With DOI", doi="10.1234/c")

        def broken(url, **kw):
            raise OSError("offline")

        out = {r["id"]: r for r in checks.check_retractions([no_doi, with_doi, "missing"], broken)}
        self.assertEqual(out[no_doi]["status"], "skipped")
        self.assertEqual(out[with_doi]["status"], "failed")
        self.assertIn("Crossref could not be reached", out[with_doi]["message"])
        self.assertEqual(out["missing"]["status"], "failed")
        self.assertEqual(papers.get(with_doi)["retraction_checked"], 0)


class FakeResolver:
    def __init__(self, records):
        self.records = records

    def resolve(self, items):
        return {refs.key_of(i["kind"], i["id"]): self.records[i["id"]] for i in items if i["id"] in self.records}


class Verify(Base):
    def test_a_guess_is_replaced_by_the_names_the_doi_gives(self):
        pid = self.add("Guessed", doi="10.1234/g", authors="Wei Zhang, John Smith")
        self.assertEqual(papers.get(pid)["authors_unsure"], 2)
        source = [AU.make("Zhang", "Wei"), AU.make("Smith", "John")]
        out = checks.verify_authors(pid, FakeResolver({"10.1234/g": {"authors_struct": source, "title": "Guessed"}}))
        self.assertEqual(out["status"], "updated")
        paper = papers.get(pid)
        self.assertEqual(paper["authors_unsure"], 0)
        self.assertEqual([(a["family"], a["given"]) for a in paper["author_list"]], [("Zhang", "Wei"), ("Smith", "John")])

    def test_a_lookup_that_lists_other_authors_changes_nothing(self):
        pid = self.add("Other", doi="10.1234/o", authors="Wei Zhang, John Smith")
        out = checks.verify_authors(pid, FakeResolver({"10.1234/o": {"authors_struct": [AU.make("Garcia", "Ana"), AU.make("Lopez", "Luis")]}}))
        self.assertEqual(out["status"], "mismatch")
        self.assertEqual(papers.get(pid)["authors_unsure"], 2)

    def test_names_that_were_not_guesses_are_not_touched_and_no_source_is_said(self):
        sure = self.add("Sure", doi="10.1234/s", authors="Smith, John")
        self.assertEqual(checks.verify_authors(sure, FakeResolver({}))["status"], "same")
        none = self.add("None", authors="Wei Zhang")
        self.assertEqual(checks.verify_authors(none, FakeResolver({}))["status"], "no_source")


class Preview(Base):
    def test_the_preview_says_what_would_be_saved_and_saves_nothing(self):
        existing = self.add("Already here", doi="10.1234/x")
        records = {"10.1234/x": {"title": "Already here", "author_list": ["A B"], "year": "2020", "doi": "10.1234/x"},
                   "10.1234/new": {"title": "A new paper", "author_list": ["Lee K", "Wu H", "Kim J", "Park S", "Choi M"], "journal": "Nature", "year": "2021", "doi": "10.1234/new"}}
        items = checks.preview("10.1234/x\n10.1234/new\nnonsense\n10.1234/missing", FakeResolver(records))
        by = {i["identifier"]: i for i in items}
        self.assertEqual(by["10.1234/x"]["existing"], existing)
        self.assertIsNone(by["10.1234/new"]["existing"])
        self.assertTrue(by["10.1234/new"]["ok"])
        self.assertIn("(+1)", by["10.1234/new"]["authors"])
        self.assertFalse(by["nonsense"]["ok"])
        self.assertFalse(by["10.1234/missing"]["ok"])
        self.assertEqual(len(papers.list_papers()), 1)


class Csv(Base):
    def test_the_csv_opens_in_excel_with_the_names_and_without_formulas(self):
        pid = self.add("=HYPERLINK(1)", authors="Smith, John A.; van den Bovenkamp, M", year="2020", tags="car-t,review")
        papers.update(pid, rating=4)
        text, media, ext = papers.export("csv")
        self.assertEqual((ext, media.split(";")[0]), ("csv", "text/csv"))
        self.assertTrue(text.startswith("﻿"))
        rows = list(csv.reader(io.StringIO(text.lstrip("﻿"))))
        self.assertEqual(rows[0][:4], ["Title", "Authors", "Year", "Journal"])
        row = dict(zip(rows[0], rows[1]))
        self.assertEqual(row["Title"], "'=HYPERLINK(1)")
        self.assertEqual(row["Authors"], "Smith, John A.; van den Bovenkamp, M")
        self.assertEqual((row["Rating"], row["Tags"], row["Type"]), ("4", "car-t; review", "Journal article"))


class Smart(Base):
    def setUp(self):
        super().setUp()
        self.path = Path(self._tmp.name) / "collections.json"
        self.a = self.add("CAR-T potency assays", year="2022", tags="car-t", journal="Cytotherapy")
        self.b = self.add("Gene therapy review", year="2018", tags="aav", journal="Nature")
        self.c = self.add("CAR-T manufacturing", year="2024", tags="car-t,cmc", journal="Blood", status="done")

    def match(self, rule):
        return papers.match_rule(rule)

    def test_a_rule_matches_every_condition_and_follows_new_papers(self):
        self.assertEqual(set(self.match({"tags": ["car-t"]})), {self.a, self.c})
        self.assertEqual(self.match({"tags": ["car-t"], "year_from": "2023"}), [self.c])
        self.assertEqual(self.match({"words": "assays potency"}), [self.a])
        self.assertEqual(self.match({"journal": "nat"}), [self.b])
        self.assertEqual(self.match({"status": "done"}), [self.c])
        col = collections.create("CAR-T", path=self.path, rule={"tags": "car-t"}, match=self.match)
        self.assertEqual((col["smart"], col["count"]), (True, 2))
        later = self.add("CAR-T trial", tags="car-t")
        listed = collections.list_collections(self.path, match=self.match)[0]
        self.assertEqual((listed["count"], later in listed["paper_ids"]), (3, True))

    def test_a_rule_must_ask_for_something_and_a_smart_collection_cannot_be_filled_by_hand(self):
        with self.assertRaises(ValueError):
            collections.create("All", path=self.path, rule={"status": ""}, match=self.match)
        with self.assertRaises(ValueError):
            collections.clean_rule({"year_from": "22"})
        col = collections.create("Smart", path=self.path, rule={"words": "gene"}, match=self.match)
        with self.assertRaises(ValueError):
            collections.update(col["id"], paper_ids=[self.a], path=self.path, match=self.match)
        changed = collections.update(col["id"], rule={"words": "potency"}, path=self.path, match=self.match)
        self.assertEqual(changed["paper_ids"], [self.a])
        plain = collections.create("Plain", path=self.path)
        with self.assertRaises(ValueError):
            collections.update(plain["id"], rule={"words": "x"}, path=self.path)
        self.assertFalse(plain["smart"])


class Complete(Base):
    def test_missing_details_are_filled_from_the_lookup_and_nothing_present_is_overwritten(self):
        pid = self.add("Needs details", doi="10.1234/need", journal="Real Journal")
        papers.update(pid, fields={"volume": "7"})
        rec = {"abstract": "A long abstract.", "volume": "99", "issue": "3", "pages": "10-20", "publisher": "Elsevier", "doc_type": "chapter"}
        out = checks.complete_details([pid, "missing"], FakeResolver({"10.1234/need": rec}))
        self.assertEqual(out[0]["status"], "updated")
        self.assertEqual(set(out[0]["fields"]), {"abstract", "issue", "pages", "publisher", "doc_type"})
        paper = papers.get(pid)
        self.assertEqual((paper["volume"], paper["issue"], paper["pages"], paper["abstract"], paper["doc_type"]), ("7", "3", "10-20", "A long abstract.", "chapter"))
        self.assertEqual(out[1]["status"], "failed")
        self.assertEqual(checks.complete_details([pid], FakeResolver({"10.1234/need": rec}))[0]["status"], "same")

    def test_pubmed_is_the_second_place_to_look_for_an_abstract_when_crossref_has_none(self):
        pid = self.add("Abstract at PubMed", doi="10.1234/pm")
        xml = "<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>555</PMID><Article><Abstract><AbstractText>Found it.</AbstractText></Abstract></Article></MedlineCitation></PubmedArticle></PubmedArticleSet>"

        class Resp:
            def __init__(self, payload=None, text=""):
                self.ok = True
                self.content = json.dumps(payload or {}).encode("utf-8")
                self.text = text

        def get(url, **kw):
            if "esearch" in url:
                assert kw["params"]["term"] == "10.1234/pm[AID]"
                return Resp({"esearchresult": {"idlist": ["555"]}})
            return Resp(text=xml)

        out = checks.complete_details([pid], FakeResolver({"10.1234/pm": {"title": "x"}}), get)
        self.assertEqual((out[0]["status"], out[0]["fields"]), ("updated", ["abstract"]))
        self.assertEqual(papers.get(pid)["abstract"], "Found it.")
        # more than one PubMed record for the DOI is ambiguous: nothing is taken
        other = self.add("Ambiguous", doi="10.1234/amb")
        self.assertEqual(checks.pubmed_abstract_for_doi("10.1234/amb", lambda url, **kw: Resp({"esearchresult": {"idlist": ["1", "2"]}})), "")
        self.assertEqual(checks.pubmed_abstract_for_doi("10.1234/amb", lambda url, **kw: (_ for _ in ()).throw(OSError("offline"))), "")
        self.assertEqual(papers.get(other)["abstract"], "")

    def test_a_paper_with_no_identifier_says_so(self):
        pid = self.add("No identifier")
        self.assertEqual(checks.complete_details([pid], FakeResolver({}))[0]["status"], "no_source")

    def test_pubmed_abstracts_keep_their_section_labels(self):
        xml = ("<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>123</PMID><Article><Abstract>"
               "<AbstractText Label=\"BACKGROUND\">Why <i>this</i> matters.</AbstractText><AbstractText Label=\"METHODS\">What we did.</AbstractText>"
               "</Abstract></Article></MedlineCitation></PubmedArticle><PubmedArticle><MedlineCitation><PMID>9</PMID></MedlineCitation></PubmedArticle></PubmedArticleSet>")
        self.assertEqual(refs.parse_pubmed_abstracts(xml), {"123": "Background: Why this matters.\nMethods: What we did."})
        self.assertEqual(refs.parse_pubmed_abstracts("not xml"), {})
        crossref = refs.parse_crossref({"message": {"title": ["T"], "abstract": "<jats:p>Hello <jats:italic>world</jats:italic>.</jats:p>"}})
        self.assertEqual(crossref["abstract"], "Hello world .")


if __name__ == "__main__":
    unittest.main()
