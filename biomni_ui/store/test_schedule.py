import tempfile
import unittest
from pathlib import Path

from biomni_ui.store import notes, plans

TODAY = "2026-06-15"


class Schedule(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved = notes.STORE
        notes.STORE = Path(self._tmp.name) / "db" / "app.db"
        plans.set_dates("p1", "2026-06-01", "2026-07-31")

    def tearDown(self):
        notes.STORE = self._saved
        self._tmp.cleanup()

    def sched(self, today=TODAY):
        return plans.plan("p1", today=today)["schedule"]

    def test_a_task_behind_its_window_is_said_so(self):
        plans.add_item("p1", "task", "Collect samples", start="2026-06-01", due="2026-06-30")  # half way through the window, nothing done
        s = self.sched()
        item = s["items"][0]
        self.assertGreaterEqual(item["expected"], 40)
        self.assertTrue(item["behind"])
        self.assertIn("behind", [x["kind"] for x in s["suggestions"]])
        self.assertEqual(s["risk"], "at_risk")

    def test_a_late_predecessor_pushes_the_items_after_it_and_the_project_is_late(self):
        plans.set_dates("p1", "2026-06-01", "2026-06-25")  # the project should end on the 25th
        a = plans.add_item("p1", "task", "Build the library", start="2026-06-01", due="2026-06-12")  # overdue on the 15th, nothing done
        b = plans.add_item("p1", "task", "Run the screen", start="2026-06-13", due="2026-06-20", after_id=a)
        s = self.sched()
        by_title = {i["title"]: i for i in s["items"]}
        self.assertTrue(by_title["Build the library"]["overdue"])
        self.assertGreater(by_title["Run the screen"]["forecast_start"], by_title["Build the library"]["forecast_start"])
        self.assertTrue(by_title["Run the screen"]["late"])
        self.assertGreater(s["slip_days"], 0)
        self.assertEqual(s["risk"], "late")
        self.assertEqual(s["critical_path"], ["Build the library", "Run the screen"])
        kinds = [x["kind"] for x in s["suggestions"]]
        self.assertIn("overdue", kinds)
        self.assertIn("slip", kinds)

    def test_finished_items_do_not_slip_and_a_clean_plan_is_on_track(self):
        a = plans.add_item("p1", "task", "Design", start="2026-06-01", due="2026-06-10", status="done")
        plans.add_item("p1", "task", "Order", start="2026-06-10", due="2026-07-31", after_id=a, progress=20)
        s = self.sched()
        done = next(i for i in s["items"] if i["title"] == "Design")
        self.assertTrue(done["done"])
        self.assertEqual(done["forecast_end"], "2026-06-10")
        self.assertIn(s["risk"], ("on_track", "at_risk"))
        self.assertNotEqual(s["risk"], "late")

    def test_the_forecast_uses_what_is_left_of_the_window(self):
        plans.add_item("p1", "task", "Write", start="2026-06-15", due="2026-06-25", progress=50)  # 10 days, half left: 5 days
        item = self.sched()["items"][0]
        self.assertEqual(item["forecast_end"], "2026-06-20")
        self.assertFalse(item["late"])

    def test_a_blocked_item_is_reported(self):
        plans.add_item("p1", "task", "Wait for the vendor", start="2026-06-01", due="2026-07-01", status="blocked")
        self.assertIn("blocked", [x["kind"] for x in self.sched()["suggestions"]])

    def test_an_item_cannot_start_after_itself_or_after_something_waiting_for_it(self):
        a = plans.add_item("p1", "task", "A", start="2026-06-01", due="2026-06-05")
        b = plans.add_item("p1", "task", "B", start="2026-06-06", due="2026-06-10", after_id=a)
        with self.assertRaisesRegex(ValueError, "waits for it"):
            plans.update_item("p1", a, after_id=b)
        with self.assertRaisesRegex(ValueError, "waits for it"):
            plans.update_item("p1", a, after_id=a)

    def test_a_start_after_the_due_date_is_refused(self):
        with self.assertRaisesRegex(ValueError, "after the due date"):
            plans.add_item("p1", "task", "Backwards", start="2026-07-01", due="2026-06-01")

    def test_goals_and_criteria_cannot_wait_for_anything(self):
        a = plans.add_item("p1", "task", "A", start="2026-06-01", due="2026-06-05")
        with self.assertRaisesRegex(ValueError, "Only milestones and tasks"):
            plans.add_item("p1", "goal", "G", after_id=a)

    def test_deleting_an_item_frees_the_items_that_waited_for_it(self):
        a = plans.add_item("p1", "task", "A", start="2026-06-01", due="2026-06-05")
        b = plans.add_item("p1", "task", "B", start="2026-06-06", due="2026-06-10", after_id=a)
        plans.delete_item("p1", a)
        self.assertEqual(plans.plan("p1")["items"][0]["after_id"], "")
        self.assertIsNotNone(b)


if __name__ == "__main__":
    unittest.main()
