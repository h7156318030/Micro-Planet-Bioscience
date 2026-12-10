"""The directory of important websites: the sites worth coming back to, kept in the library.

A task finds a regulator's page, a database, a journal's author instructions, a company's pipeline page. Without a place to keep it, the next task searches for it again.
The directory keeps each site with what it is for (a note), tags, a kind, the question that found it, and who added it (the user, or the agent when asked to remember a
site). It is part of the knowledge base: `library_search` finds a site by its words, `library_read` gives its note and address, and the agent then opens it with
`read_webpage`. The use of each site is counted (store/capabilities.py): how often the agent read it, whether it worked, how often the user opened it; the sites that are
used more rank higher when the agent searches. Sites the agent keeps using that are not in the directory are offered as suggestions.
"""

from __future__ import annotations

import re
import time
import uuid
from typing import Any
from urllib.parse import urlparse

from biomni_ui.store import capabilities, notes

KINDS = ("regulator", "database", "journal", "company", "news", "tool", "other")
MIN_SUGGEST_USES = 3  # a site the agent has read this often, and that is not in the directory, is suggested
NOISE_HOSTS = ("google.", "bing.com", "baidu.com", "360.cn", "so.com", "duckduckgo.com", "sogou.com", "yahoo.", "localhost", "127.0.0.1", "doi.org", "github.com", "githubusercontent.com")
MAX_NOTE = 1200


def _db():
    return notes._connect()


def normalize(url: str) -> tuple[str, str]:
    """(address, host): https is assumed, the fragment and a trailing slash on a path are dropped. ValueError for anything that is not a web address."""
    raw = (url or "").strip()
    if not raw:
        raise ValueError("Give the web address of the site.")
    if not re.match(r"^[a-z][a-z0-9+.-]*://", raw, re.IGNORECASE):
        raw = "https://" + raw
    parts = urlparse(raw)
    if parts.scheme not in ("http", "https") or not parts.hostname or "." not in parts.hostname:
        raise ValueError("That is not a web address (http or https).")
    host = parts.hostname.lower().removeprefix("www.")
    path = parts.path.rstrip("/")
    address = f"{parts.scheme}://{host}{(':' + str(parts.port)) if parts.port else ''}{path}" + (f"?{parts.query}" if parts.query else "")
    return address, host


def _row(r: Any) -> dict[str, Any]:
    d = dict(r)
    d["tags"] = [t for t in (d.get("tags") or "").split(",") if t]
    return d


def get(site_id: str) -> dict[str, Any] | None:
    db = _db()
    try:
        r = db.execute("SELECT * FROM sites WHERE id = ?", (site_id,)).fetchone()
    finally:
        db.close()
    return _row(r) if r else None


def _index(site_id: str) -> None:
    from biomni_ui.store import kb

    try:
        kb.upsert_site(site_id)
    except Exception:  # noqa: BLE001 - the index can be rebuilt from the table
        pass
    mirror()


def _db_is_scratch() -> bool:
    """True when the database is not the app's own (a test's temporary one): the copy of the directory is not written then, so that a test never overwrites the person's real copy."""
    from pathlib import Path

    return Path(notes.STORE).resolve() != Path(notes.DEFAULT_STORE).resolve()


