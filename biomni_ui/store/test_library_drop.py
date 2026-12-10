"""Files and folders dropped onto the library, and the order of its categories."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from biomni_ui import server as srv
from biomni_ui.store import libraries, notes, trash


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self._tmp.name)
        self._saved = (notes.STORE, trash.FILES, libraries.ROOT_FILE)
        notes.STORE = self.root / "db" / "app.db"
        trash.FILES = self.root / "trash"
        libraries.ROOT_FILE = self.root / "library_root.json"
        self._root = mock.patch.object(libraries, "default_root", return_value=self.root / "library")
        self._root.start()

    def tearDown(self):
        self._root.stop()
        notes.STORE, trash.FILES, libraries.ROOT_FILE = self._saved
        self._tmp.cleanup()


class Order(Base):
    def test_the_categories_can_be_put_in_another_order_and_keep_it(self):
        ids = [c["id"] for c in libraries.categories()]
        self.assertGreaterEqual(len(ids), 3)
        new = [ids[2], ids[0]]  # two named: they go first, the rest follow in their old order
        out = libraries.reorder_categories(new)
        self.assertEqual([c["id"] for c in out][:2], new)
        self.assertEqual([c["id"] for c in out][2:], [i for i in ids if i not in new])
        self.assertEqual([c["id"] for c in libraries.categories()], [c["id"] for c in out])
        self.assertEqual([c["id"] for c in libraries.reorder_categories(["nonsense"] + ids)], ids)  # an unknown id is ignored

    def test_a_category_can_be_renamed_and_deleted(self):
        made = libraries.add_category("Trials")
        libraries.rename_category(made["id"], "Trial documents")
        self.assertIn("Trial documents", [c["name"] for c in libraries.categories()])
        self.assertTrue(libraries.delete_category(made["id"]))
        self.assertNotIn(made["id"], [c["id"] for c in libraries.categories()])


class Upload(Base):
    def setUp(self):
        super().setUp()
        self.client = TestClient(srv.app)
        self.cat = libraries.categories()[0]["id"]

    def test_a_dropped_file_lands_in_the_category_and_is_searchable(self):
        r = self.client.post(f"/api/libraries/upload?category={self.cat}", files={"file": ("notes.txt", b"zebrafish crispr protocol", "text/plain")})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["rel"], "notes.txt")
        self.assertTrue(Path(r.json()["path"]).read_text(encoding="utf-8").startswith("zebrafish"))
        self.assertEqual(libraries.search("zebrafish")[0]["path"], "notes.txt")

    def test_a_dropped_folder_keeps_its_own_folders_and_cannot_leave_the_import_folder(self):
        ok = self.client.post(f"/api/libraries/upload?category={self.cat}&subdir=Study/Run1", files={"file": ("a.txt", b"alpha", "text/plain")})
        self.assertEqual(ok.json()["rel"], "Study/Run1/a.txt")
        sneaky = self.client.post(f"/api/libraries/upload?category={self.cat}&subdir=../../escape", files={"file": ("b.txt", b"beta", "text/plain")})
        rel = sneaky.json()["rel"]
        self.assertNotIn("..", rel)
        self.assertTrue(Path(sneaky.json()["path"]).resolve().is_relative_to(Path(ok.json()["path"]).resolve().parents[2]))

    def test_the_same_file_dropped_twice_is_kept_once(self):
        a = self.client.post(f"/api/libraries/upload?category={self.cat}", files={"file": ("same.txt", b"one", "text/plain")}).json()
        b = self.client.post(f"/api/libraries/upload?category={self.cat}", files={"file": ("same.txt", b"one", "text/plain")}).json()
        self.assertTrue(b["existing"])
        self.assertEqual(a["path"], b["path"])

    def test_an_unknown_category_says_so(self):
        r = self.client.post("/api/libraries/upload?category=nope", files={"file": ("a.txt", b"x", "text/plain")})
        self.assertEqual(r.status_code, 400)

    def test_the_order_endpoint(self):
        ids = [c["id"] for c in libraries.categories()]
        r = self.client.put("/api/library/categories-order", json={"ids": list(reversed(ids))})
        self.assertEqual([c["id"] for c in r.json()["categories"]], list(reversed(ids)))


class TopLevel(Base):
    def test_a_category_can_be_lifted_to_the_top_level_and_put_back(self):
        cid = libraries.add_category("Protocols")["id"]
        self.assertFalse(next(c for c in libraries.categories() if c["id"] == cid)["top"])
        self.assertTrue(libraries.set_category_top(cid, True))
        self.assertTrue(next(c for c in libraries.categories() if c["id"] == cid)["top"])
        self.assertTrue(libraries.set_category_top(cid, False))
        self.assertFalse(next(c for c in libraries.categories() if c["id"] == cid)["top"])
        self.assertFalse(libraries.set_category_top("no-such", True))

    def test_the_server_route_changes_it_and_refuses_an_unknown_category(self):
        client = TestClient(srv.app)
        cid = libraries.add_category("Methods")["id"]
        r = client.put(f"/api/library/categories/{cid}/top", json={"top": True})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(next(c for c in r.json()["categories"] if c["id"] == cid)["top"])
        self.assertEqual(client.put("/api/library/categories/nope/top", json={"top": True}).status_code, 404)


if __name__ == "__main__":
    unittest.main()
