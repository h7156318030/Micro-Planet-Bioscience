"""The seven database tools added in round 1 (Enrichr, OLS, Monarch, MyGene, Human Protein Atlas, cBioPortal, ENCODE): their answers are
read from the public responses (checked here against the shapes the services return), and each is registered like the others."""

import unittest
from unittest import mock

from biomni_ui import dbtools as d
from biomni_ui.store import connectors
from biomni_ui.agent import fast_tools, native_agent

NEW = ("enrichr_enrichment", "ols_search", "monarch_search", "mygene_lookup", "hpa_expression", "cbioportal_studies", "encode_experiments")


def resp(payload=None, status=200):
    r = mock.Mock(status_code=status)
    r.json.return_value = payload
    r.raise_for_status = mock.Mock()
    return r


class Registry(unittest.TestCase):
    def test_each_new_tool_is_defined_listed_offered_and_switchable(self):
        schemas = {s["name"]: s for s in fast_tools._db_schemas()}
        for name in NEW:
            with self.subTest(tool=name):
                self.assertTrue(callable(getattr(d, name)))
                self.assertIn(name, fast_tools.DB_TOOLS)
                self.assertIn(name, native_agent.DIRECT_NAMES)
                self.assertIn(name, native_agent.DIRECT_KEYWORDS)
                self.assertIsNotNone(connectors.group_of(name))
                self.assertIn(name, schemas)
                self.assertIn(name, d._CACHED_TOOLS)

    def test_a_question_that_names_the_data_offers_the_tool(self):
        names = {s["name"] for s in native_agent.direct_specs("Run an enrichment analysis of these genes: TP53, BRCA1, EGFR")}
        self.assertIn("enrichr_enrichment", names)
        names = {s["name"] for s in native_agent.direct_specs("Which tissues express TP53 most? Use the Human Protein Atlas")}
        self.assertIn("hpa_expression", names)


class Enrichr(unittest.TestCase):
    def setUp(self):
        d.clear_cache()

    def test_rows_are_sorted_by_adjusted_p_and_show_the_hit_genes(self):
        terms = [[1, "cell cycle", 0.01, 1.0, 20.0, ["TP53", "CDK1"], 0.2, 0, 0],
                 [2, "apoptosis", 0.0001, 3.0, 90.5, ["TP53", "BAX", "BAK1"], 0.001, 0, 0]]
        with mock.patch.object(d.requests, "post", return_value=resp({"userListId": 7})) as post, \
                mock.patch.object(d.requests, "get", return_value=resp({"GO_Biological_Process_2023": terms})) as get:
            out = d.enrichr_enrichment("TP53, BRCA1, EGFR")
        self.assertIn("Enrichr, GO_Biological_Process_2023, 3 genes", out)
        self.assertLess(out.index("apoptosis"), out.index("cell cycle"))  # the smaller adjusted p comes first
        self.assertIn("TP53, BAX, BAK1", out)
        self.assertIn("TP53\nBRCA1\nEGFR", post.call_args.kwargs["files"]["list"][1])  # the symbols, one per line, nothing else is sent
        self.assertEqual(get.call_args.kwargs["params"]["userListId"], 7)

    def test_too_few_or_too_many_genes_and_unknown_libraries_are_refused_before_any_call(self):
        with mock.patch.object(d.requests, "post") as post:
            self.assertIn("at least 3", d.enrichr_enrichment("TP53, BRCA1"))
            self.assertIn("at most 500", d.enrichr_enrichment(" ".join(f"G{i}" for i in range(501))))
            self.assertIn("Unknown Enrichr library", d.enrichr_enrichment("TP53 BRCA1 EGFR", library="nope"))
        post.assert_not_called()

    def test_a_failed_call_is_reported_not_raised(self):
        with mock.patch.object(d.requests, "post", side_effect=OSError("offline")):
            self.assertIn("Enrichr query failed", d.enrichr_enrichment("TP53 BRCA1 EGFR"))


