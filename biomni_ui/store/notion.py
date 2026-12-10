"""Notion as a source of the knowledge base: the pages the user shares with an integration they created in Notion.

Nothing is read until the user asks to sync. A sync lists the pages the integration can see, reads only the pages whose last-edited
time changed since the last sync, and keeps each one as text under ui_data/notion_text. A page that is no longer shared is removed
from the knowledge base (and only the local copy goes; nothing in Notion changes). Each page is one item of the knowledge base, so
the agent searches and reads it with the same tools as papers and files.

The token is kept in ui_data/notion.json on this computer. It is sent only to api.notion.com, and the page only learns whether one
is set and its last four characters. Error messages never contain it.
"""

from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable

import httpx

from biomni_ui.store import notes

ROOT = Path(__file__).resolve().parent.parent.parent
CONFIG_FILE = ROOT / "ui_data" / "notion.json"
TEXT_DIR = ROOT / "ui_data" / "notion_text"
API = "https://api.notion.com/v1"
NOTION_VERSION = "2022-06-28"  # the version whose page and block shapes the reader below is written for
TIMEOUT = 30
PACE = 0.35  # seconds between requests: Notion allows about three a second on average
MAX_PAGES = 500  # pages read in one sync; a larger workspace is read in part and the rest is left alone
MAX_BLOCKS = 1500  # blocks read from one page
MAX_DEPTH = 6  # nesting read inside a page (toggles, lists, columns)
PAGE_CHARS = 200_000  # text kept for one page
_TOKEN = re.compile(r"^(?:secret_|ntn_)[A-Za-z0-9_\-]{10,300}$")  # internal integration tokens: secret_… (older) and ntn_… (newer)
_ID = re.compile(r"^[0-9a-fA-F]{8}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{12}$")
_NO_CHILDREN = {"child_page", "child_database", "link_to_page"}  # listed by title; their contents are other pages
_LAYOUT = {"column_list", "column", "table", "synced_block", "template", "breadcrumb", "table_of_contents", "unsupported"}
_HEADINGS = {"heading_1": "# ", "heading_2": "## ", "heading_3": "### "}
_lock = threading.Lock()  # guards the config file
_state_lock = threading.Lock()
_state: dict[str, Any] = {"running": False, "done": 0, "total": 0, "phase": "", "error": ""}


class NotionError(ValueError):
    """A problem with Notion, worded for the user. It never contains the token."""


# ---- the token and the configuration ------------------------------------------------------------------------------------------

def _read() -> dict[str, Any]:
    try:
        raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _write(data: dict[str, Any]) -> None:
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _token() -> str | None:
    return str(_read().get("token") or "").strip() or None


# ---- the Notion API ---------------------------------------------------------------------------------------------------------

def _pace() -> None:
    if PACE:
        time.sleep(PACE)


def _seconds(value: Any) -> float:
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        return 1.0


def _explain(resp: httpx.Response, tok: str) -> str:
    code = resp.status_code
    if code == 401:
        return "Notion did not accept this token. Copy the whole token from the integration's page in Notion."
    if code == 403:
        return "This integration cannot read that page. In Notion, open the page's menu, choose Connections and add the integration."
    if code == 404:
        return "Notion cannot find that page. It may have been deleted, or it is not shared with the integration."
    detail = ""
    try:
        detail = str((resp.json() or {}).get("message") or "")
    except (ValueError, AttributeError):
        detail = ""
    detail = detail.replace(tok, "…")[:160]
    return f"Notion returned an error (HTTP {code})" + (f": {detail}" if detail else ".")


