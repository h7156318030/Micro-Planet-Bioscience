"""NOTE: the page has a ball of its own that must behave the same as this one: read docs/FLOATING_BALL.md before changing either of them.

The floating ball of the proactive agent: a small round button that stays on the whole screen, above every window, also when the browser is minimised or closed.

What a floating ball is (the Android "floating ball", the iPhone's AssistiveTouch): a small button that lives above all apps, not inside one. It can be dragged anywhere
and stays where it is let go; let go close to a side edge, it clings to that edge, and then, when it has not been used for a few seconds, it turns half transparent and tucks
half of itself behind the edge, so it stays out of the way; it comes out when the pointer is over it. A tap opens the assistant (and a second tap closes it); a right click offers a small menu.
A badge shows that the agent is working.

Here the ball is the same picture as the ball in the page (the page draws it and sends it to the backend: shape, colours, glyph), shown as a layered Windows window with
per-pixel transparency. A tap opens the page's own chat, the very same one as in the workspace (/agent), in a window of its own without address bar or tabs. Without a
browser, or without the web page, it opens a plain chat in Tk that talks to the same backend. The ball keeps its place in ui_data/companion.json. Windows only.

It starts with the app (start.bat, the CLI's start); `--no-companion` leaves it out. It can still be run alone with `python -m biomni_ui.companion`.
"""

from __future__ import annotations

import base64
import json
import os
import queue
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
POSITION = ROOT / "ui_data" / "companion.json"
ORB_IMAGE = ROOT / "ui_data" / "orb.png"  # the ball as the page draws it (PUT /api/orb-image)
WEB = f"http://localhost:{os.environ.get('BIOMNI_WEB_PORT', '3001').strip() or '3001'}"
MUTEX = "Biomni.FloatingBall"  # held by the running ball: a second start leaves, and the page can tell that the ball is on
CHAT_TITLE = "Micro-Planet Bioscience Agent"  # the title of the page /agent, by which its window is found
EDGE_PULL = 28  # a ball let go this close to a side edge clings to it; anywhere else it stays exactly where it was let go
TUCK_AFTER = 3.0  # seconds without the pointer on the ball before it tucks half behind the screen edge
DIM_ALPHA = 150  # how see-through the ball is while it is not in use (255 is solid)
TUCK_SHARE = 0.55  # how much of the ball goes behind the edge
WEB_CHAT_W, WEB_CHAT_H = 440, 690  # the chat window, in the units of the screen the ball is placed in
API = f"http://127.0.0.1:{os.environ.get('BIOMNI_API_PORT', '8765').strip() or '8765'}"
PROJECT = "quick"
ICON = 56  # the icon's size in pixels, as the page's ball
PAD = 8  # room around the round icon for its shadow: the window is a little larger than the icon
CHAT_W, CHAT_H = 380, 540  # the page's chat window
ACCENT = "#2b6b5a"  # the page's accent colour (light theme)
ACCENT_RGBA = (0x2B, 0x6B, 0x5A, 255)
VOICE_RGBA = (0x1F, 0xB8, 0x8E, 255)  # the teal dot while a voice conversation is on
BADGE_RGBA = (0xD9, 0xA4, 0x41, 255)  # the amber dot while the agent works
PAPER = "#f0ede6"
INK = "#1e1c17"
POLL_MS = 1500
# the star of the page's icon set, in its own 24-unit grid; on the 56-pixel ball it is 22 pixels wide, as on the page
STAR = [(12, 3.8), (14.5, 8.9), (20.1, 9.7), (16.1, 13.6), (17, 19.2), (12, 16.6), (7, 19.2), (7.9, 13.6), (3.9, 9.7), (9.5, 8.9)]
STAR_UNIT = 22 / 24  # one unit of the star's grid, in pixels on the 56-pixel ball (the page's star is 22 pixels across the ball's 24 units)

# Win32 constants (the window of the icon)
WS_POPUP = 0x80000000
WS_EX_TOPMOST, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE, WS_EX_LAYERED = 0x8, 0x80, 0x08000000, 0x80000
GWL_EXSTYLE = -20
SW_SHOWNOACTIVATE = 4
SW_HIDE = 0
SM_CXSCREEN, SM_CYSCREEN = 0, 1
ULW_ALPHA, AC_SRC_OVER, AC_SRC_ALPHA = 0x2, 0x0, 0x1
BI_RGB, DIB_RGB_COLORS = 0, 0


# ---- the parts that do not need a window (tested on their own) -------------------------------------------------------------------

def clamp_position(x: int, y: int, screen_w: int, screen_h: int, size: int = ICON) -> tuple[int, int]:
    """Keeps the icon on the screen: a saved place off the edge (a screen was unplugged) is brought back."""
    return max(0, min(int(x), max(0, screen_w - size))), max(0, min(int(y), max(0, screen_h - size)))


# A voice conversation lives in the chat window's page (the microphone and the speaker are the page's): closing the window would end it. While one is on, the page says so
# (PUT /api/companion/voice, every few seconds: a page that has gone away stops saying it, and the flag runs out), and the window is put away instead of closed (hidden: the
# page, and the voice with it, goes on), a tap on the ball brings it back. The backend keeps this small state; the ball reads it from GET /api/companion.
VOICE_TTL = 15.0  # seconds a "voice is on" lasts without the page saying it again
_voice = {"until": 0.0, "hide_seq": 0}


def set_voice(on: bool) -> None:
    _voice["until"] = time.monotonic() + VOICE_TTL if on else 0.0


def voice_on() -> bool:
    return time.monotonic() < _voice["until"]


def request_hide() -> int:
    """The chat window's own button 'keep talking in the background': the ball puts the window away. Returns the request's number (the ball acts once on each number)."""
    _voice["hide_seq"] += 1
    return _voice["hide_seq"]


def hide_seq() -> int:
    return int(_voice["hide_seq"])


def tap_action(exists: bool, visible: bool, in_front: bool, iconic: bool, voice: bool) -> str:
    """What a tap on the ball does to the chat window: "open" (there is none), "show" (it is hidden), "front" (it is behind something or minimised), or, when it is in front, "close" —
    or, while a voice conversation is on, "hide" (closing would end the conversation)."""
    if not exists:
        return "open"
    if not visible:
        return "show"
    if in_front and not iconic:
        return "hide" if voice else "close"
    return "front"


