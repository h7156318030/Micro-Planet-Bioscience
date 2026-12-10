import importlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.skills import plugins

# The lists the code held before the plugin manifests existed. The manifests must give back exactly these (as sets; the order
# of the database tools in the prompt may differ). A change to a connector is made in its plugins/<id>/plugin.json and this list
# is then updated on purpose.
OLD_GROUP_IDS = ["gnomad", "clinicaltrials", "openfda", "chembl", "opentargets", "uniprot", "gtex", "geo", "string", "reactome",
                 "literature", "civic", "ensembl", "pdb", "pubchem", "openalex", "dgidb", "enrichr", "ols", "monarch", "mygene",
                 "hpa", "cbioportal", "encode", "interpro", "clinvar", "jaspar", "lens"]
OLD_DIRECT = {"clinical_trials", "fda_adverse_events", "chembl_target_compounds", "open_targets", "target_tractability", "uniprot_lookup",
              "gtex_expression", "gnomad_constraint", "geo_search", "string_interactions", "reactome_pathways",
              "pubmed_search", "europepmc_search", "paper_abstracts", "civic_gene_variants",
              "ensembl_gene", "pdb_structures", "alphafold_structure", "pubchem_compound", "openalex_works", "dgidb_interactions",
              "enrichr_enrichment", "ols_search", "monarch_search", "mygene_lookup", "hpa_expression", "cbioportal_studies", "encode_experiments",
              "interpro_domains", "clinvar_variants", "jaspar_matrices", "lens_patent_search"}
OLD_CACHED = {"clinical_trials", "fda_adverse_events", "chembl_target_compounds", "open_targets", "target_tractability", "uniprot_lookup",
              "gtex_expression", "gnomad_constraint", "geo_search", "string_interactions", "reactome_pathways", "ensembl_gene",
              "pdb_structures", "alphafold_structure", "pubchem_compound", "openalex_works", "dgidb_interactions",
              "enrichr_enrichment", "ols_search", "monarch_search", "mygene_lookup", "hpa_expression", "cbioportal_studies", "encode_experiments",
              "interpro_domains", "clinvar_variants", "jaspar_matrices"}
OLD_DB_TOOLS = {"clinical_trials", "fda_adverse_events", "chembl_target_compounds", "open_targets", "target_tractability", "uniprot_lookup",
                "gtex_expression", "gnomad_constraint", "geo_search", "string_interactions", "reactome_pathways",
                "ensembl_gene", "pdb_structures", "alphafold_structure", "pubchem_compound", "openalex_works", "dgidb_interactions",
                "enrichr_enrichment", "ols_search", "monarch_search", "mygene_lookup", "hpa_expression", "cbioportal_studies", "encode_experiments",
                "interpro_domains", "clinvar_variants", "jaspar_matrices", "lens_patent_search"}
