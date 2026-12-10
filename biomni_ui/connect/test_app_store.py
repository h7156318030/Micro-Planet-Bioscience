"""The connected-apps store: a valid catalog, each entry's state, and each connection type taking its own path."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.connect import app_store
from biomni_ui.tools import mcp_client, mcp_oauth

# The shipped catalogue has no app that needs the researcher's own developer app (those moved to the sources). The client-credential
# path is still tested, with this stand-in entry in a temporary catalogue.
SLACK_CLIENT_CATALOG = {"checked_on": "x", "note": "", "categories": [{"id": "comm", "title": "通讯", "kind": "app"}], "entries": [
    {"id": "slack", "name": "Slack", "category": "comm", "auth": "client", "url": "https://mcp.slack.com/mcp",
     "note": "Slack 不自动注册应用：需要先在 Slack 中创建应用，再把客户端 ID 与密钥填入。"}]}


def use_slack_catalog(test, folder):
    path = Path(folder) / "catalog.json"
    path.write_text(json.dumps(SLACK_CLIENT_CATALOG), encoding="utf-8")
    patch = mock.patch.object(app_store, "CATALOG", path)
    patch.start()
    test.addCleanup(patch.stop)


class Catalog(unittest.TestCase):
    def test_the_shipped_catalog_has_categories_and_checked_entries(self):
        c = app_store.catalog()
        self.assertEqual({x["id"] for x in c["categories"]}, {"efficiency", "dev", "comm", "files", "research", "bio", "china", "data"})
        self.assertEqual(c["checked_on"], "2026-11-16")
        for e in c["entries"]:
            self.assertTrue(e["url"].startswith("https://"), e["id"])
            self.assertIn(e["auth"], ("dcr", "client", "none", "key"), e["id"])
            self.assertTrue(e.get("checked") and e.get("source"), e["id"])

    def test_every_entry_says_what_it_does_and_whether_it_changes_or_sends(self):
        for e in app_store.catalog()["entries"]:
            self.assertTrue(e.get("capabilities"), e["id"])
            self.assertIsInstance(e.get("sends_outside"), bool, e["id"])
            self.assertIsInstance(e.get("changes_data"), bool, e["id"])

    def test_the_catalog_has_at_least_twenty_entries_each_probed_at_its_address(self):  # P3-3
        entries = app_store.catalog()["entries"]
        self.assertGreaterEqual(len(entries), 20)
        for e in entries:
            self.assertIn("probe", e["checked"], e["id"])

    def test_every_life_pack_names_existing_entries_and_has_a_skill(self):  # P3-5
        c = app_store.catalog()
        ids = {e["id"] for e in c["entries"]}
        self.assertEqual({p["id"] for p in c["packs"]}, {"notes", "files"})
        for p in c["packs"]:
            self.assertTrue(p["skill"] and p["members"], p["id"])
            self.assertTrue(set(p["members"]) <= ids, p["id"])

    def test_an_entry_with_a_plain_http_address_or_an_unknown_category_is_left_out(self):
        bad = {"checked_on": "x", "note": "", "categories": [{"id": "dev", "title": "开发者工具"}], "entries": [
            {"id": "good", "name": "Good", "category": "dev", "auth": "none", "url": "https://a.example.org/mcp"},
            {"id": "plain", "name": "Plain", "category": "dev", "auth": "none", "url": "http://a.example.org/mcp"},
            {"id": "nocat", "name": "No cat", "category": "music", "auth": "none", "url": "https://b.example.org/mcp"},
            {"id": "badauth", "name": "Bad", "category": "dev", "auth": "password", "url": "https://c.example.org/mcp"},
        ]}
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            path = Path(d) / "catalog.json"
            path.write_text(json.dumps(bad), encoding="utf-8")
            with mock.patch.object(app_store, "CATALOG", path):
                self.assertEqual([e["id"] for e in app_store.catalog()["entries"]], ["good"])


class States(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved_store = mcp_client.STORE
        mcp_client.STORE = Path(self._tmp.name) / "mcp_servers.json"
        self._patches = [mock.patch.object(mcp_oauth, "BASE", Path(self._tmp.name))]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in self._patches:
            p.stop()
        mcp_client.STORE = self._saved_store
        self._tmp.cleanup()

    def state_of(self, entry_id):
        return next(i["state"] for i in app_store.listing()["items"] if i["id"] == entry_id)

    def test_a_server_not_added_yet_is_not_added(self):
        self.assertEqual(self.state_of("notion"), "not_added")

    def test_a_client_server_without_its_client_needs_one(self):
        use_slack_catalog(self, self._tmp.name)
        mcp_client.add("Slack", "https://mcp.slack.com/mcp", "", "Authorization", "", preset_id="slack")
        self.assertEqual(self.state_of("slack"), "needs_client")

    def test_a_life_pack_skill_is_used_only_once_a_member_is_switched_on(self):
        self.assertEqual(app_store.skills_in_use(), [])
        mcp_client.add("Notion", "https://mcp.notion.com/mcp", "", "Authorization", "", preset_id="notion")
        self.assertEqual(app_store.skills_in_use(), [])  # added but off
        mcp_client.set_enabled("notion", True)
        used = app_store.skills_in_use()
        self.assertEqual([u["pack"] for u in used], ["notes"])
        self.assertIn("笔记", used[0]["skill"])

    def test_a_connected_one_click_server_shows_connected_once_switched_on(self):
        mcp_client.add("Notion", "https://mcp.notion.com/mcp", "", "Authorization", "", preset_id="notion")
        mcp_client.set_oauth("notion", True)
        mcp_oauth._put("notion", {"access_token": "t", "expires_at": 9e12, "client_id": "c"})
        mcp_client.set_enabled("notion", True)
        self.assertEqual(self.state_of("notion"), "connected")


class Connect(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved_store = mcp_client.STORE
        mcp_client.STORE = Path(self._tmp.name) / "mcp_servers.json"
        self._patches = [mock.patch.object(mcp_oauth, "BASE", Path(self._tmp.name))]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in self._patches:
            p.stop()
        mcp_client.STORE = self._saved_store
        self._tmp.cleanup()

    def test_a_no_sign_in_server_is_added_and_switched_on_when_it_answers(self):
        with mock.patch.object(mcp_client, "test_server", return_value={"ok": True, "tools": []}):
            got = app_store.connect("open-targets", "http://127.0.0.1:8765/cb")
        self.assertEqual(got["status"], "connected")
        self.assertTrue(next(s for s in mcp_client._load() if s["id"] == "open-targets")["enabled"])

    def test_a_one_click_server_returns_the_sign_in_address_it_found(self):
        with mock.patch("biomni_ui.tools.mcp_connect.connect", return_value="https://auth.example.org/authorize?x=1") as conn:
            got = app_store.connect("notion", "http://127.0.0.1:8765/cb")
        self.assertEqual(got, {"status": "sign_in", "url": "https://auth.example.org/authorize?x=1", "message": ""})
        conn.assert_called_once()
        self.assertTrue(next(s for s in mcp_client._load() if s["id"] == "notion")["oauth"])

    def test_a_client_server_without_a_client_says_what_to_set_up(self):
        use_slack_catalog(self, self._tmp.name)
        got = app_store.connect("slack", "http://127.0.0.1:8765/cb")
        self.assertEqual(got["status"], "needs_client")
        self.assertIn("Slack", got["message"])

    def test_a_client_server_with_its_client_set_gives_a_sign_in_address(self):
        use_slack_catalog(self, self._tmp.name)
        mcp_oauth.configure("slack", "https://slack.example.org/authorize", "https://slack.example.org/token", "client-1", "secret-1", "")
        got = app_store.connect("slack", "http://127.0.0.1:8765/cb")
        self.assertEqual(got["status"], "sign_in")
        self.assertIn("client_id=client-1", got["url"])

    def test_an_unknown_entry_is_a_key_error(self):
        with self.assertRaises(KeyError):
            app_store.connect("nothing-here", "http://127.0.0.1:8765/cb")


class Biomedical(unittest.TestCase):
    """The biomedical apps are the vendors' own servers, each probed at its address; the Chinese apps take a key."""

    def test_the_biomedical_apps_are_listed_under_their_own_category(self):
        ids = {e["id"]: e for e in app_store.catalog()["entries"] if e["category"] == "bio"}
        for expected in ("pubmed", "biorxiv", "clinical-trials", "chembl", "open-targets", "synapse"):
            self.assertIn(expected, ids)
        self.assertEqual(ids["pubmed"]["auth"], "none")
        self.assertEqual(ids["pubmed"]["url"], "https://pubmed.mcp.claude.com/mcp")

    def test_the_chinese_apps_that_take_a_key_say_where_it_goes(self):
        china = {e["id"]: e for e in app_store.catalog()["entries"] if e["category"] == "china"}
        self.assertEqual(set(china), {"amap", "zhipu-search", "dashscope-search", "patsnap"})
        self.assertEqual(china["patsnap"]["key_param"], "apikey")  # PatSnap's address takes the key as apikey
        for e in china.values():
            self.assertEqual(e["auth"], "key", e["id"])
            self.assertTrue(e.get("note"), e["id"])
        self.assertEqual(china["amap"]["key_param"], "key")  # Amap takes the key in its address
        self.assertNotIn("key_param", china["zhipu-search"])  # the others take it as a bearer token

    def test_no_key_is_stored_in_the_catalog(self):
        text = app_store.CATALOG.read_text(encoding="utf-8")
        self.assertNotRegex(text, r"(?i)(api[_-]?key|secret|token)\"\s*:\s*\"[A-Za-z0-9]{12,}")


