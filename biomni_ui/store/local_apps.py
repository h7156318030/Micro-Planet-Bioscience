"""The apps installed on this computer that a project may control: found automatically, added by hand, removed, and mounted on a project.

An app is a row: its name, how to start it (a program path, or the id of a Store/Office app that Windows starts through the shell) and where the row came from (found by the
scan, or added by the user). A project works only with the apps mounted on it: the agent's `local_app` tool and the command box on the page start nothing else, so mounting is
the permission. Starting an app is a real action: a program is started, or, for an app that has an address scheme of its own, an address is opened (KuWo Music plays a song for
`kuwo://openapi/searchandplay?name=...`, found in the program's own files and checked on this computer).

Stopping or closing an app, deleting its data, and anything that sends something are not here.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import quote

from biomni_ui.store import notes

NOISE = re.compile(
    r"uninstall|卸载|帮助|help|readme|release notes|更新日志|官网|website|documentation|licen[sc]e|eula|faq|frequently|manual|changelog|使用说明|用户手册|更新说明|修复|repair|"
    r"安装向导|setup wizard|install additional|doesn.t start|does not start|safe mode|故障排查",
    re.IGNORECASE,
)
NOT_A_PROGRAM = re.compile(r"^(?:https?://|file://)|\.(?:txt|html?|chm|pdf|url|md|rtf)$", re.IGNORECASE)  # a Start menu entry that opens a page or a document, not an app
ALIASES = {"word": "Word", "excel": "Excel", "ppt": "PowerPoint", "powerpoint": "PowerPoint", "记事本": "Notepad", "微信": "WeChat", "酷我": "酷我音乐", "网易云": "网易云音乐", "qq音乐": "QQ音乐"}


def _db():
    return notes._connect()


# ---- finding apps -----------------------------------------------------------------------------------------------------------------

def _powershell(script: str, timeout: int = 60) -> str:
    out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return out.stdout


def scan_system() -> list[dict[str, str]]:
    """The apps in the Start menu: [{name, path, kind}]. kind is exe (a program path) or shell (an app id Windows starts: Store and Office apps). Empty on other systems."""
    if os.name != "nt":
        return []
    try:
        raw = _powershell("[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress")
        data = json.loads(raw) if raw.strip() else []
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    if isinstance(data, dict):
        data = [data]
    found: dict[str, dict[str, str]] = {}
    for item in data:
        name, app_id = str(item.get("Name") or "").strip(), str(item.get("AppID") or "").strip()
        if not name or not app_id or NOISE.search(name) or NOT_A_PROGRAM.search(app_id):
            continue
        looks_like_path = bool(re.match(r"^[A-Za-z]:[\\/]", app_id)) and app_id.lower().endswith(".exe")
        found.setdefault(name.lower(), {"name": name, "path": app_id, "kind": "exe" if looks_like_path else "shell"})
    return sorted(found.values(), key=lambda a: a["name"].lower())


# ---- the table --------------------------------------------------------------------------------------------------------------------

def _row(r: Any) -> dict[str, Any]:
    return dict(r)


def refresh() -> dict[str, int]:
    """Look at the computer again: new apps are added (source auto); auto apps that are gone and not mounted anywhere are dropped; apps the user added are never touched."""
    system = scan_system()
    seen = {a["path"].lower() for a in system}
    added = removed = 0
    db = _db()
    try:
        have = {r["path"].lower(): r for r in db.execute("SELECT * FROM local_apps").fetchall()}
        for a in system:
            if a["path"].lower() not in have:
                db.execute("INSERT INTO local_apps (id, name, path, kind, args, source, created, last_used, uses) VALUES (?,?,?,?,?,?,?,?,?)",
                           (uuid.uuid4().hex[:10], a["name"], a["path"], a["kind"], "", "auto", time.time(), 0, 0))
                added += 1
        if system:  # a scan that found nothing (not Windows, or it failed) removes nothing
            for path, r in have.items():
                if r["source"] == "auto" and path not in seen and not db.execute("SELECT 1 FROM project_apps WHERE app_id = ?", (r["id"],)).fetchone():
                    db.execute("DELETE FROM local_apps WHERE id = ?", (r["id"],))
                    removed += 1
        db.commit()
    finally:
        db.close()
    return {"found": len(system), "added": added, "removed": removed}


def add(name: str, path: str, args: str = "") -> dict[str, Any]:
    """Add an app by hand: a name and the path of its program (or a web address of the kind kuwo://)."""
    name, path = (name or "").strip()[:80], (path or "").strip().strip('"')
    if not name or not path:
        raise ValueError("Give the app's name and the path of its program.")
    kind = "exe"
    if re.match(r"^[a-z][a-z0-9+.-]+://", path, re.IGNORECASE):
        kind = "url"
    elif not Path(path).exists():
        raise ValueError(f"There is no file at {path}.")
    db = _db()
    try:
        if db.execute("SELECT 1 FROM local_apps WHERE lower(path) = lower(?)", (path,)).fetchone():
            raise ValueError("That app is already in the list.")
        app_id = uuid.uuid4().hex[:10]
        db.execute("INSERT INTO local_apps (id, name, path, kind, args, source, created, last_used, uses) VALUES (?,?,?,?,?,?,?,?,?)", (app_id, name, path, kind, args[:300], "manual", time.time(), 0, 0))
        db.commit()
    finally:
        db.close()
    return get(app_id) or {}


def get(app_id: str) -> dict[str, Any] | None:
    db = _db()
    try:
        r = db.execute("SELECT * FROM local_apps WHERE id = ?", (app_id,)).fetchone()
    finally:
        db.close()
    return _row(r) if r else None


def delete(app_id: str) -> bool:
    db = _db()
    try:
        db.execute("DELETE FROM project_apps WHERE app_id = ?", (app_id,))
        cur = db.execute("DELETE FROM local_apps WHERE id = ?", (app_id,))
        db.commit()
        return cur.rowcount > 0
    finally:
        db.close()


def mount(project_id: str, app_id: str, on: bool = True) -> bool:
    db = _db()
    try:
        if get(app_id) is None:
            return False
        if on:
            db.execute("INSERT OR IGNORE INTO project_apps (project_id, app_id) VALUES (?,?)", (project_id or "quick", app_id))
        else:
            db.execute("DELETE FROM project_apps WHERE project_id = ? AND app_id = ?", (project_id or "quick", app_id))
        db.commit()
    finally:
        db.close()
    from biomni_ui.store import mounts

    mounts.set_mount(project_id, "app", app_id, on)  # an app that is base stays unmounted on this project once the user takes it off
    return True


def listing(project_id: str = "") -> list[dict[str, Any]]:
    """Every app, with whether it is mounted on the project (a base app is mounted everywhere unless the project took it off), how many times it was started and when last."""
    from biomni_ui.store import mounts

    db = _db()
    try:
        explicit = {r["app_id"] for r in db.execute("SELECT app_id FROM project_apps WHERE project_id = ?", (project_id or "quick",)).fetchall()}
        rows = [_row(r) for r in db.execute("SELECT * FROM local_apps").fetchall()]
    finally:
        db.close()
    state = mounts.state(project_id or "quick", "app")
    out = []
    for r in rows:
        s = state.get(f"app:{r['id']}") or {}
        out.append({**r, "mounted": r["id"] in explicit or bool(s.get("mounted")), "base": bool(s.get("base", False)), "actions": actions_of(r["name"])})
    out.sort(key=lambda a: (not a["mounted"], -a["uses"], a["name"].lower()))
    return out


def mounted(project_id: str) -> list[dict[str, Any]]:
    return [a for a in listing(project_id) if a["mounted"]]


# ---- starting apps ---------------------------------------------------------------------------------------------------------------

# Apps that have an address scheme of their own and can do more than open. An entry is checked on a real computer before it is listed here.
ADAPTERS: list[dict[str, Any]] = [
    {"match": re.compile(r"酷我|kuwo", re.IGNORECASE), "actions": ["open", "play"], "play": "kuwo://openapi/searchandplay?name={q}"},
]


def adapter_of(name: str) -> dict[str, Any] | None:
    return next((a for a in ADAPTERS if a["match"].search(name or "")), None)


OFFICE = (("word", re.compile(r"^(?:microsoft )?word\b|文字处理", re.IGNORECASE)), ("excel", re.compile(r"^(?:microsoft )?excel\b|电子表格", re.IGNORECASE)))


def office_of(name: str) -> str | None:
    return next((kind for kind, rx in OFFICE if rx.search((name or "").strip())), None)


def actions_of(name: str) -> list[str]:
    a = adapter_of(name)
    if a:
        return list(a["actions"])
    return ["open", "open_file", "type"]


def any_apps() -> bool:
    db = _db()
    try:
        return bool(db.execute("SELECT 1 FROM local_apps LIMIT 1").fetchone())
    finally:
        db.close()


# ---- typing into an app ----------------------------------------------------------------------------------------------------------------

def _window_of(app: dict[str, Any], wait: float = 15.0) -> int:
    """The handle of a visible top-level window of the app (found by the program's name or the app's name in the title); 0 when none appeared in `wait` seconds."""
    import win32gui  # type: ignore[import-not-found]
    import win32process  # type: ignore[import-not-found]
    import psutil  # type: ignore[import-not-found]

    exe = Path(app["path"]).name.lower() if app["kind"] == "exe" else ""
    name = app["name"].lower()
    end = time.time() + wait
    while time.time() < end:
        found: list[int] = []

        def visit(hwnd: int, _: Any) -> None:
            if not win32gui.IsWindowVisible(hwnd):
                return
            title = win32gui.GetWindowText(hwnd)
            if not title.strip():
                return
            try:
                pid = win32process.GetWindowThreadProcessId(hwnd)[1]
                proc = psutil.Process(pid).name().lower()
            except Exception:  # noqa: BLE001
                proc = ""
            if (exe and proc == exe) or name in title.lower() or (name.split()[0] in title.lower() if name.split() else False) or (office_of(app["name"]) == "word" and proc == "winword.exe") \
                    or (office_of(app["name"]) == "excel" and proc == "excel.exe"):
                found.append(hwnd)

        win32gui.EnumWindows(visit, None)
        if found:
            return found[0]
        time.sleep(0.5)
    return 0


def _focus(hwnd: int) -> None:
    import win32con  # type: ignore[import-not-found]
    import win32gui  # type: ignore[import-not-found]

    if win32gui.IsIconic(hwnd):
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    try:
        win32gui.SetForegroundWindow(hwnd)
    except Exception:  # noqa: BLE001 - Windows refuses to move focus from a background process; a tap of Alt lets it through
        import pyautogui  # type: ignore[import-not-found]

        pyautogui.press("alt")
        win32gui.SetForegroundWindow(hwnd)


def type_text(app: dict[str, Any], text: str) -> str:
    """Put `text` into the app. Word and Excel are driven through their own automation interface (a new document or workbook; nothing already open is touched). Any other app is
    brought to the front and the text is pasted where its cursor is. Raises OSError when it could not be done."""
    kind = office_of(app["name"])
    if kind and os.name == "nt":
        import pythoncom  # type: ignore[import-not-found]
        import win32com.client  # type: ignore[import-not-found]

        pythoncom.CoInitialize()
        try:
            if kind == "word":
                word = win32com.client.Dispatch("Word.Application")
                word.Visible = True
                doc = word.Documents.Add()
                word.Selection.TypeText(text)
                word.Activate()
                return f"Typed it into a new Word document ({doc.Name}): the document now holds “{doc.Content.Text.strip()[:80]}”."
            excel = win32com.client.Dispatch("Excel.Application")
            excel.Visible = True
            book = excel.Workbooks.Add()
            book.ActiveSheet.Range("A1").Value = text
            return f"Typed it into cell A1 of a new workbook ({book.Name}): the cell holds “{str(book.ActiveSheet.Range('A1').Value)[:80]}”."
        finally:
            pythoncom.CoUninitialize()
    if os.name != "nt":
        raise OSError("Typing into an app works on Windows only.")
    import pyautogui  # type: ignore[import-not-found]
    import win32clipboard  # type: ignore[import-not-found]
    import win32con  # type: ignore[import-not-found]

    hwnd = _window_of(app)
    if not hwnd:
        raise OSError(f"{app['name']} has no window to type into yet.")
    _focus(hwnd)
    time.sleep(0.6)
    win32clipboard.OpenClipboard()
    try:
        old = win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT) if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT) else None
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardText(text, win32con.CF_UNICODETEXT)
    finally:
        win32clipboard.CloseClipboard()
    pyautogui.hotkey("ctrl", "v")
    time.sleep(0.4)
    if old is not None:  # the user's clipboard is put back
        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardText(old, win32con.CF_UNICODETEXT)
        finally:
            win32clipboard.CloseClipboard()
    return f"Pasted the text into {app['name']} where its cursor is. I cannot see the window, so I cannot confirm what it shows."


