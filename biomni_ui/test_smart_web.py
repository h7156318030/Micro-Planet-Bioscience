import unittest
from unittest import mock

from biomni_ui import lit, web
from biomni_ui.tools import fast_connectors, mpb_sdk


class TestSmartWebRouting(unittest.TestCase):
    def test_pubmed_url_routes_to_paper_abstracts(self):
        with mock.patch.object(lit, "paper_abstracts", return_value="PMID: 35320644 | DESTINY-Breast03\nAbstract: HR 0.28") as pa:
            out = web.read_webpage("https://pubmed.ncbi.nlm.nih.gov/35320644/")
        pa.assert_called_once_with(["35320644"])
        self.assertIn("HR 0.28", out)
        self.assertIn("Title: PubMed 35320644", out)

    def test_clinicaltrials_url_routes_to_v2_api(self):
        fake = mock.Mock()
        fake.raise_for_status.return_value = None
        fake.json.return_value = {
            "protocolSection": {
                "identificationModule": {"briefTitle": "DS-8201a Versus T-DM1"},
                "statusModule": {"overallStatus": "ACTIVE_NOT_RECRUITING"},
                "designModule": {"phases": ["PHASE3"], "enrollmentInfo": {"count": 524}},
                "outcomesModule": {"primaryOutcomes": [{"measure": "PFS", "timeFrame": "36 months"}]},
            },
            "hasResults": False,
        }
        with mock.patch.object(web.requests, "get", return_value=fake) as get:
            out = web.read_webpage("https://clinicaltrials.gov/study/NCT03529110")
        self.assertIn("https://clinicaltrials.gov/api/v2/studies/NCT03529110", get.call_args[0][0])
        self.assertIn("PHASE3", out)
        self.assertIn("524", out)

    def test_dailymed_druginfo_rewrites_to_full_xsl_label(self):
        fake = web._BufferedResponse(
            200,
            {"content-type": "text/html; charset=utf-8"},
            b"<html><head><title>Enhertu Label</title></head><body><main>DAR approximately 8</main></body></html>",
            "https://dailymed.nlm.nih.gov/dailymed/fda/fdaDrugXsl.cfm?setid=7e67e73e-ddf4-4e4d-8b5a-234d92282a9b",
        )
        with mock.patch.object(web, "_fetch", return_value=fake) as f:
            out = web.read_webpage("https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=7e67e73e-ddf4-4e4d-8b5a-234d92282a9b")
        self.assertIn("fdaDrugXsl.cfm?setid=7e67e73e-ddf4-4e4d-8b5a-234d92282a9b", f.call_args[0][0])
        self.assertIn("DAR approximately 8", out)

    def test_xml_content_type_extracts_clean_text(self):
        fake = web._BufferedResponse(
            200,
            {"content-type": "application/xml; charset=utf-8"},
            b"<document><title>SPL Label</title><text>Cleavable tetrapeptide linker</text></document>",
            "https://nctr-crs.fda.gov/sample.xml",
        )
        with mock.patch.object(web, "_fetch", return_value=fake):
            out = web.read_webpage("https://nctr-crs.fda.gov/sample.xml")
        self.assertIn("SPL Label", out)
        self.assertIn("Cleavable tetrapeptide linker", out)

    def test_paywall_403_returns_actionable_hint(self):
        import httpx

        req = httpx.Request("GET", "https://www.nejm.org/doi/full/10.1056/NEJMoa2115022")
        err = httpx.HTTPStatusError("403", request=req, response=httpx.Response(403, request=req))
        with mock.patch.object(web, "_fetch", side_effect=err):
            out = web.read_webpage("https://www.nejm.org/doi/full/10.1056/NEJMoa2115022")
        self.assertIn("paper_abstracts", out)
        self.assertIn("Access blocked (HTTP 403)", out)

    def test_fda_drug_label_formats_compact_sections(self):
        sample = {
            "results": [
                {
                    "set_id": "abc-123",
                    "openfda": {"brand_name": ["ENHERTU"], "generic_name": ["fam-trastuzumab deruxtecan-nxki"]},
                    "boxed_warning": ["INTERSTITIAL LUNG DISEASE"],
                    "description": ["DAR is approximately 8 with a cleavable linker."],
                }
            ]
        }
        with mock.patch.object(fast_connectors.http_cache, "fetch_json", return_value=sample):
            out = fast_connectors.fda_drug_label("Enhertu")
            via_sdk = mpb_sdk.fda_label("Enhertu")
        self.assertEqual(out, via_sdk)
        self.assertIn("INTERSTITIAL LUNG DISEASE", out)
        self.assertIn("DAR is approximately 8", out)
        self.assertIn("fdaDrugXsl.cfm?setid=abc-123", out)

    def test_call_connector_normalizes_drug_name_alias(self):
        captured: dict[str, object] = {}

        def fake_runner(args):
            captured.update(args)
            return {"drug": args.get("drug"), "ok": True}

        orig = fast_connectors.REGISTRY["openfda_drug_label"]
        patched = fast_connectors.ConnectorSpec(
            orig.id, orig.domain, orig.description, orig.use_when,
            orig.required, orig.params, orig.scheduling, orig.ttl_seconds, fake_runner,
        )
        with mock.patch.dict(fast_connectors.REGISTRY, {"openfda_drug_label": patched}):
            out = fast_connectors.call_connector("openfda_drug_label", {"drug_name": "Kadcyla"})
        self.assertEqual(captured.get("drug"), "Kadcyla")
        self.assertTrue(out.get("ok"))

    def test_pmc_url_routes_to_europepmc_fulltext_xml(self):
        fake = mock.Mock()
        fake.status_code = 200
        fake.text = "<article><front><title>Bystander effect</title></front><body><p>DS-8201a killed both HER2+ and HER2- cells.</p></body></article>"
        with mock.patch.object(web.requests, "get", return_value=fake) as get:
            out = web.read_webpage("https://pmc.ncbi.nlm.nih.gov/articles/PMC4946713/")
        self.assertIn("europepmc/webservices/rest/PMC4946713/fullTextXML", get.call_args[0][0])
        self.assertIn("PMC4946713 (Europe PMC Open-Access Full Text)", out)
        self.assertIn("DS-8201a killed both HER2+ and HER2- cells.", out)


if __name__ == "__main__":
    unittest.main()
