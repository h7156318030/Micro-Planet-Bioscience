"""Uploads belong to one conversation: its drive lists them, another conversation's drive does not, and the agent's prompt names only its own."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fastapi.testclient import TestClient

from biomni_ui.store import files
from biomni_ui import server as srv
from biomni_ui.agent.runner import _conversation_uploads, workspace_line


class UploadsAreScoped(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        cfg = SimpleNamespace(path=self.tmp.name)
        patcher = mock.patch.object(srv, "_config", lambda: cfg)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = TestClient(srv.app)

    def upload(self, scope, name="table.csv", body=b"a,b\n1,2\n"):
        r = self.client.post("/api/uploads", params={"scope": scope}, files={"file": (name, body, "text/csv")})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_each_conversation_sees_only_its_own_files(self):
        self.upload("conv-a", "table.csv")
        self.upload("conv-b", "table.csv")  # the same name in another conversation does not clash
        a = self.client.get("/api/uploads", params={"scope": "conv-a"}).json()
        b = self.client.get("/api/uploads", params={"scope": "conv-b"}).json()
        self.assertEqual([x["rel"] for x in a], ["conv-a/table.csv"])
        self.assertEqual([x["rel"] for x in b], ["conv-b/table.csv"])
        self.assertEqual(len(self.client.get("/api/uploads").json()), 2)  # the Settings view still sees everything

    def test_delete_removes_only_that_conversations_copy(self):
        self.upload("conv-a")
        self.upload("conv-b")
        self.assertEqual(self.client.delete("/api/uploads/table.csv", params={"scope": "conv-a"}).status_code, 200)
        self.assertEqual(self.client.get("/api/uploads", params={"scope": "conv-a"}).json(), [])
        self.assertEqual(len(self.client.get("/api/uploads", params={"scope": "conv-b"}).json()), 1)

    def test_a_bad_scope_is_refused(self):
        r = self.client.get("/api/uploads", params={"scope": "../etc"})
        self.assertEqual(r.status_code, 400)

    def test_draft_files_move_into_the_new_conversation(self):
        self.upload("draft-x", "notes.txt", b"hello")
        self.upload("draft-x", "table.csv")
        moved = srv._adopt_draft("draft-x", "conv-new")
        self.assertIsInstance(moved, dict)
        self.assertTrue(all("conv-new" in v for v in moved.values()))
        self.assertEqual(sorted(x["name"] for x in self.client.get("/api/uploads", params={"scope": "conv-new"}).json()), ["notes.txt", "table.csv"])
        self.assertEqual(self.client.get("/api/uploads", params={"scope": "draft-x"}).json(), [])

    def test_the_agent_prompt_lists_only_this_conversation_folder(self):
        self.upload("conv-a", "mine.csv")
        self.upload("conv-b", "other.csv")
        with mock.patch("biomni.config.default_config", SimpleNamespace(path=srv._config().path)):
            line = workspace_line(None, _conversation_uploads("conv-a"))
        self.assertIn("mine.csv", line)
        self.assertNotIn("other.csv", line)


if __name__ == "__main__":
    unittest.main()