def _spawn(app: dict[str, Any], extra: list[str] | None = None) -> None:
    kind, path = app["kind"], app["path"]
    args = [x for x in re.split(r"\s+", (app.get("args") or "").strip()) if x] + (extra or [])
    if kind == "url":
        os.startfile(path)  # type: ignore[attr-defined]
    elif kind == "shell":
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{path}"], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        subprocess.Popen([path, *args], cwd=str(Path(path).parent), creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0), close_fds=True)


def _used(app_id: str) -> None:
    db = _db()
    try:
        db.execute("UPDATE local_apps SET uses = uses + 1, last_used = ? WHERE id = ?", (time.time(), app_id))
        db.commit()
    finally:
        db.close()


def act(app: dict[str, Any], action: str = "open", query: str = "", file: str = "", starter: Any = None) -> str:
    """Do one thing with an app and say what was done. `starter` replaces the real start (tests). Raises ValueError for what this app cannot do."""
    start = starter or _spawn
    if action == "play":
        adapter = adapter_of(app["name"])
        if not adapter or not adapter.get("play"):
            raise ValueError(f"{app['name']} cannot be told to play something from here yet: it is opened, and you choose what to play.")
        if not query.strip():
            raise ValueError("Say what to play (a singer, a song).")
        url = adapter["play"].format(q=quote(query.strip(), safe=""))
        start({"kind": "url", "path": url, "args": ""})
        _used(app["id"])
        return f"Opened {app['name']} and sent it the request to search for “{query.strip()}” and play it. I cannot hear or see it, so I cannot confirm that it started playing."
    if action == "type":
        if not (query or file).strip():
            raise ValueError("Say what to type.")
        start(app)  # an app that is already open is simply brought up
        if starter is not None:
            return f"Started {app['name']} and typed “{(query or file).strip()}”."
        said = type_text(app, (query or file).strip())
        _used(app["id"])
        return f"Opened {app['name']}. {said}"
    if action == "open_file":
        target = Path(file).expanduser()
        if not file.strip() or not target.is_file():
            raise ValueError(f"There is no file at {file or '(no path given)'}.")
        start(app, [str(target)])
        _used(app["id"])
        return f"Opened {target.name} with {app['name']}."
    start(app)
    _used(app["id"])
    return f"Started {app['name']}."


