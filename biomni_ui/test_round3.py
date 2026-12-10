"""Round 3: project progress reports (the idle work), three more database tools, the Lens.org patent source with the user's token, and the
sub-agent comparison harness. Network calls are replaced by fakes; the live checks were run by hand and are described in the plan."""

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui import dbtools
from biomni_ui.store import connectors, notes
from biomni_ui.agent import idle, native_agent
from biomni_ui.papers import patents
from biomni_ui.automation import proactive_jobs


class Isolated(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self._tmp.name)
        self._saved = (notes.STORE, patents.STORE)
        notes.STORE = self.root / "db" / "app.db"
        patents.STORE = self.root / "patent_keys.json"

    def tearDown(self):
        notes.STORE, patents.STORE = self._saved
        self._tmp.cleanup()

    def sql(self, statement, args=()):
        db = notes._connect()
        try:
            db.execute(statement, args)
            db.commit()
        finally:
            db.close()

    def project(self, pid, name):
        self.sql("INSERT OR IGNORE INTO projects (id, name, created) VALUES (?,?,?)", (pid, name, time.time()))

    def conversation(self, cid, pid):
        self.sql("INSERT INTO conversations (id, title, created, updated, project_id) VALUES (?,?,?,?,?)", (cid, cid, time.time(), time.time(), pid))

    def task(self, tid, cid, prompt, status="done", when=None):
        self.sql("INSERT INTO tasks (id, conversation_id, prompt, created, status) VALUES (?,?,?,?,?)",
                 (tid, cid, prompt, time.time() if when is None else when, status))

    def paper(self, pid, title, status, project_id):
        self.sql("INSERT INTO papers (id, key, title, authors, journal, year, doi, url, status, tags, note, added, updated) "
                 "VALUES (?,?,?,'','','','','',?,'','',?,?)", (pid, f"pmid:{pid}", title, status, time.time(), time.time()))
        self.sql("INSERT INTO paper_links (paper_id, level, ref_id, added) VALUES (?, 'project', ?, ?)", (pid, project_id, time.time()))


class FakeLLM:
    def __init__(self, reply="1. Check the screen hits in a second cell line.\n2. Read the new review on tLNP.\n3. Ask the clinician for the cohort."):
        self.reply = reply
        self.calls = 0

    def invoke(self, messages):
        self.calls += 1

        class Out:
            content = self.reply
        return Out()


class Progress(Isolated):
    def setUp(self):
        super().setUp()
        proactive_jobs.set_config("progress", on=True)  # off by default (T23)

    def test_only_projects_with_recent_tasks_are_active_and_quick_tasks_are_never(self):
        self.project("p1", "Screen project")
        self.conversation("c1", "p1")
        self.task("t1", "c1", "Which hits?")
        self.conversation("c2", "quick")
        self.task("t2", "c2", "A quick question")
        self.project("p3", "Old project")
        self.conversation("c3", "p3")
        self.task("t3", "c3", "Old", when=time.time() - idle.ACTIVE_WINDOW - 3600)
        self.assertEqual(idle.active_projects(), ["p1"])

    def test_the_report_counts_outcomes_papers_and_the_latest_questions(self):
        self.project("p1", "Screen project")
        self.conversation("c1", "p1")
        self.task("t1", "c1", "Which hits?", status="done")
        self.task("t2", "c1", "Second question", status="error")
        self.paper("pa", "A paper to read on tLNP", "to_read", "p1")
        st = idle.project_stats("p1")
        self.assertEqual(st["name"], "Screen project")
        self.assertEqual(st["outcomes"], {"done": 1, "error": 1})
        self.assertEqual(st["papers"], {"to_read": 1})
        text = idle.progress_text(st)
        self.assertIn("2 tasks (1 finished, 1 failed or interrupted)", text)
        self.assertIn("To read: A paper to read on tLNP", text)
        self.assertIn("Which hits?", text)

    def test_a_progress_report_goes_to_the_inbox_without_a_model(self):
        from biomni_ui.automation import proactive

        self.project("p1", "Screen project")
        self.conversation("c1", "p1")
        self.task("t1", "c1", "Which hits?")
        out = idle.progress("p1", time.time(), None)
        self.assertEqual(out["status"], "done")
        items = [i for i in proactive.items(limit=50) if i["kind"] == "progress"]
        self.assertEqual(len(items), 1)
        self.assertIn("Progress: Screen project", items[0]["title"])

    def test_with_a_model_and_budget_the_report_adds_three_next_steps_and_counts_the_call(self):
        from biomni_ui.automation import proactive

        self.project("p1", "Screen project")
        self.conversation("c1", "p1")
        self.task("t1", "c1", "Which hits?")
        llm = FakeLLM()
        idle.progress("p1", time.time(), llm)
        self.assertEqual(llm.calls, 1)
        body = [i for i in proactive.items(limit=50) if i["kind"] == "progress"][0]["body"]
        self.assertIn("Next steps:", body)
        self.assertEqual(idle.spent_today(), 1)

    def test_no_model_call_once_the_budget_is_used(self):
        self.project("p1", "Screen project")
        self.conversation("c1", "p1")
        self.task("t1", "c1", "Which hits?")
        idle.save_settings(daily_budget=0)
        llm = FakeLLM()
        idle.progress("p1", time.time(), llm)
        self.assertEqual(llm.calls, 0)

    def test_run_due_writes_each_active_projects_draft_on_friday_once_a_week(self):  # P2-3: the weekly progress draft is a Friday report
        self.project("p1", "Screen project")
        self.conversation("c1", "p1")
        self.task("t1", "c1", "Which hits?")
        friday = time.mktime((2026, 11, 20, 9, 0, 0, 0, 0, -1))  # 2026-11-20 is a Friday
        monday = time.mktime((2026, 11, 16, 9, 0, 0, 0, 0, -1))
        self.assertEqual(idle.run_due(None, now=monday, search=lambda *a: [])["progress"], 0)  # not a report day
        first = idle.run_due(None, now=friday, search=lambda *a: [])
        second = idle.run_due(None, now=friday + 3600, search=lambda *a: [])
        third = idle.run_due(None, now=friday + idle.PROGRESS_EVERY + 1, search=lambda *a: [])
        self.assertEqual(first["progress"], 1)
        self.assertEqual(second["progress"], 0)
        self.assertEqual(third["progress"], 1)

    def test_the_switch_stops_progress_reports_too(self):
        self.project("p1", "Screen project")
        self.conversation("c1", "p1")
        self.task("t1", "c1", "Which hits?")
        with mock.patch("biomni_ui.core.profile.proactive_on", return_value=False):  # the one switch is Settings → Proactive agent
            self.assertEqual(idle.run_due(None)["status"], "off")


