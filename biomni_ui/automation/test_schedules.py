import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.automation import schedules
from biomni_ui.skills import skill_import, skills


class Task:
    def __init__(self, tid, conv):
        self.id = tid
        self.conversation_id = conv


class ValidateAndNext(unittest.TestCase):
    def test_interval_bounds(self):
        self.assertEqual(schedules.validate("every", 60, None), {"kind": "every", "minutes": 60})
        with self.assertRaises(ValueError):
            schedules.validate("every", 4, None)
        with self.assertRaises(ValueError):
            schedules.validate("every", None, None)

    def test_daily_time_format(self):
        self.assertEqual(schedules.validate("daily", None, "08:30"), {"kind": "daily", "time": "08:30"})
        for bad in ("8:30", "24:00", "12:60", ""):
            with self.assertRaises(ValueError):
                schedules.validate("daily", None, bad)

    def test_every_adds_minutes(self):
        self.assertEqual(schedules.next_after({"kind": "every", "minutes": 10}, 1000.0), 1600.0)

    def test_daily_is_later_today_or_tomorrow(self):
        now = time.mktime((2026, 11, 6, 9, 0, 0, 0, 0, -1))
        nxt = schedules.next_after({"kind": "daily", "time": "08:30"}, now)
        self.assertAlmostEqual(nxt - now, 23.5 * 3600, delta=1)  # 08:30 has passed, so tomorrow
        later = schedules.next_after({"kind": "daily", "time": "18:00"}, now)
        self.assertAlmostEqual(later - now, 9 * 3600, delta=1)


