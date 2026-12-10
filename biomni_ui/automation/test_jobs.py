"""Background jobs (biomni_ui/jobs.py): the action rules apply, a job's output is kept, and a job can be cancelled.
Jobs are kept in a temporary folder here, so ui_data/ is not touched. The run tests need bash (Git for Windows) and skip without it."""

import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.automation import jobs
from biomni_ui.agent.native_agent import bash_path


class Jobs(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.work = Path(self._tmp.name) / "conv"
        self.work.mkdir()
        patcher = mock.patch.object(jobs, "JOBS", Path(self._tmp.name) / "jobs")
        patcher.start()
        self.addCleanup(patcher.stop)
        log_patch = mock.patch("biomni_ui.agent.action_rules.LOG", Path(self._tmp.name) / "action_rules.jsonl")
        log_patch.start()
        self.addCleanup(log_patch.stop)

    def wait_for(self, job_id, statuses, seconds=30):
        end = time.time() + seconds
        while time.time() < end:
            job = jobs.get(job_id)
            if job and job["status"] in statuses:
                return job
            time.sleep(0.2)
        self.fail(f"job did not reach {statuses}")

    def test_a_refused_command_is_not_started(self):
        # the tier comes from the saved preferences: point them at a missing file, so the default tier (auto) applies, as on a new install
        with mock.patch("biomni_ui.agent.action_rules.PREFS", self.work.parent / "no-prefs.json"), self.assertRaises(jobs.Refused) as cm:
            jobs.start("git push origin main", self.work)
        self.assertIn("Not run:", str(cm.exception))
        self.assertEqual(jobs.listing(), [])  # nothing was recorded as a job

    def test_an_empty_command_is_an_error(self):
        with self.assertRaises(ValueError):
            jobs.start("   ", self.work)

    def test_a_job_keeps_its_output_and_its_state(self):
        if bash_path() is None:
            self.skipTest("bash is not installed here")
        job = jobs.start("echo job-output-ok", self.work, title="greet", conversation_id="c1")
        done = self.wait_for(job["id"], jobs.TERMINAL)
        self.assertEqual(done["status"], "done")
        self.assertEqual(done["exit_code"], 0)
        self.assertIn("job-output-ok", done["log"])
        self.assertEqual([j["id"] for j in jobs.listing("c1")], [job["id"]])
        self.assertEqual(jobs.listing("other"), [])

    def test_a_cancelled_job_stops(self):
        if bash_path() is None:
            self.skipTest("bash is not installed here")
        job = jobs.start("sleep 60", self.work)
        jobs.cancel(job["id"])
        stopped = self.wait_for(job["id"], ("cancelled",), seconds=30)
        self.assertEqual(stopped["status"], "cancelled")

    def test_a_job_whose_process_is_gone_is_marked_lost(self):
        job = {"id": "abcdef012345", "title": "t", "command": "x", "cwd": str(self.work), "conversation_id": "", "status": "running",
               "pid": 999999, "exit_code": None, "started": time.time(), "ended": None}
        jobs._write(job)
        self.assertEqual(jobs.get("abcdef012345")["status"], "lost")

    def test_a_bad_job_id_reads_as_not_found(self):
        self.assertIsNone(jobs.get("../../etc"))  # never a path outside the jobs folder


if __name__ == "__main__":
    unittest.main()
