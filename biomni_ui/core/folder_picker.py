"""Choosing a folder with the system's own folder dialog, so a path does not have to be typed. The dialog opens on the computer the app runs on (the person's own desktop); it is not offered
to a page opened from another device."""

from __future__ import annotations

import subprocess
import sys

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

SCRIPT = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Windows.Forms
$owner = New-Object System.Windows.Forms.Form
$owner.TopMost = $true
$owner.ShowInTaskbar = $false
$owner.StartPosition = 'CenterScreen'
$owner.Size = New-Object System.Drawing.Size(1, 1)
$owner.Opacity = 0
$owner.Show()
$d = New-Object System.Windows.Forms.FolderBrowserDialog
$d.Description = $env:BIOMNI_PICK_TITLE
$d.ShowNewFolderButton = $true
if ($env:BIOMNI_PICK_START -and (Test-Path -LiteralPath $env:BIOMNI_PICK_START)) { $d.SelectedPath = $env:BIOMNI_PICK_START }
if ($d.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $d.SelectedPath }
$owner.Close()
"""


def available() -> bool:
    return sys.platform == "win32"


def pick(start: str = "", title: str = "Choose a folder") -> str:
    """The folder the person chose, or "" when they closed the dialog. Raises RuntimeError when the dialog cannot be shown (not Windows, or PowerShell failed)."""
    if not available():
        raise RuntimeError("Choosing a folder with a dialog is available on Windows. Type the path instead.")
    import os

    env = {**os.environ, "BIOMNI_PICK_START": start or "", "BIOMNI_PICK_TITLE": title}
    try:
        done = subprocess.run(["powershell", "-NoProfile", "-STA", "-NonInteractive", "-Command", SCRIPT], capture_output=True, text=True, encoding="utf-8", env=env,
                              creationflags=NO_WINDOW, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise RuntimeError(f"The folder dialog could not be opened ({type(e).__name__}).") from e
    if done.returncode != 0:
        raise RuntimeError("The folder dialog could not be opened: " + ((done.stderr or "").strip().splitlines() or ["no message"])[-1][:160])
    return (done.stdout or "").strip().splitlines()[-1].strip() if (done.stdout or "").strip() else ""
