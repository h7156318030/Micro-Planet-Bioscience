import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui import cli


class Parser(unittest.TestCase):
    def test_each_command_parses(self):
        p = cli.build_parser()
        for argv, expected in [(["start"], "start"), (["start", "--no-web"], "start"), (["stop"], "stop"),
                               (["status"], "status"), (["url"], "url"), (["doctor"], "doctor")]:
            with self.subTest(argv=argv):
                self.assertEqual(p.parse_args(argv).command, expected)

    def test_an_unknown_command_is_refused(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            cli.build_parser().parse_args(["launch"])

    def test_no_web_flag_is_kept(self):
        self.assertTrue(cli.build_parser().parse_args(["start", "--no-web"]).no_web)


class ExitCodes(unittest.TestCase):
    def test_a_failure_is_one_and_a_warning_is_not(self):
        self.assertEqual(cli.exit_code_for_status("fail"), 1)
        self.assertEqual(cli.exit_code_for_status("warn"), 0)
        self.assertEqual(cli.exit_code_for_status("ok"), 0)


class PidFiles(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "backend.pid"

    def test_a_pid_round_trips(self):
        cli.write_pid(self.path, 4242)
        self.assertEqual(cli.read_pid(self.path), 4242)

    def test_a_missing_or_damaged_pid_file_reads_as_none(self):
        self.assertIsNone(cli.read_pid(self.path))
        self.path.write_text("not a number", encoding="utf-8")
        self.assertIsNone(cli.read_pid(self.path))

    def test_this_process_is_alive_and_none_is_not(self):
        self.assertTrue(cli.is_alive(os.getpid()))
        self.assertFalse(cli.is_alive(None))


class Commands(unittest.TestCase):
    def test_doctor_says_so_when_the_backend_is_down(self):
        err = io.StringIO()
        with mock.patch.object(cli, "_get_json", return_value=None), contextlib.redirect_stderr(err):
            self.assertEqual(cli.cmd_doctor(None), 2)
        self.assertIn("not running", err.getvalue())

    def test_doctor_prints_each_check_and_fails_on_a_failed_check(self):
        report = {"status": "fail", "checks": [
            {"id": "model", "label": "Model", "status": "fail", "detail": "No model is set up yet.", "fix": "Open Settings."},
            {"id": "python", "label": "Python packages", "status": "warn", "detail": "Not installed: squidpy.", "fix": "pip install squidpy"},
        ]}
        out = io.StringIO()
        with mock.patch.object(cli, "_get_json", return_value=report), contextlib.redirect_stdout(out):
            code = cli.cmd_doctor(None)
        text = out.getvalue()
        self.assertEqual(code, 1)
        self.assertIn("[FAIL] Model: No model is set up yet.", text)
        self.assertIn("fix: Open Settings.", text)
        self.assertIn("[warn] Python packages", text)
        self.assertIn("Overall: fail", text)

    def test_doctor_with_only_warnings_exits_zero(self):
        report = {"status": "warn", "checks": [{"id": "r", "label": "R", "status": "warn", "detail": "No R.", "fix": ""}]}
        with mock.patch.object(cli, "_get_json", return_value=report), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.cmd_doctor(None), 0)

    def test_stop_with_nothing_running_says_so(self):
        out = io.StringIO()
        # Nothing listens on our ports in this test (the ports are mocked, so the test never ends a real server).
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, mock.patch.object(cli, "RUN_DIR", Path(tmp)), \
                mock.patch.object(cli, "BACKEND_PID", Path(tmp) / "b.pid"), mock.patch.object(cli, "WEB_PID", Path(tmp) / "w.pid"), \
                mock.patch.object(cli, "port_owner", return_value=None), contextlib.redirect_stdout(out):
            self.assertEqual(cli.cmd_stop(None), 0)
        self.assertIn("Nothing was running", out.getvalue())

    def test_url_fails_when_the_page_is_not_running(self):
        err = io.StringIO()
        with mock.patch.object(cli, "web_up", return_value=False), contextlib.redirect_stderr(err):
            self.assertEqual(cli.cmd_url(None), 1)
        self.assertIn("not running", err.getvalue())

    def test_status_of_a_stopped_backend_is_one(self):
        with mock.patch.object(cli, "backend_health", return_value=None), mock.patch.object(cli, "web_up", return_value=False), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.cmd_status(None), 1)

    def test_a_closed_port_answers_none_instead_of_raising(self):
        self.assertIsNone(cli._get_json("http://127.0.0.1:1/api/health", timeout=1))


