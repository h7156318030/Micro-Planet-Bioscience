import unittest
from unittest import mock

import requests

from biomni_ui.papers import citation_graph, citation_styles, papers

PAPER = {"title": "Attention is all you need", "authors": "Vaswani A, Shazeer N, Parmar N", "journal": "Advances in Neural Information Processing Systems",
         "year": "2017", "doi": "10.5555/3295222.3295349"}
CROSSREF = {"title": "A study of cells.", "authors": "John Adam Smith, Jean-Luc Picard", "journal": "Cell", "year": "2020", "doi": "https://doi.org/10.1016/j.cell.2020.01.001"}


class Styles(unittest.TestCase):
    def test_apa(self):
        self.assertEqual(citation_styles.apa([PAPER]),
                         "Vaswani, A., Shazeer, N., & Parmar, N. (2017). Attention is all you need. Advances in Neural Information Processing Systems. "
                         "https://doi.org/10.5555/3295222.3295349\n")

    def test_ieee_is_numbered_and_quotes_the_title(self):
        self.assertEqual(citation_styles.ieee([PAPER]),
                         "[1] A. Vaswani, N. Shazeer, and N. Parmar, “Attention is all you need,” Advances in Neural Information Processing Systems, "
                         "2017, doi: 10.5555/3295222.3295349.\n")

    def test_vancouver(self):
        self.assertEqual(citation_styles.vancouver([PAPER]),
                         "1. Vaswani A, Shazeer N, Parmar N. Attention is all you need. Advances in Neural Information Processing Systems. 2017. "
                         "doi:10.5555/3295222.3295349\n")

    def test_harvard(self):
        self.assertEqual(citation_styles.harvard([PAPER]),
                         "Vaswani, A., Shazeer, N. and Parmar, N. (2017) 'Attention is all you need', Advances in Neural Information Processing Systems. "
                         "Available at: https://doi.org/10.5555/3295222.3295349.\n")

    def test_given_names_and_pubmed_initials_give_the_same_initials(self):
        line = citation_styles.apa([CROSSREF])
        self.assertIn("Smith, J. A., & Picard, J. L. (2020).", line)
        self.assertEqual(citation_styles.apa([{**PAPER, "authors": "Smith JA"}]).split(" (")[0], "Smith, J. A.")

    def test_a_doi_written_as_a_link_is_not_doubled(self):
        self.assertIn("https://doi.org/10.1016/j.cell.2020.01.001", citation_styles.apa([CROSSREF]))
        self.assertNotIn("doi.org/https", citation_styles.apa([CROSSREF]))
        self.assertIn("doi:10.1016/j.cell.2020.01.001", citation_styles.vancouver([CROSSREF]))

    def test_apa_and_harvard_are_alphabetical_and_the_numbered_ones_keep_the_order(self):
        zed = {**PAPER, "authors": "Zed Z", "title": "Z paper"}
        abe = {**PAPER, "authors": "Abe A", "title": "A paper"}
        self.assertTrue(citation_styles.apa([zed, abe]).startswith("Abe, A."))
        self.assertTrue(citation_styles.ieee([zed, abe]).startswith("[1] Z. Zed"))
        self.assertTrue(citation_styles.vancouver([zed, abe]).startswith("1. Zed Z"))

    def test_many_authors_are_shortened_the_way_each_style_does(self):
        many = {**PAPER, "authors": ", ".join(f"Name{i} A" for i in range(1, 9))}
        self.assertIn("et al.", citation_styles.ieee([many]))
        self.assertIn(", et al.", citation_styles.vancouver([many]))
        self.assertIn("et al.", citation_styles.harvard([many]))
        twenty_one = {**PAPER, "authors": ", ".join(f"Name{i} A" for i in range(1, 22))}
        self.assertIn(". . . Name21, A.", citation_styles.apa([twenty_one]))

    def test_a_question_title_keeps_its_mark_and_no_year_is_n_d(self):
        line = citation_styles.apa([{**PAPER, "title": "Is it real?", "year": ""}])
        self.assertIn("(n.d.). Is it real? Advances", line)

    def test_a_paper_without_doi_or_journal_still_formats(self):
        bare = {"title": "Only a title", "authors": "Solo S", "year": "2021"}
        for fn in citation_styles.STYLES.values():
            self.assertIn("Only a title", fn([bare]))

    def test_nothing_gives_an_empty_text(self):
        for fn in citation_styles.STYLES.values():
            self.assertEqual(fn([]), "")

    def test_the_styles_are_exportable_through_the_library(self):
        for name in ("apa", "ieee", "vancouver", "harvard"):
            self.assertIn(name, papers.EXPORTS)
        with mock.patch.object(papers, "list_papers", return_value=[PAPER]):
            text, media, ext = papers.export("apa")
        self.assertIn("Vaswani, A.", text)
        self.assertEqual(ext, "txt")

    def test_an_unknown_format_names_the_available_ones(self):
        with self.assertRaises(ValueError) as ctx:
            papers.export("mla")
        self.assertIn("apa", str(ctx.exception))


class Resp:
    def __init__(self, data, status=200):
        self._data, self.status_code = data, status

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(response=self)


