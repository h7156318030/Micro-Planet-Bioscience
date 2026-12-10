import json
import tempfile
import unittest
from pathlib import Path

from biomni_ui.store import notes
from biomni_ui.papers import papers
from biomni_ui.agent import refs


class FakeResolver:
    def __init__(self, records):
        self.records = records
        self.calls = []

    def resolve(self, items):
        self.calls.append(items)
        out = {}
        for it in items:
            k = refs.key_of(it["kind"], it["id"])
            if k in self.records:
                out[k] = self.records[k]
        return out


PUBMED = {"title": "tLNP retained potency for 30 days", "authors": "Smith JA, Lee K, Park M", "journal": "Nature Biotech",
          "year": "2025", "doi": "10.1000/abc.1", "kind": "paper"}
CROSSREF = {"title": "A Cross ref paper", "authors": "J Smith, K Lee", "journal": "Cell", "year": "2024", "doi": "10.1000/xyz", "kind": "paper"}


class PaperLibrary(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)  # Windows can hold the test database open briefly; the test does not depend on removing it
        self._saved = notes.STORE
        notes.STORE = Path(self._tmp.name) / "db" / "app.db"
        self.resolver = FakeResolver({"pmid:12345678": PUBMED, "doi:10.1000/xyz": CROSSREF})
        papers.set_context("", "")  # a task context left by another test must not narrow these lists

    def tearDown(self):
        notes.STORE = self._saved
        self._tmp.cleanup()

    def test_identifiers_are_read_from_pmids_dois_and_links(self):
        self.assertEqual(papers.parse_identifier("PMID: 12345678"), ("pmid", "12345678"))
        self.assertEqual(papers.parse_identifier("https://pubmed.ncbi.nlm.nih.gov/12345678/"), ("pmid", "12345678"))
        self.assertEqual(papers.parse_identifier("https://doi.org/10.1000/XYZ."), ("doi", "10.1000/xyz"))
        self.assertEqual(papers.parse_identifier("https://example.org/paper.pdf"), ("url", "https://example.org/paper.pdf"))
        with self.assertRaises(ValueError):
            papers.parse_identifier("tLNP stability")

    def test_saving_looks_the_paper_up_and_starts_to_read(self):
        res = papers.add(self.resolver, "12345678")
        self.assertFalse(res["existed"])
        p = res["paper"]
        self.assertEqual((p["title"], p["year"], p["doi"], p["status"]), ("tLNP retained potency for 30 days", "2025", "10.1000/abc.1", "to_read"))
        self.assertEqual(p["url"], "https://pubmed.ncbi.nlm.nih.gov/12345678/")

    def test_saving_the_same_paper_twice_keeps_one_copy(self):
        papers.add(self.resolver, "12345678")
        again = papers.add(self.resolver, "pmid:12345678")
        self.assertTrue(again["existed"])
        self.assertEqual(papers.counts()["all"], 1)

    def test_a_paper_already_saved_by_doi_is_not_saved_twice(self):
        papers.add(self.resolver, "doi:10.1000/xyz")
        self.resolver.records["pmid:99999999"] = dict(CROSSREF)  # the same DOI, found through a PMID
        again = papers.add(self.resolver, "99999999")
        self.assertTrue(again["existed"])
        self.assertEqual(papers.counts()["all"], 1)

    def test_an_identifier_that_does_not_resolve_is_refused_with_a_reason(self):
        with self.assertRaises(ValueError):
            papers.add(self.resolver, "10.9999/missing")

    def test_status_tags_and_note_can_be_changed_and_filtered(self):
        pid = papers.add(self.resolver, "12345678")["paper"]["id"]
        papers.update(pid, status="reading", tags="lnp, stability,lnp", note="check the 30-day figure")
        got = papers.get(pid)
        self.assertEqual(got["status"], "reading")
        self.assertEqual(got["tags"], ["lnp", "stability"])
        self.assertEqual([p["id"] for p in papers.list_papers("reading")], [pid])
        self.assertEqual(papers.list_papers("done"), [])
        self.assertEqual([p["id"] for p in papers.list_papers(None, "30-day")], [pid])
        self.assertEqual(papers.counts(), {"to_read": 0, "reading": 1, "done": 0, "all": 1})
        with self.assertRaises(ValueError):
            papers.update(pid, status="finished")

    def test_removing_a_paper(self):
        pid = papers.add(self.resolver, "12345678")["paper"]["id"]
        self.assertTrue(papers.remove(pid))
        self.assertIsNone(papers.get(pid))
        self.assertFalse(papers.remove(pid))

    def test_bibtex_has_one_entry_per_paper_with_distinct_keys(self):
        papers.add(self.resolver, "12345678")
        self.resolver.records["pmid:55555555"] = dict(PUBMED, doi="10.1000/other")
        papers.add(self.resolver, "55555555")
        text, media, ext = papers.export("bibtex")
        self.assertEqual(text.count("@article{"), 2)
        self.assertIn("@article{Smith2025tlnp,", text)
        self.assertIn("@article{Smith2025tlnpb,", text)
        self.assertIn("author = {Smith, JA and Lee, K and Park, M}", text)
        self.assertIn("doi = {10.1000/abc.1}", text)
        self.assertEqual((media, ext), ("application/x-bibtex; charset=utf-8", "bib"))

    def test_ris_lists_authors_as_family_then_given(self):
        papers.add(self.resolver, "doi:10.1000/xyz")
        text, _, ext = papers.export("ris")
        self.assertIn("TY  - JOUR", text)
        self.assertIn("AU  - Smith, J", text)
        self.assertIn("AU  - Lee, K", text)
        self.assertIn("PY  - 2024", text)
        self.assertTrue(text.rstrip().endswith("ER  -"))
        self.assertEqual(ext, "ris")

    def test_csl_json_is_valid_and_splits_names_in_both_styles(self):
        papers.add(self.resolver, "12345678")
        papers.add(self.resolver, "doi:10.1000/xyz")
        items = json.loads(papers.export("csl")[0])
        self.assertEqual(len(items), 2)
        pubmed = next(i for i in items if i.get("DOI") == "10.1000/abc.1")
        self.assertEqual(pubmed["author"][0], {"family": "Smith", "given": "JA"})
        self.assertEqual(pubmed["issued"], {"date-parts": [[2025]]})
        crossref = next(i for i in items if i.get("DOI") == "10.1000/xyz")
        self.assertEqual(crossref["author"][0], {"family": "Smith", "given": "J"})

    def test_export_of_one_status_only(self):
        a = papers.add(self.resolver, "12345678")["paper"]["id"]
        papers.add(self.resolver, "doi:10.1000/xyz")
        papers.update(a, status="done")
        self.assertEqual(papers.export("bibtex", "done")[0].count("@article{"), 1)

    def test_an_unknown_format_is_refused(self):
        with self.assertRaises(ValueError):
            papers.export("endnote")

    def test_every_author_is_kept_when_the_lookup_gives_the_full_list(self):
        many = ["Harris CR", "Millman KJ", "van der Walt SJ", "Gommers R", "Virtanen P", "Cournapeau D"]
        self.resolver.records["doi:10.1000/many"] = dict(CROSSREF, authors="C Harris and others", author_list=[f"{a}" for a in many], doi="10.1000/many")
        p = papers.add(self.resolver, "doi:10.1000/many")["paper"]
        self.assertEqual(papers.authors_of(p["authors"]), many)
        self.assertEqual(papers.authors_of(p["authors"])[0], "Harris CR")

    def test_the_agent_saves_and_lists(self):
        line = papers.agent_save(self.resolver, "12345678")
        self.assertIn("1 of 1 saved", line)
        self.assertIn("tLNP retained potency", line)
        self.assertIn("already in the library", papers.agent_save(self.resolver, "12345678"))
        self.assertIn("[to_read]", papers.agent_list("", ""))
        self.assertEqual(papers.agent_list("done", ""), "No papers in the library with status done.")
        self.assertIn("not saved", papers.agent_save(self.resolver, "not an id"))


if __name__ == "__main__":
    unittest.main()
