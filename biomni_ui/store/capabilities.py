"""The track record of what the agent uses: tools, skills, specialist functions, databases, connectors, browser and computer steps, libraries.

Every tool call is written down once it has a result: what it was, whether it worked, how long it took. Joined with how each task ended and how the user rated it, that
gives, for each thing the agent can use, how often it was used, how often it worked, how fast it is, what the tasks that used it scored, and when it was last used.
The record is used in three places: a short note in the agent's instructions when something it tends to use fails often here (and which route works better), the
ranking of skills and functions when the agent searches for them, and the table in Settings → Usage.

Within a tool, the way it was used is kept too (`technique`): a shell step that runs `curl` and a Python step that uses `requests` are different routes to the same
download, and on one machine one of them may work and the other be refused. The record is the user's own, on this machine; counts only, no content.
"""

from __future__ import annotations

import json
import math
import re
import sqlite3
import threading
import time
from typing import Any

from biomni_ui.store import receipts

MIN_CALLS = 6  # fewer calls than this say little: no advice and no ranking change
WEAK_FAILURE_RATE = 0.30  # a route that fails this often is worth a note to the agent
STRONG_SUCCESS_RATE = 0.85
WINDOW_DAYS = 180  # what the advice and the ranking look at
PRIOR_CALLS = 2.0  # a thing with no record is treated as having worked 80% of the time in two calls, so a single failure does not condemn it
PRIOR_RELIABILITY = 0.8
PRIOR_RATING = 3.5

DOWNLOAD_ROUTES = ("curl", "wget", "requests", "urllib", "urllib3", "httpx", "aiohttp", "http.client")  # routes to the same job: fetching a file or a page
_HTTP_LIBS = ("requests", "urllib", "urllib3", "httpx", "aiohttp", "http.client", "wget")
_BORING_IMPORTS = {"os", "sys", "json", "re", "time", "math", "pathlib", "typing", "collections", "itertools", "functools", "io", "csv", "datetime", "subprocess", "shutil", "textwrap", "glob"}
_SHELL_TOOLS = ("curl", "wget", "pdftotext", "pdftoppm", "pandoc", "libreoffice", "soffice", "convert", "ffmpeg", "git", "pip", "conda", "unzip", "tar", "grep", "sed", "awk", "jq",
                "Rscript", "samtools", "bcftools", "blastn", "makeblastdb", "python", "node", "npm", "ls", "cat", "head", "tail", "find")
_FAILED_WORDS = re.compile(
    r"^\s*(?:HTTP\s*)?(?:4\d\d|5\d\d)\b|\b(?:Not Found|Forbidden|Access Denied|Too Many Requests|Service Unavailable|Gateway Time-?out)\b|Traceback \(most recent call last\)|"
    r"\(exit code [1-9]\d*\)|curl: \(\d+\)|command not found|No such file or directory|ModuleNotFoundError|ConnectionError|TimeoutError|Max retries exceeded",
    re.IGNORECASE,
)


def parse_args(arguments: Any) -> dict[str, Any]:
    if isinstance(arguments, dict):
        return arguments
    try:
        value = json.loads(arguments) if isinstance(arguments, str) else {}
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def technique(tool: str, args: dict[str, Any]) -> str:
    """The way a shell or Python step went about it: the command it ran, or the library it used. "" for tools with only one way."""
    if tool == "bash":
        command = str(args.get("command") or "")
        found = [t for t in _SHELL_TOOLS if re.search(rf"(?:^|[\s;|&(])(?:\S*/)?{re.escape(t)}(?:\s|$)", command)]
        return found[0] if found else "shell"
    if tool == "python":
        code = str(args.get("code") or "")
        imports = re.findall(r"(?m)^\s*(?:from|import)\s+([A-Za-z_][\w\.]*)", code)
        roots = [i.split(".")[0] for i in imports]
        for lib in _HTTP_LIBS:
            if lib in roots or lib in imports or re.search(rf"\b{re.escape(lib)}\.(?:get|post|urlopen|request)", code):
                return "requests" if lib == "requests" else lib
        for root in roots:
            if root not in _BORING_IMPORTS:
                return root
        return "plain"
    if tool == "r":
        return "r"
    return ""


