import unittest

from biomni_ui.core import remote


class Local(unittest.TestCase):
    def test_loopback_addresses_are_this_computer(self):
        for host in ("127.0.0.1", "::1", "localhost"):
            with self.subTest(host=host):
                self.assertTrue(remote.is_local(host))

    def test_a_lan_address_is_a_remote_device(self):
        self.assertFalse(remote.is_local("192.168.1.20"))
        self.assertFalse(remote.is_local(None))
        self.assertFalse(remote.is_local("not-an-address"))


class Access(unittest.TestCase):
    def test_this_computer_never_needs_the_token(self):
        self.assertTrue(remote.authorized("127.0.0.1", {}, {}, enabled=False, token=None))

    def test_a_remote_device_is_refused_while_remote_access_is_off(self):
        self.assertFalse(remote.authorized("192.168.1.20", {"x-biomni-token": "abc"}, {}, enabled=False, token="abc"))

    def test_a_remote_device_needs_the_right_token_in_the_header_or_the_query(self):
        tok = remote.new_token()
        self.assertTrue(remote.authorized("192.168.1.20", {remote.HEADER: tok}, {}, enabled=True, token=tok))
        self.assertTrue(remote.authorized("192.168.1.20", {}, {"token": tok}, enabled=True, token=tok))

    def test_a_wrong_or_missing_token_is_refused(self):
        tok = remote.new_token()
        self.assertFalse(remote.authorized("192.168.1.20", {remote.HEADER: "wrong"}, {}, enabled=True, token=tok))
        self.assertFalse(remote.authorized("192.168.1.20", {}, {}, enabled=True, token=tok))
        self.assertFalse(remote.authorized("192.168.1.20", {}, {}, enabled=True, token=None))


class Bind(unittest.TestCase):
    def test_the_backend_listens_on_the_network_only_when_remote_access_is_on(self):
        self.assertEqual(remote.bind_host(True), "0.0.0.0")
        self.assertEqual(remote.bind_host(False), "127.0.0.1")


class View(unittest.TestCase):
    def test_the_token_is_never_shown_whole(self):
        tok = remote.new_token()
        shown = remote.mask(tok)
        self.assertNotEqual(shown, tok)
        self.assertTrue(shown.startswith(tok[:4]))

    def test_a_restart_is_needed_when_the_setting_and_the_listener_differ(self):
        view = remote.public_view({"enabled": True, "token": None}, listening_on="127.0.0.1")
        self.assertTrue(view["needs_restart"])
        view = remote.public_view({"enabled": False}, listening_on="127.0.0.1")
        self.assertFalse(view["needs_restart"])


class LogRedaction(unittest.TestCase):
    def test_a_token_in_an_address_is_masked_and_the_rest_is_kept(self):
        self.assertEqual(remote.redact_token("GET /api/files?p=a.png&token=SECRET123&x=1"), "GET /api/files?p=a.png&token=***&x=1")

    def test_text_without_a_token_is_unchanged(self):
        self.assertEqual(remote.redact_token("GET /api/health"), "GET /api/health")

    def test_the_access_log_filter_masks_the_token_in_its_arguments(self):
        import logging

        record = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s"', ("1.2.3.4", "GET", "/api/files?token=SECRET123"), None)
        remote.RedactTokenFilter().filter(record)
        self.assertNotIn("SECRET123", record.getMessage())


if __name__ == "__main__":
    unittest.main()
