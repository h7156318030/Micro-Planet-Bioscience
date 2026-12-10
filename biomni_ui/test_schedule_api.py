"""The schedule routes: validation of the new kinds, the limit of enabled jobs, and test runs in the history.
The store is temporary and no task is started (the start function is replaced)."""

import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from biomni_ui.automation import schedules
from biomni_ui import server as srv


class Task:
    def __init__(self, tid, conv):
        self.id = tid
        self.conversation_id = conv


class ScheduleRoutes(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.store = schedules.ScheduleStore(Path(self._tmp.name) / "schedules.json")
        patcher = mock.patch.object(srv, "schedule_store", self.store)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = TestClient(srv.app)

    def body(self, **extra):
        return {"name": "n", "prompt": "check TP53 news", "kind": "daily", "time": "08:30", "enabled": True, **extra}

    def test_weekly_and_monthly_are_accepted_and_stored(self):
        r = self.client.post("/api/schedules", json=self.body(kind="weekly", weekdays=[0, 4], time="09:00"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["schedule"], {"kind": "weekly", "weekdays": [0, 4], "time": "09:00"})
        r2 = self.client.post("/api/schedules", json=self.body(kind="monthly", day=3, time="07:45"))
        self.assertEqual(r2.json()["schedule"]["day"], 3)

    def test_bad_input_is_refused_with_a_message(self):
        r = self.client.post("/api/schedules", json=self.body(kind="monthly", day=31))
        self.assertEqual(r.status_code, 400)
        self.assertIn("1 and 28", r.json()["detail"])

    def test_at_most_ten_jobs_can_be_on_at_once(self):
        for i in range(schedules.MAX_ACTIVE):
            self.assertEqual(self.client.post("/api/schedules", json=self.body(name=f"j{i}")).status_code, 200)
        r = self.client.post("/api/schedules", json=self.body(name="eleventh"))
        self.assertEqual(r.status_code, 400)
        self.assertIn("At most 10", r.json()["detail"])
        off = self.client.post("/api/schedules", json=self.body(name="off", enabled=False))
        self.assertEqual(off.status_code, 200)  # a switched-off job does not count

    def test_a_test_run_is_recorded_as_a_test_and_does_not_move_the_schedule(self):
        job = self.client.post("/api/schedules", json=self.body()).json()
        before = self.store.get(job["id"])["next_run"]
        with mock.patch.object(srv, "_start_scheduled", return_value=Task("t9", "c9")):
            r = self.client.post(f"/api/schedules/{job['id']}/run")
        self.assertEqual(r.status_code, 200)
        after = self.store.get(job["id"])
        self.assertEqual(after["next_run"], before)
        self.assertEqual(after["history"][-1]["status"], "test")
        self.assertEqual(after["history"][-1]["task_id"], "t9")

    def test_the_list_shows_history_and_status(self):
        job = self.client.post("/api/schedules", json=self.body()).json()
        listed = self.client.get("/api/schedules").json()
        self.assertEqual(listed[0]["id"], job["id"])
        self.assertIn("history", listed[0])


if __name__ == "__main__":
    unittest.main()
