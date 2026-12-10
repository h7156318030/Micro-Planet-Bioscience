import tempfile
import unittest
from pathlib import Path

from biomni_ui.papers import library_templates as T


class LibraryTemplates(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "templates.json"

    def test_a_saved_template_is_listed_with_its_fields(self):
        made = T.create("  My   review ", "review", "Search [topic] in PubMed.", "a table", path=self.path)
        self.assertEqual(made["title"], "My review")
        self.assertEqual([t["id"] for t in T.list_templates(self.path)], [made["id"]])
        self.assertEqual(T.list_templates(self.path)[0]["prompt"], "Search [topic] in PubMed.")

    def test_a_template_needs_a_title_a_prompt_and_a_known_group(self):
        with self.assertRaises(ValueError):
            T.create("", "review", "x", path=self.path)
        with self.assertRaises(ValueError):
            T.create("t", "review", "   ", path=self.path)
        with self.assertRaises(ValueError):
            T.create("t", "mine", "x", path=self.path)  # the user's own is not a library group

    def test_long_text_is_cut_to_its_limit(self):
        made = T.create("x" * 300, "writing", "p" * 9000, path=self.path)
        self.assertEqual(len(made["title"]), T.MAX_TITLE)
        self.assertEqual(len(made["prompt"]), T.MAX_PROMPT)

    def test_update_replaces_the_fields_and_keeps_the_id(self):
        made = T.create("old", "review", "old prompt", path=self.path)
        changed = T.update(made["id"], "new", "design", "new prompt [x]", "y", path=self.path)
        self.assertEqual((changed["id"], changed["title"], changed["group"], changed["prompt"]), (made["id"], "new", "design", "new prompt [x]"))
        self.assertIsNone(T.update("missing", "t", "review", "p", path=self.path))

    def test_delete_removes_one_and_reports_a_missing_one(self):
        a = T.create("a", "review", "p", path=self.path)
        b = T.create("b", "review", "p", path=self.path)
        self.assertTrue(T.delete(a["id"], path=self.path))
        self.assertEqual([t["id"] for t in T.list_templates(self.path)], [b["id"]])
        self.assertFalse(T.delete(a["id"], path=self.path))

    def test_a_damaged_file_reads_as_no_templates(self):
        self.path.write_text("{not json", encoding="utf-8")
        self.assertEqual(T.list_templates(self.path), [])


if __name__ == "__main__":
    unittest.main()