def settle(x: int, y: int, screen_w: int, screen_h: int, size: int = ICON) -> tuple[int, int, str | None]:
    """Where a released ball stays: exactly where it was let go (kept on the screen), except that close to the left or right edge it clings to that edge.
    Returns the place and the edge it clings to, if any."""
    x, y = clamp_position(x, y, screen_w, screen_h, size)
    if x <= EDGE_PULL:
        return 0, y, "left"
    if x >= screen_w - size - EDGE_PULL:
        return max(0, screen_w - size), y, "right"
    return x, y, None


def side_of(x: int, screen_w: int, size: int = ICON) -> str | None:
    """Which edge a place is against, if any (a ball saved there is tucked in again after a start)."""
    if x <= 0:
        return "left"
    if x >= screen_w - size:
        return "right"
    return None


def tucked_offset(side: str | None, size: int = ICON) -> int:
    """How far a tucked ball is moved sideways: out through its edge, so that half of it is hidden."""
    if side == "left":
        return -int(size * TUCK_SHARE)
    if side == "right":
        return int(size * TUCK_SHARE)
    return 0


def save_orb_image(data_url: str) -> None:
    """Keeps the picture of the ball that the page sent: a PNG of a sensible size, nothing else."""
    head, _, body = data_url.partition(",")
    if head != "data:image/png;base64":
        raise ValueError("The picture must be a PNG data URL.")
    try:
        raw = base64.b64decode(body, validate=True)
    except ValueError as e:
        raise ValueError("The picture is not valid base64.") from e
    if len(raw) > 400_000 or raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR":
        raise ValueError("The picture is not a PNG of a usable size.")
    width, height = struct.unpack(">II", raw[16:24])
    if not (16 <= width <= 1024 and 16 <= height <= 1024):
        raise ValueError("The picture's size is out of range.")
    ORB_IMAGE.parent.mkdir(parents=True, exist_ok=True)
    import uuid as _uuid

    tmp = ORB_IMAGE.with_name(f"orb.{_uuid.uuid4().hex[:8]}.tmp")
    try:
        tmp.write_bytes(raw)
        os.replace(tmp, ORB_IMAGE)
    except OSError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def load_orb_picture() -> Any:
    """The ball's picture as an RGBA image, or None while the page has not sent one (the star in a green disc is drawn then)."""
    try:
        from PIL import Image

        with Image.open(ORB_IMAGE) as img:
            return img.convert("RGBA").copy()
    except Exception:  # noqa: BLE001 - a missing or damaged file is the same: the default ball
        return None


def render_icon(busy: bool = False, picture: Any = None, voice: bool = False) -> Any:
    """The icon as an RGBA image with a transparent surround of PAD pixels: the round accent button, the white star, a soft shadow under
    the button, and an amber dot at its top right while the agent is busy. It is drawn at four times the size and scaled down, so the
    edges are smooth."""
    from PIL import Image, ImageDraw, ImageFilter

    s = 4
    box = ICON + 2 * PAD
    big = Image.new("RGBA", (box * s, box * s), (0, 0, 0, 0))
    shadow = Image.new("RGBA", big.size, (0, 0, 0, 0))
    if picture is not None:
        # the page's own ball: its outline (whatever the shape) casts the shadow, then the picture itself is laid on top
        face = picture.resize((ICON * s, ICON * s), Image.Resampling.LANCZOS)
        mask = Image.new("RGBA", big.size, (12, 20, 17, 0))
        mask.paste((12, 20, 17, 120), (PAD * s, (PAD + 3) * s), face.getchannel("A"))
        big = Image.alpha_composite(big, mask.filter(ImageFilter.GaussianBlur(2.5 * s)))
        big.alpha_composite(face, (PAD * s, PAD * s))
        d = ImageDraw.Draw(big)
    else:
        ImageDraw.Draw(shadow).ellipse([(PAD + 1) * s, (PAD + 3) * s, (PAD + ICON - 1) * s, (PAD + ICON + 3) * s], fill=(12, 20, 17, 120))
        big = Image.alpha_composite(big, shadow.filter(ImageFilter.GaussianBlur(2.5 * s)))
        d = ImageDraw.Draw(big)
        d.ellipse([PAD * s, PAD * s, (PAD + ICON) * s - 1, (PAD + ICON) * s - 1], fill=ACCENT_RGBA)
        d.ellipse([(PAD + 1) * s, (PAD + 1) * s, (PAD + ICON - 1) * s, (PAD + ICON - 1) * s], outline=(255, 255, 255, 38), width=s)
        cx = cy = (PAD + ICON / 2) * s
        unit = STAR_UNIT * s
        d.polygon([v for x, y in STAR for v in (cx + (x - 12) * unit, cy + (y - 12) * unit)], fill=(255, 255, 255, 255))
    if busy:
        r, bx, by = 6.5 * s, (PAD + ICON - 9) * s, (PAD + 9) * s
        d.ellipse([bx - r - 1.5 * s, by - r - 1.5 * s, bx + r + 1.5 * s, by + r + 1.5 * s], fill=(255, 255, 255, 255))
        d.ellipse([bx - r, by - r, bx + r, by + r], fill=BADGE_RGBA)
    if voice:  # a voice conversation is on: a white-ringed teal dot at the bottom right (the amber one, at the top right, is "working")
        r, vx, vy = 6.5 * s, (PAD + ICON - 9) * s, (PAD + ICON - 9) * s
        d.ellipse([vx - r - 1.5 * s, vy - r - 1.5 * s, vx + r + 1.5 * s, vy + r + 1.5 * s], fill=(255, 255, 255, 255))
        d.ellipse([vx - r, vy - r, vx + r, vy + r], fill=VOICE_RGBA)
    return big.resize((box, box), Image.Resampling.LANCZOS)


def premultiplied_bgra(img: Any) -> bytes:
    """The image as the pixels a layered window takes: blue, green, red, alpha per pixel, colour multiplied by alpha."""
    from PIL import Image, ImageChops

    r, g, b, a = img.split()
    return Image.merge("RGBA", (ImageChops.multiply(b, a), ImageChops.multiply(g, a), ImageChops.multiply(r, a), a)).tobytes()


