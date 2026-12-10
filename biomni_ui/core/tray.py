"""S8-3: a tray icon for the local app (docs/UPGRADE_MASTER_PLAN_2026-11-13.md, S8-3).

The menu has three items: open the workspace in the browser, pause or resume the background work (the "proactive" switch in
Settings → Proactive agent, which is one switch for everything the app does on its own), and quit the tray. Quitting the tray
does not stop the server; closing the window does not either. Scheduled tasks are the user's own and keep running as before.

Run it with:  python -m biomni_ui.core.tray   (needs pystray and Pillow, which are in requirements.txt)
The menu decisions are plain functions, so they are tested without a desktop (test_tray.py).
"""

from __future__ import annotations

import json
import urllib.request
import webbrowser
from typing import Callable

API = "http://127.0.0.1:8765"
WORKSPACE = "http://localhost:3001/"


def menu_items(paused: bool) -> list[tuple[str, str]]:
    """(key, label) for each item, in order. The pause item says what the next click does."""
    return [
        ("open", "Open Micro-Planet Bioscience"),
        ("pause", "Resume background work" if paused else "Pause background work"),
        ("quit", "Quit tray icon"),
    ]


def next_paused(paused: bool) -> bool:
    """The state after the pause item is clicked."""
    return not paused


def read_paused(base: str = API, timeout: float = 5) -> bool | None:
    """True when the background work is paused, False when it runs, None when the server cannot be read."""
    try:
        with urllib.request.urlopen(f"{base}/api/prefs", timeout=timeout) as r:
            proactive = json.loads(r.read().decode("utf-8")).get("prefs", {}).get("proactive", True)
    except Exception:
        return None
    return not bool(proactive)


def set_paused(paused: bool, base: str = API, timeout: float = 5) -> bool:
    """Pause or resume the background work through the same switch as Settings. False when the server did not accept it."""
    body = json.dumps({"profile": {}, "prefs": {"proactive": not paused}}).encode("utf-8")
    req = urllib.request.Request(f"{base}/api/prefs", data=body, method="PUT", headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def _icon_image():
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((4, 4, 60, 60), fill=(43, 107, 90, 255))
    draw.ellipse((26, 26, 38, 38), fill=(255, 255, 255, 255))
    return img


def run(open_browser: Callable[[str], bool] = webbrowser.open, base: str = API) -> None:
    """Show the icon until Quit is chosen. The state is read again each time the menu is opened."""
    import pystray

    state = {"paused": bool(read_paused(base))}
    icon = None

    def make_action(key: str):
        def action(_icon, _item=None):
            if key == "open":
                open_browser(WORKSPACE)
            elif key == "pause":
                target = next_paused(state["paused"])
                if set_paused(target, base):
                    state["paused"] = target
                    _icon.update_menu()  # the label now says what the next click does
            elif key == "quit":
                _icon.stop()
        return action

    def build_menu():
        items = [pystray.MenuItem(label, make_action(key)) for key, label in menu_items(state["paused"])]
        return pystray.Menu(*items)

    icon = pystray.Icon("biomni-desk", _icon_image(), "Micro-Planet Bioscience", build_menu())
    icon.run()


if __name__ == "__main__":
    run()