def classify(tool: str, arguments: Any) -> tuple[str, str, str]:
    """(kind, name, technique) for one call. Kinds: tool, skill, func (a Biomni function), database, mcp (a connector), app (browser and computer steps), library, paper, memory."""
    args = parse_args(arguments)
    if tool.startswith("local_app:"):  # an app on this computer that a project started
        return "app", "local:" + tool.split(":", 1)[1][:60], ""
    if tool.startswith("framework:"):  # an engine that ran a task: the built-in agent or an external framework
        return "framework", tool.split(":", 1)[1][:40], ""
    if tool.startswith("auto_mount:"):  # a resource the agent asked for that the project had not mounted: it was mounted for the task
        return "automount", tool.split(":", 1)[1][:100], ""
    if tool == "use_skill":
        return "skill", str(args.get("name") or "?")[:80], ""
    if tool == "run_tool":
        return "func", str(args.get("name") or "?")[:80], ""
    if tool == "tooluniverse_run":
        return "database", str(args.get("name") or "?")[:80], ""
    if tool == "mcp_call":
        return "mcp", f"{args.get('server') or '?'}/{args.get('tool') or '?'}"[:100], ""
    if tool.startswith(("browser_", "computer_")):
        return "app", tool, ""
    if tool.startswith("library_"):
        return "library", tool, ""
    if tool in ("save_paper", "list_papers", "ask_papers", "paper_abstracts", "author_papers", "pubmed_search"):
        return "paper", tool, ""
    if tool == "memory_search":
        return "memory", tool, ""
    return "tool", tool, technique(tool, args)


_URL_HOST = re.compile(r"https?://([A-Za-z0-9._-]+\.[A-Za-z]{2,})", re.IGNORECASE)


def hosts_in(tool: str, arguments: Any) -> list[str]:
    """The sites a shell or Python step reached (at most three, without "www."): the same download can work with curl and be refused to Python's requests on one site."""
    if tool not in ("bash", "python", "read_webpage"):
        return []
    args = parse_args(arguments)
    text = str(args.get("command") or args.get("code") or "") if tool != "read_webpage" else " ".join([str(args.get("url") or ""), *[str(u) for u in (args.get("urls") or [])]])
    seen: list[str] = []
    for h in _URL_HOST.findall(text):
        h = h.lower().removeprefix("www.")
        if h not in seen:
            seen.append(h)
    return seen[:3]


_DATA_NAMES: set[str] | None = None
_FILE_TOKEN = re.compile(r"[\w\-.]+\.(?:parquet|pkl|csv|tsv|h5ad|txt|gz|xlsx|json)", re.IGNORECASE)


def _dataset_names() -> set[str]:
    """The data lake's dataset file names, read once (empty when the catalogue cannot be read)."""
    global _DATA_NAMES
    if _DATA_NAMES is None:
        try:
            from biomni.env_desc import data_lake_dict

            _DATA_NAMES = {str(k) for k in data_lake_dict}
        except Exception:  # noqa: BLE001
            _DATA_NAMES = set()
    return _DATA_NAMES


def _also_used(tool: str, arguments: Any) -> list[tuple[str, str]]:
    """The other things one call used, each counted too: the packages a Python step imported (kind package) and the data lake datasets a step or dataset_info named (kind dataset)."""
    args = parse_args(arguments)
    found: list[tuple[str, str]] = []
    if tool == "python":
        for root in dict.fromkeys(i.split(".")[0] for i in re.findall(r"(?m)^\s*(?:from|import)\s+([A-Za-z_][\w\.]*)", str(args.get("code") or ""))):
            if root and root not in _BORING_IMPORTS:
                found.append(("package", root[:60]))
    text = str(args.get("code") or args.get("command") or args.get("name") or "") if tool in ("python", "bash", "dataset_info") else ""
    if text:
        names = _dataset_names()
        for token in dict.fromkeys(_FILE_TOKEN.findall(text)):
            if token in names:
                found.append(("dataset", token))
    return found[:12]


