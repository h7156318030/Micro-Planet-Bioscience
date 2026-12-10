"""The install buttons of the Pipelines page: which steps are offered for which environment, and that nothing runs without the confirmations. A stand-in runner is used: no command is run."""

import unittest
from unittest import mock

from biomni_ui.tools import pipelines_setup as ps

BROKEN = {"wsl": {"installed": True, "usable": False, "distros": ["Ubuntu-24.04"], "default": "Ubuntu-24.04", "tools": {},
                  "problem": "The distribution Ubuntu-24.04 does not start: ... ERROR_PATH_NOT_FOUND wsl: ... ext4.vhdx"}}
NO_WSL_DISTRO = {"wsl": {"installed": True, "usable": False, "distros": [], "default": "", "tools": {}, "problem": "WSL has no Linux distribution."}}
BARE = {"wsl": {"installed": True, "usable": True, "distros": ["Ubuntu-24.04"], "default": "Ubuntu-24.04", "tools": {"curl": True}, "problem": ""}}
READY = {"wsl": {"installed": True, "usable": True, "distros": ["Ubuntu-24.04"], "default": "Ubuntu-24.04", "tools": {"java": True, "nextflow": True, "micromamba": True}, "problem": ""}}


def ids(env):
    return [a["id"] for a in ps.actions(env)]


@unittest.skipUnless(__import__("sys").platform == "win32", "the actions are for WSL on Windows")
class Offered(unittest.TestCase):
    def test_a_distribution_that_does_not_start_offers_one_repair_that_says_what_it_removes(self):
        self.assertEqual(ids(BROKEN), ["wsl-fresh"])
        a = ps.actions(BROKEN)[0]
        self.assertTrue(a["needs_second_confirm"] and a["changes_wsl"] and a["unregisters"])
        self.assertEqual(a["steps"][0], ["wsl", "--unregister", "Ubuntu-24.04"])
        self.assertEqual(a["steps"][1][:3], ["wsl", "--install", "Ubuntu-24.04"])
        self.assertIn("--no-launch", a["steps"][1])
        self.assertIn("nothing can be recovered", a["what"])  # the disk file is missing

    def test_no_distribution_at_all_installs_without_removing_anything(self):
        a = ps.actions(NO_WSL_DISTRO)[0]
        self.assertEqual(len(a["steps"]), 1)
        self.assertFalse(a["unregisters"])

    def test_a_working_wsl_offers_java_nextflow_and_micromamba_in_order(self):
        got = {a["id"]: a for a in ps.actions(BARE)}
        self.assertEqual(list(got), ["wsl-java", "wsl-nextflow", "wsl-micromamba"])
        self.assertFalse(got["wsl-nextflow"]["available"])  # Java first
        self.assertTrue(all(not a["needs_second_confirm"] for a in got.values()))

    def test_nothing_is_offered_when_everything_is_there(self):
        self.assertEqual(ids(READY), [])

    def test_the_folder_for_the_new_distribution_can_be_chosen(self):
        a = ps.actions(BROKEN, r"D:\wsl\u")[0]
        self.assertIn(r"D:\wsl\u", a["steps"][1])


@unittest.skipUnless(__import__("sys").platform == "win32", "the actions are for WSL on Windows")
class Running(unittest.TestCase):
    def setUp(self):
        ps._jobs.clear()
        self.ran = []

        def runner(step):
            self.ran.append(step)
            return 0, "line one\nline two"

        self.runner = runner

    def test_nothing_runs_without_the_confirmation_and_the_second_one_for_wsl(self):
        with self.assertRaises(ValueError):
            ps.start("wsl-java", BARE, confirmed=False, runner=self.runner)
        with self.assertRaises(ValueError):
            ps.start("wsl-fresh", BROKEN, confirmed=True, second_confirmed=False, runner=self.runner)
        self.assertEqual(self.ran, [])

    def test_an_unknown_or_not_yet_possible_step_is_refused(self):
        with self.assertRaises(ValueError):
            ps.start("rm-rf", BARE, confirmed=True, runner=self.runner)
        with self.assertRaises(ValueError):
            ps.start("wsl-nextflow", BARE, confirmed=True, runner=self.runner)  # Java is not there yet
        self.assertEqual(self.ran, [])

    def test_a_confirmed_step_runs_its_commands_in_order_and_keeps_the_output(self):
        ps.start("wsl-fresh", BROKEN, confirmed=True, second_confirmed=True, runner=self.runner, wait=True)
        st = ps.status("wsl-fresh")
        self.assertEqual(st["state"], "done")
        self.assertEqual([s[1] for s in self.ran], ["--unregister", "--install"])
        self.assertIn("line two", st["log"])

    def test_a_failing_step_stops_the_rest(self):
        calls = []

        def runner(step):
            calls.append(step)
            return 1, "boom"

        ps.start("wsl-fresh", BROKEN, confirmed=True, second_confirmed=True, runner=runner, wait=True)
        self.assertEqual(ps.status("wsl-fresh")["state"], "failed")
        self.assertEqual(len(calls), 1)  # the install was not tried after the unregister failed

    def test_a_step_that_is_running_cannot_be_started_twice(self):
        ps._jobs["wsl-java"] = {"state": "running", "log": [], "started": 0.0, "finished": 0.0}
        with self.assertRaises(ValueError):
            ps.start("wsl-java", BARE, confirmed=True, runner=self.runner)


if __name__ == "__main__":
    unittest.main()
