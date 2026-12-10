import json
import sqlite3
import tempfile
import time
import types
import unittest
from pathlib import Path

from biomni_ui.agent import dream
from biomni_ui.store import notes


class Versions(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved = notes.STORE
        notes.STORE = Path(self._tmp.name) / "app.db"
        self.db = notes._connect()

    def tearDown(self):
        self.db.close()
        notes.STORE = self._saved
        self._tmp.cleanup()

    def test_a_pass_records_a_version_and_the_changes_it_made(self):
        notes.add("Give the genome build with each coordinate", status=notes.APPROVED, source="auto", task_id="t1")
        now = time.time()  # two copies that add() would have merged are written directly, as an older database may hold them
        self.db.execute("INSERT INTO memory_notes (id, text, created, updated, status, project_id, category, source, evidence, task_ids, note) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?)", ("copy1", "Give the genome build with every coordinate.", now, now, "approved", None,
                                                          "General", "auto", 1, '["t2"]', ""))
        self.db.commit()
        summary = dream.run_once(None, "test", None)
        self.assertTrue(summary["version_before"])
        kinds = [c["kind"] for c in summary["changes"]]
        self.assertIn("archived", kinds)  # the copy is archived by the merge rule
        self.assertIn(summary["version_before"], [v["id"] for v in dream.versions()])

    def test_restore_brings_back_the_earlier_notes_and_keeps_the_user_notes(self):
        mine = notes.add("Always report p-values to two significant digits", source="you")
        kept = notes.add("Name the genome build beside each coordinate", status=notes.APPROVED, source="auto", task_id="t1")
        vid = dream.snapshot("before a test change")
        notes.update(kept["id"], text="A different wording")
        notes.add("A later suggestion the restore should retire", status=notes.APPROVED, source="auto", task_id="t9")
        out = dream.restore_version(vid)
        by_id = {n["id"]: n for n in notes.list_items()}
        self.assertEqual(by_id[kept["id"]]["text"], "Name the genome build beside each coordinate")
        self.assertEqual(by_id[mine["id"]]["text"], "Always report p-values to two significant digits")
        later = [n for n in notes.list_items() if n["text"].startswith("A later suggestion")][0]
        self.assertEqual(later["status"], notes.ARCHIVED)  # archived, not deleted
        self.assertIn("undo_version", out)
        # the state the restore replaced is itself a version, so the restore can be undone
        self.assertIn(out["undo_version"], [v["id"] for v in dream.versions()])

    def test_the_trigger_needs_a_day_and_five_finished_tasks(self):
        now = time.time()
        self.assertFalse(dream.due(now))  # no tasks yet
        for k in range(5):
            self.db.execute("INSERT INTO tasks (id, conversation_id, prompt, created, status) VALUES (?,?,?,?,?)",
                            (f"task{k}", "c1", "q", now - 100 + k, "done"))
        self.db.commit()
        self.assertTrue(dream.due(now))  # five tasks, and no pass has ever run
        dream._log(now, now, {"reason": "test"})  # a pass just ran
        self.assertFalse(dream.due(now + 60))  # too soon: less than a day since the pass
        self.assertFalse(dream.due(now + 25 * 3600))  # a day later, but no new tasks since the pass

    def test_sessions_carry_the_question_the_answer_and_the_rating(self):
        now = time.time()
        self.db.execute("INSERT INTO tasks (id, conversation_id, prompt, created, status) VALUES (?,?,?,?,?)", ("s1", "c1", "What is TP53?", now, "done"))
        self.db.execute("INSERT INTO events (task_id, seq, body) VALUES (?,?,?)", ("s1", 1, json.dumps({"type": "answer", "text": "TP53 is a tumour suppressor."})))
        self.db.execute("INSERT INTO task_ratings (task_id, score, comment, created, updated) VALUES (?,?,?,?,?)", ("s1", 4, "good", now, now))
        self.db.commit()
        rows = dream.sessions(5)
        self.assertEqual(rows[0]["question"], "What is TP53?")
        self.assertIn("tumour suppressor", rows[0]["answer"])
        self.assertEqual(rows[0]["score"], 4)

    def test_the_model_pass_is_shown_the_sessions_as_ground_truth(self):
        now = time.time()
        self.db.execute("INSERT INTO tasks (id, conversation_id, prompt, created, status) VALUES (?,?,?,?,?)", ("g1", "c1", "PPT?", now, "done"))
        self.db.execute("INSERT INTO events (task_id, seq, body) VALUES (?,?,?)", ("g1", 1, json.dumps({"type": "answer", "text": "Use 16:9."})))
        self.db.commit()
        seen = []

        def llm_invoke(msgs):
            seen.append(msgs[-1].content)
            return types.SimpleNamespace(content='{"merge": [], "rewrite": {}, "retire": [], "habits": []}')

        dream.model_pass(types.SimpleNamespace(invoke=llm_invoke))
        self.assertIn("Recent sessions (ground truth)", seen[0])
        self.assertIn("Use 16:9.", seen[0])


if __name__ == "__main__":
    unittest.main()
