"""The baseline measurement script: its definitions on a small synthetic database (no network, no model)."""

import json
import sqlite3
import unittest

from biomni_ui.core import metrics as bm


def make_db() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.executescript(
        """
        CREATE TABLE tasks (id TEXT, conversation_id TEXT, prompt TEXT, created REAL, status TEXT);
        CREATE TABLE events (task_id TEXT, seq INTEGER, body TEXT);
        CREATE TABLE task_ratings (task_id TEXT, score INTEGER, comment TEXT, created REAL, updated REAL);
        """
    )
    return con


def add_event(con, task, seq, event):
    con.execute("INSERT INTO events VALUES (?, ?, ?)", (task, seq, json.dumps(event)))


class Definitions(unittest.TestCase):
    def setUp(self):
        self.con = make_db()
        # task A: starts at 100, first visible action at 103, done at 160, a rating written 1000 seconds later
        self.con.execute("INSERT INTO tasks VALUES ('A', 'c', 'q', 100, 'done')")
        add_event(self.con, "A", 1, {"type": "status", "ts": 100})
        add_event(self.con, "A", 2, {"type": "reasoning", "ts": 103, "text": "x"})
        add_event(self.con, "A", 3, {"type": "llm", "ts": 110, "seconds": 6, "calls": 2, "input_tokens": 1000, "output_tokens": 50})
        add_event(self.con, "A", 4, {"type": "llm", "ts": 130, "seconds": 9, "calls": 0, "input_tokens": 3000, "output_tokens": 70, "reasoning_tokens": 20})
        add_event(self.con, "A", 5, {"type": "done", "ts": 160})
        add_event(self.con, "A", 6, {"type": "rating", "ts": 1160, "score": 1})
        self.con.execute("INSERT INTO task_ratings VALUES ('A', 1, '', 1160, 1160)")
        # task B: error, not timed
        self.con.execute("INSERT INTO tasks VALUES ('B', 'c', 'q', 200, 'error')")
        add_event(self.con, "B", 1, {"type": "status", "ts": 200})

    def test_duration_ends_at_done_not_at_a_later_rating(self):
        r = bm.summarize(self.con)
        self.assertEqual(r["duration_seconds"]["p50"], 60)

    def test_first_visible_action_is_the_first_reasoning_event(self):
        r = bm.summarize(self.con)
        self.assertEqual(r["first_visible_seconds"]["p50"], 3)

    def test_model_rounds_count_llm_events_not_function_calls(self):
        r = bm.summarize(self.con)
        self.assertEqual(r["model_rounds_per_task"]["p50"], 2)
        self.assertEqual(r["function_calls_per_task"]["p50"], 2)

    def test_tokens_input_share_and_per_round_input(self):
        r = bm.summarize(self.con)
        self.assertEqual(r["input_tokens_per_task"]["p50"], 4000)
        self.assertEqual(r["input_share_of_all_tokens"], round(4000 / 4120, 3))
        self.assertEqual(r["input_tokens_per_round"]["p10"], 1000)

    def test_cached_tokens_reported_as_not_recorded_when_absent(self):
        self.assertEqual(bm.summarize(self.con)["cached_tokens_per_task"], "not recorded")

    def test_model_time_share_uses_llm_seconds_over_duration(self):
        r = bm.summarize(self.con)
        self.assertEqual(r["model_time_share_of_task"]["p50"], 0.25)

    def test_failed_share_and_ratings(self):
        r = bm.summarize(self.con)
        self.assertEqual(r["statuses"], {"done": 1, "error": 1})
        self.assertEqual(r["failed_or_interrupted_share"], 0.5)
        self.assertEqual(r["ratings"], {"count": 1, "low_1_or_2": 1})

    def test_since_filters_by_creation_time(self):
        r = bm.summarize(self.con, since=150)
        self.assertEqual(r["tasks_total"], 1)
        self.assertEqual(r["statuses"], {"error": 1})

    def test_cached_tokens_are_summed_when_recorded(self):
        add_event(self.con, "A", 7, {"type": "llm", "ts": 131, "seconds": 1, "cached_tokens": 500})
        r = bm.summarize(self.con)
        self.assertEqual(r["cached_tokens_per_task"]["p50"], 500)


if __name__ == "__main__":
    unittest.main()
