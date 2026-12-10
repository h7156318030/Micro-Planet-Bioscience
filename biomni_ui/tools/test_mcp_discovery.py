"""The connected apps can be found and used by the agent: their tools are searched by words, a server's tool list is kept for a while, and
the agent is told which apps are connected. A fake Notion stands in for the server, so nothing here needs the network."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.tools import mcp_client


NOTION_TOOLS = [
    {"name": "notion-search", "description": "Search pages and databases in the workspace.", "annotations": {"readOnlyHint": True},
     "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
    {"name": "notion-fetch", "description": "Read a page or database by its URL or id.", "annotations": {"readOnlyHint": True},
     "inputSchema": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}},
    {"name": "notion-create-pages", "description": "Create pages in Notion.", "annotations": {},
     "inputSchema": {"type": "object", "properties": {}, "required": []}},
]


class Discovery(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved_store = mcp_client.STORE
        mcp_client.STORE = Path(self._tmp.name) / "mcp_servers.json"
        mcp_client.STORE.write_text(json.dumps({"servers": [
            {"id": "notion", "name": "Notion", "url": "https://mcp.notion.com/mcp", "header": "Authorization", "key_param": "", "enabled": True,
             "note": "页面和数据库", "oauth": False}]}), encoding="utf-8")
        mcp_client._TOOLS.clear()
        self._reads = mock.patch.object(mcp_client.McpSession, "tools", return_value=NOTION_TOOLS)
        self.tools = self._reads.start()

    def tearDown(self):
        self._reads.stop()
        mcp_client.STORE = self._saved_store
        mcp_client._TOOLS.clear()
        self._tmp.cleanup()

    def test_a_search_finds_the_app_tools_best_match_first_and_says_which_change_data(self):
        got = mcp_client.search_tools("search pages", "")
        lines = got.splitlines()
        self.assertTrue(lines[0].startswith("[notion] notion-search"), lines[0])
        self.assertIn("(required: query)", lines[0])
        self.assertTrue(any(l.startswith("[notion] notion-create-pages") and "changes data" in l for l in lines))

    def test_a_search_with_no_match_says_so_and_names_no_tool(self):
        got = mcp_client.search_tools("spreadsheet budget", "")
        self.assertIn("No tool of the connected apps matches", got)

    def test_a_search_is_limited_to_one_app_and_an_unknown_app_is_said(self):
        self.assertIn("[notion]", mcp_client.search_tools("", "notion"))
        self.assertIn("No connected app gmail is switched on", mcp_client.search_tools("", "gmail"))

    def test_a_server_tool_list_is_read_once_and_kept_for_a_while(self):
        mcp_client.search_tools("pages", "")
        mcp_client.search_tools("fetch", "")
        mcp_client.list_for_agent("notion", "read")
        self.assertEqual(self.tools.call_count, 1)  # three answers from one read

    def test_the_listing_narrows_by_words_and_says_when_nothing_is_connected(self):
        got = mcp_client.list_for_agent("notion", "fetch")
        self.assertIn("notion-fetch", got)
        self.assertNotIn("notion-create-pages", got)
        self.assertIn("not switched on", mcp_client.list_for_agent("gmail"))

    def test_the_instructions_name_the_connected_app_and_its_tool_count_once_known(self):
        before = mcp_client.connected_block()
        self.assertIn("Notion (id: notion)", before)
        self.assertNotIn("tools", before.split("Notion")[1].splitlines()[0])  # not read yet: no count
        mcp_client.search_tools("pages", "")
        self.assertIn("3 tools", mcp_client.connected_block())

    def test_no_app_connected_means_no_instruction_about_apps(self):
        mcp_client.STORE.write_text(json.dumps({"servers": [{"id": "notion", "name": "Notion", "url": "https://mcp.notion.com/mcp",
                                                             "enabled": False}]}), encoding="utf-8")
        self.assertEqual(mcp_client.connected_block(), "")

    def test_the_agent_reaches_search_and_list_through_its_own_step(self):
        from biomni_ui.agent import native_agent

        found = native_agent._mcp_call("mcp_search", {"query": "search pages", "server": "notion"})
        self.assertTrue(found.startswith("[notion] notion-search"))
        listed = native_agent._mcp_call("mcp_list", {"server": "notion", "query": "fetch"})
        self.assertIn("notion-fetch", listed)
        self.assertIn("mcp_search", native_agent.MCP_NAMES)


if __name__ == "__main__":
    unittest.main()
