"""The Biomni-Desk command line: start, stop, status, url and doctor (the same checks as Settings → General → Diagnostics).

    python -m biomni_ui.cli start [--no-web] [--open]
    python -m biomni_ui.cli stop
    python -m biomni_ui.cli status
    python -m biomni_ui.cli url
    python -m biomni_ui.cli doctor

Exit codes: 0 for success (doctor: ok or warn), 1 for a failure (doctor: a check failed, or a service is not running),
2 for "the backend is not running" when doctor needs it. start.bat and the CLI use the same ports and the same environment.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BACKEND_URL = "http://127.0.0.1:8765"
WEB_URL = "http://localhost:3001"
RUN_DIR = ROOT / "ui_data" / "run"
BACKEND_PID = RUN_DIR / "backend.pid"
# What our processes are called in the command line, so stop never ends an unrelated process on the same port.
BACKEND_MARKER = "biomni_ui.server"
WEB_MARKER = r"next\dist\bin\next"
WEB_PID = RUN_DIR / "web.pid"
BACKEND_LOG = ROOT / "ui_data" / "backend-cli.log"
WEB_LOG = ROOT / "ui_data" / "web-cli.log"
NO_PROXY = "localhost,127.0.0.1,::1"
START_TIMEOUT_S = 90


def python_exe() -> Path:
    """The project's own interpreter (created by install.bat). Falls back to the one running this command."""
    for rel in (".venv/Scripts/python.exe", ".venv/bin/python"):
        p = ROOT / rel
        if p.exists():
            return p
    return Path(sys.executable)


def web_host() -> str:
    """The address the web page listens on: the whole network when remote access is on (Settings → Connections → Remote access)."""
    from biomni_ui.core import remote

    return remote.bind_host(remote.load_state()["enabled"])


def exit_code_for_status(status: str) -> int:
    """doctor's overall status to a process exit code: a warning is not a failure."""
    return 1 if status == "fail" else 0


# ---- process bookkeeping -------------------------------------------------

def read_pid(path: Path) -> int | None:
    try:
        return int(path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def write_pid(path: Path, pid: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(pid), encoding="utf-8")


def is_alive(pid: int | None) -> bool:
    if not pid:
        return False
    if os.name == "nt":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True)
        return str(pid) in out.stdout
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def kill_tree(pid: int) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, text=True)
    else:
        try:
            os.kill(pid, 15)
        except OSError:
            pass


# ---- HTTP ----------------------------------------------------------------