class StoreAndRun(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.store = schedules.ScheduleStore(Path(self._tmp.name) / "schedules.json")

    def tearDown(self):
        self._tmp.cleanup()

    def test_create_list_update_delete(self):
        job = self.store.create("Daily TP53", "check TP53 news", "quick", {"kind": "every", "minutes": 30}, now=1000.0)
        self.assertEqual(job["next_run"], 1000.0 + 1800)
        self.assertEqual(len(self.store.list()), 1)
        job2 = self.store.update(job["id"], "renamed", "new prompt", "quick", {"kind": "every", "minutes": 60}, enabled=False, now=2000.0)
        self.assertIsNone(job2["next_run"])
        self.assertEqual(job2["name"], "renamed")
        self.assertTrue(self.store.delete(job["id"]))
        self.assertFalse(self.store.delete(job["id"]))

    def test_due_job_starts_and_moves_forward(self):
        job = self.store.create("j", "q", None, {"kind": "every", "minutes": 5}, now=0.0)
        calls = []
        started = schedules.run_due(self.store, lambda j: (calls.append(j["id"]), Task("t1", "c1"))[1], lambda: True, now=job["next_run"] + 1)
        self.assertEqual(started, [job["id"]])
        after = self.store.get(job["id"])
        self.assertEqual(after["last_status"], "started")
        self.assertEqual(after["last_task_id"], "t1")
        self.assertEqual(after["last_conversation_id"], "c1")
        self.assertGreater(after["next_run"], job["next_run"])

    def test_busy_agent_skips_and_retries_soon(self):
        job = self.store.create("j", "q", None, {"kind": "every", "minutes": 5}, now=0.0)
        now = job["next_run"] + 1

        def busy(_j):
            raise schedules.SkipRun("a task is running")

        schedules.run_due(self.store, busy, lambda: True, now=now)
        after = self.store.get(job["id"])
        self.assertTrue(after["last_status"].startswith("skipped"))
        self.assertEqual(after["next_run"], now + schedules.RETRY_SECONDS)

    def test_not_ready_agent_starts_nothing(self):
        job = self.store.create("j", "q", None, {"kind": "every", "minutes": 5}, now=0.0)
        self.assertEqual(schedules.run_due(self.store, lambda j: Task("x", "y"), lambda: False, now=job["next_run"] + 1), [])
        self.assertIsNone(self.store.get(job["id"])["last_run"])

    def test_disabled_job_never_runs(self):
        self.store.create("j", "q", None, {"kind": "every", "minutes": 5}, enabled=False, now=0.0)
        self.assertEqual(schedules.run_due(self.store, lambda j: Task("x", "y"), lambda: True, now=10**10), [])

    def test_one_failing_job_does_not_stop_the_others(self):
        bad = self.store.create("bad", "q1", None, {"kind": "every", "minutes": 5}, now=0.0)
        good = self.store.create("good", "q2", None, {"kind": "every", "minutes": 5}, now=0.0)
        now = bad["next_run"] + 1

        def start(job):
            if job["id"] == bad["id"]:
                raise RuntimeError("boom")
            return Task("t", "c")

        started = schedules.run_due(self.store, start, lambda: True, now=now)
        self.assertEqual(started, [good["id"]])
        self.assertIn("failed", self.store.get(bad["id"])["last_status"])

    def test_loop_stops_when_asked(self):
        stop = threading.Event()
        stop.set()
        schedules.loop(self.store, lambda j: Task("x", "y"), lambda: True, stop, interval=0.01)  # returns at once


class SkillImport(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        root = Path(self._tmp.name)
        self.store = skills.SkillStore(root / "skills", root / "state.json")

    def tearDown(self):
        self._tmp.cleanup()

    def test_github_file_page_becomes_raw_address(self):
        self.assertEqual(
            skill_import.raw_address("https://github.com/owner/repo/blob/main/skills/kinase.md"),
            "https://raw.githubusercontent.com/owner/repo/main/skills/kinase.md",
        )
        self.assertEqual(skill_import.raw_address("https://example.org/x.md"), "https://example.org/x.md")

    def test_only_https_is_accepted(self):
        with self.assertRaises(ValueError):
            skill_import.raw_address("http://example.org/x.md")
        with self.assertRaises(ValueError):
            skill_import.raw_address("file:///C:/secret.md")

    def test_import_saves_a_user_skill_with_source(self):
        text = "---\ntitle: Kinase panel check\ndescription: Check a kinase panel\nwhen_to_use: Panel questions\n---\nStep one. Step two."
        from biomni_ui.skills import github_skills

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(github_skills, "SOURCES", Path(d) / "sources.json"):
            skill = skill_import.import_skill(self.store, "https://github.com/o/r/blob/main/k.md", fetcher=lambda raw: text,
                                              commit_lookup=lambda *a: "abc123")
            self.assertEqual(github_skills.sources()["kinase-panel-check"]["commit"], "abc123")
        self.assertEqual(skill["id"], "kinase-panel-check")
        self.assertEqual(skill["source"], "mine")  # the store's label for the user's own skills
        self.assertIn("Imported from https://github.com/o/r/blob/main/k.md", skill["body"])

    def test_missing_title_or_body_is_refused(self):
        with self.assertRaises(ValueError):
            skill_import.import_skill(self.store, "https://example.org/a.md", fetcher=lambda raw: "no front matter here")
        with self.assertRaises(ValueError):
            skill_import.import_skill(self.store, "https://example.org/a.md", fetcher=lambda raw: "---\ntitle: X\n---\n")

    def test_existing_name_is_refused(self):
        text = "---\ntitle: Same name\n---\nbody"
        skill_import.import_skill(self.store, "https://example.org/a.md", fetcher=lambda raw: text)
        with self.assertRaises(FileExistsError):
            skill_import.import_skill(self.store, "https://example.org/b.md", fetcher=lambda raw: text)

    def test_slug_fallback(self):
        self.assertEqual(skill_import.slug("!!!"), "imported-skill")
        self.assertEqual(skill_import.slug("CRISPR Guide Design"), "crispr-guide-design")


class NewKinds(unittest.TestCase):
    NOW = time.mktime((2026, 11, 6, 9, 0, 0, 0, 0, -1))

    def test_weekly_picks_the_next_listed_day(self):
        wd = time.localtime(self.NOW).tm_wday
        nxt = schedules.next_after({"kind": "weekly", "weekdays": [(wd + 2) % 7], "time": "08:30"}, self.NOW)
        self.assertAlmostEqual(nxt - self.NOW, 2 * 24 * 3600 - 30 * 60, delta=2)

    def test_monthly_rolls_into_the_next_month(self):
        now = time.mktime((2026, 11, 20, 9, 0, 0, 0, 0, -1))
        nxt = schedules.next_after({"kind": "monthly", "day": 5, "time": "08:00"}, now)
        self.assertEqual(time.localtime(nxt)[:5], (2026, 12, 5, 8, 0))

    def test_once_runs_then_has_no_next_time(self):
        spec = schedules.validate("once", None, "18:00", date="2026-12-01", now=self.NOW)
        self.assertIsNotNone(schedules.next_after(spec, self.NOW))
        self.assertIsNone(schedules.next_after(spec, time.mktime((2026, 12, 2, 0, 0, 0, 0, 0, -1))))

    def test_until_ends_the_schedule(self):
        spec = schedules.validate("daily", None, "08:30", until="2026-11-06", now=self.NOW)
        self.assertIsNone(schedules.next_after(spec, self.NOW))

    def test_validation_messages(self):
        with self.assertRaises(ValueError):
            schedules.validate("once", None, "08:00", date="2026-01-01", now=self.NOW)  # already passed
        with self.assertRaises(ValueError):
            schedules.validate("weekly", None, "08:00", weekdays=[], now=self.NOW)
        with self.assertRaises(ValueError):
            schedules.validate("monthly", None, "08:00", day=29, now=self.NOW)
        with self.assertRaises(ValueError):
            schedules.validate("daily", None, "08:00", until="2026-13-01", now=self.NOW)

    def test_old_kinds_are_unchanged(self):
        self.assertEqual(schedules.validate("daily", None, "08:30", now=self.NOW), {"kind": "daily", "time": "08:30"})


class HistoryMissedAndPause(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.store = schedules.ScheduleStore(Path(self._tmp.name) / "schedules.json")

    def tearDown(self):
        self._tmp.cleanup()

    def test_a_started_run_is_recorded_in_history(self):
        job = self.store.create("j", "q", None, {"kind": "every", "minutes": 5}, now=0.0)
        schedules.run_due(self.store, lambda j: Task("t1", "c1"), lambda: True, now=job["next_run"] + 1)
        hist = self.store.get(job["id"])["history"]
        self.assertEqual([h["status"] for h in hist], ["started"])
        self.assertEqual(hist[0]["task_id"], "t1")

    def test_a_run_that_starts_late_says_by_how_much(self):
        job = self.store.create("j", "q", None, {"kind": "every", "minutes": 5}, now=0.0)
        schedules.run_due(self.store, lambda j: Task("t1", "c1"), lambda: True, now=job["next_run"] + 3 * 3600)
        self.assertEqual(self.store.get(job["id"])["history"][-1]["late_seconds"], 3 * 3600)
        on_time = self.store.create("k", "q", None, {"kind": "every", "minutes": 5}, now=0.0)
        schedules.run_due(self.store, lambda j: Task("t2", "c2"), lambda: True, now=on_time["next_run"] + 20)
        self.assertNotIn("late_seconds", self.store.get(on_time["id"])["history"][-1])

    def test_the_status_shows_a_scheduler_that_looks_and_the_jobs_it_has_not_started(self):
        job = self.store.create("j", "q", None, {"kind": "every", "minutes": 5}, now=0.0)
        schedules.STATE.update(started=None, checked=None, error=None, waiting=None)
        self.assertFalse(schedules.status(self.store, now=100.0)["running"])  # it has not looked yet
        schedules.run_due(self.store, lambda j: Task("t", "c"), lambda: False, now=job["next_run"] + 400)  # the agent is not ready: nothing starts
        st = schedules.status(self.store, now=job["next_run"] + 410)
        self.assertTrue(st["running"])
        self.assertEqual(st["waiting"], "the agent is not ready yet")
        self.assertEqual([o["id"] for o in st["overdue"]], [job["id"]])
        self.assertFalse(schedules.status(self.store, now=job["next_run"] + 400 + 3600)["running"])  # it stopped looking an hour ago

    def test_a_check_that_raises_is_reported_and_the_loop_goes_on(self):
        stop = threading.Event()
        calls = []

        def ready():
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("boom")
            stop.set()
            return False

        schedules.STATE.update(error=None)
        schedules.loop(self.store, lambda j: None, ready, stop, interval=0.01)
        self.assertEqual(len(calls), 2)  # it looked again after the failure
        self.assertIsNone(schedules.STATE["error"])  # and the next good check cleared it

    def test_a_run_more_than_a_week_late_is_not_started(self):
        job = self.store.create("j", "q", None, {"kind": "every", "minutes": 5}, now=0.0)
        called = []
        schedules.run_due(self.store, lambda j: (called.append(j), Task("x", "y"))[1], lambda: True, now=job["next_run"] + schedules.MISSED_SECONDS + 10)
        self.assertEqual(called, [])
        after = self.store.get(job["id"])
        self.assertIn("missed", after["last_status"])
        self.assertEqual(after["history"][-1]["status"], "missed")

    def test_three_failures_in_a_row_pause_the_job(self):
        job = self.store.create("j", "q", None, {"kind": "every", "minutes": 5}, now=0.0)
        now = job["next_run"] + 1

        def boom(_j):
            raise RuntimeError("no connection")

        for _ in range(schedules.MAX_FAILURES):
            schedules.run_due(self.store, boom, lambda: True, now=now)
            now = self.store.get(job["id"])["next_run"] + 1 if self.store.get(job["id"])["next_run"] else now
        after = self.store.get(job["id"])
        self.assertFalse(after["enabled"])
        self.assertIn("paused", after["last_status"])
        self.assertEqual(len([h for h in after["history"] if h["status"] == "failed"]), schedules.MAX_FAILURES)

    def test_a_one_time_run_switches_itself_off(self):
        now = time.mktime((2026, 11, 6, 9, 0, 0, 0, 0, -1))
        spec = schedules.validate("once", None, "10:00", date="2026-11-06", now=now)
        job = self.store.create("once", "q", None, spec, now=now - 3600)
        schedules.run_due(self.store, lambda j: Task("t", "c"), lambda: True, now=job["next_run"] + 1)
        self.assertFalse(self.store.get(job["id"])["enabled"])

    def test_history_is_kept_to_its_limit(self):
        job = self.store.create("j", "q", None, {"kind": "every", "minutes": 5}, now=0.0)
        for i in range(schedules.HISTORY_LIMIT + 5):
            self.store.add_history(job["id"], {"time": i, "status": "started"})
        self.assertEqual(len(self.store.get(job["id"])["history"]), schedules.HISTORY_LIMIT)


class Upcoming(unittest.TestCase):
    NOW = time.mktime((2026, 11, 21, 12, 0, 0, 0, 0, -1))

    def job(self, jid, spec, enabled=True):
        return {"id": jid, "name": jid, "enabled": enabled, "schedule": spec}

    def test_the_runs_of_the_next_days_come_soonest_first_and_paused_jobs_are_left_out(self):
        jobs = [self.job("daily", {"kind": "daily", "time": "08:00"}), self.job("weekly", {"kind": "weekly", "time": "09:00", "weekdays": [0]}),
                self.job("paused", {"kind": "daily", "time": "07:00"}, enabled=False)]
        runs = schedules.upcoming(jobs, self.NOW, days=7)
        self.assertEqual(sum(r["job_id"] == "daily" for r in runs), 7)  # 22nd to 28th at 08:00
        self.assertEqual(sum(r["job_id"] == "weekly" for r in runs), 1)  # Monday the 23rd
        self.assertNotIn("paused", {r["job_id"] for r in runs})
        self.assertEqual([r["at"] for r in runs], sorted(r["at"] for r in runs))

    def test_a_job_that_repeats_often_is_cut_and_a_finished_one_gives_nothing(self):
        runs = schedules.upcoming([self.job("often", {"kind": "every", "minutes": 10})], self.NOW, days=14, per_job=12)
        self.assertEqual(len(runs), 12)
        past = {"kind": "once", "date": "2026-11-01", "time": "09:00"}
        self.assertEqual(schedules.upcoming([self.job("old", past)], self.NOW), [])
        until = {"kind": "daily", "time": "08:00", "until": "2026-11-23"}
        self.assertEqual(len(schedules.upcoming([self.job("short", until)], self.NOW, days=14)), 2)  # the 22nd and the 23rd


if __name__ == "__main__":
    unittest.main()
