"""P3-1: OAuth sign-in for MCP connections: the authorization code with PKCE, the callback, refresh, and what a request carries."""

from __future__ import annotations

import base64
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlparse

import httpx

from biomni_ui.tools import mcp_client, mcp_oauth

AUTH = "https://accounts.example.org/oauth/authorize"
TOKEN = "https://accounts.example.org/oauth/token"


class FakeOAuth:
    """A fake token address: it returns a token for a code, and a new token for a refresh."""

    def __init__(self):
        self.calls: list[dict[str, str]] = []
        self.fail = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        form = dict(parse_qs(request.content.decode("utf-8")))
        form = {k: v[0] for k, v in form.items()}
        self.calls.append(form)
        if self.fail:
            return httpx.Response(401, json={"error": "invalid_grant"})
        if form.get("grant_type") == "authorization_code":
            return httpx.Response(200, json={"access_token": "acc-1", "refresh_token": "ref-1", "expires_in": 3600})
        return httpx.Response(200, json={"access_token": "acc-2", "expires_in": 3600})


class OAuth(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.fake = FakeOAuth()
        self._patches = [
            mock.patch.object(mcp_oauth, "BASE", Path(self._tmp.name)),
            mock.patch.object(mcp_oauth, "TRANSPORT", httpx.MockTransport(self.fake.handler)),
            mock.patch.object(mcp_oauth, "_pending", {}),
        ]
        for p in self._patches:
            p.start()
        mcp_oauth.configure("gmail", AUTH, TOKEN, "client-abc", "client-secret-xyz", "scope.read")

    def tearDown(self):
        for p in self._patches:
            p.stop()
        self._tmp.cleanup()

    def sign_in(self, now: float = 1000.0) -> str:
        url = mcp_oauth.start("gmail", "http://127.0.0.1:8765/api/mcp/oauth/callback", now=now)
        state = parse_qs(urlparse(url).query)["state"][0]
        return mcp_oauth.finish(state, "code-123", now=now)

    def test_the_sign_in_address_carries_pkce_and_a_state_and_the_scope(self):
        url = mcp_oauth.start("gmail", "http://127.0.0.1:8765/api/mcp/oauth/callback", now=1000.0)
        q = parse_qs(urlparse(url).query)
        self.assertEqual(q["response_type"], ["code"])
        self.assertEqual(q["client_id"], ["client-abc"])
        self.assertEqual(q["code_challenge_method"], ["S256"])
        self.assertEqual(q["scope"], ["scope.read"])
        verifier = next(iter(mcp_oauth._pending.values()))["verifier"]
        expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
        self.assertEqual(q["code_challenge"], [expected])

    def test_the_callback_exchanges_the_code_and_stores_the_tokens(self):
        self.assertEqual(self.sign_in(), "gmail")
        sent = self.fake.calls[-1]
        self.assertEqual(sent["grant_type"], "authorization_code")
        self.assertEqual(sent["code"], "code-123")
        self.assertIn("code_verifier", sent)
        self.assertTrue(mcp_oauth.connected("gmail"))
        self.assertEqual(mcp_oauth.access_token("gmail", now=1001.0), "acc-1")

    def test_the_secret_and_the_tokens_are_not_in_the_plain_server_file(self):
        self.sign_in()
        raw = (Path(self._tmp.name) / "mcp_oauth.bin").read_bytes()
        self.assertNotIn(b"acc-1", raw)
        self.assertNotIn(b"client-secret-xyz", raw)

    def test_a_token_near_its_end_is_refreshed_first(self):
        self.sign_in(now=1000.0)
        self.assertEqual(mcp_oauth.access_token("gmail", now=1000.0 + 3600 - 30), "acc-2")
        self.assertEqual(self.fake.calls[-1]["grant_type"], "refresh_token")
        self.assertEqual(self.fake.calls[-1]["refresh_token"], "ref-1")

    def test_a_refused_refresh_gives_no_token_so_nothing_is_sent_with_an_expired_one(self):
        self.sign_in(now=1000.0)
        self.fake.fail = True
        self.assertIsNone(mcp_oauth.access_token("gmail", now=1000.0 + 3600))

    def test_an_unknown_or_old_sign_in_is_refused(self):
        with self.assertRaises(ValueError):
            mcp_oauth.finish("no-such-state", "code")
        url = mcp_oauth.start("gmail", "http://127.0.0.1:8765/api/mcp/oauth/callback", now=1000.0)
        state = parse_qs(urlparse(url).query)["state"][0]
        with self.assertRaises(ValueError):
            mcp_oauth.finish(state, "code", now=1000.0 + mcp_oauth.PENDING_TTL_S + 1)

    def test_a_sign_in_needs_an_https_address_and_a_client_id(self):
        with self.assertRaises(ValueError):
            mcp_oauth.configure("gmail", "http://insecure.example/auth", TOKEN, "c", "s")
        with self.assertRaises(ValueError):
            mcp_oauth.configure("gmail", AUTH, TOKEN, "  ", "s")
        with self.assertRaises(ValueError):
            mcp_oauth.start("nobody", "http://127.0.0.1:8765/cb")

    def test_disconnect_forgets_the_tokens_but_keeps_the_settings(self):
        self.sign_in()
        mcp_oauth.disconnect("gmail")
        self.assertFalse(mcp_oauth.connected("gmail"))
        self.assertTrue(mcp_oauth.configured("gmail"))

    def test_a_server_signed_in_with_oauth_sends_the_access_token(self):
        import time
        self.sign_in(now=time.time())  # the header check reads the real clock, so the token is fresh now
        session = mcp_client.McpSession({"id": "gmail", "url": "https://example.org/mcp", "oauth": True, "key": "", "header": "Authorization"})
        headers = session._headers()
        self.assertEqual(headers["Authorization"], "Bearer acc-1")


if __name__ == "__main__":
    unittest.main()


class OAuthStatus(unittest.TestCase):
    def test_the_status_shows_the_settings_and_never_the_secret(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, \
                mock.patch.object(mcp_oauth, "BASE", Path(d)):
            mcp_oauth.configure("gmail", AUTH, TOKEN, "client-abc", "client-secret-xyz", "scope.read")
            got = mcp_oauth.status("gmail")
        self.assertTrue(got["configured"])
        self.assertFalse(got["connected"])
        self.assertTrue(got["secret_set"])
        self.assertEqual(got["client_id"], "client-abc")
        self.assertNotIn("client-secret-xyz", json.dumps(got))