def _call(tok: str, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    """One request to the Notion API. Waits and retries when Notion asks it to slow down."""
    headers = {"Authorization": f"Bearer {tok}", "Notion-Version": NOTION_VERSION, "Content-Type": "application/json"}
    for attempt in range(4):
        _pace()
        try:
            resp = httpx.request(method, API + path, headers=headers, json=body, timeout=TIMEOUT)
        except httpx.HTTPError as e:
            raise NotionError("Could not reach Notion. Check the internet connection, then try again.") from e
        if resp.status_code == 429 and attempt < 3:
            time.sleep(min(_seconds(resp.headers.get("retry-after")), 10.0))
            continue
        if resp.status_code >= 400:
            raise NotionError(_explain(resp, tok))
        try:
            data = resp.json()
        except ValueError as e:
            raise NotionError("Notion sent a reply that could not be read.") from e
        return data if isinstance(data, dict) else {}
    raise NotionError("Notion is busy right now (too many requests). Try again in a minute.")


def _plain(rich: Any) -> str:
    if not isinstance(rich, list):
        return ""
    return "".join(str(x.get("plain_text") or "") for x in rich if isinstance(x, dict))


def _title(page: dict[str, Any]) -> str:
    for prop in (page.get("properties") or {}).values():
        if isinstance(prop, dict) and prop.get("type") == "title":
            return _plain(prop.get("title")).strip() or "Untitled"
    return "Untitled"


def _parent(page: dict[str, Any]) -> str:
    kind = str((page.get("parent") or {}).get("type") or "")
    return {"database_id": "database", "workspace": "workspace"}.get(kind, "page")


def _shared_pages(tok: str) -> tuple[list[dict[str, Any]], bool]:
    """The pages the integration can see, newest edit first, and whether that is all of them."""
    out: list[dict[str, Any]] = []
    cursor: str | None = None
    while True:
        body: dict[str, Any] = {
            "filter": {"property": "object", "value": "page"},
            "sort": {"direction": "descending", "timestamp": "last_edited_time"},
            "page_size": 100,
        }
        if cursor:
            body["start_cursor"] = cursor
        data = _call(tok, "POST", "/search", body)
        for p in data.get("results") or []:
            if not isinstance(p, dict) or p.get("object") != "page" or p.get("archived") or p.get("in_trash"):
                continue
            if not _ID.match(str(p.get("id") or "")):
                continue
            out.append(p)
            if len(out) >= MAX_PAGES:
                return out, False
        cursor = data.get("next_cursor")
        if not data.get("has_more") or not cursor:
            return out, True


def _line(block: dict[str, Any]) -> str | None:
    """One block as one line of text (Markdown-like), or None when it has nothing to keep."""
    kind = str(block.get("type") or "")
    data = block.get(kind) if isinstance(block.get(kind), dict) else {}
    text = _plain(data.get("rich_text"))
    if kind in _HEADINGS:
        return _HEADINGS[kind] + text if text else None
    if kind == "quote":
        return "> " + text if text else None
    if kind == "bulleted_list_item":
        return "- " + text if text else None
    if kind == "numbered_list_item":
        return "1. " + text if text else None
    if kind == "to_do":
        return ("- [x] " if data.get("checked") else "- [ ] ") + text if text else None
    if kind == "code":
        return "```" + str(data.get("language") or "") + "\n" + text + "\n```" if text else None
    if kind == "equation":
        return str(data.get("expression") or "") or None
    if kind == "divider":
        return "---"
    if kind == "table_row":
        cells = [_plain(c) for c in data.get("cells") or []]
        return " | ".join(cells) if any(cells) else None
    if kind == "child_page":
        return f"[Sub-page] {data.get('title') or ''}".rstrip()
    if kind == "child_database":
        return f"[Database] {data.get('title') or ''}".rstrip()
    if kind in ("bookmark", "link_preview", "embed"):
        return str(data.get("url") or "") or None
    if kind in ("image", "file", "pdf", "video", "audio"):
        caption = _plain(data.get("caption"))
        return f"[{kind}] {caption}".rstrip()
    if kind in _LAYOUT or kind == "link_to_page":
        return None
    return text or None  # paragraph, toggle, callout and anything else with text


def _read_children(tok: str, block_id: str, depth: int, lines: list[str], count: dict[str, Any]) -> None:
    cursor: str | None = None
    while True:
        path = f"/blocks/{block_id}/children?page_size=100" + (f"&start_cursor={cursor}" if cursor else "")
        data = _call(tok, "GET", path)
        for block in data.get("results") or []:
            if not isinstance(block, dict):
                continue
            if count["blocks"] >= MAX_BLOCKS:
                if not count["cut"]:
                    lines.append("[The rest of this page is not included: it is longer than the knowledge base reads.]")
                    count["cut"] = True
                return
            count["blocks"] += 1
            line = _line(block)
            if line is not None:
                lines.append("  " * depth + line)
            if block.get("has_children") and block.get("type") not in _NO_CHILDREN and depth < MAX_DEPTH and block.get("id"):
                _read_children(tok, str(block["id"]), depth + 1, lines, count)
                if count["cut"]:
                    return
        cursor = data.get("next_cursor")
        if not data.get("has_more") or not cursor or count["cut"]:
            return


def _page_text(tok: str, page_id: str) -> str:
    lines: list[str] = []
    _read_children(tok, page_id, 0, lines, {"blocks": 0, "cut": False})
    return "\n".join(lines)


def _safe(message: str, tok: str) -> str:
    return message.replace(tok, "…") if tok else message


# ---- the local copies -------------------------------------------------------------------------------------------------------

def get_page(page_id: str) -> dict[str, Any] | None:
    """The stored row of one Notion page, or None."""
    db = notes._connect()
    try:
        row = db.execute("SELECT * FROM notion_pages WHERE id = ?", (page_id,)).fetchone()
    finally:
        db.close()
    return dict(row) if row else None


def file_of(row: dict[str, Any]) -> Path | None:
    """The text file of a stored page, or None when it has none."""
    name = str(row.get("text_file") or "")
    return TEXT_DIR / name if name else None


def _store(pid: str, title: str, url: str, parent: str, edited: str, body: str) -> None:
    from biomni_ui.store import kb

    TEXT_DIR.mkdir(parents=True, exist_ok=True)
    name = f"{pid}.md"
    head = f"{title}\n{url}\nLast edited in Notion: {edited}\n\n"
    (TEXT_DIR / name).write_text(head + body[:PAGE_CHARS], encoding="utf-8")
    db = notes._connect()
    try:
        db.execute(
            "INSERT INTO notion_pages (id, title, url, parent, edited, text_file, synced) VALUES (?,?,?,?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET title=excluded.title, url=excluded.url, parent=excluded.parent, "
            "edited=excluded.edited, text_file=excluded.text_file, synced=excluded.synced",
            (pid, title[:400], url[:400], parent, edited, name, time.time()),
        )
        kb.write_notion_page(db, pid)
        db.commit()
    finally:
        db.close()


def _forget(ids: list[str]) -> None:
    from biomni_ui.store import kb

    rows = {pid: get_page(pid) for pid in ids}  # read before the write transaction opens
    db = notes._connect()
    try:
        for pid in ids:
            db.execute("DELETE FROM notion_pages WHERE id = ?", (pid,))
            kb.drop_notion_page(db, pid)
        db.commit()
    finally:
        db.close()
    for row in rows.values():
        path = file_of(row) if row else None
        if path is not None:
            path.unlink(missing_ok=True)


def _clear_pages() -> int:
    db = notes._connect()
    try:
        ids = [r["id"] for r in db.execute("SELECT id FROM notion_pages").fetchall()]
    finally:
        db.close()
    if ids:
        _forget(ids)
    return len(ids)


def _page_count() -> int:
    db = notes._connect()
    try:
        return int(db.execute("SELECT COUNT(*) FROM notion_pages").fetchone()[0])
    finally:
        db.close()


# ---- connecting, syncing, disconnecting -------------------------------------------------------------------------------------

def status() -> dict[str, Any]:
    """What the page shows. The token itself is never included."""
    cur = _read()
    tok = str(cur.get("token") or "").strip()
    last = cur.get("last_result") if tok and isinstance(cur.get("last_result"), dict) else None
    with _state_lock:
        st = dict(_state)
    return {
        "connected": bool(tok),
        "token_hint": ("…" + tok[-4:]) if tok else "",
        "workspace": str(cur.get("workspace") or "") if tok else "",
        "pages": _page_count(),
        "last_sync": float(cur.get("last_sync") or 0) if tok else 0.0,
        "last_result": last,
        "running": bool(st["running"]),
        "done": int(st["done"]),
        "total": int(st["total"]),
        "phase": str(st["phase"]),
        "error": str(st["error"]),
    }


def connect(raw: str) -> dict[str, Any]:
    """Checks the token with Notion and keeps it. Nothing is stored when Notion does not accept it."""
    tok = (raw or "").strip()
    if not _TOKEN.match(tok):
        raise NotionError("That does not look like a Notion token. It starts with secret_ or ntn_; copy it from the integration's page in Notion.")
    me = _call(tok, "GET", "/users/me")
    bot = me.get("bot") if isinstance(me.get("bot"), dict) else {}
    workspace = str(bot.get("workspace_name") or "")
    with _lock:
        cur = _read()
        old = str(cur.get("workspace") or "")
        cur.update({"token": tok, "workspace": workspace, "bot": str(me.get("name") or "")})
        _write(cur)
    if old and old != workspace:
        _clear_pages()  # the pages of the old workspace are not this one's
    return status()


def disconnect() -> dict[str, Any]:
    """Forgets the token and the local copies of the pages. Nothing in Notion changes."""
    with _state_lock:
        if _state["running"]:
            raise NotionError("A sync is running. Wait for it to finish, then disconnect.")
    with _lock:
        CONFIG_FILE.unlink(missing_ok=True)
    _clear_pages()
    return status()


def sync(tok: str, progress: Callable[[int, int], None] | None = None) -> dict[str, Any]:
    """Reads the shared pages that changed, adds the new ones and removes the ones no longer shared. Runs in the calling thread."""
    pages, complete = _shared_pages(tok)
    db = notes._connect()
    try:
        known = {r["id"]: r["edited"] for r in db.execute("SELECT id, edited FROM notion_pages").fetchall()}
    finally:
        db.close()
    result: dict[str, Any] = {"found": len(pages), "added": 0, "updated": 0, "unchanged": 0, "removed": 0,
                              "failed": [], "complete": complete, "synced": time.time()}
    for i, page in enumerate(pages, 1):
        pid = str(page["id"])
        edited = str(page.get("last_edited_time") or "")
        if known.get(pid) == edited and (TEXT_DIR / f"{pid}.md").exists():
            result["unchanged"] += 1
        else:
            title = _title(page)
            try:
                body = _page_text(tok, pid)
            except NotionError as e:
                result["failed"].append({"id": pid, "title": title, "error": str(e)})
            else:
                _store(pid, title, str(page.get("url") or ""), _parent(page), edited, body)
                result["updated" if pid in known else "added"] += 1
        if progress:
            progress(i, len(pages))
    if complete:
        seen = {str(p["id"]) for p in pages}
        gone = [pid for pid in known if pid not in seen]
        if gone:
            _forget(gone)
        result["removed"] = len(gone)
    result["failed"] = result["failed"][:20]
    return result


def _run(tok: str) -> None:
    def progress(done: int, total: int) -> None:
        with _state_lock:
            _state.update(done=done, total=total, phase="Reading pages from Notion")

    err = ""
    try:
        result = sync(tok, progress)
        with _lock:
            cur = _read()
            if cur.get("token") == tok:  # not disconnected while the sync ran
                cur.update({"last_sync": result["synced"], "last_result": result})
                _write(cur)
    except Exception as e:  # shown on the page; the token is removed from the message
        err = _safe(str(e) or "The sync did not finish.", tok)
    finally:
        with _state_lock:
            _state.update(running=False, error=err)


def start_sync() -> dict[str, Any]:
    """Starts a sync in the background and returns at once; the page polls the status for progress."""
    tok = _token()
    if not tok:
        raise NotionError("Connect Notion first: paste the integration's token.")
    with _state_lock:
        if _state["running"]:
            return status()
        _state.update(running=True, done=0, total=0, phase="Asking Notion which pages are shared", error="")
    threading.Thread(target=_run, args=(tok,), daemon=True).start()
    return status()
