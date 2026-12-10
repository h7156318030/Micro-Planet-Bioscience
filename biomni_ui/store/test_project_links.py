"""The second level of the library: what a project uses of the master library (folders and websites). Nothing is copied; a link is a pointer."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from biomni_ui import server as srv
from biomni_ui.store import notes, project_links


class Links(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved = notes.STORE
        notes.STORE = Path(self._tmp.name) / "app.db"
        self.addCleanup(self.cleanup)

    def cleanup(self):
        notes.STORE = self._saved
        self._tmp.cleanup()

    def test_a_project_uses_the_folders_and_sites_linked_to_it_and_no_others(self):
        project_links.set_link("library", "lib1", "p1", True)
        project_links.set_link("site", "s1", "p1", True)
        project_links.set_link("library", "lib1", "p2", True)  # the same folder, used by two projects
        self.assertEqual(project_links.of_project("p1"), {"library": ["lib1"], "site": ["s1"]})
        self.assertEqual(project_links.of_project("p2"), {"library": ["lib1"], "site": []})
        self.assertEqual(project_links.projects_of("library"), {"lib1": ["p1", "p2"]})

    def test_linking_twice_is_one_link_and_unlinking_removes_only_that_one(self):
        project_links.set_link("site", "s1", "p1", True)
        project_links.set_link("site", "s1", "p1", True)
        self.assertEqual(project_links.of_project("p1")["site"], ["s1"])
        project_links.set_link("site", "s1", "p2", True)
        project_links.set_link("site", "s1", "p1", False)
        self.assertEqual(project_links.of_project("p1")["site"], [])
        self.assertEqual(project_links.of_project("p2")["site"], ["s1"])

    def test_an_item_that_is_deleted_or_a_project_that_is_deleted_takes_its_links_along(self):
        project_links.set_link("library", "lib1", "p1", True)
        project_links.set_link("library", "lib1", "p2", True)
        project_links.set_link("library", "lib2", "p1", True)
        project_links.forget("library", "lib1")
        self.assertEqual(project_links.of_project("p1")["library"], ["lib2"])
        self.assertEqual(project_links.of_project("p2")["library"], [])
        project_links.forget_project("p1")
        self.assertEqual(project_links.of_project("p1")["library"], [])

    def test_only_folders_and_websites_can_be_linked(self):
        for kind, ref, project in (("paper", "x", "p1"), ("site", "", "p1"), ("site", "s", "")):
            with self.assertRaises(ValueError):
                project_links.set_link(kind, ref, project, True)


class Api(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved = notes.STORE
        notes.STORE = Path(self._tmp.name) / "app.db"
        self.addCleanup(self.cleanup)
        self.client = TestClient(srv.app)

    def cleanup(self):
        notes.STORE = self._saved
        self._tmp.cleanup()

    def test_the_page_links_reads_and_unlinks(self):
        r = self.client.put("/api/project-links", json={"kind": "library", "ref": "lib1", "project": "p1", "on": True})
        self.assertEqual((r.status_code, r.json()), (200, {"library": ["lib1"], "site": []}))
        self.assertEqual(self.client.get("/api/project-links", params={"project": "p1"}).json()["library"], ["lib1"])
        self.client.put("/api/project-links", json={"kind": "library", "ref": "lib1", "project": "p1", "on": False})
        self.assertEqual(self.client.get("/api/project-links", params={"project": "p1"}).json()["library"], [])
        self.assertEqual(self.client.put("/api/project-links", json={"kind": "paper", "ref": "x", "project": "p1"}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
