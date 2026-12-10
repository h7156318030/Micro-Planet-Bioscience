import tempfile
import unittest
from pathlib import Path

from biomni_ui.store import notes, plans


class ProjectPlan(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved = notes.STORE
        notes.STORE = Path(self._tmp.name) / "db" / "app.db"

    def tearDown(self):
        notes.STORE = self._saved
        self._tmp.cleanup()

    def test_dates_must_be_real_and_in_order(self):
        plans.set_dates("p1", "2026-01-05", "2026-03-31")
        p = plans.plan("p1", today="2026-02-01")
        self.assertEqual((p["start_date"], p["end_date"]), ("2026-01-05", "2026-03-31"))
        with self.assertRaisesRegex(ValueError, "real date"):
            plans.set_dates("p1", "2026-02-30", "")
        with self.assertRaisesRegex(ValueError, "before start_date"):
            plans.set_dates("p1", "2026-05-01", "2026-04-01")

    def test_goals_milestones_and_tasks_nest_only_where_allowed(self):
        goal = plans.add_item("p1", "goal", "Ship the beta")
        ms = plans.add_item("p1", "milestone", "Feature freeze", parent_id=goal, due="2026-02-10")
        plans.add_item("p1", "task", "Write the spec", parent_id=ms)
        with self.assertRaisesRegex(ValueError, "can sit under"):
            plans.add_item("p1", "goal", "Nested goal", parent_id=goal)
        task = plans.add_item("p1", "task", "Spec review", parent_id=goal)
        with self.assertRaisesRegex(ValueError, "not under a task"):
            plans.add_item("p1", "milestone", "Under a task", parent_id=task)
        roots = plans.plan("p1", today="2026-01-01")["items"]
        self.assertEqual([r["title"] for r in roots], ["Ship the beta"])
        self.assertEqual(roots[0]["children"][0]["children"][0]["title"], "Write the spec")

    def test_progress_is_the_average_of_the_parts(self):
        goal = plans.add_item("p1", "goal", "G")
        a = plans.add_item("p1", "task", "A", parent_id=goal)
        b = plans.add_item("p1", "task", "B", parent_id=goal)
        plans.update_item("p1", a, progress=50)
        self.assertEqual(plans.plan("p1")["items"][0]["effective"], 25)
        plans.update_item("p1", b, status="done")
        p = plans.plan("p1")
        self.assertEqual(p["items"][0]["effective"], 75)
        self.assertEqual(p["progress"]["percent"], 75)
        self.assertEqual((p["progress"]["done"], p["progress"]["total"]), (1, 3))
        plans.update_item("p1", b, status="todo")
        self.assertEqual(plans.plan("p1")["items"][0]["children"][1]["progress"], 0)

    def test_overdue_only_while_not_done(self):
        t = plans.add_item("p1", "task", "Late", due="2026-01-10")
        self.assertEqual(plans.plan("p1", today="2026-01-11")["progress"]["overdue"], 1)
        plans.update_item("p1", t, status="done")
        self.assertEqual(plans.plan("p1", today="2026-01-11")["progress"]["overdue"], 0)

    def test_acceptance_waits_for_every_criterion(self):
        goal = plans.add_item("p1", "goal", "G")
        with self.assertRaisesRegex(ValueError, "either done or not done"):
            plans.add_item("p1", "criterion", "Half", status="doing")
        with self.assertRaisesRegex(ValueError, "can sit under"):
            plans.add_item("p1", "criterion", "Under a goal", parent_id=goal)
        c1 = plans.add_item("p1", "criterion", "Users can sign in")
        c2 = plans.add_item("p1", "criterion", "Export works")
        plans.update_item("p1", c1, status="done")
        with self.assertRaisesRegex(ValueError, "Not every acceptance criterion"):
            plans.accept("p1", "ok")
        plans.update_item("p1", c2, status="done")
        plans.accept("p1", "Signed off by the client")
        p = plans.plan("p1")
        self.assertIsNotNone(p["accepted_at"])
        self.assertEqual(p["accept_note"], "Signed off by the client")
        self.assertTrue(p["progress"]["all_criteria_met"])
        plans.reopen("p1")
        self.assertIsNone(plans.plan("p1")["accepted_at"])

    def test_moving_an_item_cannot_make_a_loop(self):
        a = plans.add_item("p1", "task", "A")
        b = plans.add_item("p1", "task", "B", parent_id=a)
        with self.assertRaisesRegex(ValueError, "own parts"):
            plans.update_item("p1", a, parent_id=b)
        plans.update_item("p1", b, parent_id="")
        self.assertEqual(len(plans.plan("p1")["items"]), 2)

    def test_deleting_an_item_removes_its_parts(self):
        g = plans.add_item("p1", "goal", "G")
        t = plans.add_item("p1", "task", "T", parent_id=g)
        plans.add_item("p1", "task", "U", parent_id=t)
        plans.add_item("p1", "task", "Other")
        self.assertEqual(plans.delete_item("p1", g), 3)
        self.assertEqual([r["title"] for r in plans.plan("p1")["items"]], ["Other"])

    def test_a_project_cannot_touch_another_projects_items(self):
        mine = plans.add_item("p1", "task", "Mine")
        with self.assertRaises(KeyError):
            plans.update_item("p2", mine, title="Changed")
        self.assertEqual(plans.plan("p2")["items"], [])
        retro = plans.add_retro("p1", "worked", "Weekly check-ins")
        with self.assertRaises(KeyError):
            plans.delete_retro("p2", retro)
        with self.assertRaisesRegex(ValueError, "kind must be one of"):
            plans.add_retro("p1", "bad", "x")
        self.assertEqual(len(plans.plan("p1")["retros"]), 1)

    def test_deleting_a_project_removes_its_plan(self):
        plans.set_dates("p3", "2026-01-01", "2026-01-31")
        plans.add_item("p3", "task", "T")
        plans.add_retro("p3", "lesson", "L")
        plans.delete_project("p3")
        p = plans.plan("p3")
        self.assertEqual((p["start_date"], p["items"], p["retros"]), ("", [], []))

    def test_brief_tells_the_agent_where_the_plan_stands(self):
        self.assertEqual(plans.brief("p4"), "")
        plans.set_dates("p4", "2026-01-01", "2026-02-01")
        plans.add_item("p4", "task", "Pilot run", due="2026-01-15")
        text = plans.brief("p4", today="2026-03-01")
        self.assertIn("Progress: 0%", text)
        self.assertIn("Overdue: Pilot run.", text)
        self.assertIn("Not accepted yet", text)


if __name__ == "__main__":
    unittest.main()