class SourcesLibrary(unittest.TestCase):
    def test_every_source_is_an_https_link_with_a_status_when_it_is_official(self):
        sources = app_store.catalog()["sources"]
        self.assertGreaterEqual(len(sources), 15)
        for s in sources:
            self.assertTrue(s["url"].startswith("https://"), s["id"])
            self.assertIn(s["kind"], ("official", "community"), s["id"])
            if s["kind"] == "official":
                self.assertIn(s["status"], ("verified", "pending", "none"), s["id"])
            else:
                self.assertEqual(s["status"], "", s["id"])  # a community directory is checked by hand before anything is added from it
            self.assertTrue(s["what"] and s["checked"], s["id"])

    def test_a_source_with_a_plain_http_link_or_a_wrong_status_is_left_out(self):
        bad = {"checked_on": "x", "note": "", "categories": [], "entries": [], "sources": [
            {"id": "ok", "name": "OK", "url": "https://a.example.org", "kind": "official", "status": "verified", "what": "w", "checked": "c"},
            {"id": "plain", "name": "Plain", "url": "http://a.example.org", "kind": "official", "status": "verified", "what": "w", "checked": "c"},
            {"id": "wrong", "name": "Wrong", "url": "https://b.example.org", "kind": "official", "status": "maybe", "what": "w", "checked": "c"},
            {"id": "community-status", "name": "C", "url": "https://c.example.org", "kind": "community", "status": "verified", "what": "w",
             "checked": "c"},
        ]}
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            path = Path(d) / "catalog.json"
            path.write_text(json.dumps(bad), encoding="utf-8")
            with mock.patch.object(app_store, "CATALOG", path):
                self.assertEqual([s["id"] for s in app_store.catalog()["sources"]], ["ok"])

    def test_the_store_listing_carries_the_sources(self):
        listed = app_store.listing()["sources"]
        self.assertTrue(any(s["id"] == "glama" and s["kind"] == "community" for s in listed))
        self.assertTrue(any(s["id"] == "amap-docs" and s["status"] == "verified" for s in listed))


