"""The browser the agent works in: a Chromium-based browser on this computer, driven through the browser's own debugging interface.

How it connects. The agent attaches to a browser that is running with a remote-debugging port (9222 by default). That is the same
interface Chrome's extension API and DevTools use, so the user's own browser keeps its tabs and signed-in sessions. If no such browser is
running, the app starts a dedicated Microsoft Edge with that port, using a profile kept in ui_data; the user signs in there once.
Playwright is only the client library that speaks the protocol; nothing is downloaded.

How the agent sees a page. read_page returns the page's text and a numbered list of its interactive elements (links, buttons, fields),
each with a ref. The agent acts on refs (click 12, type 14 "query"), not on guessed positions, and gets the page again after each step.

What is refused without the user. Each site is a permission (once, this conversation, this project, always, or deny), decided by the same
chat prompt as the database connectors. Actions that can submit, buy, pay, send, delete or sign in are asked for every time, and cannot be
granted for good. Every action is written to ui_data/browser_audit.jsonl.
"""

from __future__ import annotations

import json
import queue
from collections import deque
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

from biomni_ui.tools.outcome import Failed

ROOT = Path(__file__).resolve().parent.parent.parent
PROFILE = ROOT / "ui_data" / "browser_profile"
SHOTS = ROOT / "ui_data" / "browser_shots"
AUDIT = ROOT / "ui_data" / "browser_audit.jsonl"
DEFAULT_PORT = 9222
MAX_TEXT = 12000
MAX_ELEMENTS = 150
SENSITIVE = re.compile(
    r"\b(buy|purchase|checkout|check out|pay|payment|order|submit|send|delete|remove|confirm|sign ?in|log ?in|password|transfer|"
    r"publish|post|subscribe|unsubscribe|accept|agree|install|download|cancel subscription)\b|购买|支付|付款|结账|下单|提交|发送|删除|确认|登录|密码|转账|发布|订阅|同意|下载|发表|群发|投递|立即沟通|打招呼|立即申请|申请职位|发起沟通|发消息|推送|撤回|取消订单",
    re.IGNORECASE,
)
UPLOAD_NAME = re.compile(r"上传|图片|照片|附件|文件|封面|头像|简历|浏览|选择|导入|插图|upload|attach|choose|browse|file|image|picture|photo|cover|resume|\bcv\b|import", re.IGNORECASE)  # a button that picks a file says so
EDGE_PATHS = (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")

_OWN: list[Any] = []  # the tabs the agent works in: the one it opened, and those its clicks opened. It never lists or touches the researcher's own tabs.
_LOG: "deque[str]" = deque(maxlen=80)  # console errors and warnings, page errors, failed and error responses of the agent's tabs
_DIALOGS: list[str] = []  # alerts, confirms and prompts that appeared since the agent last looked
_SWITCH: dict[str, Any] = {"page": None}  # a tab the step just chose: the worker works there from the next step on

_jobs: "queue.Queue[tuple[Callable[[Any], Any], queue.Queue]]" = queue.Queue()
_thread: threading.Thread | None = None
_thread_lock = threading.Lock()
_port = DEFAULT_PORT


def set_port(port: int) -> None:
    global _port
    _port = int(port) if 1024 <= int(port) <= 65535 else DEFAULT_PORT


def _edge() -> str | None:
    for p in EDGE_PATHS:
        if Path(p).exists():
            return p
    return shutil.which("msedge") or shutil.which("chrome")


def _on_dialog(dialog: Any) -> None:
    """A dialog blocks the page until it is answered: an alert is accepted, a confirm or prompt is dismissed (the agent does not answer for the researcher), and the agent is told."""
    _DIALOGS.append(f"{dialog.type}: {str(dialog.message)[:200]}")
    try:
        if dialog.type in ("alert", "beforeunload"):
            dialog.accept()
        else:
            dialog.dismiss()
    except Exception:  # noqa: BLE001 - the page may be gone
        pass


def _watch(page: Any) -> None:
    """Listen to a tab of the agent: what the console and the network say, and the dialogs."""
    def console(msg: Any) -> None:
        if msg.type in ("error", "warning"):
            _LOG.append(f"console {msg.type}: {str(msg.text)[:300]}")

    page.on("console", console)
    page.on("pageerror", lambda e: _LOG.append(f"page error: {str(e)[:300]}"))
    page.on("requestfailed", lambda r: _LOG.append(f"request failed: {r.method} {r.url[:160]} ({r.failure})"))
    page.on("response", lambda r: _LOG.append(f"HTTP {r.status}: {r.request.method} {r.url[:160]}") if r.status >= 400 else None)
    page.on("dialog", _on_dialog)


def _adopt(page: Any) -> None:
    if page not in _OWN:
        _OWN.append(page)
        _watch(page)


def _connect(p: Any) -> tuple[Any, Any]:
    """Attach to the running browser's debugging port; if none answers, start a dedicated Edge with the port and attach to it."""
    endpoint = f"http://127.0.0.1:{_port}"
    try:
        browser = p.chromium.connect_over_cdp(endpoint, timeout=4000)
    except Exception:
        exe = _edge()
        if exe is None:
            raise RuntimeError("No Chromium browser found on this computer. Install Microsoft Edge or Google Chrome.")
        PROFILE.mkdir(parents=True, exist_ok=True)
        subprocess.Popen([exe, f"--remote-debugging-port={_port}", f"--user-data-dir={PROFILE}", "--no-first-run"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        browser = None
        for _ in range(40):
            time.sleep(0.5)
            try:
                browser = p.chromium.connect_over_cdp(endpoint, timeout=2000)
                break
            except Exception:
                continue
        if browser is None:
            raise RuntimeError(f"The browser did not open its debugging port {_port}.")
    context = browser.contexts[0] if browser.contexts else browser.new_context()
    # The agent works in a tab of its own. It never takes over a tab the researcher uses (a tab where they are signing in, for example):
    # taking the first tab and navigating it reloaded the page under the researcher, again and again.
    page = context.new_page()
    _OWN.clear()
    _adopt(page)

    def opened(new: Any) -> None:  # a click of the agent opened a tab: it is one of the agent's, the researcher's own tabs are not
        try:
            if new.opener in _OWN or new.opener() in _OWN:
                _adopt(new)
        except Exception:  # noqa: BLE001
            pass

    context.on("page", opened)
    return browser, page


def _worker() -> None:
    from playwright.sync_api import sync_playwright

    p = sync_playwright().start()
    page = None
    browser = None
    try:
        while True:
            fn, reply = _jobs.get()
            if fn is None:
                break
            try:
                if page is None or page.is_closed():
                    page = next((q for q in _OWN if not q.is_closed()), None)  # another tab of the agent's, before a new browser
                if page is None:
                    browser, page = _connect(p)
                result = fn(page)
                if _SWITCH["page"] is not None:  # a step chose another tab
                    page, _SWITCH["page"] = _SWITCH["page"], None
                reply.put(("ok", result))
            except Exception as e:  # reported to the agent as the step's result
                if "Target" in type(e).__name__ or "closed" in str(e).lower():
                    page = None
                reply.put(("error", f"{type(e).__name__}: {str(e)[:300]}"))
    finally:
        p.stop()


def _run(fn: Callable[[Any], Any], timeout: float = 120) -> Any:
    global _thread
    with _thread_lock:
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(target=_worker, name="browser-tool", daemon=True)
            _thread.start()
    reply: queue.Queue = queue.Queue()
    _jobs.put((fn, reply))
    try:
        status, value = reply.get(timeout=timeout)
    except queue.Empty:
        return Failed("The browser did not answer in time.")
    return value if status == "ok" else Failed(f"The browser step failed: {value}")


def _same_page(current: str, target: str) -> bool:
    """True when the open page is the address asked for (the scheme, host, path and query; the fragment and a final slash do not count)."""
    def key(u: str) -> tuple[str, ...]:
        s = urlsplit(u or "")
        return (s.scheme, s.netloc.lower(), s.path.rstrip("/"), s.query)

    return bool(current) and key(current) == key(target)


def host_of(url: str) -> str:
    try:
        return urlsplit(url).hostname or ""
    except ValueError:
        return ""


def audit(action: str, host: str, detail: str, decision: str) -> None:
    AUDIT.parent.mkdir(parents=True, exist_ok=True)
    with AUDIT.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), "action": action, "site": host, "detail": detail[:300], "decision": decision}, ensure_ascii=False) + "\n")


