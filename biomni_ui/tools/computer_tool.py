"""Control of this computer's screen, mouse and keyboard, for the agent. Off unless the user turns "Let the agent control the computer" on.

How the agent works. The loop is the one computer-use agents use: take a screenshot, decide the next action from the picture, act, and
take a new screenshot to check the result. Every action is a step the user can see. Typing and key presses are asked for each time (they
can change anything in the focused window); clicking and the other actions are allowed for the conversation once the user agrees to
computer control for it. Moving the mouse into a screen corner stops the control at once (PyAutoGUI's fail-safe).

The agent works in screen pixels. Its screenshots are saved, and look_at_image reads them; the image size is reported so the coordinates
can be checked against it.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
SHOTS = ROOT / "ui_data" / "computer_shots"
AUDIT = ROOT / "ui_data" / "computer_audit.jsonl"
MAX_TEXT = 500  # characters typed in one step


def _gui() -> Any:
    import pyautogui

    pyautogui.FAILSAFE = True
    pyautogui.PAUSE = 0.15
    return pyautogui


def audit(action: str, detail: str, decision: str) -> None:
    AUDIT.parent.mkdir(parents=True, exist_ok=True)
    with AUDIT.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), "action": action, "detail": detail[:200], "decision": decision}, ensure_ascii=False) + "\n")


def screenshot() -> str:
    try:
        gui = _gui()
        SHOTS.mkdir(parents=True, exist_ok=True)
        path = SHOTS / f"screen-{int(time.time())}.png"
        img = gui.screenshot()
        img.save(path)
        w, h = img.size
        return f"Screenshot saved: {path} (screen {w}x{h} pixels). Look at it with look_at_image; clicks use these pixel positions."
    except Exception as e:
        return f"Screenshot failed: {type(e).__name__}: {str(e)[:200]}"


def _inside(gui: Any, x: int, y: int) -> bool:
    w, h = gui.size()
    return 0 <= int(x) < w and 0 <= int(y) < h


def click(x: int, y: int, button: str = "left", double: bool = False) -> str:
    try:
        gui = _gui()
        if not _inside(gui, x, y):
            return f"That position is off the screen ({gui.size()[0]}x{gui.size()[1]})."
        btn = button if button in ("left", "right", "middle") else "left"
        if double:
            gui.doubleClick(int(x), int(y), button=btn)
        else:
            gui.click(int(x), int(y), button=btn)
        return f"Clicked ({int(x)}, {int(y)}) with the {btn} button{' (double)' if double else ''}."
    except Exception as e:
        return f"Click failed: {type(e).__name__}: {str(e)[:200]}"


def drag(x1: int, y1: int, x2: int, y2: int) -> str:
    try:
        gui = _gui()
        if not (_inside(gui, x1, y1) and _inside(gui, x2, y2)):
            return "A position is off the screen."
        gui.moveTo(int(x1), int(y1))
        gui.dragTo(int(x2), int(y2), duration=0.4, button="left")
        return f"Dragged from ({int(x1)}, {int(y1)}) to ({int(x2)}, {int(y2)})."
    except Exception as e:
        return f"Drag failed: {type(e).__name__}: {str(e)[:200]}"


def scroll(clicks: int, x: int | None = None, y: int | None = None) -> str:
    try:
        gui = _gui()
        if x is not None and y is not None and _inside(gui, x, y):
            gui.moveTo(int(x), int(y))
        gui.scroll(int(clicks))
        return f"Scrolled {int(clicks)} clicks ({'up' if int(clicks) > 0 else 'down'})."
    except Exception as e:
        return f"Scroll failed: {type(e).__name__}: {str(e)[:200]}"


def type_text(text: str) -> str:
    try:
        gui = _gui()
        clipped = str(text)[:MAX_TEXT]
        gui.write(clipped, interval=0.02)
        return f"Typed {len(clipped)} characters where the keyboard focus is."
    except Exception as e:
        return f"Typing failed: {type(e).__name__}: {str(e)[:200]}"


def press(key: str) -> str:
    keys = [k.strip().lower() for k in str(key or "").split("+") if k.strip()]
    if not keys or len(keys) > 3:
        return "Give one key, such as enter, tab, esc, or a combination like ctrl+s (at most three keys)."
    try:
        gui = _gui()
        gui.hotkey(*keys) if len(keys) > 1 else gui.press(keys[0])
        return f"Pressed {'+'.join(keys)}."
    except Exception as e:
        return f"Key press failed: {type(e).__name__}: {str(e)[:200]}"


def wait(seconds: float = 2) -> str:
    s = max(0.2, min(float(seconds or 2), 15.0))
    time.sleep(s)
    return f"Waited {s:g} seconds."


# ---- programs and windows (Windows) ----------------------------------------------------------------------------------------------

# Friendly names of the programs people ask for, and the executable each one is.
PROGRAMS = {
    "word": "WINWORD.EXE", "winword": "WINWORD.EXE", "microsoft word": "WINWORD.EXE",
    "excel": "EXCEL.EXE", "powerpoint": "POWERPNT.EXE", "outlook": "OUTLOOK.EXE",
    "wps": "wps.exe", "notepad": "notepad.exe", "记事本": "notepad.exe", "edge": "msedge.exe", "chrome": "chrome.exe",
}
OFFICE_DIRS = [r"C:\Program Files\Microsoft Office\root\Office16", r"C:\Program Files (x86)\Microsoft Office\root\Office16",
               r"C:\Program Files\Microsoft Office\Office16", r"C:\Program Files (x86)\Microsoft Office\Office16"]


def program_path(name: str) -> str | None:
    """Where a program is: from its friendly name, from the system's App Paths list, from the PATH, or from the usual Office folders."""
    import os
    import shutil

    key = " ".join(str(name or "").lower().split())
    exe = PROGRAMS.get(key) or (key if key.endswith(".exe") else f"{key}.exe")
    found = shutil.which(exe)
    if found:
        return found
    try:
        import winreg

        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                with winreg.OpenKey(hive, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}") as k:
                    value, _ = winreg.QueryValueEx(k, "")
                    if value and os.path.exists(value):
                        return value
            except OSError:
                continue
    except ImportError:
        pass
    for folder in OFFICE_DIRS:
        candidate = os.path.join(folder, exe)
        if os.path.exists(candidate):
            return candidate
    return None