def mirror() -> None:
    """Writes a copy of the directory into the websites folder of the library (sites.json, and sites.md to read), so it can be backed up or shared. The database stays the source of
    truth; a copy that cannot be written (a folder that is gone) is left for the next change."""
    import json
    from pathlib import Path

    from biomni_ui.store import libraries

    if _db_is_scratch():
        return
    try:
        folder = Path(libraries.extra_path("sites"))
        folder.mkdir(parents=True, exist_ok=True)
        db = _db()
        try:
            rows = [_row(r) for r in db.execute("SELECT * FROM sites ORDER BY created").fetchall()]
        finally:
            db.close()
        keep = ("url", "host", "title", "note", "tags", "kind", "added_by", "created", "updated")
        data = [{k: r.get(k) for k in keep} for r in rows]
        (folder / "sites.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        lines = ["# Important websites", "", "A copy kept by the app. Change the sites in the app, not here.", ""]
        for r in data:
            lines.append(f"- [{r['title'] or r['host']}]({r['url']})" + (f" ({r['kind']})" if r["kind"] else "") + (f": {r['note']}" if r["note"] else ""))
        (folder / "sites.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError:
        pass


def add(url: str, title: str = "", note: str = "", tags: str | list[str] = "", kind: str = "", source_task: str = "", source_prompt: str = "",
        added_by: str = "user") -> dict[str, Any]:
    """Keep a site. A site that is already in the directory is not added twice: its empty fields are filled from what is given, and it is returned with existing=True."""
    address, host = normalize(url)
    tag_text = ",".join(dict.fromkeys(t.strip() for t in (tags if isinstance(tags, list) else str(tags).split(",")) if t.strip()))[:200]
    kind = kind if kind in KINDS else ""
    db = _db()
    try:
        found = db.execute("SELECT * FROM sites WHERE url = ?", (address,)).fetchone()
        now = time.time()
        if found is not None:
            patch = {
                "title": found["title"] or title[:200], "note": found["note"] or note[:MAX_NOTE], "tags": found["tags"] or tag_text, "kind": found["kind"] or kind,
                "source_task": found["source_task"] or source_task, "source_prompt": found["source_prompt"] or source_prompt[:300],
            }
            db.execute("UPDATE sites SET title=?, note=?, tags=?, kind=?, source_task=?, source_prompt=?, updated=? WHERE id=?",
                       (patch["title"], patch["note"], patch["tags"], patch["kind"], patch["source_task"], patch["source_prompt"], now, found["id"]))
            db.commit()
            site_id, existing = found["id"], True
        else:
            site_id, existing = uuid.uuid4().hex[:12], False
            db.execute(
                "INSERT INTO sites (id, url, host, title, note, tags, kind, source_task, source_prompt, added_by, created, updated) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (site_id, address, host, title[:200] or host, note[:MAX_NOTE], tag_text, kind, source_task, source_prompt[:300], added_by if added_by in ("user", "agent") else "user", now, now),
            )
            db.commit()
    finally:
        db.close()
    _index(site_id)
    return {**(get(site_id) or {}), "existing": existing}


def update(site_id: str, **fields: Any) -> dict[str, Any] | None:
    allowed = {"title": 200, "note": MAX_NOTE, "kind": 20, "url": 500}
    sets, args = [], []
    for key, limit in allowed.items():
        if key in fields and fields[key] is not None:
            value = str(fields[key]).strip()[:limit]
            if key == "kind" and value and value not in KINDS:
                value = "other"
            if key == "url":
                address, host = normalize(value)
                sets += ["url = ?", "host = ?"]
                args += [address, host]
                continue
            sets.append(f"{key} = ?")
            args.append(value)
    if "tags" in fields and fields["tags"] is not None:
        tags = fields["tags"] if isinstance(fields["tags"], list) else str(fields["tags"]).split(",")
        sets.append("tags = ?")
        args.append(",".join(dict.fromkeys(t.strip() for t in tags if str(t).strip()))[:200])
    if not sets:
        return get(site_id)
    db = _db()
    try:
        cur = db.execute(f"UPDATE sites SET {', '.join(sets)}, updated = ? WHERE id = ?", (*args, time.time(), site_id))
        db.commit()
        if cur.rowcount == 0:
            return None
    finally:
        db.close()
    _index(site_id)
    return get(site_id)


def delete(site_id: str) -> bool:
    from biomni_ui.store import kb

    db = _db()
    try:
        cur = db.execute("DELETE FROM sites WHERE id = ?", (site_id,))
        db.commit()
        gone = cur.rowcount > 0
    finally:
        db.close()
    if gone:
        try:
            kb.remove_site(site_id)
        except Exception:  # noqa: BLE001
            pass
        mirror()
    return gone


def with_use(site: dict[str, Any], use: dict[str, dict[str, Any]], worked: dict[str, tuple[int, int]]) -> dict[str, Any]:
    key = f"site:{site['id']}"
    u = use.get(key) or {"agent": 0, "user": 0, "tasks": 0, "last_used": 0.0, "level": 0}
    calls, failed = worked.get(key, (0, 0))
    return {**site, "use": {**u, "reads": calls, "failed": failed, "success_rate": round((calls - failed) / calls, 3) if calls else None}}


def listing(q: str = "", kind: str = "") -> list[dict[str, Any]]:
    """The sites with their use, the most used first, then the newest."""
    db = _db()
    try:
        rows = [_row(r) for r in db.execute("SELECT * FROM sites ORDER BY updated DESC").fetchall()]
    finally:
        db.close()
    words = [w for w in re.findall(r"[\w一-鿿]+", (q or "").lower()) if w]
    if words:
        rows = [r for r in rows if all(w in f"{r['title']} {r['url']} {r['note']} {','.join(r['tags'])} {r['source_prompt']}".lower() for w in words)]
    if kind:
        rows = [r for r in rows if r["kind"] == kind]
    use = capabilities.file_usage()
    worked: dict[str, tuple[int, int]] = {}
    for r in capabilities._cached():
        if r["kind"] == "site":
            c, f = worked.get(r["name"], (0, 0))
            worked[r["name"]] = (c + r["calls"], f + r["failed"])
    out = [with_use(r, use, worked) for r in rows]
    out.sort(key=lambda s: (-s["use"]["level"], -(s["use"]["agent"] + s["use"]["user"]), -s["updated"]))
    return out


def match(url: str) -> str | None:
    """The id of the directory site that a visited address belongs to: the site whose address is the longest beginning of it (a site kept as a whole domain takes every page of it)."""
    try:
        address, host = normalize(url)
    except ValueError:
        return None
    db = _db()
    try:
        rows = db.execute("SELECT id, url FROM sites WHERE host = ?", (host,)).fetchall()
    finally:
        db.close()
    best, best_len = None, -1
    for r in rows:
        base = r["url"].split("?")[0]
        if address == base or address.startswith(base.rstrip("/") + "/") or base.endswith("://" + host):
            if len(base) > best_len:
                best, best_len = r["id"], len(base)
    return best


def suggestions(limit: int = 12) -> list[dict[str, Any]]:
    """Sites the agent has read at least MIN_SUGGEST_USES times, mostly with success, that are not in the directory (search engines and the like are left out)."""
    kept = {s["host"] for s in listing()}
    by_host: dict[str, dict[str, Any]] = {}
    for r in capabilities._cached():
        if r["kind"] != "route":
            continue
        host = r["name"]
        if host in kept or any(n in host for n in NOISE_HOSTS):
            continue
        e = by_host.setdefault(host, {"host": host, "uses": 0, "failed": 0, "last_used": 0.0})
        e["uses"] += r["calls"]
        e["failed"] += r["failed"]
        e["last_used"] = max(e["last_used"], r["last_used"])
    out = [{**e, "success_rate": round((e["uses"] - e["failed"]) / e["uses"], 3)} for e in by_host.values()
           if e["uses"] >= MIN_SUGGEST_USES and (e["uses"] - e["failed"]) / e["uses"] >= 0.7]
    out.sort(key=lambda e: (-e["uses"], e["host"]))
    return out[:limit]


def text(site_id: str) -> str:
    """What `library_read` gives for a site: its address, what it is for, and the question that found it."""
    s = get(site_id)
    if s is None:
        return "No such site in the directory."
    lines = [s["title"], s["url"]]
    if s["kind"]:
        lines.append(f"Kind: {s['kind']}")
    if s["note"]:
        lines += ["", s["note"]]
    if s["tags"]:
        lines.append("Tags: " + ", ".join(s["tags"]))
    if s["source_prompt"]:
        lines.append(f"Found for the question: {s['source_prompt']}")
    lines += ["", "Open the page with read_webpage (or a browser tool) before you rely on it; the note says what it was for, not what it says today."]
    return "\n".join(lines)


def agent_save(args: dict[str, Any]) -> str:
    """save_site: the agent keeps a site the user asked it to remember."""
    try:
        s = add(str(args.get("url") or ""), title=str(args.get("title_of_site") or ""), note=str(args.get("note") or ""), tags=str(args.get("tags") or ""),
                kind=str(args.get("kind") or ""), source_prompt=str(args.get("why") or ""), added_by="agent")
    except ValueError as e:
        return str(e)
    if s["existing"]:
        return f"That site was already in the directory ({s['title']}); its empty fields were filled in."
    return f"Kept in the directory of important websites: {s['title']} ({s['url']})."