_TAG_ELEMENTS = r"""(args) => {
  const offset = args.offset, limit = args.limit;
  const sel = 'a[href], button, input, textarea, select, [role=button], [role=link], [role=checkbox], [role=radio], [role=switch], [role=menuitem], [role=option], [role=tab], [role=textbox], [role=combobox], [contenteditable=true], [contenteditable=""], summary, [draggable=true], [onclick], [onmousedown], [onpointerdown], [onmouseup], [ondrop], [ondragover], [tabindex]:not([tabindex="-1"])';
  const collect = (root, acc) => {
    root.querySelectorAll(sel).forEach(e => acc.push(e));
    root.querySelectorAll('*').forEach(e => { if (e.shadowRoot) collect(e.shadowRoot, acc); });  // the controls inside web components are part of the page
    return acc;
  };
  const shown = e => {
    const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && !e.disabled;
  };
  const found = collect(document, []);
  // Modern pages make a <div> clickable with a listener the markup does not show: the pointer cursor gives it away. Only the outermost such element with some text, none inside a control already found.
  const have = new Set(found);
  const extra = [];
  const all = document.querySelectorAll('body *');
  for (let i = 0; i < all.length && i < 4000 && extra.length < 60; i++) {
    const e = all[i];
    if (have.has(e) || e.closest('a, button, input, select, textarea, [role=button], [role=link]') || e.shadowRoot) continue;
    if (getComputedStyle(e).cursor !== 'pointer') continue;
    const t = (e.innerText || '').trim();
    // a control inside it is the one to use, except a file field that is not shown: then the thing around it is the upload button (an editor's picture button)
    if (!t || t.length > 80 || [...e.querySelectorAll('a, button, input, select, textarea')].some(c => !(c.matches('input[type=file]') && !shown(c)))) continue;
    if (e.parentElement && getComputedStyle(e.parentElement).cursor === 'pointer') continue;  // the parent is the clickable one
    extra.push(e);
  }
  const els = [...found, ...extra].filter(shown).slice(0, limit);
  els.forEach((e, i) => e.setAttribute('data-bd-ref', String(offset + i)));
  const clean = t => (t || '').replace(/\s+/g, ' ').trim();
  const labelOf = e => {
    const ids = (e.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean);
    if (ids.length) {
      const t = clean(ids.map(id => (document.getElementById(id) || {}).innerText || '').join(' '));
      if (t) return t;
    }
    if (e.labels && e.labels.length) return clean([...e.labels].map(l => l.innerText || l.textContent).join(' '));
    return '';
  };
  return els.map((e, i) => {
    const tag = e.tagName.toLowerCase();
    let name = labelOf(e) || clean(e.getAttribute('aria-label')) || clean(e.innerText) || clean(e.value) || clean(e.placeholder) || clean(e.title) || clean(e.name);
    if (tag === 'select') {
      const opts = [...e.options].map(o => clean(o.text)).filter(Boolean);
      const chosen = e.options[e.selectedIndex] ? clean(e.options[e.selectedIndex].text) : '';
      name = (name || 'list') + (chosen ? ' [chosen: ' + chosen + ']' : '') + (opts.length ? ' [options: ' + opts.slice(0, 8).join(' | ') + ']' : '');
    }
    if (e.isContentEditable && tag !== 'input' && tag !== 'textarea') name = (clean(e.getAttribute('aria-label')) || clean(e.getAttribute('data-placeholder')) || 'text editor') + ' [rich text editor]';
    if (tag === 'input' && e.type === 'file') name = (name || 'file field') + (e.files && e.files.length ? ' [attached: ' + e.files[0].name + ']' : ' [file field]');
    if (tag === 'input' && e.type === 'password') name = (name || 'password') + ' [password]';
    if (tag === 'input' && (e.type === 'checkbox' || e.type === 'radio')) name = (name || e.type) + (e.checked ? ' [checked]' : ' [not checked]');
    const aria = e.getAttribute('aria-checked') || e.getAttribute('aria-pressed') || e.getAttribute('aria-expanded');
    if (aria !== null && tag !== 'input') name = (name || e.getAttribute('role') || tag) + ' [' + (e.getAttribute('aria-checked') !== null ? 'checked: ' : e.getAttribute('aria-pressed') !== null ? 'pressed: ' : 'expanded: ') + aria + ']';
    const holds = tag !== 'input' && e.querySelectorAll('input[type=file]').length === 1 && (e.innerText || '').trim().length <= 80;
    name = name.slice(0, 160) + (holds ? ' [picks a file: browser_upload]' : '');
    return { ref: offset + i, tag: tag, role: e.getAttribute('role') || '', type: e.getAttribute('type') || '', holds_file: holds,
             name: name, href: (e.getAttribute('href') || '').slice(0, 100) };
  });
}"""


