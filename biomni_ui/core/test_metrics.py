"""The /api/metrics figures: read-only, computed from a temporary task history (no network, no model)."""

import json
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from biomni_ui.core import metrics
from biomni_ui import server as srv


def build_history(path: Path, created: float) -> None:
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE tasks (id TEXT, conversation_id TEXT, prompt TEXT, created REAL, status TEXT);
        CREATE TABLE events (task_id TEXT, seq INTEGER, body TEXT);
        CREATE TABLE task_ratings (task_id TEXT, score INTEGER, comment TEXT, created REAL, updated REAL);
        """
    )
    con.execute("INSERT INTO tasks VALUES ('T1', 'c', 'q', ?, 'done')", (created,))
    events = [
        {"type": "status", "ts": created, "state": "running"},
        {"type": "reasoning", "ts": created + 2, "text": "x"},
        {"type": "llm", "ts": created + 5, "seconds": 3, "calls": 1, "input_tokens": 9000, "output_tokens": 100},
        {"type": "done", "ts": created + 20},
    ]
    for i, e in enumerate(events, start=1):
        con.execute("INSERT INTO events VALUES ('T1', ?, ?)", (i, json.dumps(e)))
    con.commit()
    con.close()


class MetricsEndpoint(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "history.db"
        build_history(self.db, time.time() - 60)

    def test_summarize_db_reads_the_file_read_only(self):
        r = metrics.summarize_db(self.db)
        self.assertEqual(r["tasks_total"], 1)
        self.assertEqual(r["duration_seconds"]["p50"], 20)
        self.assertEqual(r["first_visible_seconds"]["p50"], 2)

    def test_endpoint_returns_the_figures_for_the_window(self):
        with mock.patch.object(srv, "METRICS_DB", self.db):
            client = TestClient(srv.app)
            res = client.get("/api/metrics", params={"days": 1})
        self.assertEqual(res.status_code, 200)
        body = res.json()
        for key in ("tasks_total", "duration_seconds", "first_visible_seconds", "model_rounds_per_task", "input_tokens_per_round", "ratings"):
            self.assertIn(key, body)
        self.assertEqual(body["tasks_total"], 1)

    def test_a_window_that_excludes_the_task_counts_nothing(self):
        old = Path(self.tmp.name) / "old.db"
        build_history(old, time.time() - 10 * 86400)
        self.assertEqual(metrics.summarize_db(old, time.time() - 86400)["tasks_total"], 0)

    def test_days_must_be_at_least_one(self):
        with mock.patch.object(srv, "METRICS_DB", self.db):
            res = TestClient(srv.app).get("/api/metrics", params={"days": 0})
        self.assertEqual(res.status_code, 422)


if __name__ == "__main__":
    unittest.main()
