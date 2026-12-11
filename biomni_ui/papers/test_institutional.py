"""Unit tests for Institutional Literature Access (EZproxy & OpenURL)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from biomni_ui.papers import institutional


class TestInstitutionalAccess(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.cfg_path = Path(self._tmp.name) / "inst.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_save_validates_urls_and_resolves_ezproxy_and_openurl(self) -> None:
        with self.assertRaises(ValueError):
            institutional.save({"ezproxy_prefix": "javascript:alert(1)"}, path=self.cfg_path)

        saved = institutional.save(
            {
                "institution_name": "Example Medical University",
                "ezproxy_prefix": "https://ezproxy.example.edu/login?url=",
                "openurl_base": "https://resolver.example.edu/openurl",
            },
            path=self.cfg_path,
        )
        self.assertEqual(saved["institution_name"], "Example Medical University")

        res = institutional.resolve_links(doi="https://doi.org/10.1038/s41586-024-00001-1", pmid="PMID:38123456", path=self.cfg_path)
        self.assertTrue(res["configured"])
        self.assertIn("ezproxy.example.edu/login?url=https%3A%2F%2Fdoi.org", res["ezproxy_url"])
        self.assertIn("info%3Adoi%2F10.1038", res["openurl_link"])
        self.assertIn("info%3Apmid%2F38123456", res["openurl_link"])


if __name__ == "__main__":
    unittest.main()
