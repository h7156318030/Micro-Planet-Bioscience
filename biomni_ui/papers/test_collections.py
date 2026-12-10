import tempfile
import unittest
from pathlib import Path

from biomni_ui.papers import collections as col


class Collections(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "collections.json"

    def test_a_new_collection_is_empty_and_listed(self):
        c = col.create("CAR-T reviews", path=self.path)
        self.assertEqual(c["count"], 0)
        self.assertEqual([x["name"] for x in col.list_collections(self.path)], ["CAR-T reviews"])

    def test_a_name_is_trimmed_and_needs_text(self):
        self.assertEqual(col.create("  Gene   sets  ", path=self.path)["name"], "Gene sets")
        with self.assertRaises(ValueError):
            col.create("   ", path=self.path)

    def test_papers_can_be_set_and_duplicates_are_dropped(self):
        c = col.create("A", path=self.path)
        out = col.update(c["id"], paper_ids=["p1", "p2", "p1"], path=self.path)
        self.assertEqual(out["paper_ids"], ["p1", "p2"])
        self.assertEqual(out["count"], 2)

    def test_a_paper_can_be_in_two_collections(self):
        a = col.create("A", path=self.path)
        b = col.create("B", path=self.path)
        col.update(a["id"], paper_ids=["p1"], path=self.path)
        col.update(b["id"], paper_ids=["p1"], path=self.path)
        self.assertEqual({c["name"]: c["count"] for c in col.list_collections(self.path)}, {"A": 1, "B": 1})

    def test_rename_keeps_the_papers(self):
        c = col.create("Old", path=self.path)
        col.update(c["id"], paper_ids=["p1"], path=self.path)
        out = col.update(c["id"], name="New", path=self.path)
        self.assertEqual((out["name"], out["paper_ids"]), ("New", ["p1"]))

    def test_deleting_a_collection_keeps_the_others(self):
        a = col.create("A", path=self.path)
        col.create("B", path=self.path)
        self.assertTrue(col.delete(a["id"], path=self.path))
        self.assertEqual([c["name"] for c in col.list_collections(self.path)], ["B"])
        self.assertFalse(col.delete("missing", path=self.path))

    def test_unknown_collection_gives_none(self):
        self.assertIsNone(col.update("missing", name="x", path=self.path))

    def test_papers_must_be_a_list(self):
        c = col.create("A", path=self.path)
        with self.assertRaises(ValueError):
            col.update(c["id"], paper_ids="p1", path=self.path)

    def test_a_damaged_file_reads_as_empty(self):
        self.path.write_text("not json", encoding="utf-8")
        self.assertEqual(col.list_collections(self.path), [])


if __name__ == "__main__":
    unittest.main()