def _get_json(url: str, timeout: float = 5.0) -> dict[str, Any] | None:
    """The JSON at `url`, or None when nothing answers. Local addresses never use a proxy."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError):
        return None


def backend_health() -> dict[str, Any] | None:
    return _get_json(f"{BACKEND_URL}/api/health")


def web_up() -> bool:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(WEB_URL, timeout=5):
            return True
    except (urllib.error.URLError, OSError):
        return False


def port_of(url: str) -> int:
    return int(url.rsplit(":", 1)[-1].split("/", 1)[0])


def listener_pid(netstat_text: str, port: int) -> int | None:
    """The pid listening on `port`, read from `netstat -ano` output. None when the port is free or the line cannot be read."""
    for line in netstat_text.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[0].upper() == "TCP" and parts[3].upper() == "LISTENING" and parts[1].rsplit(":", 1)[-1] == str(port):
            try:
                return int(parts[4])
            except ValueError:
                return None
    return None


def port_owner(port: int) -> int | None:
    """The pid that owns the port (Windows, through netstat). None when unknown or not on Windows."""
    if os.name != "nt":
        return None
    try:
        out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, timeout=15).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return listener_pid(out, port)


def plan(recorded_alive: bool, answering: bool) -> str:
    """What `start` does for one service. 'running': ours and up. 'starting': ours, not up yet, so do not start another.
    'refuse': something answers on the port that this command did not start. 'start': nothing is there, so start it."""
    if recorded_alive:
        return "running" if answering else "starting"
    return "refuse" if answering else "start"


def _record_listener(pid_path: Path, port: int) -> None:
    """Write the pid of the process listening on `port` into its pid file (nothing is written when it is not known)."""
    owner = port_owner(port)
    if owner:
        write_pid(pid_path, owner)


def _refuse(label: str, port: int) -> int:
    owner = port_owner(port)
    who = f"process {owner}" if owner else "a process this command did not start"
    print(f"{label} is already answering on port {port} ({who}), and this command did not start it. Starting another would fail on the port. "
          f"Stop it first (end pid {owner} in Task Manager, or run stop), then start again.", file=sys.stderr)
    return 1


# ---- commands ------------------------------------------------------------

def _env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["NO_PROXY"] = NO_PROXY
    env["no_proxy"] = NO_PROXY
    return env


def cmd_start(args: argparse.Namespace) -> int:
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    state = plan(is_alive(read_pid(BACKEND_PID)), backend_health() is not None)
    if state == "refuse":
        return _refuse("The backend", port_of(BACKEND_URL))
    if state == "start":
        with BACKEND_LOG.open("ab") as log:
            proc = subprocess.Popen(
                [str(python_exe()), "-m", "biomni_ui.server"], cwd=str(ROOT), env=_env(),
                stdout=log, stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        write_pid(BACKEND_PID, proc.pid)
        print(f"Backend starting (pid {proc.pid}); the agent needs about a minute to load. Log: {BACKEND_LOG}")
    elif state == "running":
        print("Backend already running.")
    else:
        print("Backend is still starting; not starting another.")

    if not args.no_web:
        if not (ROOT / "web" / ".next").exists():
            print("The web page is not built yet. Run: cd web && npm run build", file=sys.stderr)
            return 1
        state = plan(is_alive(read_pid(WEB_PID)), web_up())
        if state == "refuse":
            return _refuse("The web page", port_of(WEB_URL))
        if state == "start":
            with WEB_LOG.open("ab") as log:
                proc = subprocess.Popen(
                    ["npm", "run", "start", "--", "-p", str(port_of(WEB_URL)), "-H", web_host()], cwd=str(ROOT / "web"), env=_env(),
                    stdout=log, stderr=subprocess.STDOUT, shell=(os.name == "nt"),
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            write_pid(WEB_PID, proc.pid)
            print(f"Web page starting (pid {proc.pid}). Log: {WEB_LOG}")
        elif state == "running":
            print("Web page already running.")
        else:
            print("Web page is still starting; not starting another.")

    deadline = time.time() + START_TIMEOUT_S
    while time.time() < deadline:
        h = backend_health()
        if h is not None:
            print(f"Backend is up. Agent: {'ready' if h.get('agent_ready') else 'starting'}.")
            break
        time.sleep(2)
    else:
        print(f"The backend did not answer within {START_TIMEOUT_S} s. See {BACKEND_LOG}.", file=sys.stderr)
        return 1
    # The pid we started is often a launcher (the venv's python.exe starts the real one and exits), so record the process that
    # actually listens on the port. stop ends that process, and start recognises it as ours on the next run.
    _record_listener(BACKEND_PID, port_of(BACKEND_URL))
    if args.no_web:
        return 0
    for _ in range(45):  # the web page takes a little longer than the backend to answer
        if web_up():
            break
        time.sleep(2)
    _record_listener(WEB_PID, port_of(WEB_URL))
    print(f"Open {WEB_URL}")
    if args.open:
        webbrowser.open(WEB_URL)
    return 0


def command_line(pid: int) -> str:
    """The command line of a process (Windows, through PowerShell). Empty when unknown."""
    if os.name != "nt":
        return ""
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", f"(Get-CimInstance Win32_Process -Filter 'ProcessId={pid}').CommandLine"],
                             capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.strip()


def cmd_stop(_args: argparse.Namespace) -> int:
    stopped: list[tuple[str, int]] = []
    for path, label in ((WEB_PID, "web page"), (BACKEND_PID, "backend")):
        pid = read_pid(path)
        if pid and is_alive(pid):
            kill_tree(pid)
            stopped.append((label, pid))
        path.unlink(missing_ok=True)
    # The recorded pid can be a launcher that already exited while the real server still runs (the venv's python.exe does this).
    # So also end whatever listens on our ports, but only when its command line is one of ours.
    for port, label, marker in ((port_of(WEB_URL), "web page", WEB_MARKER), (port_of(BACKEND_URL), "backend", BACKEND_MARKER)):
        owner = port_owner(port)
        if owner and owner not in [pid for _, pid in stopped] and marker in command_line(owner):
            kill_tree(owner)
            stopped.append((label, owner))
    for label, pid in stopped:
        print(f"Stopped the {label} (pid {pid}).")
    if not stopped:
        print("Nothing was running.")
    if stopped:
        time.sleep(1)  # a process just ended can still be listed for a moment
    for port, label in ((port_of(WEB_URL), "web page"), (port_of(BACKEND_URL), "backend")):
        owner = port_owner(port)
        if owner:
            print(f"Port {port} is still held by pid {owner} (the {label}, not one of this app's processes). End it in Task Manager.", file=sys.stderr)
    return 0


def cmd_status(_args: argparse.Namespace) -> int:
    pid = read_pid(BACKEND_PID)
    h = backend_health()
    if h is None:
        print("Backend: not running" + (f" (pid {pid} is gone)" if pid and not is_alive(pid) else ""))
    else:
        where = f"pid {pid}" if pid else "started outside this command"
        print(f"Backend: running ({where}); agent {'ready' if h.get('agent_ready') else 'starting'}; model {h.get('model')}.")
    print(f"Web page: {'running at ' + WEB_URL if web_up() else 'not running'}.")
    return 0 if h is not None else 1


def cmd_url(_args: argparse.Namespace) -> int:
    if web_up():
        print(WEB_URL)
        return 0
    print("The web page is not running. Start it with: python -m biomni_ui.cli start", file=sys.stderr)
    return 1


_MARK = {"ok": "[ok]  ", "warn": "[warn]", "fail": "[FAIL]"}


def cmd_doctor(_args: argparse.Namespace) -> int:
    report = _get_json(f"{BACKEND_URL}/api/doctor", timeout=30)
    if report is None:
        print("The backend is not running, so the checks cannot run. Start it with: python -m biomni_ui.cli start", file=sys.stderr)
        return 2
    for c in report["checks"]:
        print(f"{_MARK.get(c['status'], '[?]')} {c['label']}: {c['detail']}")
        if c["status"] != "ok" and c.get("fix"):
            print(f"        fix: {c['fix']}")
    print(f"Overall: {report['status']}")
    return exit_code_for_status(report["status"])


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="biomni", description="Start, stop and check Biomni-Desk.")
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("start", help="start the backend and the web page")
    s.add_argument("--no-web", action="store_true", help="start only the backend")
    s.add_argument("--open", action="store_true", help="open the page in the browser when it is ready")
    s.set_defaults(func=cmd_start)
    sub.add_parser("stop", help="stop what start launched").set_defaults(func=cmd_stop)
    sub.add_parser("status", help="show whether the backend and the page are running").set_defaults(func=cmd_status)
    sub.add_parser("url", help="print the page address when it is running").set_defaults(func=cmd_url)
    sub.add_parser("doctor", help="run the same checks as Settings → Diagnostics").set_defaults(func=cmd_doctor)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
