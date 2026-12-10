"""MCP keys live in the encrypted store, not in the plain server file; a key found in the plain file is moved on the next read."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.tools import mcp_client as mc


class Keys(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved = mc.STORE
        mc.STORE = Path(self._tmp.name) / "mcp_servers.json"

    def tearDown(self):
        mc.STORE = self._saved
        self._tmp.cleanup()

    def test_a_saved_key_is_not_in_the_plain_file_but_is_read_back(self):
        mc._save([{"id": "srv", "name": "S", "url": "https://example.org/mcp", "key": "sk-live-SECRET-1234", "enabled": True}])
        plain = mc.STORE.read_text(encoding="utf-8")
        self.assertNotIn("sk-live-SECRET-1234", plain)
        self.assertEqual(mc._load()[0]["key"], "sk-live-SECRET-1234")
        self.assertNotIn(b"sk-live-SECRET-1234", (Path(self._tmp.name) / "mcp_keys.bin").read_bytes())

    def test_a_key_left_in_the_plain_file_is_moved_on_the_next_read(self):
        mc.STORE.write_text(json.dumps({"servers": [{"id": "old", "name": "Old", "url": "https://example.org/mcp", "key": "sk-old-PLAIN-9999",
                                                       "enabled": True}]}), encoding="utf-8")
        got = mc._load()
        self.assertEqual(got[0]["key"], "sk-old-PLAIN-9999")
        self.assertNotIn("sk-old-PLAIN-9999", mc.STORE.read_text(encoding="utf-8"))
        self.assertEqual(mc._load()[0]["key"], "sk-old-PLAIN-9999")  # still there after the move

    def test_removing_a_server_removes_its_key(self):
        mc._save([{"id": "srv", "name": "S", "url": "https://example.org/mcp", "key": "sk-x", "enabled": True}])
        self.assertTrue(mc.remove("srv"))
        self.assertEqual(mc._load(), [])
        self.assertNotIn(b"sk-x", (Path(self._tmp.name) / "mcp_keys.bin").read_bytes() if (Path(self._tmp.name) / "mcp_keys.bin").exists() else b"")

    def test_a_server_without_a_key_has_an_empty_key(self):
        mc._save([{"id": "srv", "name": "S", "url": "https://example.org/mcp", "enabled": False}])
        self.assertEqual(mc._load()[0]["key"], "")


if __name__ == "__main__":
    unittest.main()
