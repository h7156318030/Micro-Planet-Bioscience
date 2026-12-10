import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.papers import collections as ui_collections
from biomni_ui.papers import library_templates
from biomni_ui.store import libraries, notes, sites, trash


class LibraryTrash(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self._tmp.name)
        self._saved = (notes.STORE, trash.FILES, libraries.ROOT_FILE)
        notes.STORE = self.root / "db" / "app.db"
        trash.FILES = self.root / "trash"
        libraries.ROOT_FILE = self.root / "library_root.json"
        self._root = mock.patch.object(libraries, "default_root", return_value=self.root / "library")
        self._root.start()
        self.folder = self.root / "papers"
        self.folder.mkdir()
        (self.folder / "a.txt").write_text("alpha text", encoding="utf-8")
        (self.folder / "sub").mkdir()
        (self.folder / "sub" / "b.txt").write_text("beta text", encoding="utf-8")

    def tearDown(self):
        self._root.stop()
        notes.STORE, trash.FILES, libraries.ROOT_FILE = self._saved
        self._tmp.cleanup()

    def test_a_deleted_file_is_moved_to_the_trash_and_comes_back_where_it_was(self):
        lib = libraries.add(str(self.folder), "Papers")
        out = libraries.delete_file(lib["id"], "sub/b.txt")
        self.assertFalse((self.folder / "sub" / "b.txt").exists())
        self.assertEqual(libraries.search("beta"), [])  # gone from the index
        items = trash.listing()
        self.assertEqual([i["kind"] for i in items], ["file"])
        self.assertEqual(items[0]["title"], "b.txt")
        trash.restore(out["trash_id"])
        self.assertEqual((self.folder / "sub" / "b.txt").read_text(encoding="utf-8"), "beta text")
        self.assertEqual(trash.listing(), [])
        self.assertEqual(libraries.search("beta")[0]["path"], "sub/b.txt")

    def test_a_file_cannot_be_deleted_from_outside_the_folder(self):
        lib = libraries.add(str(self.folder), "Papers")
        (self.root / "secret.txt").write_text("x", encoding="utf-8")
        with self.assertRaises(ValueError):
            libraries.delete_file(lib["id"], "../secret.txt")
        self.assertTrue((self.root / "secret.txt").exists())

    def test_deleting_for_good_removes_only_the_stored_copy(self):
        lib = libraries.add(str(self.folder), "Papers")
        out = libraries.delete_file(lib["id"], "a.txt")
        stored = Path(trash.get(out["trash_id"])["payload"]["stored"])
        self.assertTrue(stored.is_file())
        self.assertTrue(trash.purge(out["trash_id"]))
        self.assertFalse(stored.exists())
        self.assertTrue((self.folder / "sub" / "b.txt").exists())  # the rest of the folder is untouched

    def test_a_folder_taken_out_of_the_library_can_be_put_back_and_the_folder_is_never_deleted(self):
        lib = libraries.add(str(self.folder), "Papers")
        libraries.remove(lib["id"])
        tid = trash.put("folder", lib["name"], lib["path"], {"name": lib["name"], "path": lib["path"], "category": lib["category"]})
        self.assertTrue(self.folder.is_dir())
        trash.restore(tid)
        self.assertEqual([x["path"] for x in libraries.libraries()], [str(self.folder.resolve())])

    def test_a_folder_that_is_gone_cannot_be_restored_and_says_why(self):
        tid = trash.put("folder", "Gone", str(self.root / "nope"), {"name": "Gone", "path": str(self.root / "nope"), "category": "other"})
        with self.assertRaisesRegex(ValueError, "no longer on this computer"):
            trash.restore(tid)
        self.assertEqual(len(trash.listing()), 1)  # it stays in the trash

    def test_sites_templates_and_collections_come_back(self):
        site = sites.add("https://www.fda.gov/drugs", "FDA drugs", "regulator page", "reg,us", "regulator")
        sites.delete(site["id"])
        t1 = trash.put("site", "FDA drugs", site["url"], {k: site.get(k) for k in ("url", "title", "note", "tags", "kind")})
        trash.restore(t1)
        self.assertEqual(sites.listing()[0]["url"], site["url"])

        tpl = library_templates.create("Plan", "design", "Plan [x]", "a plan", path=self.root / "t.json")
        t2 = trash.put("template", tpl["title"], "", {k: tpl[k] for k in ("title", "group", "prompt", "yields")})
        with mock.patch.object(library_templates, "store_file", return_value=self.root / "t2.json"):
            trash.restore(t2)
            self.assertEqual([t["title"] for t in library_templates.list_templates()], ["Plan"])

        coll = ui_collections.create("Reading", path=self.root / "c.json")
        t3 = trash.put("collection", coll["name"], "0 papers", {"name": coll["name"], "rule": None, "paper_ids": []})
        with mock.patch.object(ui_collections, "FILE", self.root / "c2.json"):
            trash.restore(t3)
            self.assertEqual([c["name"] for c in ui_collections.list_collections(self.root / "c2.json")], ["Reading"])

    def test_empty_deletes_everything_for_good(self):
        lib = libraries.add(str(self.folder), "Papers")
        libraries.delete_file(lib["id"], "a.txt")
        trash.put("site", "x", "https://x.org", {"url": "https://x.org"})
        self.assertEqual(trash.empty(), 2)
        self.assertEqual(trash.listing(), [])