def result_failed(text: str) -> bool:
    """Whether a tool result says the step did not work: a failure message, an error code at the start, a Python traceback, a nonzero exit, or the file check's warning."""
    t = str(text or "")
    if receipts.looks_failed(t) or "File check:" in t[-900:]:
        return True
    return bool(_FAILED_WORDS.search(t[:300]) or _FAILED_WORDS.search(t[-500:]))


_LOCK = threading.Lock()
_CACHE: dict[str, Any] = {"at": 0.0, "rows": None}


def _connect() -> sqlite3.Connection:
    from biomni_ui.store import notes

    return notes._connect()


def _upsert(conn: sqlite3.Connection, task_id: str, kind: str, name: str, tech: str, bad: bool, seconds: float, created: float) -> None:
    conn.execute(
        "INSERT INTO capability_use (task_id, kind, name, technique, calls, failed, seconds, created) VALUES (?,?,?,?,1,?,?,?) "
        "ON CONFLICT(task_id, kind, name, technique) DO UPDATE SET calls = calls + 1, failed = failed + excluded.failed, seconds = seconds + excluded.seconds",
        (task_id, kind, name, tech, 1 if bad else 0, float(seconds or 0), created),
    )


def record_call(task_id: str, tool: str, arguments: Any, result: str, seconds: float, failed: bool | None = None, created: float | None = None, db: sqlite3.Connection | None = None) -> None:
    """One call, counted. Never raises: the record is an aid and must not stop a task."""
    try:
        kind, name, tech = classify(tool, arguments)
        bad = result_failed(result) if failed is None else failed
        when = created or time.time()
        own = db is None
        conn = db or _connect()
        try:
            _upsert(conn, task_id, kind, name, tech, bad, seconds, when)
            for kind2, name2 in _also_used(tool, arguments):  # the packages a Python step imported, the datasets a step opened
                _upsert(conn, task_id, kind2, name2, "", bad, seconds, when)
            for host in hosts_in(tool, arguments):  # the route: this way of fetching, from this site
                _upsert(conn, task_id, "route", host, tech or ("page" if tool == "read_webpage" else ""), bad, seconds, when)
            if tool == "read_webpage":  # a page of a site in the directory: its use, and whether it worked
                args = parse_args(arguments)
                try:
                    from biomni_ui.store import sites as _sites

                    for url in dict.fromkeys([str(args.get("url") or ""), *[str(u) for u in (args.get("urls") or [])]]):
                        site_id = _sites.match(url) if url else None
                        if site_id:
                            _upsert(conn, task_id, "site", f"site:{site_id}", "read", bad, seconds, when)
                            if not bad:
                                _upsert(conn, task_id, "file", f"site:{site_id}", "agent", False, seconds, when)
                except Exception:  # noqa: BLE001
                    pass
            if tool == "library_read" and not bad:  # a document the agent read: the more it is read, the more it matters
                item = str(parse_args(arguments).get("item") or "").strip()
                if item:
                    _upsert(conn, task_id, "file", item[:300], "agent", False, seconds, when)
            if own:
                conn.commit()
        finally:
            if own:
                conn.close()
        _CACHE["rows"] = None
        _CACHE["files"] = None
    except Exception:  # noqa: BLE001
        pass


def record_event(task_id: str, event: dict[str, Any]) -> None:
    """From an observation event that carries a receipt (the tool, its arguments and how long it took)."""
    if event.get("type") != "observation":
        return
    receipt = event.get("receipt") or {}
    tool = str(receipt.get("tool") or "")
    if tool:
        record_call(task_id, tool, receipt.get("arguments"), str(event.get("text") or ""), float(receipt.get("elapsed_seconds") or event.get("elapsed") or 0))


