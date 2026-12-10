import json
import tempfile
import types
import unittest
from pathlib import Path

from biomni_ui.agent import dream
from biomni_ui.store import notes


def fake_llm(plan):
    return types.SimpleNamespace(invoke=lambda msgs: types.SimpleNamespace(content=json.dumps(plan)))


class ModelPass(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved = notes.STORE
        notes.STORE = Path(self._tmp.name) / "app.db"

    def tearDown(self):
        notes.STORE = self._saved
        self._tmp.cleanup()

    def test_merges_rewrites_retires_and_adds_habits_but_never_touches_the_users_notes(self):
        mine = notes.add("Always report p-values to two significant digits", source="you")
        a = notes.add("Give the genome build with every coordinate", status=notes.APPROVED, source="auto", task_id="t1")
        b = notes.add("Name the genome build beside each coordinate", status=notes.APPROVED, source="auto", task_id="t2")
        c = notes.add("Open the registry page before quoting a date", status=notes.APPROVED, source="feedback", task_id="t3")
        plan = {
            "merge": [[a["id"], b["id"], mine["id"]]],  # the user's note is not in the input, so it is ignored in the group
            "rewrite": {c["id"]: "Open the registry page before quoting any date."},
            "retire": [{"id": c["id"], "reason": "not supported"}],  # a rewritten note that is then retired: the retire wins
            "habits": ["Quote an ambiguous Chinese name when searching for it."],
        }
        out = dream.model_pass(fake_llm(plan))
        self.assertEqual(out["merged"], [{"kept": a["id"], "archived": b["id"]}])
        self.assertEqual(out["retired"], [c["id"]])
        self.assertEqual(len(out["habits"]), 1)
        by_id = {n["id"]: n for n in notes.list_items()}
        self.assertEqual(by_id[mine["id"]]["status"], notes.APPROVED)  # the user's note is unchanged
        self.assertEqual(by_id[mine["id"]]["text"], "Always report p-values to two significant digits")
        self.assertEqual(by_id[b["id"]]["status"], notes.ARCHIVED)
        self.assertIn("merged into", by_id[b["id"]]["note"])
        habit = [n for n in notes.list_items(notes.PROPOSED) if n["category"] == notes.HABIT]
        self.assertEqual(len(habit), 1)

    def test_an_unreadable_reply_changes_nothing(self):
        notes.add("Keep a note", status=notes.APPROVED, source="auto")
        out = dream.model_pass(types.SimpleNamespace(invoke=lambda msgs: types.SimpleNamespace(content="no json here")))
        self.assertEqual(out["changed"], 0)
        self.assertEqual(len(notes.list_items(notes.APPROVED)), 1)

    def test_a_pass_without_a_model_still_runs_the_rules(self):
        summary = dream.run_once(None, "test", None)
        self.assertNotIn("model_pass", summary)
        self.assertIn("suggestions", summary)


if __name__ == "__main__":
    unittest.main()