def open_program(name: str) -> str:
    """Starts a program by its name (Word, Excel, Notepad, ...). Returns what was started, or why it could not be."""
    import subprocess

    path = program_path(name)
    if not path:
        return f"No program named {name!r} was found on this computer. Give its full path, or use a program that is installed."
    subprocess.Popen([path], close_fds=True)
    time.sleep(2.5)  # a program takes a moment to show its window
    audit("open_program", name, "start")
    return f"Started {Path(path).name}. Its window should be on the screen; use computer_windows to check it."


def windows() -> list[str]:
    """The titles of the visible windows, top to bottom: to see whether a program has opened and what it shows."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    titles: list[str] = []
    proc_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(hwnd: int, _lparam: int) -> bool:
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            if n > 0:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                titles.append(buf.value)
        return True

    user32.EnumWindows(proc_type(each), 0)
    return titles


def focus(fragment: str) -> str:
    """Brings the window whose title contains the text to the front, so that typing goes into it."""
    import ctypes
    from ctypes import wintypes

    words = " ".join(str(fragment or "").lower().split())
    if not words:
        return "Give part of the window's title."
    user32 = ctypes.windll.user32
    found: list[int] = []
    proc_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(hwnd: int, _lparam: int) -> bool:
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            if n > 0:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                if words in buf.value.lower():
                    found.append(hwnd)
                    return False
        return True

    user32.EnumWindows(proc_type(each), 0)
    if not found:
        return f"No window with “{fragment}” in its title is open."
    user32.ShowWindow(found[0], 9)  # restore it if it is minimised
    user32.SetForegroundWindow(found[0])
    time.sleep(0.4)
    return f"Brought the window “{fragment}” to the front."


def move(x: int, y: int) -> str:
    """Move the mouse to a position without clicking: a menu or tooltip that opens on hover."""
    try:
        gui = _gui()
        if not _inside(gui, x, y):
            return f"That position is off the screen ({gui.size()[0]}x{gui.size()[1]})."
        gui.moveTo(int(x), int(y), duration=0.15)
        time.sleep(0.4)
        return f"Moved the mouse to ({int(x)}, {int(y)}). Take a screenshot to see what opened."
    except Exception as e:
        return f"Move failed: {type(e).__name__}: {str(e)[:200]}"


def zoom(x1: int, y1: int, x2: int, y2: int, scale: float = 2.0) -> str:
    """A closer picture of one part of the screen (small text, an icon, a row of a table), enlarged. The positions are screen pixels, as in the full screenshot."""
    try:
        gui = _gui()
        w, h = gui.size()
        a, b = max(0, min(int(x1), int(x2))), max(0, min(int(y1), int(y2)))
        c, d = min(w, max(int(x1), int(x2))), min(h, max(int(y1), int(y2)))
        if c - a < 8 or d - b < 8:
            return "The region is too small: give two opposite corners at least 8 pixels apart."
        factor = max(1.0, min(float(scale or 2.0), 4.0))
        img = gui.screenshot(region=(a, b, c - a, d - b))
        if factor > 1.0:
            img = img.resize((int((c - a) * factor), int((d - b) * factor)))
        SHOTS.mkdir(parents=True, exist_ok=True)
        path = SHOTS / f"zoom-{int(time.time() * 1000)}.png"
        img.save(path)
        return f"Zoomed picture of ({a}, {b}) to ({c}, {d}) saved: {path} ({img.size[0]}x{img.size[1]} pixels, {factor:g}x). Look at it with look_at_image; positions in it are the region's, not the screen's."
    except Exception as e:
        return f"Zoom failed: {type(e).__name__}: {str(e)[:200]}"


def window_state(fragment: str, state: str) -> str:
    """Maximize, minimize or restore the window whose title contains the text (never closes one)."""
    import ctypes
    from ctypes import wintypes

    code = {"maximize": 3, "minimize": 6, "restore": 9}.get(str(state or "").lower())
    words = " ".join(str(fragment or "").lower().split())
    if not words or code is None:
        return "Give part of the window's title and a state: maximize, minimize or restore."
    user32 = ctypes.windll.user32
    found: list[int] = []
    proc_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(hwnd: int, _lparam: int) -> bool:
        n = user32.GetWindowTextLengthW(hwnd)
        if user32.IsWindowVisible(hwnd) and n > 0:
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            if words in buf.value.lower():
                found.append(hwnd)
                return False
        return True

    user32.EnumWindows(proc_type(each), 0)
    if not found:
        return f"No window with “{fragment}” in its title is open."
    user32.ShowWindow(found[0], code)
    time.sleep(0.4)
    return f"The window “{fragment}” is now {state.lower()}d." if state.lower() != "restore" else f"The window “{fragment}” is restored."


def paste(text: str) -> str:
    """Types any text, including Chinese, by putting it on the clipboard and pressing Ctrl+V. The clipboard is replaced."""
    import base64
    import subprocess

    value = str(text or "")
    if not value or len(value) > MAX_TEXT * 4:
        return f"Give between 1 and {MAX_TEXT * 4} characters."
    encoded = base64.b64encode(value.encode("utf-8")).decode("ascii")
    script = f"$t=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{encoded}')); Set-Clipboard -Value $t"
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True, capture_output=True, timeout=20)
    _gui().hotkey("ctrl", "v")
    audit("paste", str(len(value)) + " characters", "pasted")
    return f"Pasted {len(value)} characters at the keyboard focus."