OLD_KEYWORDS = {
    "gnomad_constraint": ("gnomad", "pli", "loeuf", "约束", "constraint", "missense", "lof"),
    "clinical_trials": ("临床试验", "clinical trial", "clinicaltrials", "nct", "trial", "登记"),
    "fda_adverse_events": ("不良反应", "不良事件", "adverse", "faers", "openfda", "药物安全"),
    "chembl_target_compounds": ("chembl", "化合物", "compound", "ic50", "活性", "抑制剂"),
    "open_targets": ("open targets", "opentargets", "靶点", "疾病关联", "关联疾病", "target-disease"),
    "target_tractability": ("成药", "tractab", "druggab", "可成药"),
    "uniprot_lookup": ("uniprot", "蛋白", "protein", "功能域", "亚细胞"),
    "gtex_expression": ("gtex", "表达", "expression", "组织表达"),
    "geo_search": ("geo", "表达数据集", "gds", "数据集检索"),
    "string_interactions": ("string", "相互作用", "互作", "interaction", "partner"),
    "reactome_pathways": ("reactome", "通路", "pathway"),
    "pubmed_search": ("pubmed", "文献", "论文", "综述", "review", "paper", "pmid", "发表"),
    "europepmc_search": ("europe pmc", "europepmc", "preprint", "预印本", "文献", "论文", "综述"),
    "paper_abstracts": ("摘要", "abstract", "pmid", "doi", "论文", "文献"),
    "civic_gene_variants": ("civic", "肿瘤变异", "somatic", "体细胞", "cancer variant"),
    "enrichr_enrichment": ("enrich", "富集", "gene set", "基因集", "go term", "over-representation", "富集分析"),
    "ols_search": ("ontology", "本体", "ols", "标准术语", "标准 id", "mondo", "uberon", "efo"),
    "monarch_search": ("monarch", "phenotype", "表型", "疾病基因", "rare disease", "罕见病"),
    "mygene_lookup": ("mygene", "entrez", "基因 id", "基因id", "gene id", "ensembl id", "标识符", "id 转换", "identifier"),
    "hpa_expression": ("human protein atlas", "protein atlas", "hpa", "组织表达", "组织特异", "tissue expression"),
    "cbioportal_studies": ("cbioportal", "tcga", "癌症基因组", "cancer genomics", "队列", "cohort"),
    "encode_experiments": ("encode", "chip-seq", "atac", "调控元件", "增强子", "enhancer", "转录因子", "transcription factor"),
    "interpro_domains": ("interpro", "domain", "结构域", "家族", "protein family", "功能域"),
    "clinvar_variants": ("clinvar", "致病", "pathogenic", "变异分类", "variant classification", "临床意义"),
    "jaspar_matrices": ("jaspar", "motif", "结合位点", "binding motif", "结合谱"),
    "lens_patent_search": ("patent", "专利", "lens", "发明", "专利检索", "invention"),
}
OLD_PRESET = {"id": "patsnap", "name": "PatSnap patent search (智慧芽)", "url": "", "header": "Authorization", "key_param": "apikey",
              "needs_address": True,
              "note": ("PatSnap gives each MCP server its own address. In your PatSnap account (open.patsnap.com, MCP servers, the server's Connect "
                       "panel), copy the address and paste it here, with your key in the Key field. The key is sent as the apikey parameter, as "
                       "PatSnap asks. Uses your PatSnap quota.")}


class Shipped(unittest.TestCase):
    def test_every_shipped_manifest_loads_without_errors(self):
        loaded, errors = plugins.load(refresh=True)
        self.assertEqual(errors, [])
        self.assertEqual(len(loaded), len(OLD_GROUP_IDS) + 1 + 3 + 2)  # the database and MCP plugins, four knowledge sources, two capabilities

    def test_the_connector_switches_are_the_same_connectors_in_the_same_order(self):
        groups = plugins.database_groups()
        self.assertEqual([g["id"] for g in groups], OLD_GROUP_IDS)
        from biomni_ui.store import connectors

        self.assertEqual(connectors.GROUPS, groups)

    def test_direct_tools_keywords_cache_and_schemas_match_the_old_lists(self):
        from biomni_ui import dbtools
        from biomni_ui.agent import fast_tools, native_agent

        self.assertEqual(set(native_agent.DIRECT_NAMES), OLD_DIRECT)
        self.assertEqual(dict(native_agent.DIRECT_KEYWORDS), OLD_KEYWORDS)
        self.assertEqual(set(dbtools._CACHED_TOOLS), OLD_CACHED)
        self.assertEqual(set(fast_tools.DB_TOOLS), OLD_DB_TOOLS)

    def test_the_mcp_presets_are_the_same(self):
        from biomni_ui.tools import mcp_client

        self.assertEqual(mcp_client.PRESETS, [OLD_PRESET])

    def test_every_tool_function_can_be_found_and_is_callable(self):
        for plugin, tool in plugins.tools():
            module, attr = tool.function.split(":", 1)
            fn = getattr(importlib.import_module(module), attr, None)
            self.assertTrue(callable(fn), tool.function)

    def test_cached_tools_are_functions_of_the_database_module(self):
        for plugin, tool in plugins.tools():
            if tool.cached:
                self.assertEqual(tool.module, "biomni_ui.dbtools", tool.name)

    def test_the_status_lists_every_plugin_and_no_errors(self):
        s = plugins.status()
        self.assertEqual(s["errors"], [])
        self.assertGreaterEqual(len(s["plugins"]), len(OLD_GROUP_IDS) + 1 + 3 + 2)  # the shipped ones, as the status shows them (the MCP servers the person connected come on top)
        self.assertIn("patsnap", {p["id"] for p in s["plugins"]})


