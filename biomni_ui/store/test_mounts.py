"""Mounts: base and optional resources, what a project mounts, and that the agent's lookups follow it."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.store import connectors, local_apps, mounts, notes


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)  # a database file another thread still holds is left for the system to remove
        self._saved = notes.STORE
        notes.STORE = Path(self._tmp.name) / "app.db"
        self.addCleanup(self.cleanup)

    def cleanup(self):
        mounts._active.set(None)
        notes.STORE = self._saved
        self._tmp.cleanup()


class Rules(Base):
    def test_defaults(self):
        view = mounts.View("p1")
        self.assertTrue(view.on("skill", "any"))  # skills, servers and connectors are base until the user says otherwise
        self.assertTrue(view.on("mcp", "any"))
        self.assertTrue(view.on("connector", "any"))
        self.assertFalse(view.on("app", "any"))  # an app is started only where it is mounted
        self.assertTrue(view.on("dataset", "any"))  # the datasets of the data lake too

    def test_a_dataset_can_be_unmounted_from_a_project_and_the_catalogue_follows(self):
        from biomni_ui.tools import agent_catalog

        mounts.set_mount("p1", "dataset", "gwas.parquet", False)
        mounts.activate("p1")
        block = agent_catalog.catalog_block({"gwas.parquet": "x", "hpo.pkl": "y"}, self._tmp.name)
        self.assertNotIn("gwas.parquet [", block)
        self.assertIn("hpo.pkl [", block)
        mounts.activate("p2")
        self.assertIn("gwas.parquet [", agent_catalog.catalog_block({"gwas.parquet": "x"}, self._tmp.name))

    def test_optional_resource_is_on_only_where_mounted(self):
        mounts.set_base("skill", "s1", False)
        self.assertFalse(mounts.View("p1").on("skill", "s1"))
        mounts.set_mount("p1", "skill", "s1", True)
        self.assertTrue(mounts.View("p1").on("skill", "s1"))
        self.assertFalse(mounts.View("p2").on("skill", "s1"))  # another project has not mounted it

    def test_base_resource_can_be_taken_off_one_project(self):
        mounts.set_mount("p1", "skill", "s1", False)
        self.assertFalse(mounts.View("p1").on("skill", "s1"))
        self.assertTrue(mounts.View("p2").on("skill", "s1"))

    def test_making_a_resource_optional_keeps_an_explicit_mount(self):
        mounts.set_mount("p1", "mcp", "m1", True)
        mounts.set_base("mcp", "m1", False)
        self.assertTrue(mounts.View("p1").on("mcp", "m1"))
        self.assertFalse(mounts.View("p2").on("mcp", "m1"))

    def test_unknown_kind_is_refused(self):
        with self.assertRaises(ValueError):
            mounts.set_base("nonsense", "x", True)

    def test_filter_lines_drops_unmounted_skills(self):
        mounts.set_mount("p1", "skill", "b", False)
        text = "Most relevant:\n- a: Alpha\n- b: Beta"
        self.assertEqual(mounts.View("p1").filter_lines("skill", text), "Most relevant:\n- a: Alpha")

    def test_no_active_rule_sees_everything(self):
        mounts.set_mount("p1", "skill", "b", False)
        self.assertTrue(mounts.active_on("skill", "b"))
        mounts.activate("p1")
        self.assertFalse(mounts.active_on("skill", "b"))


class Lookups(Base):
    class Store:
        def __init__(self, items):
            self.items = items

        def list(self, **_):
            return [dict(i) for i in self.items]

        def get(self, sid):
            return next(({**i, "body": "steps"} for i in self.items if i["id"] == sid), None)

    ITEMS = [{"id": "rnaseq", "title": "RNA-seq differential expression", "enabled": True, "description": "differential expression of rna-seq counts", "when_to_use": "rna-seq counts"},
             {"id": "gwas", "title": "GWAS summary statistics", "enabled": True, "description": "gwas summary statistics", "when_to_use": "gwas"}]

    def test_skill_search_and_load_follow_the_project(self):
        from biomni_ui.skills import skill_tools

        store = self.Store(self.ITEMS)
        mounts.set_base("skill", "gwas", False)
        mounts.activate("p1")
        with mock.patch.dict("os.environ", {"BIOMNI_AUTO_MOUNT": "0"}):  # strict: what is not mounted is out of reach
            self.assertNotIn("- gwas:", skill_tools.find(store, "gwas summary statistics"))
            self.assertEqual(skill_tools.load(store, "gwas"), "")
        mounts.set_mount("p1", "skill", "gwas", True)
        mounts.activate("p1")
        self.assertIn("- gwas:", skill_tools.find(store, "gwas summary statistics"))
        self.assertIn("steps", skill_tools.load(store, "gwas"))

    def test_an_unmounted_skill_is_listed_after_the_mounted_ones_and_mounted_when_loaded(self):
        from biomni_ui.skills import skill_tools

        store = self.Store(self.ITEMS)
        mounts.set_base("skill", "gwas", False)
        view = mounts.activate("p1")
        found = skill_tools.find(store, "gwas summary statistics")
        self.assertIn("Not mounted on this project", found)
        self.assertIn("- gwas:", found)
        self.assertFalse(mounts.active_on("skill", "gwas"))  # listing does not mount it
        self.assertIn("steps", skill_tools.load(store, "gwas"))  # loading does, for this task
        self.assertTrue(mounts.active_on("skill", "gwas"))
        self.assertIn("skill:gwas", view.auto)
        mounts.activate("p1")
        self.assertFalse(mounts.active_on("skill", "gwas"))  # the next task starts from the project's mounts again

    def test_an_extension_tool_group_is_optional_until_mounted(self):
        self.assertFalse(mounts.View("p1").on("tool", "tooluniverse"))
        self.assertTrue(mounts.View("p1").on("tool", "web"))
        mounts.set_mount("p1", "tool", "tooluniverse", True)
        self.assertTrue(mounts.View("p1").on("tool", "tooluniverse"))
        mounts.set_mount("p1", "tool", "web", False)
        self.assertFalse(mounts.View("p1").on("tool", "web"))

    def test_the_tools_offered_follow_the_mounted_groups(self):
        from biomni_ui.agent import tool_groups

        tools = [{"name": n} for n in ("bash", "web_search", "ask_papers", "tooluniverse_search", "browser_open", "delegate_task", "some_database_tool")]
        mounts.set_mount("p1", "tool", "paperqa", False)
        mounts.activate("p1")
        names = [t["name"] for t in tool_groups.keep_mounted(tools)]
        self.assertNotIn("ask_papers", names)  # Paper Q&A taken off
        self.assertNotIn("tooluniverse_search", names)  # the extension is not mounted by default
        self.assertIn("bash", names)
        self.assertIn("some_database_tool", names)  # a tool in no group is kept
        self.assertIn("is not mounted", tool_groups.refusal("ask_papers"))
        mounts.set_mount("p1", "tool", "code", False)  # the shell and Python cannot be taken off
        mounts.activate("p1")
        self.assertIn("bash", [t["name"] for t in tool_groups.keep_mounted(tools)])

    def test_mcp_servers_follow_the_project(self):
        from biomni_ui.tools import mcp_client

        servers = [{"id": "a", "enabled": True}, {"id": "b", "enabled": True}, {"id": "c", "enabled": False}]
        with mock.patch.object(mcp_client, "_load", return_value=servers):
            self.assertEqual([s["id"] for s in mcp_client.enabled_servers()], ["a", "b"])
            mounts.set_mount("p1", "mcp", "b", False)
            mounts.activate("p1")
            self.assertEqual([s["id"] for s in mcp_client.enabled_servers()], ["a"])

    def test_connector_follows_the_project(self):
        group = connectors.GROUPS[0]
        tool = group["tools"][0]
        with mock.patch.object(connectors, "_disabled", return_value=set()):
            self.assertTrue(connectors.enabled(tool))
            mounts.set_mount("p1", "connector", group["id"], False)
            mounts.activate("p1")
            with mock.patch.dict("os.environ", {"BIOMNI_AUTO_MOUNT": "0"}):
                self.assertFalse(connectors.enabled(tool))
                self.assertIn("not mounted on this project", connectors.off_message(tool))
            self.assertTrue(connectors.enabled(tool))  # on-demand: the agent asked for it, so it is mounted for this task


class Apps(Base):
    FOUND = [{"name": "Notepad", "path": "Microsoft.WindowsNotepad_8wekyb3d8bbwe!App", "kind": "shell"}]

    def setUp(self):
        super().setUp()
        with mock.patch.object(local_apps, "scan_system", return_value=self.FOUND):
            local_apps.refresh()
        self.app = local_apps.listing("p1")[0]

    def test_optional_by_default_and_mount_per_project(self):
        self.assertFalse(self.app["mounted"])
        local_apps.mount("p1", self.app["id"])
        self.assertTrue(local_apps.listing("p1")[0]["mounted"])
        self.assertFalse(local_apps.listing("p2")[0]["mounted"])

    def test_a_base_app_is_on_every_project_until_taken_off(self):
        mounts.set_base("app", self.app["id"], True)
        self.assertTrue(local_apps.listing("p2")[0]["mounted"])
        self.assertTrue(local_apps.listing("p2")[0]["base"])
        local_apps.mount("p2", self.app["id"], False)
        self.assertFalse(local_apps.listing("p2")[0]["mounted"])
        self.assertTrue(local_apps.listing("p1")[0]["mounted"])


if __name__ == "__main__":
    unittest.main()
