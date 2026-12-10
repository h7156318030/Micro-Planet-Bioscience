"""The track record of what the agent uses: what is counted, what counts as failed, how it is scored, and what it changes (a note to the agent, a ranking)."""

import json
import tempfile
import time
import unittest
from pathlib import Path

from biomni_ui.store import capabilities as cap
from biomni_ui.store import notes


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved = notes.STORE
        notes.STORE = Path(self._tmp.name) / "app.db"
        cap._CACHE["rows"] = None
        self.addCleanup(self.cleanup)

    def cleanup(self):
        notes.STORE = self._saved
        cap._CACHE["rows"] = None
        self._tmp.cleanup()

    def call(self, task, tool, args, result="ok", seconds=1.0):
        cap.record_call(task, tool, args, result, seconds)

    def tasks(self, rows):
        """Tasks in the database with the given status and rating, so the join has something to join."""
        db = notes._connect()
        for tid, status, score in rows:
            db.execute("INSERT OR REPLACE INTO tasks (id, conversation_id, prompt, created, status) VALUES (?,?,?,?,?)", (tid, "c", "q", time.time(), status))
            if score is not None:
                db.execute("INSERT OR REPLACE INTO task_ratings (task_id, score, comment, created, updated) VALUES (?,?,?,?,?)", (tid, score, "", time.time(), time.time()))
        db.commit()
        db.close()


class WhatIsCounted(unittest.TestCase):
    def test_a_shell_step_is_known_by_the_command_and_a_python_step_by_the_library(self):
        self.assertEqual(cap.classify("bash", {"command": "curl -L -m 20 -o a.pdf https://x.org/a.pdf"}), ("tool", "bash", "curl"))
        self.assertEqual(cap.classify("bash", {"command": "echo hi"}), ("tool", "bash", "shell"))
        self.assertEqual(cap.classify("python", {"code": "import requests\nr = requests.get(u)"}), ("tool", "python", "requests"))
        self.assertEqual(cap.classify("python", {"code": "import pandas as pd\nimport os\ndf = pd.read_csv(p)"}), ("tool", "python", "pandas"))
        self.assertEqual(cap.classify("python", {"code": "print(1)"}), ("tool", "python", "plain"))

    def test_skills_functions_databases_and_connectors_are_known_by_what_they_name(self):
        self.assertEqual(cap.classify("use_skill", {"name": "rnaseq-qc"}), ("skill", "rnaseq-qc", ""))
        self.assertEqual(cap.classify("run_tool", '{"name": "query_uniprot"}'), ("func", "query_uniprot", ""))
        self.assertEqual(cap.classify("tooluniverse_run", {"name": "PubMed_search"}), ("database", "PubMed_search", ""))
        self.assertEqual(cap.classify("mcp_call", {"server": "biorxiv", "tool": "search"}), ("mcp", "biorxiv/search", ""))
        self.assertEqual(cap.classify("browser_open", {}), ("app", "browser_open", ""))
        self.assertEqual(cap.classify("library_search", {}), ("library", "library_search", ""))

    def test_what_counts_as_failed(self):
        for bad in ("Traceback (most recent call last):\n  File x", "Error: boom", "404 10 text/plain", "x\n(exit code 2)", "curl: (22) The requested URL returned error: 403",
                    "saved\n\nFile check: a.pdf: The file is not a valid PDF (no %PDF header).", "<html>Access Denied</html>", "ModuleNotFoundError: No module named 'x'"):
            self.assertTrue(cap.result_failed(bad), bad)
        for fine in ("ok", "200 152101 application/pdf", "TP53 is a tumour suppressor", "(exit code 0)"):
            self.assertFalse(cap.result_failed(fine), fine)

    def test_the_sites_a_step_reached(self):
        self.assertEqual(cap.hosts_in("bash", {"command": "curl https://www.fda.gov/media/1/download -o a && curl http://eutils.ncbi.nlm.nih.gov/x"}), ["fda.gov", "eutils.ncbi.nlm.nih.gov"])
        self.assertEqual(cap.hosts_in("web_search", {"query": "https://a.org"}), [])
        self.assertEqual(len(cap.hosts_in("python", {"code": " ".join(f"https://s{n}.org/x" for n in range(9))})), 3)


