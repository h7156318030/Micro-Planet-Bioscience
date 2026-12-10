"""S5-3: the watchdog notices a backend that stops answering, restarts only the server it started, and stops restarting after too many
restarts in an hour. The processes are not started here: the restart function is replaced, and the health route is a local test server."""

import json
import socket
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from biomni_ui.core import watchdog


def _server(handler_cls):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/api/health"


class Answers(BaseHTTPRequestHandler):
    body = b'{"ok": true}'

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(self.body)

    def log_message(self, *a):
        pass


class Hangs(BaseHTTPRequestHandler):
    def do_GET(self):
        time.sleep(2)  # longer than the test timeout: the port is open, nothing comes back

    def log_message(self, *a):
        pass


class Decisions(unittest.TestCase):
    def test_one_miss_is_only_a_warning_and_an_answer_resets_the_count(self):
        dog = watchdog.Watchdog(fails_before_restart=3)
        self.assertEqual([dog.observe(False, 0), dog.observe(False, 15), dog.observe(True, 30)], ["warn", "warn", "ok"])
        self.assertEqual([dog.observe(False, 45), dog.observe(False, 60)], ["warn", "warn"])
        self.assertEqual(dog.restarts, [])

    def test_three_misses_in_a_row_restart_the_server(self):
        dog = watchdog.Watchdog(fails_before_restart=3)
        self.assertEqual([dog.observe(False, t) for t in (0, 15, 30)], ["warn", "warn", "restart"])
        self.assertEqual(dog.restarts, [30])
        self.assertEqual(dog.fails, 0)

    def test_too_many_restarts_in_an_hour_stop_the_restarts(self):
        dog = watchdog.Watchdog(fails_before_restart=1, max_restarts=2)
        self.assertEqual(dog.observe(False, 0), "restart")
        self.assertEqual(dog.observe(False, 10), "restart")
        self.assertEqual(dog.observe(False, 20), "give_up")
        self.assertEqual(dog.observe(False, 3700), "restart")  # an hour later the window is empty again


class Probe(unittest.TestCase):
    def test_a_closed_port_is_a_miss(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        self.assertFalse(watchdog.healthy(f"http://127.0.0.1:{port}/api/health", 1))

    def test_an_answer_with_ok_true_is_healthy(self):
        srv, url = _server(Answers)
        self.addCleanup(srv.shutdown)
        self.assertTrue(watchdog.healthy(url, 2))

    def test_an_answer_that_is_not_ok_is_a_miss(self):
        class NotOk(Answers):
            body = b'{"ok": false}'

        srv, url = _server(NotOk)
        self.addCleanup(srv.shutdown)
        self.assertFalse(watchdog.healthy(url, 2))

    def test_a_server_that_hangs_is_a_miss_within_the_timeout(self):
        srv, url = _server(Hangs)
        self.addCleanup(srv.shutdown)
        started = time.time()
        self.assertFalse(watchdog.healthy(url, 0.3))
        self.assertLess(time.time() - started, 1.5)


class Loop(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.log_path = Path(self._tmp.name) / "watchdog.log"

    def test_a_hung_server_is_restarted_after_three_misses(self):
        srv, url = _server(Hangs)
        self.addCleanup(srv.shutdown)
        restarts = []

        def on_restart():
            restarts.append(time.time())
            return "restarted (test)"

        dog = watchdog.run(
            interval=0, timeout=0.2,
            probe=lambda _u, t: watchdog.healthy(url, t),
            on_restart=on_restart, sleep=lambda s: None, max_checks=3, log_path=self.log_path,
        )
        self.assertEqual(len(restarts), 1)
        self.assertEqual(len(dog.restarts), 1)
        text = self.log_path.read_text(encoding="utf-8")
        self.assertIn("no answer for 3 checks in a row; restarting", text)
        self.assertIn("restarted (test)", text)

    def test_a_healthy_server_is_left_alone(self):
        srv, url = _server(Answers)
        self.addCleanup(srv.shutdown)
        restarts = []
        watchdog.run(interval=0, timeout=2, probe=lambda _u, t: watchdog.healthy(url, t),
                     on_restart=lambda: restarts.append(1) or "", sleep=lambda s: None, max_checks=3, log_path=self.log_path)
        self.assertEqual(restarts, [])
        self.assertFalse(self.log_path.exists())


class Restart(unittest.TestCase):
    def test_a_server_started_by_hand_is_not_restarted(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, mock.patch.object(watchdog, "PID_FILE", Path(tmp) / "server.pid"):
            self.assertIn("not started by the watchdog", watchdog._restart())

    def test_a_restart_stops_the_old_process_and_starts_a_new_one(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            pid_file = Path(tmp) / "server.pid"
            pid_file.write_text("4242", encoding="utf-8")
            with mock.patch.object(watchdog, "PID_FILE", pid_file), mock.patch.object(watchdog, "stop_tree") as stop, \
                    mock.patch.object(watchdog, "start_server", return_value=5151) as start, mock.patch.object(watchdog.time, "sleep"):
                message = watchdog._restart("python")
            stop.assert_called_once_with(4242)
            start.assert_called_once_with("python")
            self.assertIn("started 5151", message)


if __name__ == "__main__":
    unittest.main()