def backfill(db: sqlite3.Connection | None = None) -> int:
    """Once, from the recorded task history, when nothing has been counted yet: every observation with a receipt becomes a call. Returns how many."""
    conn = db or _connect()
    try:
        if conn.execute("SELECT 1 FROM capability_meta WHERE key = 'backfilled'").fetchone():
            return 0
        conn.execute("INSERT OR REPLACE INTO capability_meta (key, value) VALUES ('backfilled', ?)", (str(time.time()),))  # first: a task that starts meanwhile must not run it twice
        conn.commit()
        n = 0
        for row in conn.execute("SELECT task_id, body FROM events WHERE body LIKE '%\"receipt\"%'").fetchall():
            try:
                event = json.loads(row[1])
            except ValueError:
                continue
            receipt = event.get("receipt") or {}
            if event.get("type") != "observation" or not receipt.get("tool"):
                continue
            record_call(row[0], str(receipt["tool"]), receipt.get("arguments"), str(event.get("text") or ""), float(receipt.get("elapsed_seconds") or 0),
                        created=float(event.get("ts") or time.time()), db=conn)
            n += 1
        conn.commit()
        return n
    finally:
        if db is None:
            conn.close()


def reliability(calls: int, failed: int) -> float:
    """The share of calls that worked, with a small prior so a first failure or a first success does not decide."""
    return (calls - failed + PRIOR_CALLS * PRIOR_RELIABILITY) / (calls + PRIOR_CALLS)


def quality(calls: int, failed: int, tasks: int, done_tasks: int, rated_sum: float, rated_n: int) -> float:
    """0 to 100: 60% how often it worked, 25% what the tasks that used it were rated (1 to 5), 15% how often those tasks ended done. Each part starts from a prior."""
    rel = reliability(calls, failed)
    rate = (rated_sum + 2 * PRIOR_RATING) / (rated_n + 2) / 5
    done = (done_tasks + 1) / (tasks + 1.5)
    return round(100 * (0.6 * rel + 0.25 * rate + 0.15 * min(1.0, done)), 1)


def rows(days: int = WINDOW_DAYS, db: sqlite3.Connection | None = None) -> list[dict[str, Any]]:
    """The record, one row per thing and technique, best first. Read-only."""
    conn = db or _connect()
    try:
        since = time.time() - days * 86400
        found = conn.execute(
            "SELECT u.kind AS kind, u.name AS name, u.technique AS technique, SUM(u.calls) AS calls, SUM(u.failed) AS failed, SUM(u.seconds) AS seconds, "
            "COUNT(DISTINCT u.task_id) AS tasks, MAX(u.created) AS last_used, "
            "SUM(CASE WHEN t.status = 'done' THEN 1 ELSE 0 END) AS done_tasks, SUM(r.score) AS rated_sum, COUNT(r.score) AS rated_n "
            "FROM capability_use u LEFT JOIN tasks t ON t.id = u.task_id LEFT JOIN task_ratings r ON r.task_id = u.task_id "
            "WHERE u.created >= ? GROUP BY u.kind, u.name, u.technique",
            (since,),
        ).fetchall()
    finally:
        if db is None:
            conn.close()
    out = []
    for r in found:
        calls, failed = int(r["calls"] or 0), int(r["failed"] or 0)
        out.append({
            "kind": r["kind"], "name": r["name"], "technique": r["technique"], "calls": calls, "failed": failed,
            "success_rate": round((calls - failed) / calls, 3) if calls else None,
            "avg_seconds": round(float(r["seconds"] or 0) / calls, 2) if calls else None,
            "tasks": int(r["tasks"] or 0), "done_tasks": int(r["done_tasks"] or 0),
            "rated_n": int(r["rated_n"] or 0), "rated_avg": round(float(r["rated_sum"]) / int(r["rated_n"]), 2) if r["rated_n"] else None,
            "last_used": float(r["last_used"] or 0),
            "score": quality(calls, failed, int(r["tasks"] or 0), int(r["done_tasks"] or 0), float(r["rated_sum"] or 0), int(r["rated_n"] or 0)),
            "enough": calls >= MIN_CALLS,
        })
    out.sort(key=lambda x: (-x["score"], -x["calls"], x["name"]))
    return out


