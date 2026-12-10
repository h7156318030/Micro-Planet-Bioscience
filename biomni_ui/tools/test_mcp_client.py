import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from biomni_ui.tools import mcp_client


class FakeMcp(BaseHTTPRequestHandler):
    """A minimal MCP server: initialize (with a session id), tools/list, tools/call. The tool call answers as an event stream."""

    seen_headers: list[dict] = []
    seen_paths: list[str] = []

    def log_message(self, *args):  # keep test output quiet
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        FakeMcp.seen_headers.append({k.lower(): v for k, v in self.headers.items()})
        FakeMcp.seen_paths.append(self.path)  # includes the query string, where a key may travel
        method = body.get("method")
        if method == "notifications/initialized":
            self.send_response(202)
            self.end_headers()
            return
        if method == "initialize":
            out = {"jsonrpc": "2.0", "id": body["id"], "result": {"protocolVersion": "2025-03-26", "capabilities": {}}}
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Mcp-Session-Id", "sess-1")
            self.end_headers()
            self.wfile.write(json.dumps(out).encode())
            return
        if method == "tools/list":
            out = {"jsonrpc": "2.0", "id": body["id"], "result": {"tools": [
                {"name": "patent_search", "description": "Search patents by keyword.", "annotations": {"readOnlyHint": True}, "inputSchema": {"type": "object", "required": ["query"]}}]}}
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(out).encode())
            return
        if method == "tools/call":
            args = body["params"]["arguments"]
            out = {"jsonrpc": "2.0", "id": body["id"], "result": {"content": [{"type": "text", "text": f"found 3 patents for {args['query']}"}]}}
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(f"event: message\ndata: {json.dumps(out)}\n\n".encode())
            return
        self.send_response(400)
        self.end_headers()


class McpClient(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved = mcp_client.STORE
        mcp_client._READ_ONLY.clear()  # the write gate remembers each tool; each test starts without a memory
        mcp_client.STORE = Path(self._tmp.name) / "mcp_servers.json"
        self.httpd = HTTPServer(("127.0.0.1", 0), FakeMcp)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/mcp"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        FakeMcp.seen_headers = []
        FakeMcp.seen_paths = []
        mcp_client._save([{"id": "fake", "name": "Fake patents", "url": self.url, "header": "Authorization", "key": "sk-test-1234567890",
                           "enabled": True, "note": ""}])

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        mcp_client.STORE = self._saved
        self._tmp.cleanup()

    def test_lists_and_calls_tools_with_session_and_key(self):
        tools = mcp_client.McpSession(mcp_client.enabled_servers()[0]).tools()
        self.assertEqual([t["name"] for t in tools], ["patent_search"])
        out = mcp_client.call_tool("fake", "patent_search", {"query": "tLNP"})
        self.assertEqual(out, "found 3 patents for tLNP")
        later = [h for h in FakeMcp.seen_headers if h.get("mcp-session-id") == "sess-1"]
        self.assertTrue(later, "the session id is sent back after initialize")
        self.assertTrue(any(h.get("authorization") == "Bearer sk-test-1234567890" for h in FakeMcp.seen_headers))

    def test_a_switched_off_server_is_refused(self):
        mcp_client.set_enabled("fake", False)
        self.assertIn("not switched on", mcp_client.call_tool("fake", "patent_search", {"query": "x"}))
        self.assertIn("not switched on", mcp_client.list_for_agent("fake"))

    def test_the_key_is_never_listed_in_full(self):
        listed = mcp_client.listing()[0]
        self.assertNotIn("sk-test-1234567890", json.dumps(listed))
        self.assertEqual(listed["key_hint"], "sk-…890")

    def test_only_https_addresses_can_be_added(self):
        with self.assertRaises(ValueError):
            mcp_client.add("x", "http://insecure.example/mcp", "k")

    def test_a_key_the_address_needs_travels_in_the_address_and_never_as_a_header(self):
        mcp_client._save([{"id": "fake", "name": "Fake patents", "url": self.url, "header": "Authorization", "key": "sk-test-1234567890",
                           "key_param": "apikey", "enabled": True, "note": ""}])
        tools = mcp_client.McpSession(mcp_client.enabled_servers()[0]).tools()
        self.assertEqual([t["name"] for t in tools], ["patent_search"])
        self.assertTrue(FakeMcp.seen_paths)
        self.assertTrue(all(p.endswith("/mcp?apikey=sk-test-1234567890") for p in FakeMcp.seen_paths), FakeMcp.seen_paths)
        self.assertFalse(any("authorization" in h for h in FakeMcp.seen_headers))
        self.assertEqual(mcp_client._load()[0]["url"], self.url)  # the stored address never gains the key

    def test_a_pasted_address_with_its_key_is_split_and_the_key_is_kept_apart(self):
        mcp_client.add("PatSnap", "https://connect.patsnap.com/33072f/mcp?apikey=sk-test-PASTED-99", "")
        entry = next(s for s in mcp_client._load() if s["name"] == "PatSnap")
        self.assertEqual(entry["url"], "https://connect.patsnap.com/33072f/mcp")
        self.assertEqual(entry["key"], "sk-test-PASTED-99")
        self.assertEqual(entry["key_param"], "apikey")
        self.assertNotIn("sk-test-PASTED-99", json.dumps(mcp_client.listing()))

    def test_a_pasted_key_that_differs_from_the_key_field_is_refused(self):
        with self.assertRaises(ValueError):
            mcp_client.add("X", "https://example.org/mcp?apikey=one", "two")

    def test_an_address_with_several_query_parameters_is_refused(self):
        with self.assertRaises(ValueError):
            mcp_client.add("X", "https://example.org/mcp?lang=en&apikey=one", "")

    def test_an_error_message_never_shows_the_key(self):
        import httpx
        from unittest import mock

        server = {"id": "x", "name": "X", "url": self.url, "header": "Authorization", "key": "sk-test-SECRET-5678", "key_param": "apikey"}

        def refused(_client, url, **_kwargs):
            raise httpx.ConnectError(f"could not reach {url}")

        with mock.patch.object(httpx.Client, "post", refused), self.assertRaises(RuntimeError) as ctx:
            mcp_client.McpSession(server).tools()
        self.assertIn("could not reach", str(ctx.exception))
        self.assertNotIn("sk-test-SECRET-5678", str(ctx.exception))
        self.assertIn("•••", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