def load_position() -> tuple[int, int] | None:
    try:
        data = json.loads(POSITION.read_text(encoding="utf-8"))
        return int(data["x"]), int(data["y"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save_position(x: int, y: int) -> None:
    POSITION.parent.mkdir(parents=True, exist_ok=True)
    POSITION.write_text(json.dumps({"x": int(x), "y": int(y)}), encoding="utf-8")


def lines_of(view: dict[str, Any]) -> list[tuple[str, str]]:
    """The chat as (who, text) pairs: the researcher's words, and what the agent answered (a task's answer once it has ended)."""
    out: list[tuple[str, str]] = []
    for m in view.get("messages") or []:
        meta = m.get("meta") or {}
        task = meta.get("task") or {}
        text = (task.get("summary") or task.get("answer") or m.get("text") or "").strip()  # the agent's own report of a finished task, not its answer repeated
        if task and task.get("state") in ("running", "queued") and not task.get("answer"):
            text = "正在处理。"
        if text:
            out.append(("me" if m.get("role") == "user" else "agent", text))
    return out


def running(view: dict[str, Any]) -> bool:
    return any(((m.get("meta") or {}).get("task") or {}).get("state") in ("running", "queued") for m in view.get("messages") or [])


# ---- the backend ------------------------------------------------------------------------------------------------------------------

def _request(method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_state() -> dict[str, Any]:
    """What the backend says about the ball: where Settings wants it ("mode"), whether a voice conversation is on in the chat window, and the number of the last request to put
    the window away."""
    return _request("GET", "/api/companion")


def fetch_mode() -> str | None:
    """Where Settings wants the ball: "desktop", "page" or "off" (None when the backend does not answer: the ball stays as it is)."""
    mode = fetch_state().get("mode")
    return mode if mode in ("desktop", "page", "off") else None


def fetch_view(thread_id: str | None = None) -> dict[str, Any]:
    if thread_id:
        return _request("GET", f"/api/assistant/thread?project_id={PROJECT}&thread_id={thread_id}")
    return _request("GET", f"/api/assistant?project_id={PROJECT}")


def send(text: str, thread_id: str | None) -> dict[str, Any]:
    return _request("POST", "/api/assistant/messages", {"project_id": PROJECT, "text": text, "thread_id": thread_id})


def new_thread() -> dict[str, Any]:
    return _request("POST", "/api/assistant/threads", {"project_id": PROJECT, "text": "", "thread_id": None})


# ---- the icon's window (Windows) -------------------------------------------------------------------------------------------------

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

    class POINT(ctypes.Structure):
        _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

    class SIZE(ctypes.Structure):
        _fields_ = [("cx", wintypes.LONG), ("cy", wintypes.LONG)]

    class BLENDFUNCTION(ctypes.Structure):
        _fields_ = [("BlendOp", wintypes.BYTE), ("BlendFlags", wintypes.BYTE), ("SourceConstantAlpha", wintypes.BYTE), ("AlphaFormat", wintypes.BYTE)]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                    ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
                    ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]

    class BITMAPINFO(ctypes.Structure):
        _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 1)]

    user32.CreateWindowExW.restype = ctypes.c_void_p
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int, ctypes.c_int,
                                       ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    user32.GetDC.restype = ctypes.c_void_p
    user32.GetDC.argtypes = [ctypes.c_void_p]
    user32.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_ushort
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.GetSystemMetrics.restype = ctypes.c_int
    user32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
    user32.DestroyWindow.argtypes = [ctypes.c_void_p]
    user32.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
    user32.GetWindowLongW.restype = wintypes.LONG
    user32.UpdateLayeredWindow.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(POINT), ctypes.POINTER(SIZE), ctypes.c_void_p,
                                           ctypes.POINTER(POINT), wintypes.DWORD, ctypes.POINTER(BLENDFUNCTION), wintypes.DWORD]
    user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
    user32.CreatePopupMenu.restype = ctypes.c_void_p
    user32.AppendMenuW.argtypes = [ctypes.c_void_p, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
    user32.TrackPopupMenu.argtypes = [ctypes.c_void_p, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
    user32.DestroyMenu.argtypes = [ctypes.c_void_p]
    user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
    user32.PostMessageW.argtypes = [ctypes.c_void_p, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
    user32.IsIconic.argtypes = [ctypes.c_void_p]
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    user32.GetWindowTextW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR, ctypes.c_int]
    user32.SetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.LONG]
    user32.SetLayeredWindowAttributes.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.BYTE, wintypes.DWORD]
    user32.GetClassNameW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.RECT)]
    user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, ctypes.c_void_p, ctypes.c_void_p)
    HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, ctypes.c_size_t, ctypes.c_ssize_t)
    user32.SetWindowsHookExW.restype = ctypes.c_void_p
    user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, ctypes.c_void_p, wintypes.DWORD]
    user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
    user32.CallNextHookEx.restype = ctypes.c_ssize_t
    user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_size_t, ctypes.c_ssize_t]
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetModuleHandleW.restype = ctypes.c_void_p
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]

    class MSLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [("pt", POINT), ("mouseData", wintypes.DWORD), ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class KBDLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]
    user32.EnumWindows.argtypes = [WNDENUMPROC, ctypes.c_void_p]
    gdi32.CreateCompatibleDC.restype = ctypes.c_void_p
    gdi32.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
    gdi32.CreateDIBSection.restype = ctypes.c_void_p
    gdi32.CreateDIBSection.argtypes = [ctypes.c_void_p, ctypes.POINTER(BITMAPINFO), wintypes.UINT, ctypes.POINTER(ctypes.c_void_p),
                                       ctypes.c_void_p, wintypes.DWORD]
    gdi32.SelectObject.restype = ctypes.c_void_p
    gdi32.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
    gdi32.DeleteDC.argtypes = [ctypes.c_void_p]

VK_LBUTTON, VK_RBUTTON = 0x01, 0x02
TPM_RETURNCMD, TPM_NONOTIFY, TPM_RIGHTBUTTON = 0x100, 0x80, 0x2
MF_STRING = 0x0
WM_CLOSE, WM_NULL = 0x10, 0x0
SW_RESTORE = 9
SWP_NOZORDER, SWP_NOACTIVATE = 0x4, 0x10
WH_KEYBOARD_LL, WH_MOUSE_LL = 13, 14
WM_LBUTTONDOWN, WM_LBUTTONUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x201, 0x202, 0x104, 0x105
VK_F4, LLKHF_ALTDOWN = 0x73, 0x20
CLOSE_W, CLOSE_H = 50, 36  # the chat window's close button: this wide and this high from its top right corner, in the screen units the ball works in (generous: it includes the border)
LWA_ALPHA = 0x2


