"""P9: one-click connection to a remote MCP server: the sign-in is found from the server's own answers, the app registers itself when the
server allows it, and the sign-in address names the server (RFC 8707). A fake vendor answers every step."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlparse

import httpx

from biomni_ui.tools import mcp_connect, mcp_oauth

MCP = "https://vendor.example.org/mcp"
REDIRECT = "http://127.0.0.1:8765/api/mcp/oauth/callback"


class FakeVendor:
    def __init__(self, registers: bool = True):
        self.registers = registers
        self.registered: list[dict] = []
        self.token_forms: list[dict] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == MCP and request.method == "POST":
            return httpx.Response(401, json={"error": "unauthorized"},
                                  headers={"WWW-Authenticate": 'Bearer realm="OAuth", resource_metadata="https://vendor.example.org/.well-known/oauth-protected-resource/mcp"'})
        if url == "https://vendor.example.org/.well-known/oauth-protected-resource/mcp":
            return httpx.Response(200, json={"resource": MCP, "authorization_servers": ["https://auth.vendor.example.org"]})
        if url == "https://auth.vendor.example.org/.well-known/oauth-authorization-server":
            meta = {"authorization_endpoint": "https://auth.vendor.example.org/authorize", "token_endpoint": "https://auth.vendor.example.org/token",
                    "code_challenge_methods_supported": ["S256"]}
            if self.registers:
                meta["registration_endpoint"] = "https://auth.vendor.example.org/register"
            return httpx.Response(200, json=meta)
        if url == "https://auth.vendor.example.org/register" and request.method == "POST":
            self.registered.append(json.loads(request.content))
            return httpx.Response(201, json={"client_id": "dyn-client-42", "redirect_uris": [REDIRECT]})
        if url == "https://auth.vendor.example.org/token" and request.method == "POST":
            form = {k: v[0] for k, v in parse_qs(request.content.decode("utf-8")).items()}
            self.token_forms.append(form)
            return httpx.Response(200, json={"access_token": "vendor-token", "refresh_token": "vendor-refresh", "expires_in": 3600})
        return httpx.Response(404, json={"error": "not here"})


class OneClick(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.vendor = FakeVendor()
        self._patches = [
            mock.patch.object(mcp_oauth, "BASE", Path(self._tmp.name)),
            mock.patch.object(mcp_oauth, "TRANSPORT", httpx.MockTransport(lambda r: self.vendor.handler(r))),
            mock.patch.object(mcp_oauth, "_pending", {}),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in self._patches:
            p.stop()
        self._tmp.cleanup()

    def test_the_addresses_come_from_the_servers_own_answers(self):
        found = mcp_connect.discover(MCP)
        self.assertEqual(found["auth_url"], "https://auth.vendor.example.org/authorize")
        self.assertEqual(found["token_url"], "https://auth.vendor.example.org/token")
        self.assertEqual(found["registration_url"], "https://auth.vendor.example.org/register")

    def test_the_app_registers_itself_and_the_sign_in_names_the_server(self):
        url = mcp_connect.connect("vendor", MCP, REDIRECT)
        q = parse_qs(urlparse(url).query)
        self.assertEqual(q["client_id"], ["dyn-client-42"])
        self.assertEqual(q["resource"], [MCP])
        self.assertEqual(q["code_challenge_method"], ["S256"])
        self.assertEqual(self.vendor.registered[0]["redirect_uris"], [REDIRECT])
        self.assertEqual(self.vendor.registered[0]["token_endpoint_auth_method"], "none")

    def test_the_callback_exchanges_the_code_with_the_same_server_name(self):
        url = mcp_connect.connect("vendor", MCP, REDIRECT)
        state = parse_qs(urlparse(url).query)["state"][0]
        mcp_oauth.finish(state, "auth-code")
        self.assertEqual(self.vendor.token_forms[-1]["resource"], MCP)
        self.assertEqual(self.vendor.token_forms[-1]["client_id"], "dyn-client-42")
        self.assertEqual(mcp_oauth.access_token("vendor"), "vendor-token")

    def test_a_server_that_does_not_register_apps_asks_for_a_hand_set_client(self):
        self.vendor.registers = False
        with self.assertRaises(RuntimeError) as cm:
            mcp_connect.connect("vendor", MCP, REDIRECT)
        self.assertIn("set up by hand", str(cm.exception))

    def test_an_address_that_is_not_https_is_refused_before_anything_is_sent(self):
        with self.assertRaises(ValueError):
            mcp_connect.discover("http://vendor.example.org/mcp")

    def test_a_server_that_does_not_ask_for_a_sign_in_is_reported(self):
        with mock.patch.object(mcp_oauth, "TRANSPORT", httpx.MockTransport(lambda r: httpx.Response(200, json={}))):
            with self.assertRaises(RuntimeError):
                mcp_connect.discover(MCP)


if __name__ == "__main__":
    unittest.main()