def _cached(days: int = WINDOW_DAYS) -> list[dict[str, Any]]:
    now = time.time()
    with _LOCK:
        if _CACHE["rows"] is None or now - _CACHE["at"] > 60:
            try:
                _CACHE["rows"], _CACHE["at"] = rows(days), now
            except Exception:  # noqa: BLE001
                _CACHE["rows"], _CACHE["at"] = [], now
        return _CACHE["rows"] or []


def summary(kind: str, names: list[str] | None = None, prefix: str | None = None, days: int = WINDOW_DAYS) -> dict[str, Any] | None:
    """The record of one resource, all its techniques together: {calls, failed, success_rate, avg_seconds, tasks, score, last_used, rated_avg}. `names` or `prefix` pick the rows of a
    resource that is several (a connector's tools, a tool group's tools, an MCP server's tools). None when it was never used."""
    calls = failed = tasks = done = rated_n = 0
    seconds = rated_sum = last = 0.0
    for r in _cached(days):
        if r["kind"] != kind and not (kind == "tool" and r["kind"] in ("tool", "paper", "library", "memory", "app", "func", "database", "mcp")):
            continue
        if names is not None and r["name"] not in names:
            continue
        if prefix is not None and not str(r["name"]).startswith(prefix):
            continue
        calls += r["calls"]
        failed += r["failed"]
        seconds += (r["avg_seconds"] or 0) * r["calls"]
        tasks += r["tasks"]
        done += r["done_tasks"]
        rated_n += r["rated_n"]
        rated_sum += (r["rated_avg"] or 0) * r["rated_n"]
        last = max(last, r["last_used"])
    if not calls:
        return None
    return {"calls": calls, "failed": failed, "success_rate": round((calls - failed) / calls, 3), "avg_seconds": round(seconds / calls, 2), "tasks": tasks,
            "score": quality(calls, failed, tasks, done, rated_sum, rated_n), "last_used": last, "rated_avg": round(rated_sum / rated_n, 2) if rated_n else None, "enough": calls >= MIN_CALLS}


def quality_term(kind: str, name: str) -> float:
    """A change to the ranking score of a skill or function (core/usage.py bonus): from -1.5 for one that mostly fails to +0.9 for one that reliably works; 0 with too
    little record to say."""
    total_calls = total_failed = 0
    for r in _cached():
        if r["kind"] == kind and r["name"] == name:
            total_calls += r["calls"]
            total_failed += r["failed"]
    if total_calls < MIN_CALLS:
        return 0.0
    return max(-1.5, min(0.9, (reliability(total_calls, total_failed) - 0.7) * 3))


def advice(limit: int = 4) -> str:
    """A note for the agent's instructions, empty when nothing has a record worth acting on. It names the routes that often fail here, and, where the same tool has a route
    that works, that one. A few words: this rides with every model call."""
    weak, strong = [], []
    for r in _cached():
        if not r["enough"] or r["kind"] not in ("tool", "database", "func", "mcp", "app"):
            continue
        rate = 1 - (r["success_rate"] or 0)
        label = f"{r['name']}·{r['technique']}" if r["technique"] and r["technique"] not in ("shell", "plain") else r["name"]
        entry = (label, r["calls"] - r["failed"], r["calls"], r["name"])
        if rate >= WEAK_FAILURE_RATE:
            weak.append(entry)
        elif (r["success_rate"] or 0) >= STRONG_SUCCESS_RATE and r["technique"] in DOWNLOAD_ROUTES:
            strong.append(entry)
    if not weak:
        return ""
    weak.sort(key=lambda e: (e[1] / e[2], -e[2]))
    weak = weak[:limit]
    parts = [f"{label} {ok}/{n}" for label, ok, n, _ in weak]
    # an alternative is named only where the routes do the same job: today, fetching a file or a page
    downloading = any(w[0].split("·")[-1] in DOWNLOAD_ROUTES for w in weak)
    better = [f"{label} {ok}/{n}" for label, ok, n, _ in strong][:2] if downloading else []
    text = "Track record on this machine (worked/calls): " + "; ".join(parts) + " work poorly"
    if better:
        text += "; these work well: " + "; ".join(better)
    return text + ". When one of them fails, take another route at once instead of repeating it."


