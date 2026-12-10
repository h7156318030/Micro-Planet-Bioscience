"""Goal mode keeps going until the goal is met; loop mode repeats on the clock. They are different, and each stops when it should."""

import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.agent import assist
from biomni_ui.automation import proactive, run_styles
from biomni_ui.store import notes


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved = (notes.STORE, run_styles.START, run_styles.JUDGE, run_styles.RUNNING, run_styles.BUSY_WAIT)
        notes.STORE = Path(self._tmp.name) / "db" / "app.db"
        run_styles.BUSY_WAIT = 0.01
        self.started: list[tuple[str, str]] = []
        run_styles.START = lambda prompt, conv: self.started.append((conv, prompt))
        run_styles.RUNNING = lambda conv: False

    def tearDown(self):
        notes.STORE, run_styles.START, run_styles.JUDGE, run_styles.RUNNING, run_styles.BUSY_WAIT = self._saved
        self._tmp.cleanup()

    def judge_with(self, verdicts):
        queue = list(verdicts)
        run_styles.JUDGE = lambda goal, answer: queue.pop(0)

    def run_round(self):
        with mock.patch.object(proactive, "answer_of", return_value="an answer"):
            run_styles._judge_and_continue("c1", "t1")


class Goal(Base):
    def test_a_goal_that_is_not_met_starts_the_next_round_with_what_is_missing(self):
        run_styles.set_goal("c1", "Find three papers", 3)
        self.judge_with([{"met": False, "missing": "only two found"}])
        self.run_round()
        self.assertEqual(len(self.started), 1)
        self.assertEqual(self.started[0][0], "c1")
        self.assertIn("only two found", self.started[0][1])
        self.assertEqual(run_styles.state("c1")["goal"]["round"], 2)

    def test_a_goal_that_is_met_stops_and_starts_nothing(self):
        run_styles.set_goal("c1", "Find three papers", 3)
        self.judge_with([{"met": True, "reason": "three found"}])
        self.run_round()
        self.assertEqual(self.started, [])
        self.assertEqual(run_styles.state("c1")["goal"]["status"], "met")

    def test_the_round_cap_ends_it_as_exhausted(self):
        run_styles.set_goal("c1", "Hard goal", 1)
        self.judge_with([{"met": False, "missing": "most of it"}])
        self.run_round()
        self.assertEqual(self.started, [])
        self.assertEqual(run_styles.state("c1")["goal"]["status"], "exhausted")

    def test_no_verdict_stops_instead_of_looping_blind(self):
        run_styles.set_goal("c1", "Goal", 3)
        self.judge_with([{}])
        self.run_round()
        self.assertEqual(self.started, [])
        self.assertEqual(run_styles.state("c1")["goal"]["status"], "failed")

    def test_a_stopped_goal_is_not_continued(self):
        run_styles.set_goal("c1", "Goal", 3)
        self.assertTrue(run_styles.stop("c1", "goal"))
        self.judge_with([{"met": False, "missing": "x"}])
        self.run_round()
        self.assertEqual(self.started, [])
        self.assertFalse(run_styles.stop("c1", "goal"))

    def test_the_next_round_waits_while_the_conversation_is_still_running(self):
        run_styles.set_goal("c1", "Goal", 3)
        busy = iter([True, True, False])
        run_styles.RUNNING = lambda conv: next(busy)
        self.judge_with([{"met": False, "missing": "x"}])
        self.run_round()
        self.assertEqual(len(self.started), 1)

    def test_the_status_hook_judges_only_a_finished_task_of_a_conversation_with_a_goal(self):
        db = notes._connect()
        db.execute("INSERT OR REPLACE INTO tasks (id, conversation_id, prompt, created, status) VALUES ('t1', 'c1', 'p', 0, 'done')")
        db.commit()
        db.close()
        run_styles.set_goal("c1", "Goal", 2)
        ran = []
        with mock.patch.object(run_styles, "_judge_and_continue", lambda c, t: ran.append((c, t))), mock.patch("threading.Thread", lambda target, args=(), **kw: mock.Mock(start=lambda: target(*args))):
            run_styles.task_finished("t1", "done")
            self.assertEqual(ran, [("c1", "t1")])
            run_styles.task_finished("t1", "cancelled")  # the person stopped the task: the goal stops with it
        self.assertEqual(run_styles.state("c1")["goal"]["status"], "stopped")


class Loop(Base):
    def test_a_loop_runs_when_it_is_due_and_waits_for_the_clock(self):
        run_styles.set_loop("c1", "Check the feed", 10, 3)
        now = time.time()
        self.assertEqual(run_styles.tick(now + 60), 0)  # not due yet
        self.assertEqual(run_styles.tick(now + 11 * 60), 1)
        self.assertEqual(self.started[0][0], "c1")
        self.assertIn("Check the feed", self.started[0][1])
        self.assertEqual(run_styles.state("c1")["loop"]["runs"], 2)

    def test_a_loop_ends_at_its_count(self):
        run_styles.set_loop("c1", "Check", 1, 2)
        now = time.time()
        run_styles.tick(now + 120)
        self.assertEqual(run_styles.state("c1")["loop"]["status"], "done")
        self.assertEqual(run_styles.tick(now + 600), 0)

    def test_a_loop_does_not_stack_a_run_on_one_that_is_still_going(self):
        run_styles.set_loop("c1", "Check", 1, 5)
        run_styles.RUNNING = lambda conv: True
        self.assertEqual(run_styles.tick(time.time() + 120), 0)

    def test_a_stopped_loop_does_not_run_and_bad_input_is_refused(self):
        run_styles.set_loop("c1", "Check", 1, 5)
        run_styles.stop("c1", "loop")
        self.assertEqual(run_styles.tick(time.time() + 600), 0)
        with self.assertRaises(ValueError):
            run_styles.set_loop("c1", "Check", 0, 5)
        with self.assertRaises(ValueError):
            run_styles.set_goal("c1", "   ")

    def test_both_can_be_on_in_one_conversation_and_survive_a_reload(self):
        run_styles.set_goal("c1", "Goal", 2)
        run_styles.set_loop("c1", "Check", 5, 4)
        st = run_styles.state("c1")
        self.assertEqual((st["goal"]["status"], st["loop"]["status"]), ("active", "active"))


class Judge(unittest.TestCase):
    def test_the_verdict_is_read_from_the_models_json(self):
        class Llm:
            def __init__(self, text):
                self.text = text

            def invoke(self, _):
                return mock.Mock(content=self.text)

        ok = assist.judge_goal(Llm('Sure. {"met": false, "reason": "r", "missing": "the table"}'), "g", "a")
        self.assertEqual((ok["met"], ok["missing"]), (False, "the table"))
        self.assertEqual(assist.judge_goal(Llm("no json here"), "g", "a"), {})
        self.assertTrue(assist.judge_goal(Llm('{"met": true}'), "g", "a")["met"])


if __name__ == "__main__":
    unittest.main()
