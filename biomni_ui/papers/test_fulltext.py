"""P4-2: a PubMed ID becomes its PubMed Central ID; the article text is the paper library's own reader (papers.fetch_pmc_text)."""

from __future__ import annotations

import unittest
from unittest import mock

import httpx

from biomni_ui.papers import fulltext, papers

LONG = "The first paragraph describes the construct, its delivery route and the measured outcome in the treated animals."
XML = f"""<?xml version="1.0"?>
<article><front><article-meta><article-title>A title</article-title></article-meta></front>
<body><sec><p>{LONG}</p><p>short</p></sec></body></article>""".encode("utf-8")


def idconv_handler(idconv_json, idconv_status=200):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(idconv_status, json=idconv_json)
    return handler


class FullText(unittest.TestCase):
    def use_idconv(self, handler):
        return mock.patch.object(fulltext, "TRANSPORT", httpx.MockTransport(handler))

    def use_article(self, body=XML, status=200):
        return mock.patch.object(papers, "FETCH_BYTES", return_value=(status, body, ""))

    def test_a_pubmed_id_becomes_its_pubmed_central_id(self):
        with self.use_idconv(idconv_handler({"records": [{"pmid": "123", "pmcid": "PMC9999"}]})):
            self.assertEqual(fulltext.pmcid_for("123"), "PMC9999")

    def test_an_article_not_in_pubmed_central_has_no_pmcid(self):
        with self.use_idconv(idconv_handler({"records": [{"pmid": "123", "status": "error"}]})):
            self.assertIsNone(fulltext.pmcid_for("123"))

    def test_the_text_is_the_library_readers_text(self):
        with self.use_idconv(idconv_handler({"records": [{"pmcid": "PMC9999"}]})), self.use_article():
            got = fulltext.fetch("123")
        self.assertEqual(got["pmcid"], "PMC9999")
        self.assertIn(LONG, got["text"])
        self.assertNotIn("short", got["text"])  # short paragraphs are left out by the library reader
        self.assertEqual(got["chars"], len(got["text"]))

    def test_a_paper_without_full_text_says_so_and_fetches_no_article(self):
        with self.use_idconv(idconv_handler({"records": [{"pmid": "123"}]})), self.use_article() as fetch:
            got = fulltext.fetch("123")
        fetch.assert_not_called()
        self.assertIsNone(got["pmcid"])
        self.assertIn("No full text", got["note"])

    def test_a_pubmed_id_must_be_digits(self):
        with self.assertRaises(ValueError):
            fulltext.pmcid_for("PMC123; drop")

    def test_a_failed_lookup_is_an_error_not_an_empty_article(self):
        with self.use_idconv(idconv_handler({}, idconv_status=503)):
            with self.assertRaises(RuntimeError):
                fulltext.pmcid_for("123")

    def test_an_article_with_no_readable_text_is_reported(self):
        with self.use_idconv(idconv_handler({"records": [{"pmcid": "PMC1"}]})), self.use_article(body=b"<article><front/></article>"):
            got = fulltext.fetch("123")
        self.assertEqual(got["text"], "")
        self.assertIn("no text could be read", got["note"])


if __name__ == "__main__":
    unittest.main()