# ---- the files the agent and the user use: saved papers, the files of the libraries, Notion pages (the ids of store/kb.py) --------------------------------------------
# A document that is read often, by the agent while it works or by the user when they open it, is one that matters here: it ranks higher when the agent searches the
# libraries, and the lists show how much it is used. "agent" counts the times the agent read it in a task; "user" the times it was opened in the app (one count per day).
FILE_LEVELS = ("", "used", "often used", "key document")


def record_user_open(item_id: str) -> None:
    """The user opened a paper or a library file in the app. Never raises."""
    item = str(item_id or "").strip()
    if not item:
        return
    try:
        conn = _connect()
        try:
            _upsert(conn, "user-" + time.strftime("%Y%m%d"), "file", item[:300], "user", False, 0.0, time.time())
            conn.commit()
        finally:
            conn.close()
        _CACHE["files"] = None
    except Exception:  # noqa: BLE001
        pass


def importance(agent: int, user: int) -> int:
    """0 to 5 from how much a file is used: the agent reading it counts double. Stays 0 until it has been used."""
    return min(5, round(math.log2(1 + 2 * agent + user))) if (agent or user) else 0


def file_usage(days: int = 365) -> dict[str, dict[str, Any]]:
    """item id -> {agent, user, tasks, last_used, level}, for every file that has been used. Cached for a minute."""
    now = time.time()
    with _LOCK:
        cached = _CACHE.get("files")
        if cached is not None and now - _CACHE.get("files_at", 0) < 60:
            return cached
    out: dict[str, dict[str, Any]] = {}
    try:
        for r in rows(days):
            if r["kind"] != "file":
                continue
            e = out.setdefault(r["name"], {"agent": 0, "user": 0, "tasks": 0, "last_used": 0.0})
            e["agent" if r["technique"] == "agent" else "user"] += r["calls"]
            e["tasks"] += r["tasks"] if r["technique"] == "agent" else 0
            e["last_used"] = max(e["last_used"], r["last_used"])
        for e in out.values():
            e["level"] = importance(e["agent"], e["user"])
    except Exception:  # noqa: BLE001
        out = {}
    with _LOCK:
        _CACHE["files"], _CACHE["files_at"] = out, now
    return out


def file_boost(item_id: str) -> int:
    """Added to a search score in the libraries: 3 for each level of use."""
    return 3 * int((file_usage().get(item_id) or {}).get("level", 0))


def route_hint(tool: str, arguments: Any) -> str:
    """After a bash or Python step that failed: for the sites it reached, which way of fetching has worked here and which has not ("fda.gov: curl 5/5, requests 0/3"). Empty
    without a better way on record. Read from the record, so it improves as tasks run."""
    hosts = hosts_in(tool, arguments)
    if not hosts:
        return ""
    now = classify(tool, arguments)[2]
    lines = []
    for host in hosts:
        ways = {r["technique"]: r for r in _cached() if r["kind"] == "route" and r["name"] == host and r["technique"]}
        good = [r for t, r in ways.items() if t != now and (r["calls"] - r["failed"]) >= 2 and (r["success_rate"] or 0) >= STRONG_SUCCESS_RATE]
        if not good:
            continue
        best = max(good, key=lambda r: (r["success_rate"] or 0, r["calls"]))
        mine = ways.get(now)
        mine_text = f"; {now} {mine['calls'] - mine['failed']}/{mine['calls']}" if mine else ""
        lines.append(f"{host}: {best['technique']} {best['calls'] - best['failed']}/{best['calls']}{mine_text}")
    if not lines:
        return ""
    return "\n\nTrack record here (worked/calls): " + "; ".join(lines) + ". Fetch it the way that has worked."