def work(wid, title, year, cited, doi="", refs=None):
    return {"id": f"https://openalex.org/{wid}", "title": title, "publication_year": year, "cited_by_count": cited,
            "doi": f"https://doi.org/{doi}" if doi else None, "referenced_works": [f"https://openalex.org/{r}" for r in refs or []],
            "authorships": [{"author": {"display_name": n}} for n in ("A One", "B Two", "C Three", "D Four")],
            "primary_location": {"source": {"display_name": "Nature"}}, "ids": {"pmid": "https://pubmed.ncbi.nlm.nih.gov/12345"}}


class Graph(unittest.TestCase):
    def fake(self, center):
        def fake_get(url, params=None, headers=None, **kw):
            if "/works/" in url:
                reply = Resp(center) if center is not None else Resp({}, 404)
                reply.raise_for_status()  # lit._get does this too: a 404 becomes an HTTPError
                return reply
            flt = (params or {}).get("filter", "")
            if flt.startswith("openalex_id:"):
                return Resp({"results": [work("W11", "Ref one", 2001, 900), work("W12", "Ref two", 2005, 400)]})
            if flt.startswith("cites:"):
                return Resp({"results": [work("W21", "Citing one", 2022, 5)]})
            return Resp({"results": []})
        return fake_get

    def run_graph(self, center, ident="10.1000/x", limit=15):
        with mock.patch.object(citation_graph.lit, "_get", side_effect=self.fake(center)), mock.patch.object(citation_graph, "_in_library", return_value=False):
            return citation_graph.graph(ident, limit)

    def test_the_graph_has_references_citations_and_edges_in_the_right_direction(self):
        g = self.run_graph(work("W1", "Centre paper", 2010, 120, "10.1000/x", refs=["W11", "W12", "W13"]))
        self.assertEqual(g["center"]["id"], "W1")
        self.assertEqual([r["id"] for r in g["references"]], ["W11", "W12"])
        self.assertEqual([c["id"] for c in g["cited_by"]], ["W21"])
        self.assertIn({"from": "W1", "to": "W11"}, g["edges"])  # the centre cites its references
        self.assertIn({"from": "W21", "to": "W1"}, g["edges"])  # a citing paper points at the centre
        self.assertEqual(g["counts"], {"references": 3, "cited_by": 120})

    def test_nodes_carry_what_the_page_needs(self):
        node = self.run_graph(work("W1", "Centre paper", 2010, 120, "10.1000/x"))["center"]
        self.assertEqual(node["doi"], "10.1000/x")
        self.assertEqual(node["pmid"], "12345")
        self.assertEqual(node["authors"], "A One, B Two, C Three et al.")
        self.assertEqual(node["venue"], "Nature")

    def test_a_paper_nobody_cites_makes_no_citation_request(self):
        calls = []

        def fake_get(url, params=None, headers=None, **kw):
            calls.append((params or {}).get("filter", ""))
            return Resp(work("W1", "Fresh", 2026, 0, "10.1000/x"))

        with mock.patch.object(citation_graph.lit, "_get", side_effect=fake_get), mock.patch.object(citation_graph, "_in_library", return_value=False):
            g = citation_graph.graph("10.1000/x")
        self.assertEqual(g["cited_by"], [])
        self.assertFalse(any(c.startswith("cites:") for c in calls))

    def test_an_unknown_paper_is_an_empty_graph_with_a_message(self):
        g = self.run_graph(None)
        self.assertIsNone(g["center"])
        self.assertIn("does not know", g["message"])

    def test_the_identifier_forms(self):
        self.assertEqual(citation_graph._work_path("10.1038/nature12373"), "works/doi:10.1038/nature12373")
        self.assertEqual(citation_graph._work_path("https://doi.org/10.1038/nature12373."), "works/doi:10.1038/nature12373")
        self.assertEqual(citation_graph._work_path("PMID: 23868258"), "works/pmid:23868258")
        self.assertEqual(citation_graph._work_path("W2741809807"), "works/W2741809807")
        self.assertEqual(citation_graph._work_path("https://openalex.org/w2741809807"), "works/W2741809807")
        self.assertIsNone(citation_graph._work_path("not an identifier"))

    def test_text_that_is_not_an_identifier_is_a_value_error(self):
        with self.assertRaises(ValueError):
            citation_graph.graph("not an identifier")

    def test_the_limit_is_kept_within_bounds(self):
        seen = []

        def fake_get(url, params=None, headers=None, **kw):
            if "/works/" in url:
                return Resp(work("W1", "C", 2010, 5, "10.1000/x", refs=["W11"]))
            seen.append((params or {}).get("per-page"))
            return Resp({"results": []})

        with mock.patch.object(citation_graph.lit, "_get", side_effect=fake_get), mock.patch.object(citation_graph, "_in_library", return_value=False):
            citation_graph.graph("10.1000/x", limit=9999)
        self.assertEqual(set(seen), {citation_graph.MAX_LIMIT})

    def test_a_library_lookup_that_fails_does_not_fail_the_graph(self):
        with mock.patch.object(papers, "find_duplicate", side_effect=RuntimeError("db locked")):
            self.assertFalse(citation_graph._in_library({"doi": "10.1000/x", "title": "T", "year": 2020}))


if __name__ == "__main__":
    unittest.main()