def _elements(page: Any) -> list[dict[str, Any]]:
    """The controls of the page, numbered: the main document and every frame in it (a login box or an editor is often in a frame), through shadow roots."""
    out: list[dict[str, Any]] = []
    try:
        frames = list(page.frames)
    except Exception:
        return out
    for fr in frames:
        room = MAX_ELEMENTS - len(out)
        if room <= 0:
            break
        try:
            items = fr.evaluate(_TAG_ELEMENTS, {"offset": len(out) + 1, "limit": room})  # the numbers start at 1: a model that fills an optional ref with 0 then means "no element"
        except Exception:  # a frame that is gone, or not ready
            continue
        out.extend(items)
    return out


def _locator(page: Any, ref: int) -> Any:
    """The element a ref names, in whichever frame it is."""
    css = f'[data-bd-ref="{int(ref)}"]'
    for fr in page.frames:
        try:
            loc = fr.locator(css)
            if loc.count() > 0:
                return loc.first
        except Exception:
            continue
    return page.locator(css).first


def current_host() -> str:
    """The host of the page now open (empty before any page is open). Used to decide which site a step concerns."""
    def get(page):
        return host_of(page.url)

    value = _run(get, timeout=20)
    return value if isinstance(value, str) else ""


def element_name(ref: int) -> str:
    """The visible name of one element by its ref (used to see whether a click is sensitive before it happens)."""
    def name(page):
        for e in _elements(page):
            if e.get("ref") == int(ref):
                return e.get("name", "")
        return ""

    value = _run(name, timeout=20)
    return value if isinstance(value, str) else ""


def open_page(url: str) -> str:
    url = (url or "").strip()
    if not re.match(r"^https?://", url):
        raise ValueError("Give a full web address starting with https:// (file:// and other schemes are not used).")

    def go(page):
        # A page already open at this address is not loaded again: a second load reset the page under the researcher.
        if _same_page(page.url, url):
            wait_kind = check_handoff(page)
            note = f" {HANDOFF_TEXT[wait_kind]}" if wait_kind else ""
            return f"Already open at {page.url} — title: {page.title()}.{note}"
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(600)
        wait_kind = check_handoff(page)
        note = f" {HANDOFF_TEXT[wait_kind]}" if wait_kind else ""
        return f"Opened {page.url} — title: {page.title()}.{note}"

    return _run(go)


def _dialog_note() -> str:
    if not _DIALOGS:
        return ""
    seen = "; ".join(_DIALOGS)
    _DIALOGS.clear()
    return f" A dialog appeared and was handled ({seen})."


def read_page(max_chars: int = MAX_TEXT, mode: str = "text", ref: int | None = None) -> str:
    """The open page: its text and a numbered list of its controls (mode "text"), or its structure as an accessibility tree, headings, landmarks, tables, lists and controls by role (mode "tree").
    With `ref`, only that element: its text, or its subtree."""
    def read(page):
        n = max(500, min(int(max_chars or MAX_TEXT), 40000))
        if ref is not None:
            loc = _locator(page, int(ref))
            if mode == "tree":
                body = loc.aria_snapshot(timeout=15000)
            else:
                body = " ".join(loc.inner_text(timeout=15000).split())
            return f"Element {ref} of {page.url}:" + _dialog_note() + "\n" + body[:n] + (" ... (truncated)" if len(body) > n else "")
        wait_kind = check_handoff(page)
        lines = [f"Page: {page.url}", f"Title: {page.title()}"]
        tabs = [q for q in _OWN if not q.is_closed()]
        if len(tabs) > 1:
            lines.append(f"Tabs: {len(tabs)} open (browser_tabs lists them)")
        if wait_kind:
            lines += ["Waiting for the researcher: " + HANDOFF_TEXT[wait_kind]]
        if _DIALOGS:
            lines.append("Dialog:" + _dialog_note())
        if mode == "tree":
            try:
                body = page.locator("body").aria_snapshot(timeout=15000)
            except Exception:
                body = ""
            lines += ["", "Structure:", body[:n] + (" ... (truncated)" if len(body) > n else ""), "", "Elements (use the ref number):"]
        else:
            try:
                text = " ".join(page.inner_text("body", timeout=15000).split())
            except Exception:
                text = ""
            lines += ["", "Text:", text[:n] + (" ... (truncated)" if len(text) > n else ""), "", "Elements (use the ref number):"]
        for e in _elements(page):
            kind = e.get("role") or e.get("type") or e.get("tag")
            lines.append(f"[{e['ref']}] {kind}: {e.get('name') or '(no name)'}")
        return "\n".join(lines)

    return _run(read)