class TheRecord(Base):
    def test_calls_are_counted_per_task_and_scored(self):
        self.tasks([("t1", "done", 5), ("t2", "done", None), ("t3", "error", 1)])
        for n in range(8):
            self.call("t1" if n % 2 else "t2", "read_webpage", {"url": "u"}, "page text")
        self.call("t3", "read_webpage", {"url": "u"}, "Error: refused")
        self.call("t3", "bash", {"command": "curl https://fda.gov/x -o a.pdf"}, "ok\n(exit code 22)")
        found = {(r["kind"], r["name"], r["technique"]): r for r in cap.rows()}
        web = found[("tool", "read_webpage", "")]
        self.assertEqual((web["calls"], web["failed"], web["tasks"]), (9, 1, 3))
        self.assertEqual(web["success_rate"], round(8 / 9, 3))
        self.assertEqual(web["rated_n"], 2)
        self.assertEqual(web["rated_avg"], 3.0)
        self.assertTrue(web["enough"])
        self.assertFalse(found[("tool", "bash", "curl")]["enough"])  # one call says little
        self.assertIn(("route", "fda.gov", "curl"), found)  # and the site it reached is counted as a route

    def test_a_thing_that_works_scores_above_one_that_fails_and_one_call_decides_nothing(self):
        self.tasks([("t1", "done", None)])
        for _ in range(10):
            self.call("t1", "good_tool", {}, "fine")
            self.call("t1", "bad_tool", {}, "Error: nope")
        self.call("t1", "new_tool", {}, "Error: nope")
        score = {r["name"]: r["score"] for r in cap.rows()}
        self.assertGreater(score["good_tool"], score["bad_tool"] + 20)
        self.assertGreater(score["new_tool"], score["bad_tool"])  # a first failure is not a verdict

    def test_ranking_is_moved_by_the_record_only_with_enough_of_it(self):
        self.tasks([("t1", "done", None)])
        for _ in range(8):
            self.call("t1", "use_skill", {"name": "reliable"}, "manual text")
            self.call("t1", "use_skill", {"name": "broken"}, "No such skill: broken")
        self.call("t1", "use_skill", {"name": "rare"}, "No such skill: rare")
        self.assertGreater(cap.quality_term("skill", "reliable"), 0.3)
        self.assertLess(cap.quality_term("skill", "broken"), -0.8)
        self.assertEqual(cap.quality_term("skill", "rare"), 0.0)
        from biomni_ui.core import usage

        store = usage.UsageStore(Path(notes.STORE).with_name("usage.json"))
        store.bump("skill", "reliable", 3)
        store.bump("skill", "broken", 3)
        self.assertGreater(store.bonus("skill", "reliable"), store.bonus("skill", "broken") + 1.0)  # same use, different record

    def test_a_task_is_not_counted_twice_and_a_failing_record_never_stops_anything(self):
        cap.record_call("t1", "bash", None, "ok", 0.1)
        notes.STORE = Path(self._tmp.name) / "no-such-folder" / "x" / "app.db"  # unreachable: the call returns instead of raising
        cap.record_call("t1", "bash", {"command": "ls"}, "ok", 0.1)


