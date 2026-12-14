"""OS-level System Operator tools for the Proactive Agent (Windows + macOS).

Gives the Proactive Agent direct, structured operating-system control:
- System telemetry (OS, CPU, RAM, disks, foreground window, active tier)
- Window management (list, focus, minimize, maximize, restore, close)
- Process & application control (list, launch apps/files/URLs, terminate non-critical PIDs)
- Clipboard read/write (UTF-8 / Unicode safe)
- Native desktop notifications
- Direct OS shell execution (governed by action_rules; full authority in `system` tier)

Every mutating call is logged to `ui_data/action_rules.jsonl` and respects the
instant global Emergency Pause switch (`is_paused()` / `set_paused()`).
"""

from __future__ import annotations

import base64
import json
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from biomni_ui.agent import action_rules

_LOCK = threading.Lock()
_PAUSED = False
_PROTECTED_PIDS = {0, 4}


def rust_ctl_path() -> str | None:
    """Locate the compiled Rust `mpb-os-ctl` binary for <10ms Win32/OS control (60x faster than PowerShell)."""
    env_p = os.environ.get("BIOMNI_OS_CTL_PATH", "").strip()
    if env_p and Path(env_p).is_file():
        return env_p
    root = Path(__file__).resolve().parents[2]
    exe = "mpb-os-ctl.exe" if os.name == "nt" else "mpb-os-ctl"
    for cand in (
        root.parent / "tools" / exe,
        root / "tools" / exe,
        root / "src-tauri" / "target" / "release" / exe,
    ):
        if cand.is_file():
            return str(cand)
    return shutil.which("mpb-os-ctl")


