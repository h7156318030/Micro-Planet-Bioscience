"""The directory of important websites: kept with a note and the question that found it, searched and read like the rest of the library, and counted when it is used."""

import tempfile
import time
import unittest
from pathlib import Path

from biomni_ui.store import capabilities as cap
from biomni_ui.store import kb, notes, sites


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved = notes.STORE
        notes.STORE = Path(self._tmp.name) / "app.db"
        cap._CACHE["rows"] = None
        cap._CACHE["files"] = None
        self.addCleanup(self.cleanup)

    def cleanup(self):
        notes.STORE = self._saved
        cap._CACHE["rows"] = None
        cap._CACHE["files"] = None
        self._tmp.cleanup()


class Addresses(unittest.TestCase):
    def test_an_address_is_made_plain(self):
        self.assertEqual(sites.normalize("www.FDA.gov/vaccines-blood-biologics/#top"), ("https://fda.gov/vaccines-blood-biologics", "fda.gov"))
        self.assertEqual(sites.normalize("http://eutils.ncbi.nlm.nih.gov/entrez/?db=pubmed"), ("http://eutils.ncbi.nlm.nih.gov/entrez?db=pubmed", "eutils.ncbi.nlm.nih.gov"))
        for bad in ("", "   ", "ftp://x.org/a", "localhost", "javascript:alert(1)"):
            with self.assertRaises(ValueError, msg=bad):
                sites.normalize(bad)


class Keeping(Base):
    def test_a_site_is_kept_once_and_a_second_add_fills_the_empty_fields(self):
        first = sites.add("https://www.cde.org.cn/ichWeb", title="CDE ICH 专栏", note="", kind="regulator", source_prompt="下载 ICH 翻译稿")
        self.assertFalse(first["existing"])
        again = sites.add("cde.org.cn/ichWeb/", note="ICH 指导原则的中文翻译稿，按 Q/E/S/M 分类；脚本访问会被反爬页拦住，需要浏览器。", tags="ICH, CDE")
        self.assertTrue(again["existing"])
        self.assertEqual(again["id"], first["id"])
        self.assertIn("反爬", again["note"])
        self.assertEqual(again["title"], "CDE ICH 专栏")  # what was there is kept
        self.assertEqual(again["tags"], ["ICH", "CDE"])
        self.assertEqual(len(sites.listing()), 1)

    def test_update_and_delete_keep_the_search_index_in_step(self):
        s = sites.add("https://www.fda.gov/media/196183", title="FDA potency guidance", note="效力保证指南")
        self.assertEqual([r["id"] for r in kb.search("效力保证")], [f"site:{s['id']}"])
        sites.update(s["id"], note="完全不同的说明 zebrafish")
        self.assertEqual(kb.search("效力保证"), [])
        self.assertEqual(len(kb.search("zebrafish")), 1)
        self.assertTrue(sites.delete(s["id"]))
        self.assertEqual(kb.search("zebrafish"), [])
        self.assertFalse(sites.delete(s["id"]))

    def test_the_agent_finds_a_site_with_library_search_and_reads_its_note(self):
        s = sites.add("https://www.ich.org/page/quality-guidelines", title="ICH Quality guidelines", note="official ICH quality guideline texts Q1 to Q14", kind="regulator",
                      source_prompt="what does ICH Q2 require")
        found = kb.agent_search("quality guideline")
        self.assertIn(f"[site:{s['id']}]", found)
        self.assertIn("(site)", found)
        text = kb.text(f"site:{s['id']}")
        self.assertIn("https://ich.org/page/quality-guidelines", text)
        self.assertIn("official ICH quality guideline texts", text)
        self.assertIn("Found for the question: what does ICH Q2 require", text)
        self.assertIn("read_webpage", text)

    def test_the_save_tool_keeps_a_site_and_says_when_it_was_there(self):
        said = sites.agent_save({"url": "https://clinicaltrials.gov", "title_of_site": "ClinicalTrials.gov", "note": "registry", "kind": "database", "tags": "trials", "why": "CAR-T trials"})
        self.assertIn("Kept in the directory", said)
        self.assertIn("already in the directory", sites.agent_save({"url": "clinicaltrials.gov", "note": "x"}))
        self.assertIn("web address", sites.agent_save({"url": "not a url"}))
        self.assertEqual(sites.listing()[0]["added_by"], "agent")


class Use(Base):
    def test_reading_a_page_of_a_kept_site_counts_for_the_site(self):
        s = sites.add("https://www.fda.gov/vaccines-blood-biologics", title="FDA CBER")
        for n in range(3):
            cap.record_call(f"t{n}", "read_webpage", {"url": "https://www.fda.gov/vaccines-blood-biologics/cellular-gene-therapy-products/x"}, "[@1] text of the page", 0.5)
        cap.record_call("t9", "read_webpage", {"url": "https://www.fda.gov/vaccines-blood-biologics/y"}, "Could not read the web page: SSLError", 0.5)
        cap.record_call("t9", "read_webpage", {"url": "https://www.fda.gov/media/1"}, "[@2] page", 0.5)  # another part of the same host: not this site
        cap.record_user_open(f"site:{s['id']}")
        mine = sites.listing()[0]
        self.assertEqual((mine["use"]["agent"], mine["use"]["user"], mine["use"]["tasks"]), (3, 1, 3))
        self.assertEqual((mine["use"]["reads"], mine["use"]["failed"]), (4, 1))
        self.assertEqual(mine["use"]["success_rate"], 0.75)

    def test_a_site_kept_as_a_whole_domain_takes_every_page_and_the_longest_match_wins(self):
        whole = sites.add("https://www.ema.europa.eu", title="EMA")
        section = sites.add("https://www.ema.europa.eu/en/human-regulatory-overview", title="EMA overview")
        self.assertEqual(sites.match("https://www.ema.europa.eu/en/news/x"), whole["id"])
        self.assertEqual(sites.match("https://www.ema.europa.eu/en/human-regulatory-overview/research"), section["id"])
        self.assertIsNone(sites.match("https://example.org/en/news"))
        self.assertIsNone(sites.match("nonsense"))

    def test_sites_the_agent_keeps_using_are_suggested_until_they_are_kept(self):
        for n in range(4):
            cap.record_call(f"t{n}", "read_webpage", {"url": "https://www.nmpa.gov.cn/xxgk/a.html"}, "[@1] text", 0.5)
        cap.record_call("t0", "read_webpage", {"url": "https://www.google.com/search?q=x"}, "[@1] text", 0.5)
        for n in range(5):
            cap.record_call(f"u{n}", "read_webpage", {"url": "https://broken.example.org/a"}, "Could not read the web page", 0.5)
        hosts = [x["host"] for x in sites.suggestions()]
        self.assertEqual(hosts, ["nmpa.gov.cn"])  # a search engine and a site that never worked are not suggested
        sites.add("https://www.nmpa.gov.cn")
        self.assertEqual(sites.suggestions(), [])

    def test_the_used_site_ranks_above_an_unused_one_in_a_search(self):
        a = sites.add("https://a.example.org", title="Alpha potency reference", note="potency reference")
        b = sites.add("https://b.example.org", title="Beta potency reference", note="potency reference")
        for n in range(8):
            cap.record_call(f"t{n}", "read_webpage", {"url": "https://b.example.org/page"}, "[@1] text", 0.5)
        ranked = [r["id"] for r in kb.search("potency reference")]
        self.assertEqual(ranked[0], f"site:{b['id']}")
        self.assertIn(f"site:{a['id']}", ranked)


if __name__ == "__main__":
    unittest.main()
