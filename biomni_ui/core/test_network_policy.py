import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.core import network_policy as np


class Matching(unittest.TestCase):
    def enforced(self, mode: str, hosts: list[str]) -> dict:
        with mock.patch.object(np, "provider_hosts", return_value=["openrouter.ai"]):
            return np.effective({"mode": mode, "hosts": hosts})

    def test_off_allows_everything(self):
        self.assertTrue(np.host_allowed("anything.example", self.enforced("off", [])))

    def test_this_computer_is_always_allowed(self):
        e = self.enforced("strict", [])
        for host in ("localhost", "127.0.0.1", "::1"):
            self.assertTrue(np.host_allowed(host, e), host)

    def test_allowlist_contains_the_research_sources(self):
        e = self.enforced("allowlist", [])
        self.assertTrue(np.host_allowed("eutils.ncbi.nlm.nih.gov", e))
        self.assertTrue(np.host_allowed("api.crossref.org", e))
        self.assertFalse(np.host_allowed("example.org", e))

    def test_strict_has_only_the_researchers_hosts_and_the_model(self):
        e = self.enforced("strict", ["data.lab.example"])
        self.assertTrue(np.host_allowed("data.lab.example", e))
        self.assertTrue(np.host_allowed("openrouter.ai", e))
        self.assertFalse(np.host_allowed("api.crossref.org", e))

    def test_a_similar_name_is_not_a_subdomain(self):
        e = self.enforced("allowlist", [])
        self.assertFalse(np.host_allowed("evilcrossref.org", e))
        self.assertFalse(np.host_allowed("crossref.org.evil.example", e))

    def test_an_ipv6_literal_that_is_not_local_is_refused(self):
        self.assertFalse(np.host_allowed("::ffff:8.8.8.8", self.enforced("strict", [])))

    def test_a_url_is_reduced_to_its_host(self):
        self.assertEqual(np._clean_host("https://Data.Lab.Example:8443/path"), "data.lab.example")


class Saving(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self._tmp.name)
        for name, value in (("POLICY", self.dir / "p.json"), ("BLOCKED", self.dir / "b.jsonl")):
            patcher = mock.patch.object(np, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def tearDown(self):
        self._tmp.cleanup()

    def test_nothing_saved_means_off(self):
        self.assertEqual(np.load(), {"mode": "off", "hosts": []})

    def test_save_and_load_round_trip_and_clean_the_hosts(self):
        np.save("strict", ["https://Data.Lab.Example/x", "data.lab.example", " other.example "])
        self.assertEqual(np.load(), {"mode": "strict", "hosts": ["data.lab.example", "other.example"]})

    def test_an_unknown_mode_or_a_bad_host_is_refused(self):
        with self.assertRaises(ValueError):
            np.save("open", [])
        with self.assertRaises(ValueError):
            np.save("strict", ["bad host!"])

    def test_the_signature_changes_with_the_policy(self):
        with mock.patch.object(np, "provider_hosts", return_value=[]):
            before = np.signature()
            np.save("strict", ["a.example"])
            self.assertNotEqual(before, np.signature())

    def test_recent_blocks_list_each_host_once_newest_first(self):
        rows = [{"ts": 1, "host": "a.example", "mode": "strict"}, {"ts": 2, "host": "b.example", "mode": "strict"}, {"ts": 3, "host": "a.example", "mode": "strict"}]
        np.BLOCKED.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
        self.assertEqual([r["host"] for r in np.recent_blocks()], ["a.example", "b.example"])


class InsideTheSession(unittest.TestCase):
    """The real thing: a Python session started under a strict policy refuses an outside host and still reaches this computer."""

    def test_a_strict_session_refuses_a_host_and_names_it(self):
        from biomni_ui.tools import pykernel

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:  # the ended session may hold its folder for a moment on Windows
            tmpdir = Path(tmp)
            with mock.patch.object(np, "POLICY", tmpdir / "p.json"), mock.patch.object(np, "BLOCKED", tmpdir / "b.jsonl"), \
                    mock.patch.object(np, "provider_hosts", return_value=["openrouter.ai"]):
                np.save("strict", ["data.lab.example"])
                kernel = pykernel.Kernel(tmpdir)
                try:
                    code = ("import socket\n"
                            "try:\n"
                            "    socket.getaddrinfo('example.org', 80)\n"
                            "    print('reached')\n"
                            "except PermissionError as e:\n"
                            "    print('blocked:', e)\n"
                            "print('local:', bool(socket.getaddrinfo('localhost', 80)))\n")
                    out = kernel.run(code, 90, lambda: False)
                finally:
                    kernel.kill()
            self.assertIn("blocked: Blocked by the network allowlist (strict mode): example.org", out)
            self.assertIn("local: True", out)
            self.assertNotIn("reached", out)

    def test_a_configured_proxy_does_not_let_a_blocked_host_through(self):
        """Found on real use: with HTTP(S)_PROXY set, the program connects to the proxy and the proxy resolves the target, so a guard on name
        lookup alone let requests and urllib reach any host. The libraries are checked by target host too."""
        import os

        from biomni_ui.tools import pykernel

        code = ("import requests, urllib.request, httpx\n"
                "def attempt(name, fn):\n"
                "    try:\n"
                "        fn(); print(name, 'reached')\n"
                "    except PermissionError as e:\n"
                "        print(name, 'blocked:', str(e).split(':')[0] + ':' + str(e).split(':')[1][:40])\n"
                "    except Exception as e:\n"
                "        print(name, 'NOT blocked', type(e).__name__)\n"
                "for host in ('blocked.example', 'data.lab.example'):\n"
                "    attempt('requests ' + host, lambda: requests.get('https://' + host, timeout=3))\n"
                "    attempt('urllib ' + host, lambda: urllib.request.urlopen('https://' + host, timeout=3))\n"
                "    attempt('httpx ' + host, lambda: httpx.get('https://' + host, timeout=3))\n")
        proxy = {"HTTP_PROXY": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9", "NO_PROXY": ""}
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            tmpdir = Path(tmp)
            with mock.patch.object(np, "POLICY", tmpdir / "p.json"), mock.patch.object(np, "BLOCKED", tmpdir / "b.jsonl"), \
                    mock.patch.object(np, "provider_hosts", return_value=[]), mock.patch.dict(os.environ, proxy):
                np.save("strict", ["data.lab.example"])
                kernel = pykernel.Kernel(tmpdir)
                try:
                    out = kernel.run(code, 120, lambda: False)
                finally:
                    kernel.kill()
        for library in ("requests", "urllib", "httpx"):
            self.assertIn(f"{library} blocked.example blocked", out, out)  # not on the list: refused before any connection
            self.assertIn(f"{library} data.lab.example NOT blocked", out, out)  # on the list: passes the guard (then fails at the dummy proxy)

    def test_a_session_with_the_policy_off_reaches_names_as_before(self):
        from biomni_ui.tools import pykernel

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            tmpdir = Path(tmp)
            with mock.patch.object(np, "POLICY", tmpdir / "p.json"):
                kernel = pykernel.Kernel(tmpdir)
                try:
                    out = kernel.run("import socket\nprint(socket.getaddrinfo.__module__)", 90, lambda: False)
                finally:
                    kernel.kill()
            self.assertNotIn("network_policy", out)


if __name__ == "__main__":
    unittest.main()