def _run_rust_ctl(args: list[str], timeout: float = 8.0) -> dict[str, Any] | None:
    exe = rust_ctl_path()
    if not exe:
        return None
    try:
        res = subprocess.run(
            [exe, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if res.returncode == 0 and res.stdout.strip():
            data = json.loads(res.stdout)
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return None


def is_paused() -> bool:
    with _LOCK:
        return _PAUSED


def set_paused(value: bool) -> bool:
    global _PAUSED
    with _LOCK:
        _PAUSED = bool(value)
        return _PAUSED


def _check_paused() -> str | None:
    if is_paused():
        return "Paused: OS Operator emergency pause is active. Resume it in Settings → Proactive OS Agent or the floating orb before running system actions."
    return None


def _run_ps(script: str, env_extra: dict[str, str] | None = None, timeout: float = 30.0) -> tuple[int, str, str]:
    """Run a UTF-8 PowerShell script cleanly with no console popup."""
    env = {**os.environ, **(env_extra or {})}
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    done = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=timeout,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return done.returncode, (done.stdout or "").strip(), (done.stderr or "").strip()


def os_system_info() -> dict[str, Any]:
    """Return structured OS, CPU, RAM, disk, and foreground window status (Rust fast-path when mpb-os-ctl is bundled)."""
    rust_res = _run_rust_ctl(["system-info"])
    if rust_res and rust_res.get("ok"):
        rust_res.update(
            python=sys.version.split()[0],
            action_tier=action_rules.current_tier(),
            system_operator_active=action_rules.current_tier() == "system",
            paused=is_paused(),
            pid=os.getpid(),
        )
        return rust_res
    info: dict[str, Any] = {
        "os": platform.platform(),
        "system": platform.system(),
        "release": platform.release(),
        "machine": platform.machine(),
        "python": sys.version.split()[0],
        "cpu_count": os.cpu_count() or 1,
        "action_tier": action_rules.current_tier(),
        "system_operator_active": action_rules.current_tier() == "system",
        "paused": is_paused(),
        "pid": os.getpid(),
    }
    drives: list[dict[str, Any]] = []
    if os.name == "nt":
        for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
            root = f"{letter}:\\"
            if os.path.exists(root):
                try:
                    u = shutil.disk_usage(root)
                    drives.append({
                        "drive": f"{letter}:",
                        "total_gb": round(u.total / (1024**3), 1),
                        "free_gb": round(u.free / (1024**3), 1),
                    })
                except OSError:
                    pass
    else:
        try:
            u = shutil.disk_usage("/")
            drives.append({
                "drive": "/",
                "total_gb": round(u.total / (1024**3), 1),
                "free_gb": round(u.free / (1024**3), 1),
            })
        except OSError:
            pass
    info["disks"] = drives

    if os.name == "nt":
        ps = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$os = Get-CimInstance Win32_OperatingSystem
Add-Type @"
using System;
using System.Runtime.InteropServices;
using System.Text;
public class MPBWin {
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
}
"@
$h = [MPBWin]::GetForegroundWindow()
$sb = New-Object System.Text.StringBuilder 256
[void][MPBWin]::GetWindowText($h, $sb, 256)
@{
  ram_total_gb = [math]::Round($os.TotalVisibleMemorySize / 1MB, 1)
  ram_free_gb  = [math]::Round($os.FreePhysicalMemory / 1MB, 1)
  foreground_window = $sb.ToString()
} | ConvertTo-Json -Compress
"""
        try:
            rc, out, _ = _run_ps(ps, timeout=10.0)
            if rc == 0 and out:
                extra = json.loads(out)
                if isinstance(extra, dict):
                    info.update(extra)
        except Exception:
            pass
    return info


def os_windows(action: str = "list", title: str = "", pid: int = 0) -> dict[str, Any]:
    """List or manipulate desktop windows: list, focus, minimize, maximize, restore, close."""
    act = (action or "list").strip().lower()
    if act != "list":
        paused = _check_paused()
        if paused:
            return {"ok": False, "error": paused}
    rust_res = _run_rust_ctl(["windows", act, title or "", str(int(pid or 0))])
    if rust_res is not None:
        if act != "list":
            action_rules.record(f"os_windows:{act} title={title!r} pid={pid}", action_rules.ALLOW, "", action_rules.current_tier())
        return rust_res
    if os.name != "nt":
        if sys.platform == "darwin" and act == "list":
            try:
                res = subprocess.run(
                    ["osascript", "-e", 'tell application "System Events" to get name of every process whose visible is true'],
                    capture_output=True, text=True, timeout=8.0,
                )
                apps = [x.strip() for x in (res.stdout or "").split(",") if x.strip()]
                return {"ok": True, "windows": [{"title": a, "process": a} for a in apps]}
            except Exception as e:
                return {"ok": False, "error": str(e)}
        return {"ok": False, "error": f"Window action '{act}' is supported on Windows."}

    ps = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$req = [Environment]::GetEnvironmentVariable('MPB_WIN_REQ') | ConvertFrom-Json
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class MPBWinCtl {
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr hWnd, uint Msg, IntPtr wParam, IntPtr lParam);
}
"@
$procs = Get-Process | Where-Object { $_.MainWindowHandle -ne 0 -and $_.MainWindowTitle } |
  Select-Object Id, ProcessName, MainWindowTitle, MainWindowHandle
if ($req.action -eq 'list') {
  $rows = @()
  foreach ($p in $procs) {
    $rows += @{ pid = $p.Id; process = $p.ProcessName; title = $p.MainWindowTitle }
  }
  @{ ok = $true; count = $rows.Count; windows = $rows } | ConvertTo-Json -Depth 4 -Compress
  exit 0
}
$target = $null
foreach ($p in $procs) {
  if ($req.pid -gt 0 -and $p.Id -eq $req.pid) { $target = $p; break }
  if ($req.title -and ($p.MainWindowTitle.ToLower().Contains($req.title.ToLower()) -or $p.ProcessName.ToLower().Contains($req.title.ToLower()))) { $target = $p; break }
}
if (-not $target) {
  @{ ok = $false; error = "No visible window matched title='$($req.title)' pid=$($req.pid)." } | ConvertTo-Json -Compress
  exit 0
}
$h = [IntPtr]$target.MainWindowHandle
switch ($req.action) {
  'focus'    { [void][MPBWinCtl]::ShowWindow($h, 9); [void][MPBWinCtl]::SetForegroundWindow($h) }
  'restore'  { [void][MPBWinCtl]::ShowWindow($h, 9) }
  'minimize' { [void][MPBWinCtl]::ShowWindow($h, 6) }
  'maximize' { [void][MPBWinCtl]::ShowWindow($h, 3) }
  'close'    { [void][MPBWinCtl]::PostMessage($h, 0x0010, [IntPtr]::Zero, [IntPtr]::Zero) }
  default    { @{ ok = $false; error = "Unknown window action: $($req.action)" } | ConvertTo-Json -Compress; exit 0 }
}
@{ ok = $true; action = $req.action; pid = $target.Id; process = $target.ProcessName; title = $target.MainWindowTitle } | ConvertTo-Json -Compress
"""
    try:
        rc, out, err = _run_ps(ps, {"MPB_WIN_REQ": json.dumps({"action": act, "title": title, "pid": int(pid or 0)}, ensure_ascii=False)}, timeout=15.0)
        if act != "list":
            action_rules.record(f"os_windows:{act} title={title!r} pid={pid}", action_rules.ALLOW, "", action_rules.current_tier())
        if rc == 0 and out:
            return json.loads(out)
        return {"ok": False, "error": err or f"PowerShell exited {rc}"}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def os_processes(action: str = "list", query: str = "", pid: int = 0, program: str = "", args: str = "", limit: int = 25) -> dict[str, Any]:
    """List running processes, launch a desktop program/file/URL, or terminate a process by PID."""
    act = (action or "list").strip().lower()
    if act != "list":
        paused = _check_paused()
        if paused:
            return {"ok": False, "error": paused}
    if act == "launch":
        target = (program or "").strip()
        if not target:
            return {"ok": False, "error": "Provide a program name, file path, or URL to launch."}
        try:
            if os.name == "nt" and not args:
                os.startfile(target)  # type: ignore[attr-defined]
                action_rules.record(f"os_processes:launch {target}", action_rules.ALLOW, "", action_rules.current_tier())
                return {"ok": True, "launched": target}
            cmd = [target] + ([a for a in args.split() if a] if args else [])
            p = subprocess.Popen(cmd, creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
            action_rules.record(f"os_processes:launch {' '.join(cmd)}", action_rules.ALLOW, "", action_rules.current_tier())
            return {"ok": True, "launched": target, "pid": p.pid}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    if act == "kill":
        tier = action_rules.current_tier()
        if tier not in ("full", "system"):
            return {"ok": False, "error": f"Terminating processes requires 'full' or 'system' tier (current: '{tier}')."}
        target_pid = int(pid or 0)
        if target_pid <= 0 or target_pid in _PROTECTED_PIDS or target_pid == os.getpid():
            return {"ok": False, "error": f"Refused to terminate protected/invalid PID {target_pid}."}
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(target_pid), "/F"], capture_output=True, text=True, timeout=10.0,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=True)
            else:
                os.kill(target_pid, 15)
            action_rules.record(f"os_processes:kill pid={target_pid}", action_rules.ALLOW, "", tier)
            return {"ok": True, "killed_pid": target_pid}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # Default: list top processes
    cap = max(5, min(int(limit or 25), 80))
    if os.name == "nt":
        ps = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$req = [Environment]::GetEnvironmentVariable('MPB_PROC_REQ') | ConvertFrom-Json
$all = Get-Process | Sort-Object WorkingSet64 -Descending
if ($req.query) {
  $q = $req.query.ToLower()
  $all = $all | Where-Object { $_.ProcessName.ToLower().Contains($q) -or ($_.MainWindowTitle -and $_.MainWindowTitle.ToLower().Contains($q)) }
}
$rows = @()
foreach ($p in ($all | Select-Object -First ([int]$req.limit))) {
  $rows += @{
    pid = $p.Id
    name = $p.ProcessName
    ram_mb = [math]::Round($p.WorkingSet64 / 1MB, 1)
    title = $p.MainWindowTitle
  }
}
@{ ok = $true; count = $rows.Count; processes = $rows } | ConvertTo-Json -Depth 4 -Compress
"""
        try:
            rc, out, err = _run_ps(ps, {"MPB_PROC_REQ": json.dumps({"query": query, "limit": cap}, ensure_ascii=False)}, timeout=15.0)
            if rc == 0 and out:
                return json.loads(out)
            return {"ok": False, "error": err or f"PowerShell exited {rc}"}
        except Exception as e:
            return {"ok": False, "error": str(e)}
    try:
        res = subprocess.run(["ps", "-eo", "pid,comm,rss"], capture_output=True, text=True, timeout=10.0)
        lines = [ln.strip() for ln in res.stdout.splitlines()[1:] if ln.strip()]
        rows = []
        for ln in lines:
            parts = ln.split(None, 2)
            if len(parts) < 3:
                continue
            if query and query.lower() not in parts[1].lower():
                continue
            rows.append({"pid": int(parts[0]), "name": parts[1], "ram_mb": round(int(parts[2]) / 1024, 1)})
        rows.sort(key=lambda r: r["ram_mb"], reverse=True)
        return {"ok": True, "count": len(rows[:cap]), "processes": rows[:cap]}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def os_clipboard(action: str = "read", text: str = "") -> dict[str, Any]:
    """Read or write the OS clipboard (Unicode-safe)."""
    act = (action or "read").strip().lower()
    if act == "write":
        paused = _check_paused()
        if paused:
            return {"ok": False, "error": paused}
    if os.name == "nt":
        if act == "write":
            ps = "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; Set-Clipboard -Value ([Environment]::GetEnvironmentVariable('MPB_CLIP'))"
            rc, _, err = _run_ps(ps, {"MPB_CLIP": text}, timeout=10.0)
            if rc == 0:
                action_rules.record(f"os_clipboard:write len={len(text)}", action_rules.ALLOW, "", action_rules.current_tier())
                return {"ok": True, "chars": len(text)}
            return {"ok": False, "error": err or f"Set-Clipboard exited {rc}"}
        rc, out, err = _run_ps("[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; Get-Clipboard -Raw", timeout=10.0)
        if rc == 0:
            return {"ok": True, "text": out[:20000]}
        return {"ok": False, "error": err or f"Get-Clipboard exited {rc}"}
    if sys.platform == "darwin":
        if act == "write":
            subprocess.run(["pbcopy"], input=text, text=True, timeout=8.0, check=True)
            return {"ok": True, "chars": len(text)}
        res = subprocess.run(["pbpaste"], capture_output=True, text=True, timeout=8.0, check=True)
        return {"ok": True, "text": (res.stdout or "")[:20000]}
    return {"ok": False, "error": "Clipboard access is supported on Windows and macOS."}


def os_notify(title: str, message: str) -> dict[str, Any]:
    """Show a native desktop notification."""
    t = (title or "Micro-Planet Bioscience").strip()[:120]
    m = (message or "").strip()[:400]
    if not m:
        return {"ok": False, "error": "Notification message is empty."}
    if os.name == "nt":
        ps = r"""
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$n = New-Object System.Windows.Forms.NotifyIcon
$n.Icon = [System.Drawing.SystemIcons]::Information
$n.BalloonTipTitle = [Environment]::GetEnvironmentVariable('MPB_NT_TITLE')
$n.BalloonTipText  = [Environment]::GetEnvironmentVariable('MPB_NT_BODY')
$n.Visible = $true
$n.ShowBalloonTip(4000)
Start-Sleep -Milliseconds 300
$n.Dispose()
"""
        try:
            rc, _, err = _run_ps(ps, {"MPB_NT_TITLE": t, "MPB_NT_BODY": m}, timeout=10.0)
            return {"ok": rc == 0, "error": err if rc != 0 else ""}
        except Exception as e:
            return {"ok": False, "error": str(e)}
    if sys.platform == "darwin":
        try:
            subprocess.run(["osascript", "-e", f'display notification {json.dumps(m)} with title {json.dumps(t)}'], timeout=8.0, check=True)
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}
    return {"ok": False, "error": "Desktop notifications are supported on Windows and macOS."}


def os_shell(command: str, cwd: str = "", timeout: int = 60) -> dict[str, Any]:
    """Execute an OS command directly under action_rules (full OS privileges in `system` tier)."""
    paused = _check_paused()
    if paused:
        return {"ok": False, "error": paused}
    cmd = (command or "").strip()
    if not cmd:
        return {"ok": False, "error": "Command is empty."}
    work = Path(cwd).expanduser() if cwd else Path.home()
    if not work.is_dir():
        work = Path.home()
    tier = action_rules.current_tier()
    decision, reason = action_rules.decide(cmd, work, tier=tier)
    action_rules.record(f"os_shell:{cmd[:400]}", decision, reason, tier)
    if decision != action_rules.ALLOW:
        return {"ok": False, "error": action_rules.refusal(reason, tier), "tier": tier}
    secs = max(5, min(int(timeout or 60), 300))
    t0 = time.perf_counter()
    try:
        if os.name == "nt":
            res = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
                 f"[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; {cmd}"],
                cwd=str(work),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=secs,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        else:
            res = subprocess.run(
                ["bash", "-lc", cmd],
                cwd=str(work),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=secs,
            )
        return {
            "ok": res.returncode == 0,
            "returncode": res.returncode,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
            "stdout": (res.stdout or "")[:16000],
            "stderr": (res.stderr or "")[:4000],
            "tier": tier,
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"Command timed out after {secs}s.", "tier": tier}
    except Exception as e:
        return {"ok": False, "error": str(e), "tier": tier}


def recent_audit(limit: int = 20) -> list[dict[str, Any]]:
    """Read the newest OS & command audit decisions from ui_data/action_rules.jsonl."""
    if not action_rules.LOG.exists():
        return []
    try:
        lines = action_rules.LOG.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return []
    out: list[dict[str, Any]] = []
    for ln in reversed(lines[-max(1, min(limit, 100)):]):
        try:
            row = json.loads(ln)
            if isinstance(row, dict):
                out.append(row)
        except ValueError:
            continue
    return out


def status() -> dict[str, Any]:
    tier = action_rules.current_tier()
    return {
        "tier": tier,
        "enabled": tier == "system",
        "paused": is_paused(),
        "platform": platform.system(),
        "rust_native": bool(rust_ctl_path()),
        "capabilities": [
            "os_system_info",
            "os_windows",
            "os_processes",
            "os_clipboard",
            "os_notify",
            "os_shell",
            "uia_desktop_automation",
            "vision_computer_control",
            "browser_automation",
            "rust_ripgrep_search",
        ],
        "recent_audit": recent_audit(15),
    }