class Validation(unittest.TestCase):
    """A bad manifest is reported and skipped; the rest still load. Each case writes its own plugin folder."""

    GOOD_DB = {"schema": 1, "id": "good", "kind": "database", "title": "Good connector", "order": 1,
               "tools": [{"name": "good_tool", "function": "biomni_ui.dbtools:uniprot_lookup", "direct": True, "keywords": ["good"]}]}

    def load_with(self, manifests: dict[str, object]):
        root = Path(self._tmp.name)
        for folder, body in manifests.items():
            (root / folder).mkdir(parents=True, exist_ok=True)
            text = body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)
            (root / folder / "plugin.json").write_text(text, encoding="utf-8")
        with mock.patch.object(plugins, "ROOT", root):
            return plugins.load(refresh=True)

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)

    def tearDown(self):
        plugins.load(refresh=True)  # back to the shipped plugins
        self._tmp.cleanup()

    def test_a_bad_json_file_is_reported_and_the_good_plugin_still_loads(self):
        loaded, errors = self.load_with({"good": self.GOOD_DB, "broken": "{not json"})
        self.assertEqual([p.id for p in loaded], ["good"])
        self.assertTrue(any(e.startswith("broken/plugin.json") for e in errors), errors)

    def test_a_function_outside_biomni_ui_is_refused(self):
        bad = dict(self.GOOD_DB, id="evil", tools=[{"name": "evil_tool", "function": "os:system"}])
        loaded, errors = self.load_with({"evil": bad})
        self.assertEqual(loaded, [])
        self.assertIn("biomni_ui.module:function", errors[0])

    def test_an_mcp_plugin_needs_https_and_cannot_add_python(self):
        plain = {"schema": 1, "id": "web", "kind": "mcp", "title": "Plain", "order": 2, "url": "http://example.org/mcp"}
        with_code = dict(plain, id="code", url="https://example.org/mcp", tools=[{"name": "x", "function": "biomni_ui.lit:pubmed_search"}])
        loaded, errors = self.load_with({"web": plain, "code": with_code})
        self.assertEqual([p.id for p in loaded], ["code"])  # the extra tools key is ignored
        self.assertTrue(any(e.startswith("web/plugin.json") and "https" in e for e in errors), errors)

    def test_the_id_must_match_the_folder_name(self):
        loaded, errors = self.load_with({"folder": dict(self.GOOD_DB)})
        self.assertEqual(loaded, [])
        self.assertIn("must match the folder name", errors[0])

    def test_a_tool_offered_by_two_plugins_is_reported(self):
        other = dict(self.GOOD_DB, id="other", title="Other", order=2)
        loaded, errors = self.load_with({"good": self.GOOD_DB, "other": other})
        self.assertTrue(any("already offered" in e for e in errors), errors)

    def test_a_missing_folder_is_reported(self):
        with mock.patch.object(plugins, "ROOT", Path(self._tmp.name) / "nope"):
            loaded, errors = plugins.load(refresh=True)
        self.assertEqual(loaded, [])
        self.assertIn("plugins folder not found", errors[0])


