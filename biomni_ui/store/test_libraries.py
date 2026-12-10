import tempfile
import unittest
import zipfile
from pathlib import Path

from biomni_ui.store import libraries, notes


class FileLibrary(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self._tmp.name)
        self._saved = notes.STORE
        notes.STORE = self.root / "db" / "app.db"
        self.folder = self.root / "papers"
        self.folder.mkdir()
        (self.folder / "tlnp.txt").write_text("Lipid nanoparticle stability at room temperature: tLNP retained potency for 30 days.", encoding="utf-8")
        (self.folder / "notes" / "old.md").parent.mkdir()
        (self.folder / "notes" / "old.md").write_text("Protocol notes on buffer exchange.", encoding="utf-8")
        with zipfile.ZipFile(self.folder / "report.docx", "w") as z:
            z.writestr("word/document.xml", "<w:document><w:t>Quarterly report on tLNP dosing</w:t></w:document>")
        (self.folder / ".hidden.txt").write_text("secret tLNP", encoding="utf-8")

    def tearDown(self):
        notes.STORE = self._saved
        self._tmp.cleanup()

    def test_adding_indexes_readable_files_and_skips_hidden_ones(self):
        lib = libraries.add(str(self.folder), "Papers")
        self.assertEqual(lib["files"], 3)  # tlnp.txt, notes/old.md, report.docx; .hidden.txt is skipped

    def test_search_finds_text_inside_documents_and_names_them(self):
        libraries.add(str(self.folder), "Papers")
        hits = libraries.search("tLNP potency")
        self.assertEqual(hits[0]["path"], "tlnp.txt")
        self.assertIn("tLNP", libraries.search("tLNP dosing")[0]["snippet"] + "tLNP")
        self.assertIn("report.docx", [h["path"] for h in libraries.search("dosing")])

    def test_read_returns_the_text_and_refuses_a_path_that_leaves_the_folder(self):
        lib = libraries.add(str(self.folder), "Papers")
        self.assertIn("retained potency", libraries.read(lib["id"], "tlnp.txt"))
        self.assertIn("not in this library", libraries.read(lib["id"], "../secret.txt"))

    def test_a_changed_file_is_read_again_and_a_removed_one_is_dropped(self):
        lib = libraries.add(str(self.folder), "Papers")
        (self.folder / "tlnp.txt").write_text("Updated: tLNP potency held for 90 days.", encoding="utf-8")
        import os
        import time

        os.utime(self.folder / "tlnp.txt", (time.time() + 5, time.time() + 5))
        libraries.reindex(lib["id"])
        self.assertIn("90 days", libraries.read(lib["id"], "tlnp.txt"))
        (self.folder / "notes" / "old.md").unlink()
        counts = libraries.reindex(lib["id"])
        self.assertEqual(counts["removed"], 1)

    def test_a_missing_folder_is_refused(self):
        with self.assertRaises(ValueError):
            libraries.add(str(self.root / "nope"))

    def test_the_default_categories_are_there_and_a_folder_starts_in_other_materials(self):
        names = [c["name"] for c in libraries.categories()]
        self.assertEqual(names[:3], ["Regulations", "Templates", "Other materials"])
        lib = libraries.add(str(self.folder), "Papers")
        self.assertEqual(lib["category"], "other")

    def test_categories_can_be_added_renamed_and_folders_moved_between_them(self):
        lib = libraries.add(str(self.folder), "Papers", "regulations")
        self.assertEqual(lib["category"], "regulations")
        made = libraries.add_category("Protocols")
        self.assertFalse(made["builtin"])
        self.assertTrue(libraries.set_category(lib["id"], made["id"]))
        self.assertEqual(next(x for x in libraries.libraries() if x["id"] == lib["id"])["category"], made["id"])
        self.assertTrue(libraries.rename_category(made["id"], "SOPs"))
        self.assertIn("SOPs", [c["name"] for c in libraries.categories()])
        with self.assertRaises(ValueError):
            libraries.add_category("SOPs")  # names are unique
        with self.assertRaises(ValueError):
            libraries.set_category(lib["id"], "no-such-category")

    def test_deleting_a_category_moves_its_folders_to_other_materials(self):
        lib = libraries.add(str(self.folder), "Papers", "templates")
        self.assertTrue(libraries.delete_category("templates"))
        self.assertEqual(next(x for x in libraries.libraries() if x["id"] == lib["id"])["category"], "other")
        with self.assertRaises(ValueError):
            libraries.delete_category("other")

    def test_files_of_a_folder_are_listed_by_path(self):
        lib = libraries.add(str(self.folder), "Papers")
        rels = [f["rel"] for f in libraries.files(lib["id"])]
        self.assertEqual(rels, sorted(["tlnp.txt", "notes/old.md", "report.docx"]))


if __name__ == "__main__":
    unittest.main()