class KeyConnect(unittest.TestCase):
    """A key-based app: the key is kept in the encrypted store, not in the list of servers, and is taken out of any message."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved_store = mcp_client.STORE
        mcp_client.STORE = Path(self._tmp.name) / "mcp_servers.json"
        self._patches = [mock.patch.object(mcp_oauth, "BASE", Path(self._tmp.name))]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in self._patches:
            p.stop()
        mcp_client.STORE = self._saved_store
        self._tmp.cleanup()

    def state_of(self, entry_id):
        return next(i["state"] for i in app_store.listing()["items"] if i["id"] == entry_id)

    def test_without_a_key_the_app_asks_for_one_and_nothing_is_added(self):
        got = app_store.connect("amap", "http://127.0.0.1:8765/cb", "")
        self.assertEqual(got["status"], "needs_key")
        self.assertEqual(self.state_of("amap"), "not_added")
        self.assertFalse(any(s["id"] == "amap" for s in mcp_client._load()))

    def test_a_key_in_the_address_is_kept_apart_and_the_server_is_switched_on_when_it_answers(self):
        with mock.patch.object(mcp_client, "test_server", return_value={"ok": True, "tools": []}):
            got = app_store.connect("amap", "http://127.0.0.1:8765/cb", "amap-key-123")
        self.assertEqual(got["status"], "connected")
        entry = next(s for s in mcp_client._load() if s["id"] == "amap")
        self.assertEqual(entry["url"], "https://mcp.amap.com/mcp")  # the address the list shows has no key in it
        self.assertEqual(entry["key_param"], "key")
        self.assertEqual(mcp_client.address_for(entry), "https://mcp.amap.com/mcp?key=amap-key-123")  # only the call adds it
        self.assertEqual(self.state_of("amap"), "connected")

    def test_a_bearer_key_goes_in_the_header_and_its_server_answers_with_it(self):
        with mock.patch.object(mcp_client, "test_server", return_value={"ok": True, "tools": []}):
            got = app_store.connect("zhipu-search", "http://127.0.0.1:8765/cb", "zhipu-token-9")
        self.assertEqual(got["status"], "connected")
        entry = next(s for s in mcp_client._load() if s["id"] == "zhipu-search")
        self.assertEqual(entry["header"], "Authorization")
        self.assertEqual(entry.get("key", ""), "zhipu-token-9")  # the key is held by the store, and sent as Bearer by the client
        self.assertNotIn("zhipu-token-9", entry["url"])

    def test_a_key_the_server_refuses_switches_the_app_off_and_the_message_hides_the_key(self):
        with mock.patch.object(mcp_client, "test_server", side_effect=RuntimeError("refused: https://x/mcp?key=amap-key-123")):
            got = app_store.connect("amap", "http://127.0.0.1:8765/cb", "amap-key-123")
        self.assertEqual(got["status"], "failed")
        self.assertNotIn("amap-key-123", got["message"])
        self.assertFalse(next(s for s in mcp_client._load() if s["id"] == "amap")["enabled"])
        self.assertEqual(self.state_of("amap"), "needs_key")


if __name__ == "__main__":
    unittest.main()