def find_browser() -> str | None:
    """A Chromium browser that can show a page as an app window (no address bar, no tabs): Chrome if it is installed, otherwise Edge, which Windows has."""
    names = ("chrome.exe", "msedge.exe")
    if sys.platform == "win32":
        import winreg

        for name in names:
            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    with winreg.OpenKey(hive, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{name}") as key:
                        path = winreg.QueryValue(key, None)
                except OSError:
                    continue
                if path and Path(path).exists():
                    return path
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")):
        for rel in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe"):
            if base and (Path(base) / rel).exists():
                return str(Path(base) / rel)
    return None


def is_running() -> bool:
    """Whether the floating ball is on the screen (it holds a named mutex while it runs)."""
    if sys.platform != "win32":
        return False
    kernel32 = ctypes.windll.kernel32
    kernel32.OpenMutexW.restype = ctypes.c_void_p
    handle = kernel32.OpenMutexW(0x00100000, False, MUTEX)  # SYNCHRONIZE
    if not handle:
        return False
    kernel32.CloseHandle(ctypes.c_void_p(handle))
    return True


def ensure_running() -> bool:
    """Starts the floating ball if it is not on the screen: the backend calls this when it starts, so a restart of the backend alone brings the ball back too.
    Not when BIOMNI_NO_COMPANION is set (the CLI's --no-companion). Returns whether a ball was started."""
    if sys.platform != "win32" or os.environ.get("BIOMNI_NO_COMPANION") or is_running():
        return False
    try:
        subprocess.Popen([sys.executable, "-m", "biomni_ui.companion"], cwd=str(ROOT), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW)
    except OSError:
        return False
    return True


def web_is_up() -> bool:
    """Whether the web server answers. Asked on every tap, so it must be instant: a plain connection to the port, on the address the server listens on. (It once asked
    for `localhost`, which Windows tries on IPv6 first: 1.5 seconds lost on every tap, with the whole ball frozen meanwhile.)"""
    try:
        socket.create_connection(("127.0.0.1", int(WEB.rsplit(":", 1)[1])), timeout=0.3).close()
        return True
    except (OSError, ValueError):
        return False


def chat_window(hidden_too: bool = False) -> int | None:
    """The window of the page's chat, if it is open: the visible top-level window whose title is CHAT_TITLE (also a hidden one, when hidden_too: it is put away, not closed)."""
    found: list[int] = []

    def visit(hwnd: Any, _lparam: Any) -> bool:
        if hwnd and (hidden_too or user32.IsWindowVisible(hwnd)):
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf, 256)
            if CHAT_TITLE in buf.value:
                found.append(int(hwnd))
        return True

    user32.EnumWindows(WNDENUMPROC(visit), None)
    return found[0] if found else None


def browser_windows() -> set[int]:
    """Every top-level window of a Chromium browser (visible or not): the set before and after the chat window is asked for tells which window is the new one."""
    found: set[int] = set()

    def visit(hwnd: Any, _lparam: Any) -> bool:
        buf = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, buf, 64)
        if buf.value == "Chrome_WidgetWin_1":
            found.add(int(hwnd))
        return True

    user32.EnumWindows(WNDENUMPROC(visit), None)
    return found


def place_new_window(before: set[int], x: int, y: int, w: int, h: int, give_up: float = 4.0) -> int | None:
    """Puts the browser's new window where it belongs, without it ever being seen anywhere else. The browser makes the window hidden, then shows it where it remembers it was
    last (it ignores the position it is told on its command line once it is running), and a window moved only after that is seen jumping. So the moment the window exists it is
    made fully transparent, moved, and kept in place until the browser has shown it and stopped moving it; only then is it made solid again. Runs on its own thread.
    Returns the window, or None if none appeared."""
    # Windows sleeps in steps of about 15 ms unless asked for finer ones: asked for 1 ms here, so the looks below really are a millisecond apart.
    ctypes.windll.winmm.timeBeginPeriod(1)
    try:
        return _place_new_window(before, x, y, w, h, give_up)
    finally:
        ctypes.windll.winmm.timeEndPeriod(1)


def _veil(hwnd: int, on: bool) -> None:
    """Fully transparent (on) or solid (off). The window keeps its layered style afterwards: at full strength it looks and works as before."""
    if on:
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, user32.GetWindowLongW(hwnd, GWL_EXSTYLE) | WS_EX_LAYERED)
        user32.SetLayeredWindowAttributes(hwnd, 0, 0, LWA_ALPHA)
    else:
        user32.SetLayeredWindowAttributes(hwnd, 0, 255, LWA_ALPHA)


def _place_new_window(before: set[int], x: int, y: int, w: int, h: int, give_up: float) -> int | None:
    deadline = time.monotonic() + give_up
    rect = wintypes.RECT()
    while time.monotonic() < deadline:
        for hwnd in browser_windows() - before:
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            if rect.right - rect.left < 200 or rect.bottom - rect.top < 200:  # a tooltip or a menu of the browser, not the chat window
                continue
            _veil(hwnd, True)
            user32.SetWindowPos(hwnd, None, x, y, w, h, SWP_NOZORDER | SWP_NOACTIVATE)
            end = time.monotonic() + 3.0
            steady_since = None
            try:
                while time.monotonic() < end:
                    time.sleep(0.001)
                    user32.GetWindowRect(hwnd, ctypes.byref(rect))
                    if abs(rect.left - x) > 3 or abs(rect.top - y) > 3:
                        user32.SetWindowPos(hwnd, None, x, y, w, h, SWP_NOZORDER | SWP_NOACTIVATE)
                        steady_since = None
                    elif user32.IsWindowVisible(hwnd):
                        steady_since = steady_since or time.monotonic()
                        if time.monotonic() - steady_since > 0.08:  # shown, and not moved for a moment: it is where it belongs
                            break
            finally:
                _veil(hwnd, False)
            return hwnd
        time.sleep(0.001)
    return None


def bring_to_front(hwnd: int) -> None:
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    user32.keybd_event(0x12, 0, 0, 0)  # a tap on Alt lets this program take the front (Windows refuses it to a program that has had no input)
    user32.SetForegroundWindow(hwnd)
    user32.keybd_event(0x12, 0, 2, 0)


