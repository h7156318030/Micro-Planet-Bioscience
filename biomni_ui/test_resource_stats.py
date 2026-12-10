"""The Resource center's tool groups and track record: every kind of resource is counted, a group is the unit a project mounts, and the Compute page finds kernels."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.agent import tool_groups
from biomni_ui.store import capabilities, mounts, notes
from biomni_ui.tools import compute_status


class Groups(unittest.TestCase):
    def test_every_tool_of_a_family_is_in_its_group(self):
        self.assertEqual(tool_groups.group_of("browser_click"), "browser")
        self.assertEqual(tool_groups.group_of("computer_type"), "computer")
        self.assertEqual(tool_groups.group_of("ui_tree"), "computer")
        self.assertEqual(tool_groups.group_of("word_edit"), "office")
        self.assertEqual(tool_groups.group_of("ask_papers"), "paperqa")
        self.assertEqual(tool_groups.group_of("tooluniverse_run"), "tooluniverse")
        self.assertIsNone(tool_groups.group_of("uniprot_lookup"))  # a database tool is covered by its connector

    def test_the_real_tool_list_is_covered(self):
        from biomni_ui.agent import native_agent as na

        unmapped = [t["name"] for t in na.ALL_TOOLS if tool_groups.group_of(t["name"]) is None]
        self.assertLessEqual(set(unmapped), {"look_at_image", "read_tool_result", "local_app"}, unmapped)  # only the small helpers stay outside the groups

    def test_only_the_extension_is_optional_by_default_and_only_the_shell_is_locked(self):
        self.assertEqual([g["id"] for g in tool_groups.GROUPS if not g["base"]], ["tooluniverse"])
        self.assertEqual([g["id"] for g in tool_groups.GROUPS if g["protected"]], ["code"])


class Record(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved = notes.STORE
        notes.STORE = Path(self._tmp.name) / "app.db"
        capabilities._CACHE["rows"] = None
        self.addCleanup(self.cleanup)

    def cleanup(self):
        notes.STORE = self._saved
        capabilities._CACHE["rows"] = None
        self._tmp.cleanup()

    def test_a_python_step_counts_the_packages_it_imported_and_the_datasets_it_opened(self):
        with mock.patch.object(capabilities, "_dataset_names", return_value={"hpo.pkl"}):
            capabilities.record_call("t1", "python", {"code": "import pandas as pd\nimport os\ndf = pd.read_pickle('hpo.pkl')"}, "ok", 1.5)
        self.assertEqual(capabilities.summary("package", names=["pandas"])["calls"], 1)
        self.assertIsNone(capabilities.summary("package", names=["os"]))  # the standard library is not a finding
        self.assertEqual(capabilities.summary("dataset", names=["hpo.pkl"])["calls"], 1)
        self.assertEqual(capabilities.summary("tool", names=["python"])["calls"], 1)

    def test_a_failure_lowers_the_success_rate_and_the_score(self):
        for i in range(8):
            capabilities.record_call(f"t{i}", "web_search", {}, "Traceback (most recent call last)" if i < 4 else "fine", 2.0)
        s = capabilities.summary("tool", names=["web_search"])
        self.assertEqual((s["calls"], s["failed"], s["success_rate"]), (8, 4, 0.5))
        self.assertTrue(s["enough"])
        self.assertLess(s["score"], 75)

    def test_a_group_is_counted_over_its_tools(self):
        capabilities.record_call("t1", "web_search", {}, "ok", 1.0)
        capabilities.record_call("t1", "read_webpage", {}, "ok", 1.0)
        self.assertEqual(capabilities.summary("tool", names=["web_search", "read_webpage", "search_literature"])["calls"], 2)

    def test_mounting_on_demand_is_counted(self):
        mounts.activate("p1")
        mounts.set_base("skill", "gwas", False)
        mounts.activate("p1")
        self.assertTrue(mounts.allow("skill", "gwas"))
        self.assertEqual(capabilities.summary("automount", names=["skill:gwas"])["calls"], 1)


class Organise(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved = notes.STORE
        notes.STORE = Path(self._tmp.name) / "app.db"
        self.addCleanup(lambda: (setattr(notes, "STORE", self._saved), self._tmp.cleanup()))

    def test_what_was_used_becomes_base_and_the_rest_an_extension(self):
        from fastapi import HTTPException

        from biomni_ui import server as srv

        rows = {"skills": [{"id": "used", "stats": {"calls": 5}}, {"id": "mine", "stats": None, "source": "mine"}, {"id": "idle", "stats": None, "source": "builtin"}]}
        with mock.patch.object(srv, "get_mounts", lambda project_id="": rows):
            srv.organise_mounts(srv.OrganiseIn(kind="skill"))
        view = mounts.View("p1")
        self.assertTrue(view.on("skill", "used"))
        self.assertTrue(view.on("skill", "mine"))  # the user's own skill stays
        self.assertFalse(view.on("skill", "idle"))  # an extension now: not mounted unless the project chooses it
        with mock.patch.object(srv, "get_mounts", lambda project_id="": {"skills": [{"id": "a", "stats": None}]}):
            with self.assertRaises(HTTPException):
                srv.organise_mounts(srv.OrganiseIn(kind="skill"))  # nothing was used: nothing to sort by
        with self.assertRaises(HTTPException):
            srv.organise_mounts(srv.OrganiseIn(kind="app"))


class Kernels(unittest.TestCase):
    def test_only_a_kernel_server_can_be_stopped_from_here(self):
        import os

        self.assertFalse(compute_status.stop(os.getpid()))  # this very process is not a kernel
        self.assertFalse(compute_status.stop(999999))

    def test_a_kernel_is_told_by_its_command(self):
        self.assertEqual(compute_status._is_kernel(["python.exe", "-X", "utf8", r"F:\x\pykernel_server.py"]), "python")
        self.assertEqual(compute_status._is_kernel(["Rscript.exe", "--vanilla", r"F:\x\rkernel_server.R"]), "r")
        self.assertIsNone(compute_status._is_kernel(["python.exe", "-m", "biomni_ui.server"]))

    def test_the_machine_has_a_load_and_memory(self):
        m = compute_status.machine()
        self.assertGreater(m["memory_total"], 0)
        self.assertGreaterEqual(m["cpu_percent"], 0)


if __name__ == "__main__":
    unittest.main()