# ---- a command in words -------------------------------------------------------------------------------------------------------------

_OPEN = re.compile(r"^(?:请|帮我|麻烦)?\s*(?:打开|启动|运行|开启|open|launch|start)\s*", re.IGNORECASE)
_PLAY = re.compile(r"(?:并|然后|再|，|,|\s)*(?:放一?首?|播放一?首?|来一?首?|听一?首?|放点|play)\s*(?P<q>.+?)\s*(?:的)?\s*(?:歌曲|歌|音乐|music|songs?)?\s*$", re.IGNORECASE)
_TYPE = re.compile(r"(?:[，,。.\s]|并|然后|再|接着)*(?:输入|键入|写入|写上|打上|type)\s*[:：]?\s*(?P<t>.+?)\s*$", re.IGNORECASE)
_WITH = re.compile(r"^(?:用|使用|with)\s*(?P<app>.+?)\s*(?:打开|open)\s*(?P<file>.+)$", re.IGNORECASE)


def _find(text: str, apps: list[dict[str, Any]]) -> dict[str, Any] | None:
    low = text.lower()
    best, score = None, 0
    for a in apps:
        name = a["name"].lower()
        hit = len(name) if name in low else 0
        for alias, target in ALIASES.items():
            if alias in low and target.lower() in name:
                hit = max(hit, len(alias))
        if hit > score:
            best, score = a, hit
    return best


