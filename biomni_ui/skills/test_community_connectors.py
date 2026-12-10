import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.skills import community_connectors as cc
from biomni_ui.tools import mcp_client


class Community(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        root = Path(self._tmp.name)
        self._patches = [mock.patch.object(mcp_client, "STORE", root / "mcp_servers.json")]
        self._patches.append(mock.patch.object(cc, "CATALOG", root / "community_connectors.json"))
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in self._patches:
            p.stop()
        self._tmp.cleanup()

    def write(self, entries):
        cc.CATALOG.write_text(json.dumps({"checked_on": "2026-11-12", "note": "n", "entries": entries}), encoding="utf-8")

    def entry(self, **kw):
        base = {"id": "vendor-one", "name": "Vendor one", "vendor": "V", "url": "https://example.org/mcp", "header": "Authorization",
                "description": "A remote connector.", "source": "https://example.org/docs"}
        return {**base, **kw}

    def test_only_https_addresses_with_a_plain_id_and_a_name_are_listed(self):
        self.write([self.entry(), self.entry(id="plain-http", url="http://example.org/mcp"), self.entry(id="Bad ID"),
                    self.entry(id="no-name", name="")])
        self.assertEqual([e["id"] for e in cc.listing()["entries"]], ["vendor-one"])

    def test_adding_stores_only_the_address_switched_off_and_without_a_key(self):
        self.write([self.entry()])
        self.assertEqual(cc.add("vendor-one"), {"id": "vendor-one", "added": True})
        saved = mcp_client._load()
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["url"], "https://example.org/mcp")
        self.assertEqual(saved[0]["key"], "")
        self.assertFalse(saved[0]["enabled"])
        self.assertTrue(cc.listing()["entries"][0]["added"])

    def test_adding_twice_is_refused(self):
        self.write([self.entry()])
        cc.add("vendor-one")
        with self.assertRaises(ValueError):
            cc.add("vendor-one")

    def test_one_click_switches_on_a_server_that_answers_without_a_key(self):
        self.write([self.entry()])
        with mock.patch.object(mcp_client.McpSession, "status_code", return_value=200), \
                mock.patch.object(mcp_client.McpSession, "tools", return_value=[{"name": "search"}]):
            cc.add("vendor-one")
            got = cc.connect("vendor-one")
        self.assertEqual(got, {"id": "vendor-one", "connected": True, "needs_key": False, "error": "", "tools": 1})
        self.assertTrue(mcp_client._load()[0]["enabled"])

    def test_a_server_that_asks_for_a_key_stays_off_and_says_so(self):
        self.write([self.entry()])
        with mock.patch.object(mcp_client.McpSession, "status_code", return_value=401):
            cc.add("vendor-one")
            got = cc.connect("vendor-one")
        self.assertTrue(got["needs_key"])
        self.assertFalse(got["connected"])
        self.assertFalse(mcp_client._load()[0]["enabled"])

    def test_a_key_given_once_is_saved_and_the_server_is_then_switched_on(self):
        self.write([self.entry()])
        with mock.patch.object(mcp_client.McpSession, "status_code", return_value=401):
            cc.add("vendor-one")
        with mock.patch.object(mcp_client.McpSession, "status_code", return_value=200), \
                mock.patch.object(mcp_client.McpSession, "tools", return_value=[]):
            got = cc.connect("vendor-one", "  KEY-123  ")
        self.assertTrue(got["connected"])
        saved = mcp_client._load()[0]
        self.assertEqual(saved["key"], "KEY-123")
        self.assertTrue(saved["enabled"])

    def test_an_error_answer_keeps_the_server_off_and_reports_the_status(self):
        self.write([self.entry()])
        with mock.patch.object(mcp_client.McpSession, "status_code", return_value=500):
            cc.add("vendor-one")
            got = cc.connect("vendor-one")
        self.assertEqual(got["error"], "HTTP 500")
        self.assertFalse(got["connected"])
        self.assertFalse(mcp_client._load()[0]["enabled"])

    def test_connecting_needs_an_added_connector_and_a_known_entry(self):
        self.write([self.entry()])
        with self.assertRaises(ValueError):
            cc.connect("vendor-one")
        with self.assertRaises(KeyError):
            cc.connect("nope")

    def test_the_listing_shows_whether_each_is_switched_on_and_has_a_key(self):
        self.write([self.entry()])
        with mock.patch.object(mcp_client.McpSession, "status_code", return_value=401):
            cc.add("vendor-one")
            cc.connect("vendor-one")
        row = cc.listing()["entries"][0]
        self.assertTrue(row["added"])
        self.assertFalse(row["enabled"])
        self.assertFalse(row["key_set"])

    def test_an_unknown_entry_is_a_key_error(self):
        self.write([self.entry()])
        with self.assertRaises(KeyError):
            cc.add("nope")

    def test_a_community_entry_cannot_take_the_name_of_an_app_plugin(self):
        self.write([self.entry(id="gnomad")])
        with self.assertRaises(ValueError):
            cc.add("gnomad")
        self.assertEqual(mcp_client._load(), [])

    def test_the_shipped_catalog_lists_only_verified_https_entries(self):
        real = Path(cc.__file__).resolve().parent / "community_connectors.json"
        with mock.patch.object(cc, "CATALOG", real):
            entries = cc.listing()["entries"]
        self.assertTrue(entries)
        for e in entries:
            self.assertTrue(e["url"].startswith("https://"), e["id"])
            self.assertTrue(e.get("source", "").startswith("https://"), e["id"])


if __name__ == "__main__":
    unittest.main()