def click(ref: int, button: str = "left", double: bool = False) -> str:
    """Click an element (the left button; or right or middle, or a double click). A tab the click opens is named, and a dialog that appeared."""
    btn = button if button in ("left", "right", "middle") else "left"

    def do(page):
        before = len([q for q in _OWN if not q.is_closed()])
        loc = _locator(page, ref)
        if double:
            loc.dblclick(button=btn, timeout=15000)
        else:
            loc.click(button=btn, timeout=15000)
        try:
            page.wait_for_load_state("domcontentloaded", timeout=30000 if btn == "left" and not double else 3000)
        except Exception:  # noqa: BLE001 - not every click loads a page
            pass
        page.wait_for_timeout(300)
        wait_kind = check_handoff(page)
        note = f" {HANDOFF_TEXT[wait_kind]}" if wait_kind else ""
        tabs = [q for q in _OWN if not q.is_closed()]
        if len(tabs) > before:
            note += f" A new tab opened ({tabs[-1].url}): browser_tabs with action select and index {len(tabs) - 1} works there."
        how = {"left": "", "right": " with the right button", "middle": " with the middle button"}[btn] + (" (double)" if double else "")
        return f"Clicked element {ref}{how}. Now at {page.url} — title: {page.title()}.{note}{_dialog_note()}"

    return _run(do)


def hover(ref: int) -> str:
    """Move the mouse over an element: menus that open on hover, tooltips."""
    def do(page):
        loc = _locator(page, ref)
        loc.hover(timeout=15000)
        page.wait_for_timeout(400)
        return f"Hovering over element {ref}. Read the page to see what appeared." + _dialog_note()

    return _run(do)


def drag(ref: int, to_ref: int) -> str:
    """Drag one element onto another: a slider, a sortable list, a file onto a drop area."""
    def do(page):
        _locator(page, ref).drag_to(_locator(page, to_ref), timeout=15000)
        page.wait_for_timeout(300)
        return f"Dragged element {ref} onto element {to_ref}." + _dialog_note()

    return _run(do)


def scroll_to(ref: int) -> str:
    def do(page):
        _locator(page, ref).scroll_into_view_if_needed(timeout=10000)
        return f"Scrolled element {ref} into view."

    return _run(do)


def check(ref: int, checked: bool = True) -> str:
    """Set a check box, a radio button or a switch on or off, and read it back."""
    def do(page):
        loc = _locator(page, ref)
        try:
            loc.set_checked(bool(checked), timeout=10000)
        except Exception:  # noqa: BLE001 - a custom switch that is not an input: click it when it is not in the wanted state
            state = (loc.get_attribute("aria-checked") or "").lower()
            if (state == "true") != bool(checked):
                loc.click(timeout=10000)
        try:
            now = loc.is_checked(timeout=3000)
        except Exception:  # noqa: BLE001
            now = (loc.get_attribute("aria-checked") or "").lower() == "true"
        return f"Element {ref} is now {'checked' if now else 'not checked'}."

    return _run(do)


def wait_for(text: str, gone: bool = False, seconds: float = 10) -> str:
    """Wait until some text appears on the page (or disappears): a result after a search, a message after a save."""
    needle = str(text or "").strip()
    if not needle:
        return "Give the text to wait for."
    limit = max(1.0, min(float(seconds or 10), 30.0))

    def do(page):
        try:
            page.wait_for_function("([t, gone]) => (document.body.innerText || '').includes(t) !== gone", arg=[needle, bool(gone)], timeout=int(limit * 1000))
        except Exception:  # noqa: BLE001
            return Failed(f"“{needle[:60]}” did not {'go away' if gone else 'appear'} within {limit:g} seconds." + _dialog_note())
        return f"“{needle[:60]}” {'is gone' if gone else 'is on the page'}." + _dialog_note()

    return _run(do)


def console(limit: int = 30) -> str:
    """What the page's console and network said lately: errors, warnings, page errors, failed requests and responses of 400 or more. Useful when a page does not do what it should."""
    n = max(1, min(int(limit or 30), 80))

    def do(page):
        lines = list(_LOG)[-n:]
        return "\n".join(lines) if lines else "The console and the network have reported no errors, warnings or failed requests."

    return _run(do)


def tabs(action: str = "list", url: str = "", index: int = 0) -> str:
    """The agent's own tabs: list them, open a new one (with an address), select one by its number, close one. The researcher's own tabs are not shown and not touched."""
    act = (action or "list").strip().lower()

    def do(page):
        mine = [q for q in _OWN if not q.is_closed()]
        if act == "new":
            if url and not re.match(r"^https?://", url.strip()):
                return "Give a full web address starting with https://."
            new = page.context.new_page()
            _adopt(new)
            if url:
                new.goto(url.strip(), wait_until="domcontentloaded", timeout=45000)
            _SWITCH["page"] = new
            return f"Opened tab {len([q for q in _OWN if not q.is_closed()]) - 1}" + (f" at {new.url}." if url else ".")
        if act in ("select", "close"):
            if not 0 <= int(index) < len(mine):
                return f"There is no tab {index}. The agent's tabs are 0 to {len(mine) - 1}."
            target = mine[int(index)]
            if act == "select":
                target.bring_to_front()
                _SWITCH["page"] = target
                return f"Working in tab {index}: {target.url} — {target.title()}."
            if len(mine) == 1:
                return "That is the only tab. Open another before closing it."
            target.close()
            rest = [q for q in _OWN if not q.is_closed()]
            _SWITCH["page"] = rest[-1]
            return f"Closed tab {index}. Working in {rest[-1].url}."
        if act != "list":
            return "The action is list, new, select or close."
        rows = [f"[{i}] {q.url} — {q.title()}" + (" (current)" if q is page else "") for i, q in enumerate(mine)]
        return "\n".join(rows) or "No tab is open."

    return _run(do)


def type_text(ref: int, text: str, submit: bool = False) -> str:
    def do(page):
        loc = _locator(page, ref)
        loc.fill(str(text)[:2000], timeout=15000)
        if submit:
            loc.press("Enter", timeout=5000)
        return f"Typed into element {ref}" + (" and pressed Enter." if submit else ".")

    return _run(do)


def press(key: str) -> str:
    keys = str(key or "").strip()
    if not keys or len(keys) > 40:
        return "Give one key, such as Enter, Tab or Escape."

    def do(page):
        page.keyboard.press(keys)
        return f"Pressed {keys}."

    return _run(do)