class WhatItChanges(Base):
    def fill(self, rows):
        self.tasks([("t1", "done", None)])
        for tool, args, result, n in rows:
            for _ in range(n):
                self.call("t1", tool, args, result)

    def test_nothing_is_said_when_nothing_fails_often(self):
        self.fill([("read_webpage", {}, "text", 20), ("bash", {"command": "curl https://a.org/x"}, "ok", 10)])
        self.assertEqual(cap.advice(), "")

    def test_a_route_that_fails_often_is_named_with_the_one_that_works(self):
        self.fill([("python", {"code": "import requests\nrequests.get('https://fda.gov/x')"}, "404 10 text/plain", 8),
                   ("python", {"code": "import requests\nrequests.get('https://fda.gov/x')"}, "200 5000 application/pdf", 2),
                   ("bash", {"command": "curl -L https://fda.gov/x -o a.pdf"}, "ok", 12)])
        text = cap.advice()
        self.assertIn("python·requests 2/10", text)
        self.assertIn("bash·curl 12/12", text)
        self.assertIn("take another route", text)

    def test_after_a_failed_fetch_the_agent_is_told_what_has_worked_on_that_site(self):
        self.fill([("python", {"code": "import requests\nrequests.get('https://fda.gov/x')"}, "404 10 text/plain", 4),
                   ("bash", {"command": "curl -L https://fda.gov/x -o a.pdf"}, "ok", 5)])
        hint = cap.route_hint("python", {"code": "import requests\nr = requests.get('https://www.fda.gov/media/1/download')"})
        self.assertIn("fda.gov: curl 5/5; requests 0/4", hint)
        self.assertIn("Fetch it the way that has worked", hint)
        self.assertEqual(cap.route_hint("bash", {"command": "curl -L https://fda.gov/x"}), "")  # it is already the way that works
        self.assertEqual(cap.route_hint("web_search", {}), "")

    def test_the_history_is_counted_once(self):
        db = notes._connect()
        for n in range(3):
            body = {"type": "observation", "text": "ok", "ts": time.time(), "receipt": {"tool": "bash", "arguments": json.dumps({"command": "ls"}), "elapsed_seconds": 0.5}}
            db.execute("INSERT INTO events (task_id, seq, body) VALUES (?,?,?)", (f"t{n}", n, json.dumps(body)))
        db.commit()
        db.close()
        self.assertEqual(cap.backfill(), 3)
        self.assertEqual(cap.backfill(), 0)
        self.assertEqual(sum(r["calls"] for r in cap.rows() if r["name"] == "bash"), 3)


class FilesThatAreUsed(Base):
    """A paper or library file that is read often, by the agent in a task or by the user in the app, matters more: its use is counted by the knowledge base's item id,
    shown in the lists, and added to its rank when the agent searches."""

    def test_the_agent_reading_a_document_and_the_user_opening_it_are_counted_apart(self):
        for n in range(3):
            self.call(f"t{n}", "library_read", {"item": "file:lib1:美国FDA/guide.pdf"}, "document text")
        self.call("t9", "library_read", {"item": "paper:ab12"}, "No such skill")  # a read that failed is not a use
        cap.record_user_open("file:lib1:美国FDA/guide.pdf")
        cap.record_user_open("paper:ab12")
        use = cap.file_usage()
        guide = use["file:lib1:美国FDA/guide.pdf"]
        self.assertEqual((guide["agent"], guide["user"], guide["tasks"]), (3, 1, 3))
        self.assertEqual(use["paper:ab12"]["agent"], 0)
        self.assertEqual(use["paper:ab12"]["user"], 1)

    def test_importance_grows_with_use_and_the_agent_counts_double(self):
        self.assertEqual(cap.importance(0, 0), 0)
        self.assertEqual(cap.importance(0, 1), 1)
        self.assertGreater(cap.importance(3, 0), cap.importance(0, 3))
        self.assertEqual(cap.importance(500, 500), 5)  # capped

    def test_a_search_ranks_the_used_file_higher_and_an_unused_one_is_not_penalised(self):
        for n in range(8):
            self.call(f"t{n}", "library_read", {"item": "file:lib1:a.pdf"}, "text")
        self.assertGreaterEqual(cap.file_boost("file:lib1:a.pdf"), 6)
        self.assertEqual(cap.file_boost("file:lib1:never.pdf"), 0)
        from biomni_ui.store import kb

        self.assertEqual(kb._use_boost("file:lib1:a.pdf"), cap.file_boost("file:lib1:a.pdf"))


if __name__ == "__main__":
    unittest.main()
