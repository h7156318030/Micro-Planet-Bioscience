"""P3-2 (interim): an MCP tool that its server does not mark read-only is refused, so a write cannot run without the researcher's yes."""

from __future__ import annotations

import unittest
from unittest import mock

from biomni_ui.tools import mcp_client as mc

SERVER = {"id": "srv1", "name": "Srv", "url": "https://example.org/mcp", "header": "Authorization", "key": "", "enabled": True}
TOOLS = [
    {"name": "search", "annotations": {"readOnlyHint": True}},
    {"name": "send_mail", "annotations": {"readOnlyHint": False, "destructiveHint": True}},
    {"name": "unmarked", "annotations": {}},
]


class WriteGate(unittest.TestCase):
    def setUp(self):
        mc._READ_ONLY.clear()
        self._patches = [
            mock.patch.object(mc, "enabled_servers", return_value=[SERVER]),
            mock.patch.object(mc.McpSession, "tools", return_value=TOOLS),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in self._patches:
            p.stop()
        mc._READ_ONLY.clear()

    def test_a_read_only_tool_runs(self):
        with mock.patch.object(mc.McpSession, "call", return_value={"content": [{"type": "text", "text": "ok"}]}) as call:
            self.assertEqual(mc.call_tool("srv1", "search", {"q": "x"}), "ok")
        call.assert_called_once()

    def test_a_write_tool_is_refused_and_never_called(self):
        with mock.patch.object(mc.McpSession, "call") as call:
            out = mc.call_tool("srv1", "send_mail", {"to": "a@example.org"})
        self.assertEqual(out, mc.WRITE_REFUSED)
        call.assert_not_called()

    def test_a_tool_without_the_read_only_mark_is_refused(self):
        with mock.patch.object(mc.McpSession, "call") as call:
            self.assertEqual(mc.call_tool("srv1", "unmarked", {}), mc.WRITE_REFUSED)
        call.assert_not_called()

    def test_a_tool_the_server_does_not_list_is_refused(self):
        with mock.patch.object(mc.McpSession, "call") as call:
            self.assertEqual(mc.call_tool("srv1", "nonexistent", {}), mc.WRITE_REFUSED)
        call.assert_not_called()

    def test_the_tool_list_is_fetched_once_per_server_and_tool(self):
        with mock.patch.object(mc.McpSession, "call", return_value={"content": []}):
            mc.call_tool("srv1", "search", {})
            mc.call_tool("srv1", "search", {})
        self.assertEqual(mc.McpSession.tools.call_count, 1)


if __name__ == "__main__":
    unittest.main()