# Fields that are never filled by the agent: a password, a code, an identity or a card number (the researcher types those).
CREDENTIAL_FIELD = re.compile(r"password|passcode|passwd|one.time|verification code|\bcvv\b|card number|credit card|bank account|iban|"
                              r"social security|\bssn\b|密码|口令|验证码|身份证|银行卡|卡号|信用卡|社保", re.IGNORECASE)


def credential_field(label: str) -> bool:
    """True for a field the agent must not fill: the researcher types a password, a code or a card or identity number."""
    return bool(CREDENTIAL_FIELD.search(label or ""))


def find(text: str, limit: int = 12) -> str:
    """The elements of the open page whose name or label contains the text, with their refs. Use it on a long page instead of scanning."""
    needle = " ".join(str(text or "").split()).lower()
    if not needle:
        return "Give some words of the element's label or text."
    n = max(1, min(int(limit or 12), 40))

    def look(page):
        hits = [e for e in _elements(page) if needle in str(e.get("name") or "").lower()][:n]
        if not hits:
            return f"No element on the page is named like “{text}”. Read the page, or scroll and try again."
        return "\n".join(f"[{e['ref']}] {e.get('role') or e.get('type') or e.get('tag')}: {e.get('name') or '(no name)'}" for e in hits)

    return _run(look)


def choose(ref: int, option: str) -> str:
    """Picks an option of a drop-down list by its visible text (or by its value)."""
    choice = str(option or "").strip()
    if not choice or len(choice) > 200:
        return "Give the option's text."

    def do(page):
        loc = _locator(page, ref)
        try:
            loc.select_option(label=choice, timeout=10000)
        except Exception:
            loc.select_option(value=choice, timeout=10000)
        return f"Chose “{choice}” in element {ref}."

    return _run(do)


def upload(ref: int, path: str) -> str:
    """Attaches a file from the app's own folders to a page (a resume, a certificate, a picture in an editor). The element may be the file field itself, a button with the file field
    hidden inside it (an editor's picture button), or a button that opens the file dialog; the dialog is answered by the browser and never shows."""
    from biomni_ui.agent import senses

    target = senses.resolve_file(path)
    if target.suffix.lower() in senses.BLOCKED_EXT:
        raise ValueError("Programs and scripts are not attached to a page.")

    def do(page):
        loc = _locator(page, ref)
        info = loc.evaluate("""e => ({ field: e.matches('input[type=file]'), inside: e.querySelectorAll('input[type=file]').length,
          name: (e.innerText || e.value || e.getAttribute('aria-label') || e.title || '').replace(/\\s+/g, ' ').trim().slice(0, 120) })""")
        if info["field"]:
            loc.set_input_files(str(target), timeout=20000)
            return f"Attached {target.name} to element {ref}."
        name = str(info.get("name") or "")
        if sensitive(name):  # an upload never presses a button that may send, publish, pay or delete
            return f"Nothing was done: element {ref} (“{name[:60]}”) may send, publish, pay or delete, so no file is attached through it."
        if info["inside"] == 1:
            loc.locator("input[type=file]").set_input_files(str(target), timeout=20000)
        elif UPLOAD_NAME.search(name):
            try:
                with page.expect_file_chooser(timeout=8000) as chooser:
                    loc.click(timeout=10000)
                chooser.value.set_files(str(target), timeout=20000)
            except Exception as e:  # noqa: BLE001 - the model is told what happened and looks at the page
                return f"Could not attach {target.name}: element {ref} (“{name[:60]}”) was clicked and no file dialog opened ({type(e).__name__}). Read the page: it may have opened a menu with its own upload entry."
        else:
            return f"Nothing was done: element {ref} (“{name[:60]}”) is not a file field and does not look like an upload button. Find the file field or the upload button (browser_find)."
        page.wait_for_timeout(1500)  # the page takes the file and shows it
        return f"Gave {target.name} to the upload button “{name[:60]}” (element {ref}). Read the page to check that it arrived."

    return _run(do)


def paste_html(ref: int, path: str) -> str:
    """Puts formatted text (an HTML file of the app's own folders) into an editor of the page as a paste, without the computer's clipboard: the page gets a paste event that carries the HTML,
    which is what Ctrl+V gives it. It works with the screen locked or another program holding the clipboard, and it leaves the person's clipboard alone. A password field is refused."""
    from biomni_ui.agent import senses

    target = senses.resolve_file(path)
    if target.suffix.lower() not in (".html", ".htm", ".txt"):
        raise ValueError("Give an .html file (python -m biomni_ui.tools.wechat_html makes one from a Markdown article).")
    html = target.read_text(encoding="utf-8", errors="replace")
    if not html.strip():
        raise ValueError("The file is empty.")
    if len(html) > 400_000:
        raise ValueError("The file is too large to paste (over 400 000 characters): paste it in parts.")
    payload_js = """(el, payload) => {
  el.focus();
  const holder = document.createElement('div');
  holder.innerHTML = payload.html;
  const dt = new DataTransfer();
  dt.setData('text/html', payload.html);
  dt.setData('text/plain', holder.innerText || holder.textContent || '');
  const ev = new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true });
  const untouched = el.dispatchEvent(ev);   // false: the editor handled the paste itself
  if (untouched) { document.execCommand('insertHTML', false, payload.html); }
  const text = (el.innerText || el.value || '').length;
  return { handled_by_editor: !untouched, text_length: text, pictures: el.querySelectorAll ? el.querySelectorAll('img').length : 0 };
}"""

    def do(page):
        loc = _locator(page, ref)
        if (loc.get_attribute("type") or "").lower() == "password":
            raise ValueError("A password field is never filled.")
        info = loc.evaluate(payload_js, {"html": html})
        how = "the editor handled the paste itself" if info.get("handled_by_editor") else "the page took it as plain editing"
        embedded = len(re.findall(r"<img\b[^>]*\bsrc\s*=\s*[\"']?data:", html, re.IGNORECASE))
        note = (f" The HTML carries {embedded} picture(s) inside it (data: addresses), which editors usually drop: if they do not show, upload each with browser_upload on the editor's picture button."
                if embedded else "")
        return f"Pasted {len(html)} characters of formatted text into element {ref} ({how}); the editor now holds {info.get('text_length')} characters and {info.get('pictures')} pictures. Read the page to check it.{note}"

    return _run(do)