def in_close_button(x: int, y: int, left: int, top: int, right: int, bottom: int) -> bool:
    """Whether a point on the screen is on the close button of a window with this rectangle (the button sits at the top right corner of the title bar)."""
    return right - CLOSE_W <= x <= right and top <= y <= min(top + CLOSE_H, bottom)


# The guard below watches the machine's mouse and keyboard input (two low-level hooks), which is a heavy thing to do: it is OFF unless BIOMNI_CLOSE_GUARD=1 is set for the ball.
# Off, a close of the chat window while talking is only asked about ("leave this page?" in the page), and the window's "keep going in the background" button and a tap on the
# ball put it away.
CLOSE_GUARD_ON = os.environ.get("BIOMNI_CLOSE_GUARD") == "1"


class CloseGuard:
    """While a voice conversation is on (or a reply is being read aloud), closing the chat window would end it: the microphone and the speaker are the page's. A browser window cannot
    be asked not to close, so this watches the input instead (two low-level hooks of this process, installed only while it matters): a click on the chat window's close button,
    and Alt+F4 while it is in front, are swallowed, and the window is put away instead (`hide_requested`; the ball hides it on its own loop). The conversation goes on in the hidden
    window, and a tap on the ball brings it back. The page asks "leave this page?" as a second line of defence, for a close the hooks do not see (the taskbar)."""

    def __init__(self) -> None:
        self.running = False
        self.hide_requested = False
        self._hooks: list[int] = []
        self._mouse = HOOKPROC(self._on_mouse)  # kept: a hook whose callback is collected would crash the process
        self._keys = HOOKPROC(self._on_key)

    def _chat_in_front(self) -> int | None:
        hwnd = chat_window()
        return hwnd if hwnd is not None and hwnd == user32.GetForegroundWindow() else None

    def _on_mouse(self, code: int, wparam: int, lparam: int) -> int:
        try:
            if code == 0 and wparam in (WM_LBUTTONDOWN, WM_LBUTTONUP):
                info = ctypes.cast(lparam, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                hwnd = self._chat_in_front()
                if hwnd is not None:
                    r = wintypes.RECT()
                    user32.GetWindowRect(hwnd, ctypes.byref(r))
                    if in_close_button(info.pt.x, info.pt.y, r.left, r.top, r.right, r.bottom):
                        if wparam == WM_LBUTTONUP:
                            self.hide_requested = True
                        return 1  # swallowed: the browser never sees the click
        except Exception:  # noqa: BLE001 - nothing may escape into the system's input path
            pass
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def _on_key(self, code: int, wparam: int, lparam: int) -> int:
        try:
            if code == 0 and wparam in (WM_SYSKEYDOWN, WM_SYSKEYUP):
                info = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if info.vkCode == VK_F4 and info.flags & LLKHF_ALTDOWN and self._chat_in_front() is not None:
                    if wparam == WM_SYSKEYDOWN:
                        self.hide_requested = True
                    return 1
        except Exception:  # noqa: BLE001
            pass
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def start(self) -> bool:
        if self.running:
            return True
        module = kernel32.GetModuleHandleW(None)
        mouse = user32.SetWindowsHookExW(WH_MOUSE_LL, self._mouse, module, 0)
        keys = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._keys, module, 0)
        self._hooks = [h for h in (mouse, keys) if h]
        self.running = len(self._hooks) == 2
        if not self.running:
            self.stop()
        return self.running

    def stop(self) -> None:
        for h in self._hooks:
            user32.UnhookWindowsHookEx(h)
        self._hooks = []
        self.running = False
        self.hide_requested = False


def chat_place(ball_x: int, ball_y: int, screen_w: int, screen_h: int) -> tuple[int, int]:
    """Where the chat window goes: beside the ball, on the side that has room, and on the screen."""
    left = ball_x - WEB_CHAT_W - 12 if ball_x - WEB_CHAT_W - 12 >= 0 else ball_x + ICON + 12
    top = min(max(0, ball_y + ICON - WEB_CHAT_H), max(0, screen_h - WEB_CHAT_H - 48))
    return max(0, min(left, screen_w - WEB_CHAT_W)), top


