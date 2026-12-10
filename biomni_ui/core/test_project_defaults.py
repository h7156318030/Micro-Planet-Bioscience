import unittest

from biomni_ui.core import prefs


class CleanDefaults(unittest.TestCase):
    def test_a_known_mode_is_kept(self):
        for m in ("plan", "ask", "auto"):
            with self.subTest(mode=m):
                self.assertEqual(prefs.clean_task_mode(m), m)

    def test_an_unknown_or_missing_mode_is_dropped(self):
        self.assertEqual(prefs.clean_task_mode("fully-automatic"), "")
        self.assertEqual(prefs.clean_task_mode(None), "")
        self.assertEqual(prefs.clean_task_mode(3), "")

    def test_the_sub_agent_count_must_be_one_to_six(self):
        self.assertEqual(prefs.clean_subagent_count(3), 3)
        self.assertIsNone(prefs.clean_subagent_count(0))
        self.assertIsNone(prefs.clean_subagent_count(7))
        self.assertIsNone(prefs.clean_subagent_count(True))  # a bool is not a count
        self.assertIsNone(prefs.clean_subagent_count("2"))

    def test_the_project_settings_keep_both_defaults(self):
        out = prefs.clean_project_settings({"task_mode": "ask", "subagent_count": 2})
        self.assertEqual(out["task_mode"], "ask")
        self.assertEqual(out["subagent_count"], 2)

    def test_the_defaults_are_empty_when_not_set(self):
        out = prefs.clean_project_settings({})
        self.assertEqual(out["task_mode"], "")
        self.assertIsNone(out["subagent_count"])


class ProjectEffort(unittest.TestCase):
    def test_a_known_level_is_kept_and_anything_else_follows_the_page(self):
        for lvl in ("low", "medium", "high", "xhigh", "max"):
            with self.subTest(level=lvl):
                self.assertEqual(prefs.clean_effort(lvl), lvl)
        self.assertEqual(prefs.clean_effort("minimal"), "")
        self.assertEqual(prefs.clean_effort(None), "")
        self.assertEqual(prefs.clean_project_settings({"effort": "high"})["effort"], "high")

    def test_a_task_takes_the_override_only_when_it_is_a_real_level(self):
        from biomni_ui.agent.runner import Task

        self.assertEqual(Task("q", "c1", effort_override="high").effort_override, "high")
        self.assertIsNone(Task("q", "c2", effort_override="minimal").effort_override)
        self.assertIsNone(Task("q", "c3").effort_override)


if __name__ == "__main__":
    unittest.main()