_NOT_TEXT = {"checkbox", "radio", "file", "submit", "button", "image", "reset", "hidden", "range", "color"}


def _kind_of(e: dict[str, Any]) -> str:
    tag, role, typ, name = str(e.get("tag") or ""), str(e.get("role") or ""), str(e.get("type") or "").lower(), str(e.get("name") or "")
    if typ == "file":
        return "file"
    if tag == "select" or role == "combobox":
        return "select"
    if typ in ("checkbox", "radio") or role in ("checkbox", "radio", "switch"):
        return "check"
    if "[rich text editor]" in name or (role == "textbox" and tag not in ("input", "textarea")):
        return "editor"
    if tag == "textarea" or (tag == "input" and typ not in _NOT_TEXT):
        return "text"
    if tag in ("button", "a", "summary") or role in ("button", "link", "menuitem", "tab") or typ in ("submit", "button"):
        return "button"
    return "other"


def _plain(name: str) -> str:
    return re.sub(r"\s*\[[^\]]*\]\s*$", "", name or "").strip().lower()


def _takes_file(e: dict[str, Any]) -> bool:
    """A control that is not a file field but takes a file: the file field hidden inside it, or a button whose name says it uploads."""
    name = str(e.get("name") or "")
    return bool(e.get("holds_file")) or (_kind_of(e) == "button" and bool(UPLOAD_NAME.search(name)) and not sensitive(name))


def _match(els: list[dict[str, Any]], label: str, kinds: tuple[str, ...], also: Callable[[dict[str, Any]], bool] | None = None) -> tuple[dict[str, Any] | None, str]:
    """The element a label names: among the controls of those kinds, the name that equals it, else starts with it, else contains it. More than one at the best level is not guessed.
    When no control of those kinds is called that, the controls `also` accepts are looked at the same way."""
    want = (label or "").strip().lower()
    if not want:
        return None, "an empty label"
    pool = [e for e in els if _kind_of(e) in kinds]
    if also is not None and not any(want in _plain(str(e.get("name") or "")) for e in pool):
        pool = [e for e in els if also(e)]
    for level, test in (("equals", lambda n: n == want), ("starts", lambda n: n.startswith(want)), ("contains", lambda n: want in n)):
        hits = [e for e in pool if test(_plain(str(e.get("name") or "")))]
        if len(hits) == 1:
            return hits[0], ""
        if len(hits) > 1:
            return None, f"“{label}” matches {len(hits)} controls: " + ", ".join(f"[{e['ref']}] {str(e.get('name'))[:30]}" for e in hits[:5])
    return None, f"no control called “{label}”"


def fill_form(fields: list[dict[str, Any]] | None = None, uploads: list[dict[str, Any]] | None = None, pastes: list[dict[str, Any]] | None = None,
              choices: list[dict[str, Any]] | None = None, checks: list[dict[str, Any]] | None = None, click_label: str = "", read_after: bool = True) -> str:
    """A whole form by the names of its controls, in one step: the page is read, each label is matched to its control, and the fields are filled, files attached, formatted text pasted, options
    chosen, boxes ticked and (last) one button clicked. If a label matches no control or more than one, nothing at all is done and the controls are listed, so the next call can name them better.
    A button whose name says it sends, publishes or pays is not clicked here when the label did not say so: that goes through browser_click, which asks."""
    fields, uploads, pastes, choices, checks = (list(x or []) for x in (fields, uploads, pastes, choices, checks))
    if not (fields or uploads or pastes or choices or checks or click_label):
        return "Nothing to do: give fields, uploads, pastes, choices, checks or click."

    def resolve(page):
        els = _elements(page)
        plan: dict[str, list] = {"fields": [], "uploads": [], "pastes": [], "choices": [], "checks": []}
        problems: list[str] = []

        def one(key, items, kinds, also):
            for it in items:
                if not isinstance(it, dict):
                    continue
                e, err = _match(els, str(it.get("label") or ""), kinds, also)
                if e is None:
                    problems.append(err)
                else:
                    plan[key].append((e, it))

        one("fields", fields, ("text", "editor"), None)
        one("uploads", uploads, ("file",), _takes_file)
        one("pastes", pastes, ("editor", "text"), None)
        one("choices", choices, ("select",), None)
        one("checks", checks, ("check",), None)
        target = None
        if click_label:
            target, err = _match(els, click_label, ("button",))
            if target is None:
                problems.append(err)
        listing = [f"[{e['ref']}] {_kind_of(e)}: {str(e.get('name') or '')[:60]}" for e in els if _kind_of(e) != "other" or e.get("holds_file")][:60]
        return plan, target, problems, listing

    plan, target, problems, listing = _run(resolve)
    if problems:
        return "Nothing was done: " + "; ".join(problems) + "\nControls on the page:\n" + "\n".join(listing)
    lines: list[str] = []

    def step(label: str, out: str) -> bool:
        lines.append(f"{len(lines) + 1}. {label}: {str(out)[:300]}")
        return not str(out).startswith(("The browser step failed", "Refused", "Could not", "Error"))

    ok = True
    if plan["fields"]:
        ok = step("fill " + ", ".join(str(it.get("label")) for _, it in plan["fields"]), fill_many([{"ref": e["ref"], "text": str(it.get("text") or "")} for e, it in plan["fields"]]))
    for e, it in plan["uploads"] if ok else []:
        ok = step(f"attach to {it.get('label')}", upload(int(e["ref"]), str(it.get("path") or ""))) and ok
    for e, it in plan["pastes"] if ok else []:
        ok = step(f"paste into {it.get('label')}", paste_html(int(e["ref"]), str(it.get("path") or ""))) and ok
    for e, it in plan["choices"] if ok else []:
        ok = step(f"choose in {it.get('label')}", choose(int(e["ref"]), str(it.get("option") or ""))) and ok
    for e, it in plan["checks"] if ok else []:
        ok = step(f"tick {it.get('label')}", check(int(e["ref"]), bool(it.get("checked", True)))) and ok
    if ok and target is not None:
        if sensitive(str(target.get("name") or "")) and not sensitive(click_label):
            lines.append(f"Did not click “{target.get('name')}”: its name says it may send, publish or pay, and your label did not. Use browser_click on [{target['ref']}] so it is asked.")
            ok = False
        else:
            ok = step(f"click {target.get('name')}", click(int(target["ref"])))
    elif not ok:
        lines.append("Stopped at the first failure; the rest was not done.")
    if read_after:
        lines.append("Page now:\n" + read_page(6000, "tree", None))
    return "\n".join(lines)