class LayeredIcon:
    """The icon's window (Windows): a layered window with per-pixel alpha, so the shadow is soft and the surround is see-through; clicks on
    the surround reach the windows below. The window takes no messages. Its owner polls the mouse (poll, every few milliseconds) and works
    out the click, the drag and the right click from the screen. That needs no callback into the window system, so it stays safe inside
    the Tk loop."""

    def __init__(self, x: int, y: int, on_click: Callable[[], None], on_right: Callable[[], None], on_move: Callable[[int, int], None],
                 on_release: Callable[[int, int], None], picture: Any = None) -> None:
        self.pos = (x, y)  # the round icon's top-left corner on the screen
        self.picture = picture  # the page's ball, as a picture (None: the default star in a green disc)
        self.screen = (user32.GetSystemMetrics(SM_CXSCREEN), user32.GetSystemMetrics(SM_CYSCREEN))
        self.side = side_of(x, self.screen[0])  # the edge the ball lies against, if any
        self.tucked = False  # half of the ball is behind that edge
        self.dim = False  # the ball is half transparent (not in use)
        self.hold = False  # the assistant is open: the ball stays out and solid
        self.shown = True  # Settings can send the ball elsewhere (only the page, or off): then it is not on the desktop
        self.last_active = time.monotonic()
        self.busy = False
        self.voice = False  # a voice conversation is on (a dot on the ball)
        self.drag: tuple[int, int, int, int] | None = None
        self.moved = False
        self.was_down = False
        self.callbacks = (on_click, on_right, on_move, on_release)
        self.size = ICON + 2 * PAD
        self._pixels: dict[tuple[bool, bool], bytes] = {}
        self.hwnd = user32.CreateWindowExW(WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_TOPMOST | WS_EX_NOACTIVATE, "STATIC", "", WS_POPUP,
                                           x - PAD, y - PAD, self.size, self.size, None, None, None, None)
        if not self.hwnd:
            raise OSError(ctypes.get_last_error(), "the icon window could not be created")
        self.paint()
        user32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)

    @property
    def view_x(self) -> int:
        """Where the ball is seen: its place, moved out through its edge while it is tucked."""
        return self.pos[0] + (tucked_offset(self.side) if self.tucked else 0)

    def set_picture(self, picture: Any) -> None:
        self.picture = picture
        self._pixels.clear()
        self.paint()

    def paint(self) -> None:
        key = (self.busy, self.voice)
        if key not in self._pixels:
            self._pixels[key] = premultiplied_bgra(render_icon(self.busy, self.picture, self.voice))
        data = self._pixels[key]
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = self.size
        bmi.bmiHeader.biHeight = -self.size  # rows from the top
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = BI_RGB
        screen = user32.GetDC(None)
        mem = gdi32.CreateCompatibleDC(screen)
        bits = ctypes.c_void_p()
        bmp = gdi32.CreateDIBSection(mem, ctypes.byref(bmi), DIB_RGB_COLORS, ctypes.byref(bits), None, 0)
        old = gdi32.SelectObject(mem, bmp)
        ctypes.memmove(bits.value, data, len(data))
        dst = POINT(self.view_x - PAD, self.pos[1] - PAD)
        src = POINT(0, 0)
        size = SIZE(self.size, self.size)
        blend = BLENDFUNCTION(AC_SRC_OVER, 0, DIM_ALPHA if self.dim else 255, AC_SRC_ALPHA)
        user32.UpdateLayeredWindow(self.hwnd, screen, ctypes.byref(dst), ctypes.byref(size), mem, ctypes.byref(src), 0,
                                   ctypes.byref(blend), ULW_ALPHA)
        gdi32.SelectObject(mem, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mem)
        user32.ReleaseDC(None, screen)

    def move_to(self, x: int, y: int) -> None:
        self.pos = (x, y)
        self.paint()

    def set_voice(self, voice: bool) -> None:
        if voice != self.voice:
            self.voice = voice
            self.paint()

    def set_busy(self, busy: bool) -> None:
        if busy != self.busy:
            self.busy = busy
            self.paint()

    def set_shown(self, shown: bool) -> None:
        if shown != self.shown:
            self.shown = shown
            if self.drag is not None and not shown:
                self.drag = None
            user32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE if shown else SW_HIDE)

    def inside(self, x: int, y: int) -> bool:
        """Whether a point on the screen is on the round icon (not on its surround)."""
        if not self.shown:
            return False
        r = ICON / 2
        return (x - self.view_x - r) ** 2 + (y - self.pos[1] - r) ** 2 <= r * r

    def extended_style(self) -> int:
        return int(user32.GetWindowLongW(self.hwnd, GWL_EXSTYLE))

    def poll(self) -> None:
        """Called by the window's loop. A press on the icon and a release without a move is a click; a press that moves drags the icon;
        a right click on the icon is reported as well. A press and a release between two polls still counts (the tap bit)."""
        cur = POINT()
        user32.GetCursorPos(ctypes.byref(cur))
        state = user32.GetAsyncKeyState(VK_LBUTTON)
        down, tapped = bool(state & 0x8000), bool(state & 0x1)
        on_click, on_right, on_move, on_release = self.callbacks
        hover = self.inside(cur.x, cur.y)
        now = time.monotonic()
        if hover or self.drag is not None or self.hold:
            self.last_active = now
        if (down or tapped) and not self.was_down and self.drag is None and hover:
            self.drag = (cur.x, cur.y, self.pos[0], self.pos[1])
            self.moved = False
            if self.tucked or self.dim:  # pressed while half hidden: it comes fully out at once
                self.tucked = self.dim = False
                self.paint()
        if self.drag is not None:
            x0, y0, px, py = self.drag
            if down:
                if not self.moved and abs(cur.x - x0) + abs(cur.y - y0) > 3:
                    self.moved = True
                if self.moved:
                    x, y = clamp_position(px + cur.x - x0, py + cur.y - y0, user32.GetSystemMetrics(SM_CXSCREEN),
                                          user32.GetSystemMetrics(SM_CYSCREEN))
                    if (x, y) != self.pos:
                        self.move_to(x, y)
                        on_move(x, y)
            else:
                moved = self.moved
                self.drag = None
                if moved:
                    # let go: it stays where it is (it only clings to a side edge it was let go beside)
                    x, y, self.side = settle(self.pos[0], self.pos[1], *self.screen)
                    self.last_active = now
                    self.move_to(x, y)
                    on_release(x, y)
                else:
                    on_click()
        # not in use for a while: half transparent, and tucked half behind the edge it lies against; the pointer over it brings it out
        idle = now - self.last_active > TUCK_AFTER and self.drag is None and not self.hold
        want_tuck = idle and self.side is not None
        want_dim = idle
        if (want_tuck, want_dim) != (self.tucked, self.dim):
            self.tucked, self.dim = want_tuck, want_dim
            self.paint()
        self.was_down = down
        if user32.GetAsyncKeyState(VK_RBUTTON) & 0x1 and self.inside(cur.x, cur.y):
            on_right()

    def close(self) -> None:
        if self.hwnd:
            user32.DestroyWindow(self.hwnd)
            self.hwnd = None


# ---- the windows -----------------------------------------------------------------------------------------------------------------

