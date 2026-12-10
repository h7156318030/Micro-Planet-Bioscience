import json
import unittest
from unittest import mock

from biomni_ui import web

REAL_EXA_SEARCH = web.exa_search  # captured before the class setUp replaces it


class Search(unittest.TestCase):
    def setUp(self):
        # The hosted Exa search is made unavailable here, so no test reaches the network.
        p = mock.patch.object(web, "exa_search", side_effect=RuntimeError("no network in tests"))
        p.start()
        self.addCleanup(p.stop)

    def test_exa_results_are_listed_with_title_site_url_and_snippet(self):
        rows = [{"title": "Page A", "site": "a.org", "url": "https://a.org/x", "snippet": "about A"}]
        with mock.patch.object(web, "exa_search", return_value=rows):
            out = web.web_search("王文石")
        self.assertIn("[1] Page A | a.org", out)
        self.assertIn("https://a.org/x", out)
        self.assertIn("about A", out)

    def test_when_exa_is_unavailable_nothing_else_answers(self):
        with mock.patch.object(web.requests, "get") as get:
            out = web.web_search("王文石")
        self.assertIn("unavailable", out)
        self.assertNotIn("http", out)
        get.assert_not_called()  # no scraper of search pages

    def test_no_results_is_said_plainly(self):
        with mock.patch.object(web, "exa_search", return_value=[]):
            self.assertIn("returned no results", web.web_search("q"))

    def test_exa_reply_is_parsed_into_title_url_and_text(self):
        text = ("Title: Wenshi Wang\nURL: https://linkedin.com/in/w\nPublished: 2026-10-05T06:33:07.000Z\nAuthor: N/A\nHighlights:\n# Wenshi Wang\n\nSVP Tech & Ops\n"
                "\n---\n\nTitle: Second\nURL: https://b.org/2\nPublished: N/A\nAuthor: N/A\nText:\nBody of second.")
        sse = f'event: message\ndata: {{"result": {{"content": [{{"type": "text", "text": {json.dumps(text)}}}]}}}}\n\n'

        class Reply:
            headers = {"content-type": "text/event-stream"}

            def __init__(self, body):
                self.content = body.encode("utf-8")

            def raise_for_status(self):
                pass

        # the three requests in order: initialize, the initialized notice, then the search call
        calls = [Reply('event: message\ndata: {"result": {}}\n\n'), Reply(""), Reply(sse)]
        with mock.patch.object(web.requests, "post", side_effect=lambda *a, **k: calls.pop(0)):
            rows = REAL_EXA_SEARCH("q", 5)
        self.assertEqual([r["url"] for r in rows], ["https://linkedin.com/in/w", "https://b.org/2"])
        self.assertEqual(rows[0]["title"], "Wenshi Wang")
        self.assertIn("SVP Tech & Ops", rows[0]["snippet"])
        self.assertEqual(rows[1]["snippet"], "Body of second.")


if __name__ == "__main__":
    unittest.main()
