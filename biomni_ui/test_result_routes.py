"""The routes behind the result viewers and the manuscript editor (server.py): the 2D molecule pages and saving an edited .md or .txt.
The conversation and its folder are temporary here, so no real conversation is read or written."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from biomni_ui.store import files, versions
from biomni_ui import server as srv


class ResultRoutes(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.folder = Path(self._tmp.name) / "conv"
        self.folder.mkdir()
        self.cid = "abc123def456"
        patches = [
            mock.patch.object(srv.store, "get_conversation", return_value={"id": self.cid, "tasks": []}),
            mock.patch.object(srv.workdir, "conversation_dir", return_value=self.folder),
            # the file routes accept a path inside a root; here the temporary folder is the only root
            mock.patch.object(files, "resolve", side_effect=self._resolve),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.client = TestClient(srv.app)

    def _resolve(self, candidate, roots):
        p = Path(candidate)
        if not p.is_absolute():
            p = self.folder / p
        try:
            real = p.resolve(strict=True)
        except OSError:
            return None
        if real.is_file() and real.suffix.lower() in files.ALLOWED_EXT and real.is_relative_to(self.folder.resolve()):
            return real
        return None

    def test_a_smiles_page_returns_drawings_and_where_the_next_block_starts(self):
        smi = self.folder / "mols.smi"
        smi.write_text("CCO ethanol\nc1ccccc1 benzene\nnot-a-smiles broken\n", encoding="utf-8")
        r = self.client.get("/api/files/chem", params={"p": str(smi), "offset": 0, "limit": 2})
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["total"], 3)
        self.assertEqual([i["name"] for i in body["items"]], ["ethanol", "benzene"])
        self.assertIn("<svg", body["items"][0]["svg"])
        self.assertEqual(body["next"], 2)
        last = self.client.get("/api/files/chem", params={"p": str(smi), "offset": 2, "limit": 2}).json()
        self.assertIsNone(last["next"])
        self.assertIsNotNone(last["items"][0]["error"])

    def test_the_molecule_page_is_only_for_smiles_files(self):
        txt = self.folder / "notes.txt"
        txt.write_text("CCO\n", encoding="utf-8")
        r = self.client.get("/api/files/chem", params={"p": str(txt)})
        self.assertEqual(r.status_code, 404)

    def test_an_edited_manuscript_is_saved_and_the_text_it_had_is_kept_as_a_version(self):
        md = self.folder / "draft.md"
        md.write_text("# Draft\nOld sentence.\n", encoding="utf-8")
        versions.record(self.folder, md.resolve(), None, "first")
        r = self.client.put(f"/api/conversations/{self.cid}/file-text", json={"path": str(md), "text": "# Draft\nNew sentence.\n"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(md.read_text(encoding="utf-8"), "# Draft\nNew sentence.\n")
        history = versions.versions_of(self.folder, "draft.md")  # newest first: the edit, then the text it replaced
        self.assertEqual(len(history), 2)
        old = versions.blob_path(self.folder, history[-1]["sha256"])
        self.assertEqual(old.read_text(encoding="utf-8"), "# Draft\nOld sentence.\n")
        new = versions.blob_path(self.folder, history[0]["sha256"])
        self.assertEqual(new.read_text(encoding="utf-8"), "# Draft\nNew sentence.\n")

    def test_only_manuscript_text_can_be_saved_and_only_inside_the_session(self):
        py = self.folder / "run.py"
        py.write_text("print(1)\n", encoding="utf-8")
        r = self.client.put(f"/api/conversations/{self.cid}/file-text", json={"path": str(py), "text": "import os\n"})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(py.read_text(encoding="utf-8"), "print(1)\n")
        outside = Path(self._tmp.name) / "elsewhere.md"
        outside.write_text("x", encoding="utf-8")
        r = self.client.put(f"/api/conversations/{self.cid}/file-text", json={"path": str(outside), "text": "y"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(outside.read_text(encoding="utf-8"), "x")


if __name__ == "__main__":
    unittest.main()