class Companion:
    def __init__(self, root: Any) -> None:
        import tkinter as tk

        self.tk = tk
        self.root = root
        self.thread_id: str | None = None
        self.drag_from: tuple[int, int] | None = None
        self.chat: Any = None
        self.results: queue.Queue = queue.Queue()  # what the background threads fetched, handled on the window's own loop
        self.closing = False
        root.withdraw()  # the icon has its own window (LayeredIcon); Tk shows only the chat
        screen_w, screen_h = root.winfo_screenwidth(), root.winfo_screenheight()
        x, y = clamp_position(*(load_position() or (screen_w - ICON, screen_h - ICON - 96)), screen_w, screen_h)
        self.picture_stamp = self._stamp()
        self.icon = LayeredIcon(x, y, on_click=self.on_tap, on_right=self.menu, on_move=lambda ix, iy: self.place_chat(),
                                on_release=save_position, picture=load_orb_picture())
        self.web_chat = False  # the page's chat is open in its own window
        self.voice = False  # a voice conversation is on in it
        self.hide_seen: int | None = None  # the number of the last request to put the window away that the ball has seen (the first look only remembers it)
        self.looking = False  # a look at the backend is on its way
        self.guard = CloseGuard()  # while it is talking, the chat window's close button puts the window away instead
        self.last_look = 0.0
        self.tick()
        self.pump()
        self.poll_status()

    def close(self) -> None:
        self.closing = True
        self.guard.stop()
        self.icon.close()
        self.root.destroy()

    def tick(self) -> None:
        """The mouse is read every 20 milliseconds (LayeredIcon.poll): a click on the icon opens the chat, a drag moves it."""
        if self.closing:
            return
        self.icon.poll()
        if self.guard.hide_requested:  # the close button or Alt+F4 was pressed while talking: the window is put away, not closed
            self.guard.hide_requested = False
            hwnd = chat_window()
            if hwnd is not None:
                user32.ShowWindow(hwnd, SW_HIDE)
        now = time.monotonic()
        if now - self.last_look > 1.0:  # once a second: is the assistant open (or a voice conversation on)? then the ball stays out and solid; and what Settings and the page say
            self.last_look = now
            self.web_chat = chat_window(hidden_too=True) is not None
            self.icon.hold = self.web_chat or self.chat is not None or self.voice
            if not self.looking:
                self.looking = True
                threading.Thread(target=self._look, daemon=True).start()
        self.root.after(20, self.tick)

    def later(self, fn: Any) -> None:
        """Called from a background thread: the window runs fn on its own loop."""
        self.results.put(fn)

    def pump(self) -> None:
        if self.closing:
            return
        while True:
            try:
                fn = self.results.get_nowait()
            except queue.Empty:
                break
            fn()
        self.root.after(100, self.pump)

    def on_tap(self) -> None:
        """A tap on the ball: the page's chat opens in a window of its own, beside the ball; a second tap closes it. Without a browser or the web page, the plain chat opens."""
        hwnd = chat_window(hidden_too=True)
        action = tap_action(hwnd is not None, bool(hwnd and user32.IsWindowVisible(hwnd)), bool(hwnd and hwnd == user32.GetForegroundWindow()),
                            bool(hwnd and user32.IsIconic(hwnd)), self.voice)
        if hwnd is not None:
            if action == "close":
                user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)  # it is in front: the tap closes it
            elif action == "hide":
                user32.ShowWindow(hwnd, SW_HIDE)  # a voice conversation is on: the window is put away, not closed, and the conversation goes on
            else:  # "show" (it was put away) or "front"
                if action == "show":
                    user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
                bring_to_front(hwnd)
            return
        if self.chat is None and self.open_web_chat():
            return
        self.toggle_chat()

    def open_web_chat(self) -> bool:
        browser = find_browser()
        if not browser or not web_is_up():
            return False
        before = browser_windows()
        x, y = chat_place(self.icon.pos[0], self.icon.pos[1], *self.icon.screen)
        try:
            subprocess.Popen([browser, f"--app={WEB}/agent", f"--window-size={WEB_CHAT_W},{WEB_CHAT_H}"], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            return False
        threading.Thread(target=self._place_web_chat, args=(before, x, y), daemon=True).start()
        return True

    def _place_web_chat(self, before: set[int], x: int, y: int) -> None:
        """Beside the ball, from the first moment the window exists (see place_new_window); then it is brought to the front."""
        hwnd = place_new_window(before, x, y, WEB_CHAT_W, WEB_CHAT_H)
        if hwnd is not None:
            bring_to_front(hwnd)

    def menu(self) -> None:
        """A right click: a small menu, like the long press of a floating ball."""
        menu = user32.CreatePopupMenu()
        items = {1: "打开主动代理", 2: "回到屏幕右侧", 3: "退出悬浮球"}
        for ident, label in items.items():
            user32.AppendMenuW(menu, MF_STRING, ident, label)
        cur = POINT()
        user32.GetCursorPos(ctypes.byref(cur))
        user32.SetForegroundWindow(self.icon.hwnd)
        choice = user32.TrackPopupMenu(menu, TPM_RETURNCMD | TPM_NONOTIFY | TPM_RIGHTBUTTON, cur.x, cur.y, 0, self.icon.hwnd, None)
        user32.PostMessageW(self.icon.hwnd, WM_NULL, 0, 0)
        user32.DestroyMenu(menu)
        if choice == 1:
            self.on_tap()
        elif choice == 2:
            x, y, self.icon.side = settle(self.icon.screen[0], self.icon.screen[1] - ICON - 96, *self.icon.screen)
            self.icon.tucked = self.icon.dim = False
            self.icon.move_to(x, y)
            save_position(x, y)
        elif choice == 3:
            self.close()

    def toggle_chat(self) -> None:
        if self.chat is not None:
            self.chat.destroy()
            self.chat = None
            return
        self.open_chat()

    def place_chat(self) -> None:
        """The chat beside the icon, on the side that has room, and on the screen."""
        if self.chat is None:
            return
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        x, y = self.icon.pos
        left = x - CHAT_W - 12 if x - CHAT_W - 12 >= 0 else x + ICON + 12
        top = min(max(0, y + ICON - CHAT_H), max(0, sh - CHAT_H - 48))
        self.chat.geometry(f"{CHAT_W}x{CHAT_H}+{max(0, min(left, sw - CHAT_W))}+{top}")

    def open_chat(self) -> None:
        tk = self.tk
        top = tk.Toplevel(self.root)
        top.overrideredirect(True)  # the page's chat has no title bar either
        top.attributes("-topmost", True)
        top.configure(bg=PAPER)
        self.chat = top
        self.place_chat()
        head = tk.Frame(top, bg=PAPER)
        head.pack(fill="x", padx=14, pady=(12, 6))
        tk.Label(head, text="主动代理", bg=PAPER, fg=INK, font=("Microsoft YaHei", 12, "bold")).pack(side="left")
        tk.Label(head, text="快速任务", bg=PAPER, fg="#6b6657", font=("Microsoft YaHei", 9)).pack(side="left", padx=(8, 0))
        tk.Button(head, text="×", bd=0, bg=PAPER, fg=INK, activebackground=PAPER, font=("Segoe UI", 12), command=self.toggle_chat).pack(side="right")
        tk.Button(head, text="+", bd=0, bg=PAPER, fg=INK, activebackground=PAPER, font=("Segoe UI", 12), command=self.start_new).pack(side="right", padx=4)
        head.bind("<ButtonPress-1>", self.chat_press)
        head.bind("<B1-Motion>", self.chat_drag)
        self.log = tk.Text(top, wrap="word", state="disabled", bd=0, highlightthickness=0, bg=PAPER, fg=INK, font=("Microsoft YaHei", 10),
                           padx=12, pady=8, cursor="arrow")
        self.log.tag_configure("me", justify="right", background=ACCENT, foreground="#ffffff", lmargin1=60, lmargin2=60, rmargin=8, spacing1=4)
        self.log.tag_configure("agent", justify="left", background="#fbfaf7", foreground=INK, lmargin1=8, lmargin2=8, rmargin=60, spacing1=4)
        self.log.tag_configure("hint", justify="left", foreground="#6b6657", lmargin1=6, lmargin2=6, spacing1=6)
        row = tk.Frame(top, bg=PAPER)  # packed first at the bottom: the messages take the room above it, so the box is always shown
        row.pack(side="bottom", fill="x", padx=12, pady=10)
        self.log.pack(fill="both", expand=True, padx=8)
        self.entry = tk.Entry(row, font=("Microsoft YaHei", 10), relief="flat", bd=0, bg="#fffdf8", fg=INK, insertbackground=INK,
                              highlightthickness=1, highlightbackground="#d9d4c7", highlightcolor=ACCENT)
        self.entry.pack(side="left", fill="x", expand=True, ipady=4)
        self.entry.bind("<Return>", lambda e: self.submit())
        tk.Button(row, text="➤", bd=0, bg=ACCENT, fg="#ffffff", activebackground=ACCENT, activeforeground="#ffffff", width=3,
                  command=self.submit).pack(side="left", padx=(8, 0), ipady=3)
        self.entry.focus_set()
        self.refresh_chat()

    def chat_press(self, e: Any) -> None:
        self.drag_from = (e.x_root - self.chat.winfo_x(), e.y_root - self.chat.winfo_y())

    def chat_drag(self, e: Any) -> None:
        if self.drag_from:
            self.chat.geometry(f"+{e.x_root - self.drag_from[0]}+{e.y_root - self.drag_from[1]}")

    def show(self, rows: list[tuple[str, str]]) -> None:
        if self.chat is None:
            return
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        if not rows:  # an empty chat says what to do, rather than showing a blank panel
            self.log.insert("end", "\n 写下你的问题，按回车发送。\n 查文献、整理资料、做计划，都可以在这里说。\n", "hint")
        for who, text in rows[-60:]:
            self.log.insert("end", f" {text} \n", who)
        self.log.configure(state="disabled")
        self.log.see("end")

    def start_new(self) -> None:
        threading.Thread(target=self._new, daemon=True).start()

    def _new(self) -> None:
        try:
            view = new_thread()
            self.thread_id = (view.get("thread") or {}).get("id")
            rows = lines_of(view)
        except (urllib.error.URLError, OSError, ValueError) as e:
            rows = [("agent", f"没有开始新的对话：{type(e).__name__}")]
        self.later(lambda: self.show(rows))

    def refresh_chat(self) -> None:
        if self.chat is None:
            return
        threading.Thread(target=self._fetch_chat, daemon=True).start()
        self.root.after(POLL_MS, self.refresh_chat)

    def _fetch_chat(self) -> None:
        try:
            view = fetch_view(self.thread_id)
            if view.get("thread"):
                self.thread_id = view["thread"]["id"]
            rows = lines_of(view)
        except (urllib.error.URLError, OSError, ValueError) as e:
            rows = [("agent", f"后端没有回应（{type(e).__name__}）。请先启动 Micro-Planet Bioscience。")]
        self.later(lambda: self.show(rows))

    def submit(self) -> None:
        text = self.entry.get().strip()
        if not text:
            return
        self.entry.delete(0, "end")
        threading.Thread(target=self._send, args=(text,), daemon=True).start()

    def _send(self, text: str) -> None:
        try:
            view = send(text, self.thread_id)
            if view.get("thread"):
                self.thread_id = view["thread"]["id"]
            rows = lines_of(view)
        except (urllib.error.URLError, OSError, ValueError) as e:
            rows = [("agent", f"没有发出：{type(e).__name__}")]
        self.later(lambda: self.show(rows))

    @staticmethod
    def _stamp() -> float:
        try:
            return ORB_IMAGE.stat().st_mtime
        except OSError:
            return 0.0

    def poll_status(self) -> None:
        """An amber dot on the icon while the agent has a task running, so it can be seen with the chat closed. The ball also follows a change of its look in the page."""
        stamp = self._stamp()
        if stamp != self.picture_stamp:
            self.picture_stamp = stamp
            self.icon.set_picture(load_orb_picture())
        threading.Thread(target=self._status, daemon=True).start()
        self.root.after(5000, self.poll_status)

    def _status(self) -> None:
        try:
            busy = running(fetch_view())
        except (urllib.error.URLError, OSError, ValueError):
            busy = False
        self.later(lambda: self.icon.set_busy(busy))

    def _look(self) -> None:
        """Once a second, on its own thread: where Settings wants the ball, whether a voice conversation is on, and whether the chat window is asked to be put away."""
        try:
            state = fetch_state()
        except (urllib.error.URLError, OSError, ValueError):
            state = None
        self.later(lambda: self._apply(state))

    def _apply(self, state: dict[str, Any] | None) -> None:
        self.looking = False
        if not state:
            return  # the backend does not answer: the ball stays as it is
        if state.get("mode") in ("desktop", "page", "off"):
            self.icon.set_shown(state["mode"] == "desktop")
        self.voice = bool(state.get("voice"))
        self.icon.set_voice(self.voice)
        if CLOSE_GUARD_ON and self.voice and not self.guard.running:
            self.guard.start()
        elif not self.voice and self.guard.running:
            self.guard.stop()
        seq = int(state.get("hide_seq") or 0)
        if self.hide_seen is None:
            self.hide_seen = seq  # a request made before the ball started is not acted on
        if seq > self.hide_seen:
            self.hide_seen = seq
            hwnd = chat_window()
            if hwnd is not None:  # the window's own button: put it away (it goes on in the background)
                user32.ShowWindow(hwnd, SW_HIDE)


def main() -> int:
    if sys.platform != "win32":
        print("The screen icon runs on Windows only.")
        return 1
    import tkinter as tk

    # one ball only: a second start (the CLI's start run again) leaves at once
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, MUTEX)  # noqa: F841 - held until the process ends
    if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        return 0
    root = tk.Tk()
    Companion(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
