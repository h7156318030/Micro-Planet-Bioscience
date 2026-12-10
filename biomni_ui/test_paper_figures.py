"""Original figures of open-access papers: identifiers, metadata fallback, XML parsing, WebP to PNG, and the whole route.
Every network call is replaced by a stub; nothing is downloaded and no model is called."""

import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui import paper_figures as pf

XML = b"""<?xml version="1.0"?>
<article xmlns:xlink="http://www.w3.org/1999/xlink"><body>
<fig id="undfig1"><graphic xlink:href="ga1.webp"/></fig>
<fig id="fig1"><label>Fig. 1</label><caption><title>Design</title><p>Schematic of the delivery system.</p></caption><graphic xlink:href="gr1.webp"/></fig>
<fig id="fig2"><label>Fig. 2</label><caption><p>Characterisation of particles.</p></caption><graphic xlink:href="gr2"/></fig>
</body></article>"""


def webp_bytes(size=(40, 30)) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", size, (200, 30, 30)).save(buf, format="WEBP")
    return buf.getvalue()


class Identifiers(unittest.TestCase):
    def test_a_pmcid_is_used_as_it_is(self):
        with mock.patch.object(pf, "_get") as g:
            self.assertEqual(pf.resolve_pmcid("pmc13677969"), "PMC13677969")
            g.assert_not_called()

    def test_a_pmid_is_looked_up_in_europe_pmc(self):
        response = mock.Mock(status_code=200)
        response.json.return_value = {"resultList": {"result": [{"pmcid": "PMC123"}]}}
        with mock.patch.object(pf.httpx, "get", return_value=response) as g:
            self.assertEqual(pf.resolve_pmcid("42898639"), "PMC123")
        self.assertIn("EXT_ID:42898639", g.call_args.kwargs["params"]["query"])

    def test_a_doi_is_looked_up_in_europe_pmc(self):
        response = mock.Mock(status_code=200)
        response.json.return_value = {"resultList": {"result": [{"pmcid": "PMC9"}]}}
        with mock.patch.object(pf.httpx, "get", return_value=response) as g:
            self.assertEqual(pf.resolve_pmcid("10.1016/x.y"), "PMC9")
        self.assertIn('DOI:"10.1016/x.y"', g.call_args.kwargs["params"]["query"])

    def test_unknown_or_unparseable_input_gives_none(self):
        self.assertIsNone(pf.resolve_pmcid("not a paper"))


class Metadata(unittest.TestCase):
    def test_falls_back_to_the_next_version_folder(self):
        missing = mock.Mock(status_code=404)
        found = mock.Mock(status_code=200)
        found.json.return_value = {"title": "T", "license_code": "CC BY"}
        with mock.patch.object(pf.httpx, "get", side_effect=[missing, found]):
            meta = pf.metadata("PMC1")
        self.assertEqual(meta["_version"], 2)
        self.assertEqual(meta["license_code"], "CC BY")

    def test_no_record_gives_none(self):
        with mock.patch.object(pf.httpx, "get", return_value=mock.Mock(status_code=404)):
            self.assertIsNone(pf.metadata("PMC1"))


class Parsing(unittest.TestCase):
    def test_labels_captions_and_references_are_read(self):
        figs = pf.parse_figures(XML)
        self.assertEqual([f["label"] for f in figs], ["", "Fig. 1", "Fig. 2"])
        self.assertEqual(figs[1]["caption"], "Design Schematic of the delivery system.")
        self.assertEqual(figs[1]["href"], "gr1.webp")

    def test_a_figure_without_label_is_a_graphical_abstract(self):
        figs = pf.parse_figures(XML)
        self.assertTrue(figs[0]["graphical_abstract"])
        self.assertFalse(figs[1]["graphical_abstract"])

    def test_reference_without_extension_still_matches_the_file(self):
        media = ["s3://pmc-oa-opendata/PMC1.1/gr2.webp?md5=abc", "s3://pmc-oa-opendata/PMC1.1/gr1.webp?md5=def"]
        self.assertEqual(pf.match_media("gr2", media), "https://pmc-oa-opendata.s3.amazonaws.com/PMC1.1/gr2.webp")
        self.assertIsNone(pf.match_media("gr9", media))


class Images(unittest.TestCase):
    def test_webp_is_written_as_png(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            path = Path(d) / "fig1.png"
            size = pf._to_png(webp_bytes((40, 30)), path)
            self.assertEqual(size, (40, 30))
            self.assertEqual(path.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")


class Route(unittest.TestCase):
    def test_no_pmcid_explains_and_returns_no_figures(self):
        with mock.patch.object(pf, "resolve_pmcid", return_value=None):
            out = json.loads(pf.paper_figures("12345678"))
        self.assertEqual(out["figures"], [])
        self.assertTrue(out["notes"])

    def test_closed_paper_says_so_and_invents_nothing(self):
        with mock.patch.object(pf, "resolve_pmcid", return_value="PMC1"), mock.patch.object(pf, "metadata", return_value=None):
            out = json.loads(pf.paper_figures("PMC1"))
        self.assertEqual(out["figures"], [])
        self.assertIn("do not draw", " ".join(out["notes"]))

    def test_figures_are_saved_in_order_with_graphical_abstract_last(self):
        meta = {"title": "Paper", "license_code": "CC BY-NC-ND", "is_pmc_openaccess": True, "xml_url": "s3://pmc-oa-opendata/PMC1.1/PMC1.1.xml",
                "media_urls": ["s3://pmc-oa-opendata/PMC1.1/ga1.webp?md5=1", "s3://pmc-oa-opendata/PMC1.1/gr1.webp?md5=2",
                               "s3://pmc-oa-opendata/PMC1.1/gr2.webp?md5=3"]}

        def fake_get(url, params=None, retries=1):
            r = mock.Mock()
            if url.endswith(".xml"):
                r.content = XML
            else:
                r.content = webp_bytes()
            return r

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(pf, "resolve_pmcid", return_value="PMC1"), \
                mock.patch.object(pf, "metadata", return_value=meta), mock.patch.object(pf, "_get", side_effect=fake_get):
            out = json.loads(pf.paper_figures("PMC1", out_dir=str(Path(d) / "figs")))
            files = sorted(p.name for p in (Path(d) / "figs").iterdir())
        self.assertEqual(files, ["fig1.png", "fig2.png", "fig3.png"])
        self.assertEqual([f["label"] for f in out["figures"]], ["Fig. 1", "Fig. 2", ""])
        self.assertTrue(out["figures"][-1]["graphical_abstract"])
        self.assertEqual(out["license"], "CC BY-NC-ND")

    def test_the_figure_limit_is_respected(self):
        meta = {"is_pmc_openaccess": True, "xml_url": "s3://pmc-oa-opendata/PMC1.1/PMC1.1.xml",
                "media_urls": ["s3://pmc-oa-opendata/PMC1.1/gr1.webp?md5=2", "s3://pmc-oa-opendata/PMC1.1/gr2.webp?md5=3"]}

        def fake_get(url, params=None, retries=1):
            r = mock.Mock()
            r.content = XML if url.endswith(".xml") else webp_bytes()
            return r

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(pf, "resolve_pmcid", return_value="PMC1"), \
                mock.patch.object(pf, "metadata", return_value=meta), mock.patch.object(pf, "_get", side_effect=fake_get):
            out = json.loads(pf.paper_figures("PMC1", out_dir=d, max_figures=1))
        self.assertEqual(len(out["figures"]), 1)
        self.assertTrue(any("Stopped after 1" in n for n in out["notes"]))


if __name__ == "__main__":
    unittest.main()