def fill_many(fields: list[dict[str, Any]]) -> str:
    """Types into several fields of the page in one step: [{"ref": 12, "text": "..."}]. Credential fields are refused, not filled."""
    rows = [f for f in (fields or []) if isinstance(f, dict)][:30]
    if not rows:
        return "Give the fields to fill: a list of {ref, text}."

    def do(page):
        done, skipped = [], []
        elements = {e.get("ref"): e for e in _elements(page)}
        for f in rows:
            ref = int(f.get("ref") or 0)
            label = str(elements.get(ref, {}).get("name") or "")
            if credential_field(label):
                skipped.append(f"{ref} ({label[:40] or 'a credential field'})")
                continue
            _locator(page, ref).fill(str(f.get("text") or "")[:2000], timeout=15000)
            done.append(str(ref))
        out = f"Filled {len(done)} field(s)" + (f": {', '.join(done)}" if done else "") + "."
        if skipped:
            out += " Not filled (the researcher types these): " + "; ".join(skipped) + "."
        return out

    return _run(do)


def scroll(direction: str = "down", amount: int = 600) -> str:
    dy = abs(int(amount or 600)) * (1 if direction != "up" else -1)

    def do(page):
        page.mouse.wheel(0, dy)
        page.wait_for_timeout(300)
        return f"Scrolled {'up' if dy < 0 else 'down'}."

    return _run(do)


def back() -> str:
    def do(page):
        page.go_back(timeout=20000)
        return f"Went back to {page.url}."

    return _run(do)


def wait(seconds: float = 2) -> str:
    s = max(0.2, min(float(seconds or 2), 15.0))
    time.sleep(s)
    return f"Waited {s:g} seconds."


def screenshot(ref: int | None = None, full_page: bool = False) -> str:
    """A picture of the page, of one element (a chart, a table, a captcha-free widget) when `ref` is given, or of the whole page length with `full_page`."""
    SHOTS.mkdir(parents=True, exist_ok=True)
    path = SHOTS / f"page-{int(time.time() * 1000)}.png"

    def snap(page):
        if ref is not None:
            _locator(page, int(ref)).screenshot(path=str(path), timeout=15000)
        else:
            page.screenshot(path=str(path), full_page=bool(full_page))
        return f"Screenshot saved: {path}. Look at it with look_at_image to read the page as a picture."

    return _run(snap)


def sensitive(name: str) -> bool:
    return bool(SENSITIVE.search(name or ""))


# ---- a page that waits for the researcher, and the media on a page ---------------------------------------------------------------
# The agent never types a password or a one-time code, and never solves or passes a check (a CAPTCHA, a human check). When a page asks for
# one of these, the agent stops there and says so. The researcher finishes it in the browser window (the same window keeps the sign-in);
# the agent then continues with browser_resume, which looks at the page again before it goes on.

HANDOFF_JS = """() => {
  const vis = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const frames = [...document.querySelectorAll('iframe')].map(f => (f.src || '') + ' ' + (f.title || '')).join(' ');
  const challengeEl = [...document.querySelectorAll('[class*=captcha], [id*=captcha], [class*=geetest], [id*=geetest], [class*=turnstile]')].some(vis);
  const text = ((document.body && document.body.innerText) || '').slice(0, 4000);
  const human = /verify you are (a )?human|are you a robot|checking your browser|just a moment|人机验证|安全验证|滑动验证|点击验证|请完成验证|拖动滑块|安全检测/i.test(text) || /just a moment/i.test(document.title || '');
  if (/recaptcha|hcaptcha|turnstile|captcha|geetest/i.test(frames) || challengeEl || human) return 'check';
  const code = [...document.querySelectorAll('input')].some(e => vis(e) && (e.autocomplete === 'one-time-code' || /验证码|verification code|one-time/i.test((e.name || '') + ' ' + (e.placeholder || '') + ' ' + (e.getAttribute('aria-label') || ''))));
  if (code) return 'code';
  if ([...document.querySelectorAll('input[type=password]')].some(vis)) return 'sign_in';
  // a page that asks for a login before it goes on (the sign-in field is not always on the first screen)
  if (/请先登录|登录后(即可|可以|查看|使用|投递|沟通)|扫码登录|微信扫一扫，选择|扫一扫.{0,8}登录|使用账号登录/.test(text)) return 'sign_in';
  return '';
}"""
HANDOFF_TEXT = {
    "sign_in": "This page asks you to sign in. The agent does not type passwords. Sign in yourself in the browser window, then ask the agent to continue.",
    "code": "This page asks for a one-time code. The agent does not type codes. Enter it yourself in the browser window, then ask the agent to continue.",
    "check": "This page shows a check (a CAPTCHA or a human check). The agent does not solve or pass checks. Complete it yourself in the browser window, then ask the agent to continue.",
}
_WAIT: dict[str, str] = {"kind": "", "url": ""}


def waiting() -> str:
    """What the open page waits for the researcher to do ('sign_in', 'code' or 'check'), or '' when no page waits."""
    return _WAIT["kind"]


def _handoff_kind(page: Any) -> str:
    try:
        return str(page.evaluate(HANDOFF_JS) or "")
    except Exception:
        return ""