class DatabaseTools(unittest.TestCase):
    def setUp(self):
        dbtools.clear_cache()

    def test_interpro_domains_lists_each_entry_with_its_positions(self):
        payload = {"results": [{"metadata": {"accession": "IPR011615", "type": "domain", "name": "p53, DNA-binding domain"},
                                "proteins": [{"entry_protein_locations": [{"fragments": [{"start": 100, "end": 288}]}]}]}]}
        with mock.patch.object(dbtools.lit, "_json", return_value=payload):
            out = dbtools.interpro_domains("p04637")
        self.assertIn("IPR011615 | domain | p53, DNA-binding domain | 100-288", out)

    def test_interpro_refuses_a_non_accession_without_a_call(self):
        with mock.patch.object(dbtools.lit, "_json") as j:
            self.assertIn("UniProt accession", dbtools.interpro_domains("TP53 protein"))
        j.assert_not_called()

    def test_clinvar_counts_the_records_and_shows_the_classification(self):
        search = {"esearchresult": {"count": "4072", "idlist": ["5031077"]}}
        summary = {"result": {"uids": ["5031077"], "5031077": {"accession": "VCV005031077", "title": "NM_000546.6(TP53):c.1028dup",
                                                              "germline_classification": {"description": "Pathogenic", "review_status": "reviewed by expert panel"}}}}
        with mock.patch.object(dbtools.lit, "_json", side_effect=[search, summary]):
            out = dbtools.clinvar_variants("TP53", 1)
        self.assertIn("4072 variants are recorded for TP53", out)
        self.assertIn("VCV005031077 | NM_000546.6(TP53):c.1028dup | Pathogenic | reviewed by expert panel", out)

    def test_clinvar_with_no_record_says_so(self):
        with mock.patch.object(dbtools.lit, "_json", return_value={"esearchresult": {"count": "0", "idlist": []}}):
            self.assertIn("no variant recorded for FAKEGENE", dbtools.clinvar_variants("FAKEGENE"))

    def test_jaspar_lists_the_profiles_of_a_factor(self):
        payload = {"count": 1, "results": [{"matrix_id": "MA0106.3", "name": "TP53", "collection": "CORE", "base_id": "MA0106"}]}
        with mock.patch.object(dbtools.lit, "_json", return_value=payload):
            out = dbtools.jaspar_matrices("TP53")
        self.assertIn("MA0106.3 | TP53 | CORE | MA0106", out)

    def test_the_new_tools_are_registered_switchable_and_offered(self):
        from biomni_ui.agent import fast_tools

        names = ["interpro_domains", "clinvar_variants", "jaspar_matrices", "lens_patent_search"]
        for name in names:
            with self.subTest(tool=name):
                self.assertIn(name, native_agent.DIRECT_NAMES)
                self.assertIsNotNone(connectors.group_of(name))
                self.assertIn(name, native_agent.DIRECT_KEYWORDS)
        self.assertIn("interpro_domains", fast_tools.DB_TOOLS)
        self.assertNotIn("lens_patent_search", dbtools._CACHED_TOOLS)  # a missing token must not be remembered