class Management(unittest.TestCase):
    """The switches and checks that Settings shows. The network is never used: the probe function is replaced, the store files are temporary."""

    def setUp(self):
        from biomni_ui.store import connectors
        from biomni_ui.tools import mcp_client

        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        root = Path(self._tmp.name)
        self._patches = [
            mock.patch.object(connectors, "STORE", root / "connectors.json"),
            mock.patch.object(plugins, "CHECKS", root / "plugin_checks.json"),
            mock.patch.object(mcp_client, "STORE", root / "mcp_servers.json"),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in self._patches:
            p.stop()
        self._tmp.cleanup()

    def test_every_shipped_database_plugin_has_a_probe_on_one_of_its_tools(self):
        for p in plugins._of_kind("database"):
            self.assertIsNotNone(p.probe, p.id)
            self.assertIn(p.probe["tool"], [t.name for t in p.tools], p.id)

    def test_a_check_that_answers_is_ok_and_is_kept(self):
        with mock.patch.object(plugins, "_run_probe", return_value="TP53 pLI 1.000, LOEUF 0.418"):
            result = plugins.check("gnomad")
        self.assertTrue(result["ok"])
        self.assertIn("LOEUF", result["detail"])
        self.assertEqual(plugins._read_checks()["gnomad"]["ok"], True)

    def test_a_check_that_reports_a_failure_word_is_not_ok(self):
        with mock.patch.object(plugins, "_run_probe", return_value="The database failed: timeout"):
            self.assertFalse(plugins.check("gnomad")["ok"])

    def test_a_probe_that_raises_is_kept_with_its_reason(self):
        with mock.patch.object(plugins, "_run_probe", side_effect=RuntimeError("no network")):
            result = plugins.check("gnomad")
        self.assertFalse(result["ok"])
        self.assertIn("no network", result["detail"])

    def test_a_switched_off_connector_is_not_probed(self):
        plugins.set_enabled("gnomad", False)
        with mock.patch.object(plugins, "_run_probe") as probe:
            result = plugins.check("gnomad")
        probe.assert_not_called()
        self.assertFalse(result["ok"])
        plugins.set_enabled("gnomad", True)

    def test_the_switch_is_stored_and_shows_in_the_status(self):
        plugins.set_enabled("gnomad", False)
        row = next(p for p in plugins.status()["plugins"] if p["id"] == "gnomad")
        self.assertFalse(row["enabled"])
        plugins.set_enabled("gnomad", True)
        row = next(p for p in plugins.status()["plugins"] if p["id"] == "gnomad")
        self.assertTrue(row["enabled"])

    def test_a_lens_check_waits_for_its_token(self):
        with mock.patch("biomni_ui.papers.patents.status", return_value={"lens": {"set": False, "hint": ""}}), \
                mock.patch.object(plugins, "_run_probe") as probe:
            result = plugins.check("lens")
        probe.assert_not_called()
        self.assertIsNone(result["ok"])
        self.assertIn("token", result["detail"])

    def test_an_mcp_server_that_was_not_added_cannot_be_switched_or_checked_yet(self):
        with self.assertRaises(ValueError):
            plugins.set_enabled("patsnap", True)
        self.assertFalse(plugins.check("patsnap")["ok"])

    def test_a_server_added_by_hand_is_a_row_with_its_switch_check_and_remove(self):
        from biomni_ui.tools import mcp_client

        mcp_client.add("My server", "https://example.org/mcp", "", "Authorization", "note", preset_id=None)
        sid = mcp_client._load()[0]["id"]
        row = next(p for p in plugins.status()["plugins"] if p["id"] == sid)
        self.assertEqual(row["kind"], "mcp")
        self.assertTrue(row["custom"])
        self.assertFalse(row["enabled"])
        with mock.patch.object(mcp_client, "test_server", return_value={"ok": True, "tools": [{"name": "search"}]}):
            result = plugins.check(sid)
        self.assertTrue(result["ok"])
        plugins.set_enabled(sid, True)
        self.assertTrue(next(p for p in plugins.status()["plugins"] if p["id"] == sid)["enabled"])

    def test_an_unknown_plugin_is_a_key_error(self):
        with self.assertRaises(KeyError):
            plugins.check("no-such-plugin")
        with self.assertRaises(KeyError):
            plugins.set_enabled("no-such-plugin", True)

    def test_a_probe_must_name_one_of_the_plugins_tools(self):
        bad = {"schema": 1, "id": "p", "kind": "database", "title": "P", "order": 1,
               "tools": [{"name": "good_tool", "function": "biomni_ui.dbtools:uniprot_lookup"}],
               "probe": {"tool": "other_tool", "args": {}}}
        with self.assertRaises(ValueError):
            plugins.parse(bad, Path("p"))

    def test_a_requirement_outside_the_list_is_refused(self):
        bad = {"schema": 1, "id": "p", "kind": "database", "title": "P", "order": 1, "requires": "password",
               "tools": [{"name": "good_tool", "function": "biomni_ui.dbtools:uniprot_lookup"}]}
        with self.assertRaises(ValueError):
            plugins.parse(bad, Path("p"))


if __name__ == "__main__":
    unittest.main()


class Addresses(unittest.TestCase):
    """What a manifest may leave to the user (the address of PatSnap's server), and which requirement a knowledge source may have."""

    def test_an_mcp_manifest_may_leave_its_address_to_the_user_but_its_key_parameter_must_be_a_name(self):
        ok = plugins.parse({"schema": 1, "id": "srv", "kind": "mcp", "title": "Srv", "order": 9, "key_param": "apikey"}, Path("srv"))
        self.assertEqual(ok.url, "")
        self.assertTrue(ok.needs_address)
        self.assertEqual(ok.key_param, "apikey")
        with self.assertRaises(ValueError):
            plugins.parse({"schema": 1, "id": "srv", "kind": "mcp", "title": "Srv", "order": 9, "key_param": "api key"}, Path("srv"))
        with self.assertRaises(ValueError):
            plugins.parse({"schema": 1, "id": "srv", "kind": "mcp", "title": "Srv", "order": 9, "url": "http://x.example/mcp"}, Path("srv"))

    def test_a_knowledge_source_can_need_the_notion_token_and_only_known_requirements_are_accepted(self):
        k = plugins.parse({"schema": 1, "id": "kn", "kind": "knowledge", "title": "N", "order": 1, "kb_kind": "page",
                           "requires": "notion_token"}, Path("kn"))
        self.assertEqual(k.requires, "notion_token")
        with self.assertRaises(ValueError):
            plugins.parse({"schema": 1, "id": "kn", "kind": "knowledge", "title": "N", "order": 1, "kb_kind": "page",
                           "requires": "bogus"}, Path("kn"))

    def test_notion_is_not_ready_until_its_token_is_connected(self):
        with mock.patch("biomni_ui.store.notion.status", return_value={"connected": False}):
            self.assertFalse(plugins._requirement_met("notion_token"))
        with mock.patch("biomni_ui.store.notion.status", return_value={"connected": True}):
            self.assertTrue(plugins._requirement_met("notion_token"))

    def test_the_status_row_of_a_source_that_needs_a_token_says_so(self):
        with mock.patch("biomni_ui.store.notion.status", return_value={"connected": False}):
            row = next(p for p in plugins.status()["plugins"] if p["id"] == "knowledge-notion")
        self.assertEqual(row["requires"], "notion_token")
        self.assertFalse(row["requirement_met"])
        patsnap = next(p for p in plugins.status()["plugins"] if p["id"] == "patsnap")
        self.assertTrue(patsnap["needs_address"])
        self.assertEqual(patsnap["key_param"], "apikey")
        self.assertEqual(patsnap["url"], "")
