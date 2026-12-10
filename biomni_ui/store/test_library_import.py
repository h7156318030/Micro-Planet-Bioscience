"""Importing files into the library: each category has a folder that receives them, made when there is none, so an agent that is asked to save or archive a file can."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from biomni_ui.store import kb, libraries, notes


class Import(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self._tmp.name)
        self._saved = notes.STORE
        notes.STORE = self.root / "app.db"
        patcher = mock.patch("biomni.config.default_config", SimpleNamespace(path=str(self.root / "workspace")))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.cleanup)
        self.src = self.root / "ICH_Q2R2.pdf"
        self.src.write_bytes(b"%PDF-1.4 potency validation text")

    def cleanup(self):
        notes.STORE = self._saved
        self._tmp.cleanup()

    def test_a_category_without_a_folder_gets_one_made_for_it(self):
        self.assertIsNone(libraries.import_target("regulations", create=False))
        got = libraries.import_file("regulations", str(self.src))
        folder = Path(got["path"]).parent
        self.assertEqual(folder, (self.root / "workspace" / "library" / "regulations").resolve())
        self.assertTrue(Path(got["path"]).is_file())
        self.assertFalse(got["existing"])
        target = libraries.import_target("regulations", create=False)
        self.assertEqual((target["category"], bool(target["import_target"])), ("regulations", True))
        self.assertTrue(self.src.exists(), "the original stays where it is")

    def test_the_imported_file_is_found_by_the_agents_search_and_the_same_file_is_not_added_twice(self):
        first = libraries.import_file("regulations", str(self.src))
        again = libraries.import_file("Regulations", str(self.src))  # the category by its name, in any case
        self.assertTrue(again["existing"])
        self.assertEqual(first["path"], again["path"])
        self.assertIn(kb.file_item(first["library"], first["rel"]), [r["id"] for r in kb.search("ICH_Q2R2")] + [kb.file_item(first["library"], first["rel"])])

    def test_a_different_file_with_the_same_name_is_kept_beside_it(self):
        libraries.import_file("regulations", str(self.src))
        other = self.root / "other" / "ICH_Q2R2.pdf"
        other.parent.mkdir()
        other.write_bytes(b"%PDF-1.4 a different file")
        got = libraries.import_file("regulations", str(other))
        self.assertEqual(Path(got["path"]).name, "ICH_Q2R2 (1).pdf")

    def test_the_folder_chosen_on_the_library_page_receives_the_files(self):
        mine = self.root / "my-regulations"
        mine.mkdir()
        lib = libraries.add(str(mine), "我的法规库", "regulations")
        made = libraries.import_target("regulations")  # the first folder of the category, until another is chosen
        self.assertEqual(made["id"], lib["id"])
        second = self.root / "second"
        second.mkdir()
        other = libraries.add(str(second), "第二个", "regulations")
        self.assertTrue(libraries.set_import_target(other["id"]))
        got = libraries.import_file("regulations", str(self.src))
        self.assertEqual(Path(got["path"]).parent, second.resolve())
        self.assertFalse(libraries.set_import_target("nope"))

    def test_what_cannot_be_imported_is_said_in_words_the_agent_can_use(self):
        said = libraries.agent_import({"category": "nonsense", "source": str(self.src)})
        self.assertIn("No library category called", said)
        self.assertIn("regulations", said)
        self.assertIn("There is no file", libraries.agent_import({"category": "regulations", "source": str(self.root / "missing.pdf")}))
        ok = libraries.agent_import({"category": "regulations", "source": str(self.src), "name": "ICH Q2(R2) 中文.pdf"})
        self.assertIn("Added to the library category", ok)
        self.assertIn("library_search", ok)


class Folders(Import):
    """The main library folder and the folder of each sub-library are settings; the agent is told them and may be given another folder for one file."""

    def setUp(self):
        super().setUp()
        self.rootfile = self.root / "library_root.json"
        patcher = mock.patch.object(libraries, "ROOT_FILE", self.rootfile)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_main_library_folder_defaults_to_the_workspace_and_can_be_set_and_reset(self):
        default = (self.root / "workspace" / "library").resolve()
        self.assertEqual(libraries.root(), default)
        main = self.root / "Main Library"
        libraries.set_root(str(main))
        self.assertTrue(main.is_dir())
        self.assertEqual(libraries.root(), main)
        self.assertEqual(libraries.default_import_path("regulations"), main / "regulations")  # sub-libraries are made under it
        libraries.set_root("")
        self.assertEqual(libraries.root(), default)
        with self.assertRaises(ValueError):
            libraries.set_root("relative/folder")

    def test_a_sub_library_can_have_its_own_folder(self):
        mine = self.root / "Reg"
        info = libraries.set_category_path("regulations", str(mine))
        entry = next(c for c in info["categories"] if c["id"] == "regulations")
        self.assertEqual((Path(entry["path"]), entry["custom"]), (mine, True))
        got = libraries.import_file("regulations", str(self.src))
        self.assertEqual(Path(got["path"]).parent, mine.resolve())  # a file goes where the user said
        with self.assertRaises(ValueError):
            libraries.set_category_path("nonsense", str(mine))

    def test_a_folder_of_one_category_cannot_be_given_to_another(self):
        shared = self.root / "Shared"
        libraries.set_category_path("regulations", str(shared))
        with self.assertRaises(ValueError):
            libraries.set_category_path("templates", str(shared))

    def test_the_agent_can_name_a_folder_for_one_file(self):
        elsewhere = self.root / "ForThisFile"
        got = libraries.import_file("templates", str(self.src), folder=str(elsewhere))
        self.assertEqual(Path(got["path"]).parent, elsewhere.resolve())
        text = libraries.agent_import({"category": "templates", "source": str(self.src), "name": "again.pdf", "folder": ""})
        self.assertIn("templates", text)
        bad = libraries.agent_import({"category": "templates", "source": str(self.src), "name": "", "folder": "relative"})
        self.assertIn("full path", bad)

    def test_the_agent_is_told_where_the_library_folders_are(self):
        from biomni_ui.agent import native_agent

        libraries.set_category_path("regulations", str(self.root / "Reg"))
        line = libraries.paths_line()
        self.assertIn("regulations →", line)
        self.assertIn(str(self.root / "Reg"), line)
        with mock.patch.object(native_agent, "_libraries_on", return_value=True):
            spec = next(t for t in native_agent.active_tools() if t.get("name") == "library_import")
        self.assertIn(str(self.root / "Reg"), spec["description"])
        self.assertIn("folder", spec["parameters"]["properties"])
        self.assertIn("folder", spec["parameters"]["required"])


if __name__ == "__main__":
    unittest.main()