class LensPatents(Isolated):
    def test_without_a_token_nothing_is_searched_and_the_way_to_add_one_is_given(self):
        with mock.patch.object(patents.requests, "post") as post:
            out = patents.lens_search("tLNP delivery")
        post.assert_not_called()
        self.assertIn("Lens.org needs your token", out)

    def test_a_token_is_checked_stored_and_never_echoed(self):
        token = "lensTOKEN1234567890"
        status = patents.set_token("lens", token)
        self.assertTrue(status["lens"]["set"])
        self.assertNotIn(token, json.dumps(status))
        self.assertEqual(patents.status()["lens"]["hint"], "len…890")
        with self.assertRaises(ValueError):
            patents.set_token("lens", "short")
        with self.assertRaises(ValueError):
            patents.set_token("other", token)

    def test_removing_the_token_removes_it(self):
        patents.set_token("lens", "lensTOKEN1234567890")
        self.assertFalse(patents.set_token("lens", "")["lens"]["set"])
        self.assertEqual(patents.token("lens"), "")

    def test_a_refused_token_is_reported_without_the_token(self):
        patents.set_token("lens", "lensTOKEN1234567890")
        resp = mock.Mock(status_code=401)
        with mock.patch.object(patents.requests, "post", return_value=resp):
            out = patents.lens_search("tLNP")
        self.assertIn("refused the token", out)
        self.assertNotIn("lensTOKEN", out)

    def test_patents_are_listed_with_their_title_and_applicant(self):
        patents.set_token("lens", "lensTOKEN1234567890")
        payload = {"total": 2, "data": [
            {"lens_id": "001-111", "jurisdiction": "WO", "doc_number": "2024123", "kind": "A1", "date_published": "2024-05-02",
             "biblio": {"invention_title": [{"text": "Lipid nanoparticles for mRNA"}], "parties": {"applicants": [{"name": "Acme Bio"}]}}},
            {"lens_id": "002-222", "jurisdiction": "US", "doc_number": "11111", "kind": "B2", "date_published": "2023-01-01",
             "title": "Delivery vehicle", "applicant": "Other Lab"}]}
        resp = mock.Mock(status_code=200)
        resp.json.return_value = payload
        with mock.patch.object(patents.requests, "post", return_value=resp):
            out = patents.lens_search("mRNA delivery")
        self.assertIn("(2 in all; the first 2)", out)
        self.assertIn("001-111 | WO2024123-A1 | 2024-05-02 | Lipid nanoparticles for mRNA | Acme Bio", out)
        self.assertIn("Delivery vehicle | Other Lab", out)
        self.assertNotIn("lensTOKEN", out)

    def test_an_answer_without_a_patent_list_is_reported_not_raised(self):
        patents.set_token("lens", "lensTOKEN1234567890")
        resp = mock.Mock(status_code=200)
        resp.json.return_value = {"unexpected": True}
        with mock.patch.object(patents.requests, "post", return_value=resp):
            self.assertIn("without a patent list", patents.lens_search("x"))


class SubAgentHarness(unittest.TestCase):
    def test_the_harness_can_switch_sub_agents_off_and_records_their_use(self):
        from biomni_ui.tools import evalbench

        rows = [{"facts_rate": 1.0, "tool_expected": True, "tool_hit": True, "source_required": False, "source_ok": None,
                 "unsupported_ids": 0, "ungrounded": 0, "llm_seconds": 2.0, "reasoning_tokens": 5, "status": "done", "errors": 0,
                 "subagents_started": 2, "wall_seconds": 40.0}]
        summary = evalbench.summarise(rows)
        self.assertEqual(summary["subagents_started_total"], 2)
        self.assertEqual(summary["wall_seconds_total"], 40.0)

    def test_the_question_set_has_the_multi_part_questions_used_for_the_comparison(self):
        from biomni_ui.tools import evalbench

        ids = {q["id"] for q in evalbench.load_questions()}
        self.assertTrue({"q01", "q04", "q07", "q09", "q16", "q17", "q30"} <= ids)


if __name__ == "__main__":
    unittest.main()