class Ontology(unittest.TestCase):
    def setUp(self):
        d.clear_cache()

    def test_ols_terms_show_the_obo_id_label_and_ontology(self):
        payload = {"response": {"docs": [{"obo_id": "HP:0005978", "label": "Type II diabetes mellitus", "ontology_name": "hp",
                                          "description": ["A type of diabetes mellitus initially characterized by insulin resistance."]}]}}
        with mock.patch.object(d.lit, "_json", return_value=payload) as j:
            out = d.ols_search("type 2 diabetes", ontology="HP")
        self.assertEqual(out, "HP:0005978 | Type II diabetes mellitus | hp | A type of diabetes mellitus initially characterized by insulin resistance.")
        self.assertEqual(j.call_args.kwargs["params"]["ontology"], "hp")

    def test_monarch_items_accept_a_category_string(self):
        payload = {"items": [{"id": "MONDO:0005015", "category": "biolink:Disease", "name": "diabetes mellitus", "description": "A metabolic disorder."}]}
        with mock.patch.object(d.lit, "_json", return_value=payload):
            self.assertEqual(d.monarch_search("diabetes"), "MONDO:0005015 | biolink:Disease | diabetes mellitus | A metabolic disorder.")

    def test_mygene_takes_the_first_ensembl_id_and_limits_to_human(self):
        payload = {"hits": [{"symbol": "TP53", "entrezgene": "7157", "name": "tumor protein p53", "ensembl": [{"gene": "ENSG00000141510"}, {"gene": "x"}]},
                            {"symbol": "TP53BP1", "entrezgene": "7158", "name": "TP53 binding protein 1", "ensembl": {"gene": "ENSG00000067369"}}]}
        with mock.patch.object(d.lit, "_json", return_value=payload) as j:
            out = d.mygene_lookup("TP53")
        self.assertIn("TP53 | 7157 | ENSG00000141510 | tumor protein p53", out)
        self.assertIn("TP53BP1 | 7158 | ENSG00000067369", out)
        self.assertEqual(j.call_args.kwargs["params"]["species"], "human")


class Expression(unittest.TestCase):
    def setUp(self):
        d.clear_cache()

    def test_hpa_takes_the_exact_gene_and_lists_the_top_tissues(self):
        rows = [{"Gene": "TP53INP1", "Ensembl": "ENSG1", "RNA tissue specificity": "Tissue enhanced", "RNA tissue specific nTPM": {"liver": "95"}},
                {"Gene": "TP53", "Ensembl": "ENSG00000141510", "RNA tissue specificity": "Group enriched",
                 "RNA tissue specific nTPM": {"thymus": "12.5", "lymph node": "30.1", "liver": "2"}}]
        with mock.patch.object(d.requests, "get", return_value=resp(rows)):
            out = d.hpa_expression("tp53")
        self.assertIn("TP53 (ENSG00000141510): RNA tissue specificity “Group enriched”", out)
        self.assertLess(out.index("lymph node"), out.index("thymus"))  # higher nTPM first
        self.assertNotIn("TP53INP1", out)

    def test_hpa_says_so_when_a_gene_has_no_tissue_ranking(self):
        rows = [{"Gene": "TP53", "Ensembl": "ENSG00000141510", "RNA tissue specificity": "Low tissue specificity", "RNA tissue specific nTPM": None}]
        with mock.patch.object(d.requests, "get", return_value=resp(rows)):
            out = d.hpa_expression("TP53")
        self.assertIn("“Low tissue specificity”", out)
        self.assertIn("no tissue ranking", out)

    def test_hpa_refuses_a_non_symbol_and_says_when_a_gene_is_missing(self):
        with mock.patch.object(d.requests, "get") as get:
            self.assertIn("one human gene symbol", d.hpa_expression("TP53; drop table"))
        get.assert_not_called()
        with mock.patch.object(d.requests, "get", return_value=resp([])):
            self.assertIn("no gene named FAKEGENE", d.hpa_expression("FAKEGENE"))

    def test_cbioportal_lists_studies_with_samples(self):
        studies = [{"studyId": "brca_tcga", "name": "Breast Invasive Carcinoma (TCGA, PanCancer Atlas)", "cancerTypeId": "brca", "allSampleCount": 1084}]
        with mock.patch.object(d.lit, "_json", return_value=studies):
            out = d.cbioportal_studies("breast")
        self.assertIn("brca_tcga | Breast Invasive Carcinoma (TCGA, PanCancer Atlas) | brca | 1084 samples", out)

    def test_cbioportal_says_when_nothing_matches(self):
        with mock.patch.object(d.lit, "_json", return_value=[]):
            self.assertIn("has no study", d.cbioportal_studies("zzz"))

    def test_encode_reads_a_target_given_as_an_object_or_as_a_path(self):
        graph = {"@graph": [{"accession": "ENCSR1", "assay_title": "TF ChIP-seq", "target": {"label": "CTCF"}, "biosample_summary": "HepG2"},
                            {"accession": "ENCSR2", "assay_title": "ATAC-seq", "target": "/targets/CTCF-human/", "biosample_summary": "K562"}]}
        with mock.patch.object(d.lit, "_json", return_value=graph):
            out = d.encode_experiments("CTCF")
        self.assertIn("ENCSR1 | TF ChIP-seq | CTCF | HepG2", out)
        self.assertIn("ENCSR2 | ATAC-seq | CTCF-human | K562", out)


if __name__ == "__main__":
    unittest.main()