class Folders(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self._tmp.name)
        self._saved = (notes.STORE, libraries.ROOT_FILE)
        notes.STORE = self.root / "db" / "app.db"
        libraries.ROOT_FILE = self.root / "library_root.json"
        self._root = mock.patch.object(libraries, "default_root", return_value=self.root / "library")
        self._root.start()

    def tearDown(self):
        self._root.stop()
        notes.STORE, libraries.ROOT_FILE = self._saved
        self._tmp.cleanup()

    def test_a_plain_name_makes_a_new_folder_in_the_category_folder(self):
        made = libraries.add("My protocols", "", "templates", create=True)
        self.assertTrue(Path(made["path"]).is_dir())
        self.assertEqual(Path(made["path"]).parent, (self.root / "library" / "templates").resolve())
        self.assertEqual(made["category"], "templates")

    def test_a_full_path_that_does_not_exist_is_made_only_when_asked(self):
        target = self.root / "new" / "deep"
        with self.assertRaisesRegex(ValueError, "no folder at"):
            libraries.add(str(target), "", "other")
        made = libraries.add(str(target), "", "other", create=True)
        self.assertTrue(target.is_dir())
        self.assertEqual(made["name"], "deep")

    def test_the_errors_say_what_is_wrong(self):
        f = self.root / "file.txt"
        f.write_text("x", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "is a file"):
            libraries.add(str(f))
        with self.assertRaisesRegex(ValueError, "not a full path"):
            libraries.add("relative-name")
        with self.assertRaisesRegex(ValueError, "Give the full path"):
            libraries.add("  ")

    def test_the_same_folder_is_not_added_twice(self):
        folder = self.root / "x"
        folder.mkdir()
        libraries.add(str(folder))
        with self.assertRaisesRegex(ValueError, "already in the library"):
            libraries.add(str(folder), "again", "templates")

    def test_a_folder_can_be_renamed(self):
        folder = self.root / "x"
        folder.mkdir()
        lib = libraries.add(str(folder))
        self.assertTrue(libraries.rename(lib["id"], "  Lab   notes "))
        self.assertEqual(libraries.libraries()[0]["name"], "Lab notes")
        with self.assertRaises(ValueError):
            libraries.rename(lib["id"], "  ")
        self.assertTrue(folder.is_dir())

    def test_the_websites_and_templates_have_folders_the_person_can_change(self):
        info = libraries.paths()
        self.assertEqual({e["id"] for e in info["extras"]}, {"sites", "research_templates", "paper_pdfs"})
        self.assertTrue(info["extras"][0]["path"].endswith("sites"))
        chosen = self.root / "mine" / "tpl"
        libraries.set_extra_path("research_templates", str(chosen))
        self.assertTrue(chosen.is_dir())
        self.assertEqual(libraries.extra_path("research_templates"), chosen)
        libraries.set_root(str(self.root / "main"))  # the other settings survive a change of the main folder
        self.assertEqual(libraries.extra_path("research_templates"), chosen)
        libraries.set_extra_path("research_templates", "")
        self.assertEqual(libraries.extra_path("research_templates"), self.root / "main" / "research-templates")
        with self.assertRaises(ValueError):
            libraries.set_extra_path("research_templates", "relative/path")

    def test_templates_are_kept_in_their_folder_and_move_with_it(self):
        libraries.set_extra_path("research_templates", str(self.root / "a"))
        library_templates.create("One", "design", "Do [x]")
        self.assertTrue((self.root / "a" / "research-templates.json").is_file())
        libraries.set_extra_path("research_templates", str(self.root / "b"))
        self.assertEqual([t["title"] for t in library_templates.list_templates()], ["One"])

    def test_the_two_folders_are_made_and_the_templates_file_is_in_its_folder(self):
        libraries.ensure_extras()
        self.assertTrue(libraries.extra_path("sites").is_dir())
        self.assertTrue((libraries.extra_path("research_templates") / "research-templates.json").is_file())
        libraries.ensure_extras()  # again: nothing changes, nothing fails

    def test_a_copy_of_the_websites_is_written_to_their_folder(self):
        libraries.set_extra_path("sites", str(self.root / "sitecopy"))
        self.assertTrue(sites._db_is_scratch())  # a test's own database never writes the person's real copy
        with mock.patch.object(sites, "_db_is_scratch", return_value=False):
            sites.add("https://ema.europa.eu", "EMA", "the EU regulator")
        text = (self.root / "sitecopy" / "sites.json").read_text(encoding="utf-8")
        self.assertIn("ema.europa.eu", text)
        self.assertIn("EMA", (self.root / "sitecopy" / "sites.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
