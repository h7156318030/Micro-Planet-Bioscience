"""What the agent needs to apply for jobs for the person, and a record of what it applied for.

    python -m biomni_ui.tools.applicant info              # the person's profile fields and the kept CV (its file, and its text)
    python -m biomni_ui.tools.applicant seen <job-url>    # has this posting been looked at or applied for before? (so none is applied for twice)
    python -m biomni_ui.tools.applicant log <job-url> --company X --title Y --status applied|skipped|asked|failed [--note ...]
    python -m biomni_ui.tools.applicant list [--days 30]

The record is `ui_data/job_applications.jsonl`, on this computer. The agent never types a password or a code into a site and never applies without the person's yes: the posting is shown
first (company, title, what it asks for, and what would be sent), and the send itself is a step the browser asks about every time.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent.parent
LOG = ROOT / "ui_data" / "job_applications.jsonl"
STATUSES = ("applied", "skipped", "asked", "failed")
PROFILE_KEYS = ("name", "first_name", "last_name", "institution", "position", "email", "phone", "city", "orcid", "research", "education", "skills", "languages", "summary")


def normal(url: str) -> str:
    """A posting's address without the parts that change between visits (the query, the fragment, a trailing slash), so the same posting is recognised."""
    p = urlsplit((url or "").strip())
    return f"{p.scheme}://{p.netloc.lower()}{p.path.rstrip('/')}"


def _rows(path: Path | None = None) -> list[dict[str, Any]]:
    path = path or LOG
    try:
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except (OSError, ValueError):
        return []


def seen(url: str, path: Path | None = None) -> dict[str, Any] | None:
    key = normal(url)
    return next((r for r in reversed(_rows(path)) if normal(r.get("url", "")) == key), None)


def log(url: str, company: str, title: str, status: str, note: str = "", path: Path | None = None) -> dict[str, Any]:
    if status not in STATUSES:
        raise ValueError(f"status is one of {', '.join(STATUSES)}")
    if not url.strip():
        raise ValueError("The posting's address is needed.")
    row = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "url": url.strip()[:600], "company": company[:120], "title": title[:160], "status": status, "note": note[:400]}
    path = path or LOG
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def listing(days: int = 30, path: Path | None = None) -> list[dict[str, Any]]:
    cutoff = time.time() - days * 86400
    out = []
    for r in _rows(path):
        try:
            when = time.mktime(time.strptime(r["time"], "%Y-%m-%d %H:%M:%S"))
        except (KeyError, ValueError):
            continue
        if when >= cutoff:
            out.append(r)
    return out


def info() -> dict[str, Any]:
    """The profile fields worth putting in an application, and the kept CV: where its file is (the browser can attach it from there) and its text."""
    from biomni_ui.core import profile

    data = profile.load()
    fields = {k: data[k] for k in PROFILE_KEYS if data.get(k)}
    cv = profile.cv_file()
    text = profile.kept_text()
    return {"profile": fields, "cv_file": str(cv) if cv else "", "cv_name": cv.name if cv else "", "cv_text": text[:6000], "has_cv": bool(cv)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("info")
    s = sub.add_parser("seen")
    s.add_argument("url")
    g = sub.add_parser("log")
    g.add_argument("url")
    g.add_argument("--company", default="")
    g.add_argument("--title", default="")
    g.add_argument("--status", required=True)
    g.add_argument("--note", default="")
    ls = sub.add_parser("list")
    ls.add_argument("--days", type=int, default=30)
    args = ap.parse_args(argv)
    if args.cmd == "info":
        print(json.dumps(info(), ensure_ascii=False, indent=1))
    elif args.cmd == "seen":
        row = seen(args.url)
        print(json.dumps(row, ensure_ascii=False) if row else "not seen before")
    elif args.cmd == "log":
        print(json.dumps(log(args.url, args.company, args.title, args.status, args.note), ensure_ascii=False))
    else:
        rows = listing(args.days)
        print("\n".join(f"{r['time']}  {r['status']:<8} {r['company']} · {r['title']}  {r['url']}" for r in rows) or "No applications in this period.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