if __name__ == "__main__":
    unittest.main()


NETSTAT = """
  Proto  Local Address          Foreign Address        State           PID
  TCP    0.0.0.0:3001           0.0.0.0:0              LISTENING       8304
  TCP    [::]:3001              [::]:0                 LISTENING       8304
  TCP    127.0.0.1:30010        0.0.0.0:0              LISTENING       555
  TCP    127.0.0.1:8765         127.0.0.1:50000        ESTABLISHED     777
"""


class PortOwner(unittest.TestCase):
    def test_the_listener_of_the_port_is_found_and_only_that_port(self):
        self.assertEqual(cli.listener_pid(NETSTAT, 3001), 8304)
        self.assertEqual(cli.listener_pid(NETSTAT, 30010), 555)  # not confused with 3001
        self.assertIsNone(cli.listener_pid(NETSTAT, 8765))  # established, not listening
        self.assertIsNone(cli.listener_pid(NETSTAT, 9999))

    def test_the_port_comes_from_the_url(self):
        self.assertEqual(cli.port_of("http://localhost:3001"), 3001)
        self.assertEqual(cli.port_of("http://127.0.0.1:8765"), 8765)


class StartPlan(unittest.TestCase):
    def test_each_case_has_one_action(self):
        self.assertEqual(cli.plan(True, True), "running")
        self.assertEqual(cli.plan(True, False), "starting")  # ours, still loading: never a second copy
        self.assertEqual(cli.plan(False, True), "refuse")  # answering, not ours: starting would fail on the port
        self.assertEqual(cli.plan(False, False), "start")


class StartRefusesForeignPorts(unittest.TestCase):
    def test_a_backend_answering_without_our_pid_is_refused_and_nothing_starts(self):
        err = io.StringIO()
        with mock.patch.object(cli, "read_pid", return_value=None), mock.patch.object(cli, "is_alive", return_value=False), \
                mock.patch.object(cli, "backend_health", return_value={"agent_ready": True}), mock.patch.object(cli, "port_owner", return_value=999), \
                mock.patch.object(cli.subprocess, "Popen") as popen, contextlib.redirect_stderr(err):
            code = cli.cmd_start(mock.Mock(no_web=True, open=False))
        self.assertEqual(code, 1)
        popen.assert_not_called()
        self.assertIn("pid 999", err.getvalue())

    def test_a_web_page_answering_without_our_pid_is_refused(self):
        err = io.StringIO()
        def alive(pid):
            return pid == 1  # the backend is ours and running; the web page is not
        with mock.patch.object(cli, "read_pid", side_effect=lambda p: 1 if p == cli.BACKEND_PID else None), \
                mock.patch.object(cli, "is_alive", side_effect=alive), mock.patch.object(cli, "backend_health", return_value={"agent_ready": True}), \
                mock.patch.object(cli, "web_up", return_value=True), mock.patch.object(cli, "port_owner", return_value=None), \
                mock.patch.object(cli.subprocess, "Popen") as popen, mock.patch.object(cli.Path, "exists", return_value=True), \
                contextlib.redirect_stderr(err):
            code = cli.cmd_start(mock.Mock(no_web=False, open=False))
        self.assertEqual(code, 1)
        popen.assert_not_called()
        self.assertIn("web page", err.getvalue())
        self.assertIn("did not start", err.getvalue())


class StopMarkers(unittest.TestCase):
    """stop ends a process only when its command line is one of ours (the real command lines of the two servers)."""

    def test_our_two_servers_match_and_an_unrelated_process_does_not(self):
        backend = r'"C:\Projects\Micro-Planet-Bioscience\.venv\Scripts\python.exe"  -m biomni_ui.server '
        web = r'"node"   "C:\Projects\Micro-Planet-Bioscience\web\node_modules\.bin\..\next\dist\bin\next" start -p 3001 -H 0.0.0.0'
        other = r'"python" -m http.server 3001'
        self.assertIn(cli.BACKEND_MARKER, backend)
        self.assertIn(cli.WEB_MARKER, web)
        self.assertNotIn(cli.BACKEND_MARKER, other)
        self.assertNotIn(cli.WEB_MARKER, other)
        self.assertNotIn(cli.WEB_MARKER, backend)