def command(text: str, project_id: str, starter: Any = None) -> dict[str, Any]:
    """Carry out a command like “打开酷我音乐放首周杰伦的歌” on the apps mounted on the project. Returns {ok, message, app, action}."""
    text = (text or "").strip()
    if not text:
        return {"ok": False, "message": "Type what to do, for example: 打开酷我音乐放首周杰伦的歌."}
    apps = mounted(project_id)
    if not apps:
        return {"ok": False, "message": "No app is mounted on this project. Mount the apps it may control first."}
    m = _WITH.match(text)
    try:
        if m:
            app = _find(m.group("app"), apps)
            if app is None:
                return {"ok": False, "message": f"“{m.group('app')}” is not mounted on this project."}
            return {"ok": True, "app": app["name"], "action": "open_file", "message": act(app, "open_file", file=m.group("file").strip().strip('"“”'), starter=starter)}
        body = _OPEN.sub("", text, count=1)
        app = _find(body, apps)
        if app is None:
            names = ", ".join(a["name"] for a in apps[:8])
            return {"ok": False, "message": f"I did not find a mounted app in that. Mounted on this project: {names}."}
        typed = _TYPE.search(body)
        if typed and "type" in actions_of(app["name"]) and typed.group("t").strip():
            return {"ok": True, "app": app["name"], "action": "type", "message": act(app, "type", query=typed.group("t").strip("“”\"' "), starter=starter)}
        play = _PLAY.search(body)
        if play and "play" in actions_of(app["name"]):
            query = play.group("q").strip()
            query = re.sub(re.escape(app["name"]) + r"|酷我|kuwo", "", query, flags=re.IGNORECASE).strip(" ，,的")
            if query:
                return {"ok": True, "app": app["name"], "action": "play", "message": act(app, "play", query=query, starter=starter)}
        return {"ok": True, "app": app["name"], "action": "open", "message": act(app, "open", starter=starter)}
    except ValueError as e:
        return {"ok": False, "message": str(e)}
    except OSError as e:
        return {"ok": False, "message": f"It could not be started: {e}"}


def agent_act(project_id: str, args: dict[str, Any]) -> str:
    """The agent's `local_app` tool: one action on a mounted app. The app must be mounted on the project; nothing else is started."""
    name = str(args.get("app") or "").strip()
    apps = mounted(project_id)
    app = _find(name, apps) if name else None
    if app is None:
        have = ", ".join(a["name"] for a in apps) or "none"
        return f"No app called “{name}” is mounted on this project (mounted: {have}). The user mounts apps on the page Resource center → Local apps."
    action = str(args.get("action") or "open")
    if action not in ("open", "play", "open_file", "type"):
        return "action must be open, play, open_file or type."
    try:
        return act(app, action, query=str(args.get("query") or args.get("text") or ""), file=str(args.get("file") or ""))
    except ValueError as e:
        return str(e)
    except OSError as e:
        return f"It could not be started: {e}"