def check_handoff(page: Any) -> str:
    """Looks at the open page for a sign-in, a one-time code or a check, and remembers it until the page is no longer waiting."""
    kind = _handoff_kind(page)
    if kind:
        if _WAIT["kind"] != kind or _WAIT["url"] != page.url:
            audit("handoff", host_of(page.url), kind, "waiting for the researcher")
        _WAIT.update(kind=kind, url=page.url)
    else:
        _WAIT.update(kind="", url="")
    return kind


def resume() -> str:
    """Continues after the researcher has finished the sign-in, the code or the check: the page is checked again first."""
    def do(page):
        kind = check_handoff(page)
        if kind:
            return f"The page still waits for the researcher. {HANDOFF_TEXT[kind]}"
        return f"Continued at {page.url} — title: {page.title()}. Read the page with browser_read."

    return _run(do)


MEDIA_JS = """() => [...document.querySelectorAll('video, audio')].slice(0, 8).map((m, i) => {
  m.setAttribute('data-bd-media', String(i));
  return { i: i, kind: m.tagName.toLowerCase(), src: (m.currentSrc || m.src || '').slice(0, 200),
           duration: isFinite(m.duration) ? Math.round(m.duration) : null,
           tracks: [...m.querySelectorAll('track')].map((t, j) => ({ j: j, kind: t.kind, lang: t.srclang || '', label: t.label || '', src: (t.src || '').slice(0, 300) })) };
})"""
MEDIA_STATE_JS = """(i) => { const m = document.querySelector('[data-bd-media="' + i + '"]');
  return m ? { t: m.currentTime, paused: m.paused, duration: isFinite(m.duration) ? m.duration : 0 } : null; }"""
SEEK_JS = """(a) => new Promise((resolve) => {
  const m = document.querySelector('[data-bd-media="' + a.i + '"]');
  if (!m) { resolve(-1); return; }
  const done = () => { m.removeEventListener('seeked', done); resolve(m.currentTime); };
  m.addEventListener('seeked', done);
  setTimeout(done, 4000);
  m.currentTime = a.t;
})"""
PAUSE_JS = """(i) => { const m = document.querySelector('[data-bd-media="' + i + '"]'); if (m) m.pause(); return true; }"""
FETCH_TRACK_JS = """(src) => fetch(src, { credentials: 'omit' }).then(r => r.text()).then(t => t.slice(0, 200000)).catch(() => '')"""


def _vtt_lines(raw: str) -> list[str]:
    """The cues of a WebVTT (or SRT) caption file as 'start text' lines."""
    out: list[str] = []
    for block in re.split(r"\n\s*\n", (raw or "").replace("\r", "")):
        lines = [line for line in block.split("\n") if line.strip()]
        for k, line in enumerate(lines):
            if "-->" in line:
                start = line.split("-->")[0].strip()[:8]
                body = " ".join(x.strip() for x in lines[k + 1:]).strip()
                if body and not body.startswith(("WEBVTT", "NOTE")):
                    out.append(f"{start} {body}")
                break
    return out


def _video_frames(page: Any, i: int, count: int) -> list[str]:
    """Still frames of one video, taken at evenly spread times, then the video's time and pause state are put back."""
    st = page.evaluate(MEDIA_STATE_JS, i) or {}
    duration = float(st.get("duration") or 0)
    if duration <= 0:
        return ["(its length is not known yet: start it on the page, then ask again)"]
    orig_t, was_paused = float(st.get("t") or 0), bool(st.get("paused", True))
    shots: list[str] = []
    loc = page.locator(f'[data-bd-media="{i}"]').first
    try:
        loc.scroll_into_view_if_needed(timeout=5000)
        for k in range(count):
            page.evaluate(SEEK_JS, {"i": i, "t": duration * (k + 0.5) / count})
            page.wait_for_timeout(150)  # the seek is shown on the screen a moment after the video reports it
            path = SHOTS / f"media-{int(time.time())}-{i}-{k}.png"
            loc.screenshot(path=str(path), timeout=10000)
            shots.append(str(path))
    except Exception as e:  # reported with the frames that were taken
        shots.append(f"(a frame could not be taken: {type(e).__name__})")
    finally:
        page.evaluate(SEEK_JS, {"i": i, "t": orig_t})
        if was_paused:
            page.evaluate(PAUSE_JS, i)
    return shots


def media(frames: int = 3) -> str:
    """The video and audio of the open page: each one's captions (from its subtitle file) and, for a video, a few still frames to look at.
    The sound itself is not heard here; the speech is in the captions. A video's time and pause state are put back afterwards."""
    count = max(1, min(int(frames or 3), 6))

    def do(page):
        items = page.evaluate(MEDIA_JS) or []
        if not items:
            return "No video or audio on this page."
        out = [f"Media on {page.url}:"]
        for m in items[:4]:
            i = int(m["i"])
            length = f", about {m['duration']} s" if m.get("duration") else ""
            source = f", source {m['src']}" if m.get("src") else ""
            out.append(f"[{m['kind']} {i}]{length}{source}")
            if not m.get("tracks"):
                out.append("  No caption file on the page.")
            for t in m.get("tracks") or []:
                label = t.get("lang") or t.get("label") or "language unknown"
                text = "\n".join(_vtt_lines(page.evaluate(FETCH_TRACK_JS, t["src"]) or ""))[:3000] if t.get("src") else ""
                out.append(f"  Captions ({t.get('kind') or 'captions'}, {label}):\n{text}" if text else f"  Captions ({label}): not readable here (no file, or it is blocked).")
            if m["kind"] == "video" and sum(1 for x in items[:i] if x["kind"] == "video") < 2:
                out.append("  Frames: " + ", ".join(_video_frames(page, i, count)) + ". Look at them with look_at_image.")
        out.append("The app does not hear the page's sound. The speech is in the captions above, when the page has them. For a video with no "
                   "captions, ask the researcher for the file or a transcript.")
        return "\n".join(out)

    return _run(do, timeout=180)
