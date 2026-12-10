import json
import tempfile
import time
import unittest
from pathlib import Path

from biomni_ui.agent.native_agent import SubPool


def wait_for(pool, ids=None):
    return pool.wait(ids, lambda: False)


class Journal(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.path = Path(self._tmp.name) / "conv.subagents.json"

    def tearDown(self):
        self._tmp.cleanup()

    def test_a_finished_sub_agent_is_written_with_its_result(self):
        pool = SubPool(2, journal=self.path)
        pool.start(lambda: "result A", "find A", "A")
        wait_for(pool)
        saved = json.loads(self.path.read_text(encoding="utf-8"))["subagents"]
        self.assertEqual(saved[0]["sid"], "sub-1")
        self.assertEqual(saved[0]["status"], "done")
        self.assertEqual(saved[0]["text"], "result A")
        pool.close()

    def test_after_a_restart_the_unseen_result_comes_back(self):
        first = SubPool(2, journal=self.path)
        first.start(lambda: "result A", "find A", "A")
        wait_for(first)
        first.close()  # the process ends here

        second = SubPool(2, journal=self.path)
        back, again = second.restore("no sub-agent result is in the items yet", lambda rec: (lambda: "unused"))
        self.assertEqual(back, [("sub-1", "find A", "result A")])
        self.assertEqual(again, [])
        self.assertFalse(second.pending())  # handed over once
        second.close()

    def test_a_result_the_model_has_already_seen_is_not_repeated(self):
        first = SubPool(2, journal=self.path)
        first.start(lambda: "result A", "find A", "A")
        wait_for(first)
        first.close()

        second = SubPool(2, journal=self.path)
        back, again = second.restore("...### sub-1 — find A\nresult A...", lambda rec: (lambda: "unused"))
        self.assertEqual(back, [])
        second.close()

    def test_a_sub_agent_that_was_running_starts_again_under_its_old_id(self):
        self.path.write_text(json.dumps({"subagents": [
            {"sid": "sub-7", "task": "find B", "title": "B", "context": "use PubMed", "status": "running", "text": None},
        ]}), encoding="utf-8")
        seen_recs = []

        def make(rec):
            seen_recs.append(rec)
            return lambda: "result B"

        pool = SubPool(2, journal=self.path)
        back, again = pool.restore("", make)
        self.assertEqual(again, ["sub-7"])
        self.assertEqual(back, [])
        self.assertEqual(seen_recs[0]["context"], "use PubMed")
        found = wait_for(pool, ["sub-7"])
        self.assertEqual(found, [("sub-7", "find B", "result B")])
        pool.start(lambda: "result C", "find C", "C")  # new ids go on after the old one
        self.assertIn("sub-8", pool._jobs)
        pool.close()

    def test_a_failed_sub_agent_is_reported_as_failed_not_lost(self):
        def boom():
            raise RuntimeError("network down")

        pool = SubPool(2, journal=self.path)
        pool.start(boom, "find D", "D")
        found = wait_for(pool)
        self.assertEqual(found[0][2], "[sub-agent failed: RuntimeError]")
        saved = json.loads(self.path.read_text(encoding="utf-8"))["subagents"]
        self.assertEqual(saved[0]["status"], "failed")
        pool.close()

    def test_no_journal_no_file(self):
        pool = SubPool(2)
        pool.start(lambda: "x", "t", "T")
        wait_for(pool)
        self.assertEqual(pool.restore("", lambda rec: (lambda: "")), ([], []))
        self.assertFalse(self.path.exists())
        pool.close()


if __name__ == "__main__":
    unittest.main()
