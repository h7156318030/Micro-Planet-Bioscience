"""S8-3: the tray's menu decisions and the pause switch, tested without a desktop. The server is a local test server that keeps the
preferences in memory, so the round trip through the same route as Settings is tested."""

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from biomni_ui.core import tray


class FakePrefs(BaseHTTPRequestHandler):
    state = {"prefs": {"proactive": True}}

    def do_GET(self):
        body = json.dumps(FakePrefs.state).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def do_PUT(self):
        length = int(self.headers.get("Content-Length", "0"))
        FakePrefs.state = json.loads(self.rfile.read(length).decode("utf-8"))
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *a):
        pass


class Menu(unittest.TestCase):
    def test_the_pause_item_says_what_the_next_click_does(self):
        self.assertEqual(tray.menu_items(False)[1], ("pause", "Pause background work"))
        self.assertEqual(tray.menu_items(True)[1], ("pause", "Resume background work"))

    def test_three_items_in_order(self):
        self.assertEqual([k for k, _ in tray.menu_items(False)], ["open", "pause", "quit"])

    def test_the_pause_state_flips(self):
        self.assertTrue(tray.next_paused(False))
        self.assertFalse(tray.next_paused(True))


class PauseSwitch(unittest.TestCase):
    def setUp(self):
        FakePrefs.state = {"prefs": {"proactive": True}}
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), FakePrefs)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.shutdown)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def test_reads_the_same_switch_as_settings(self):
        self.assertFalse(tray.read_paused(self.base))  # proactive on: not paused
        FakePrefs.state = {"prefs": {"proactive": False}}
        self.assertTrue(tray.read_paused(self.base))

    def test_pausing_turns_the_proactive_switch_off_and_keeps_other_fields(self):
        self.assertTrue(tray.set_paused(True, self.base))
        self.assertEqual(FakePrefs.state["prefs"]["proactive"], False)
        self.assertEqual(FakePrefs.state["profile"], {})  # the profile form is not touched by this

    def test_an_unreachable_server_is_reported_not_raised(self):
        self.assertIsNone(tray.read_paused("http://127.0.0.1:9", timeout=0.5))
        self.assertFalse(tray.set_paused(True, "http://127.0.0.1:9", timeout=0.5))


if __name__ == "__main__":
    unittest.main()
