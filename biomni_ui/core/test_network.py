import unittest

from biomni_ui.core import network


class Mask(unittest.TestCase):
    def test_a_user_and_password_are_hidden(self):
        self.assertEqual(network.mask("http://alice:s3cret@proxy.corp:8080"), "http://***@proxy.corp:8080")

    def test_a_proxy_without_credentials_is_unchanged(self):
        self.assertEqual(network.mask("http://proxy.corp:8080"), "http://proxy.corp:8080")


class Report(unittest.TestCase):
    def test_no_proxy_variables_means_none_in_use(self):
        out = network.proxy_report({})
        self.assertFalse(out["in_use"])
        self.assertEqual([r["name"] for r in out["proxies"]], list(network.NAMES))
        self.assertTrue(all(r["value"] is None for r in out["proxies"]))

    def test_a_proxy_is_in_use_and_its_credentials_are_masked(self):
        out = network.proxy_report({"HTTPS_PROXY": "http://bob:pw@proxy:3128"})
        row = next(r for r in out["proxies"] if r["name"] == "HTTPS_PROXY")
        self.assertEqual(row["value"], "http://***@proxy:3128")
        self.assertTrue(out["in_use"])

    def test_lower_case_names_are_read_too(self):
        out = network.proxy_report({"http_proxy": "http://p:1"})
        self.assertEqual(next(r for r in out["proxies"] if r["name"] == "HTTP_PROXY")["value"], "http://p:1")

    def test_only_no_proxy_does_not_count_as_a_proxy_in_use(self):
        out = network.proxy_report({"NO_PROXY": "localhost,127.0.0.1"})
        self.assertFalse(out["in_use"])


if __name__ == "__main__":
    unittest.main()
