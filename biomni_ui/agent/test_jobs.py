"""Background jobs: started at once, watched, stopped, and reported when they end (to the running task, or as a follow-up task when it has ended)."""

import tempfile
import time
import unittest
from pathlib import Path

from biomni_ui.agent import jobs, native_agent as na
from biomni_ui.store import notes

_HAS_BASH = na.bash_path() is not None


def wait_for(job_id, states=("done", "failed", "stopped", "lost"), seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        job = jobs.get(job_id)
        if job and job["status"] in states:
            return job
        time.sleep(0.1)
    raise AssertionError(f"job {job_id} did not end: {jobs.get(job_id)}")


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self._tmp.name)
        self._saved = (notes.STORE, jobs.START, jobs.RUNNING)
        notes.STORE = self.root / "db" / "app.db"
        (self.root / "task").mkdir()
        self.cwd = self.root / "task"
        self.started: list[tuple[str, str]] = []
        jobs.START = lambda prompt, conv: self.started.append((conv, prompt))
        jobs.RUNNING = lambda conv: False

    def tearDown(self):
        for j in jobs.running():
            jobs.stop(j["id"])
        notes.STORE, jobs.START, jobs.RUNNING = self._saved
        time.sleep(0.2)
        self._tmp.cleanup()


@unittest.skipUnless(_HAS_BASH, "bash.exe (Git for Windows) is not installed on this host")
class Run(Base):
    def test_a_command_starts_at_once_and_its_end_and_output_are_kept(self):
        job = jobs.start("c1", "quick", "Say hi", "echo hello-job; exit 0", self.cwd)
        self.assertIsInstance(job, dict)
        self.assertEqual(job["status"], "running")
        done = wait_for(job["id"])
        self.assertEqual((done["status"], done["exit"]), ("done", 0))
        self.assertIn("hello-job", jobs.describe(done))
        self.assertTrue(Path(done["log"]).is_file())
        self.assertEqual(Path(done["log"]).parent.name, "jobs")

    def test_a_failing_command_is_failed_with_its_exit_code(self):
        job = jobs.start("c1", "quick", "Fail", "echo oops; exit 3", self.cwd)
        done = wait_for(job["id"])
        self.assertEqual((done["status"], done["exit"]), ("failed", 3))
        self.assertIn("exit code 3", jobs.describe(done))

    def test_a_running_job_can_be_stopped_and_nobody_is_told_about_it(self):
        job = jobs.start("c1", "quick", "Sleep", "sleep 60", self.cwd)
        self.assertTrue(jobs.stop(job["id"]))
        self.assertFalse(jobs.stop(job["id"]))
        done = wait_for(job["id"])
        self.assertEqual(done["status"], "stopped")
        self.assertEqual(jobs.take_finished("c1"), [])

    def test_status_waits_for_the_end_and_then_the_end_is_not_announced_again(self):
        job = jobs.start("c1", "quick", "Short", "sleep 1; echo finished", self.cwd)
        text = jobs.status_text("c1", job["id"], wait=10)
        self.assertIn("done", text)
        self.assertIn("finished", text)
        self.assertEqual(jobs.take_finished("c1"), [])  # the agent has read it already

    def test_a_job_of_another_conversation_is_not_visible(self):
        job = jobs.start("c1", "quick", "x", "echo a", self.cwd)
        self.assertIn("No job", jobs.status_text("c2", job["id"]))

    def test_the_limits_and_the_refusals(self):
        for i in range(jobs.MAX_PER_CONVERSATION):
            self.assertIsInstance(jobs.start("c1", "quick", f"j{i}", "sleep 30", self.cwd), dict)
        self.assertIn("already running", jobs.start("c1", "quick", "one more", "sleep 30", self.cwd))
        self.assertIn("Refused", jobs.start("c2", "quick", "bad", "rm -rf /", self.cwd))


class Offered(unittest.TestCase):
    def test_the_job_tools_are_in_the_tools_the_agent_is_offered_and_not_in_a_sub_agents(self):
        from biomni_ui.agent import native_agent as na, tool_groups

        names = {t["name"] for t in na.active_tools()}
        self.assertTrue({"job_start", "job_status", "job_stop"} <= names)
        self.assertEqual({tool_groups.group_of(n) for n in ("job_start", "job_status", "job_stop")}, {"jobs"})
        self.assertFalse({"job_start", "job_status", "job_stop"} & {t["name"] for t in na.sub_tools(na.active_tools())})


class Report(Base):
    @unittest.skipUnless(_HAS_BASH, "bash.exe (Git for Windows) is not installed on this host")
    def test_a_job_that_ended_is_given_to_the_running_task_once(self):
        job = jobs.start("c1", "quick", "Fast", "echo result-42", self.cwd)
        wait_for(job["id"])
        ended = jobs.take_finished("c1")
        self.assertEqual([j["id"] for j in ended], [job["id"]])
        self.assertIn("result-42", jobs.notice_text(ended))
        self.assertEqual(jobs.take_finished("c1"), [])

    @unittest.skipUnless(_HAS_BASH, "bash.exe (Git for Windows) is not installed on this host")
    def test_when_no_task_is_running_the_result_starts_a_follow_up_task(self):
        job = jobs.start("c1", "quick", "Fast", "echo result-42", self.cwd)
        wait_for(job["id"])
        time.sleep(2.2)
        self.assertEqual(jobs.tick(), 1)
        self.assertEqual(self.started[0][0], "c1")
        self.assertIn("result-42", self.started[0][1])
        self.assertEqual(jobs.tick(), 0)  # told once

    @unittest.skipUnless(_HAS_BASH, "bash.exe (Git for Windows) is not installed on this host")
    def test_while_the_task_still_runs_the_clock_leaves_the_result_to_it(self):
        job = jobs.start("c1", "quick", "Fast", "echo x", self.cwd)
        wait_for(job["id"])
        time.sleep(2.2)
        jobs.RUNNING = lambda conv: True
        self.assertEqual(jobs.tick(), 0)
        self.assertEqual(len(jobs.take_finished("c1")), 1)

    def test_a_job_whose_process_is_gone_is_marked_lost(self):
        jobs._write({"id": "ghost001", "conversation": "c1", "project": "quick", "title": "g", "command": "x", "cwd": str(self.cwd), "log": str(self.cwd / "g.log"), "pid": 4194000,
                     "status": "running", "started": time.time() - 100, "ended": 0, "exit": None, "noticed": False})
        jobs.tick()
        self.assertEqual(jobs.get("ghost001")["status"], "lost")


if __name__ == "__main__":
    unittest.main()
