"""The agent's file tools: read, find and change files without writing Python or shell code for it.

Reading and searching are allowed wherever a shell command may read; the application's private files and the usual credential files are refused. Writing follows
the same action tier as a shell command (action_rules): inside the conversation's folder always, outside it only in the full tier, system folders never.
"""

from __future__ import annotations

import fnmatch
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from biomni_ui.agent import action_rules

_RG_CACHE: tuple[float, str | None] = (0.0, None)


def rg_path() -> str | None:
    """Locate Rust ripgrep (`rg` / `rg.exe`): bundled tools folder first, then PATH."""
    global _RG_CACHE
    env_override = os.environ.get("BIOMNI_RG_PATH", "").strip()
    if env_override and Path(env_override).is_file():
        return env_override
    now = time.time()
    if now - _RG_CACHE[0] < 60.0 and _RG_CACHE[0] > 0:
        return _RG_CACHE[1]
    root = Path(__file__).resolve().parents[2]
    exe_name = "rg.exe" if os.name == "nt" else "rg"
    candidates = [
        root.parent / "tools" / exe_name,       # desktop installer: stage/tools/rg.exe (app is stage/app)
        root / "tools" / exe_name,              # repo-local tools/rg.exe
        root / "ui_data" / "tools_bin" / exe_name,
    ]
    found: str | None = None
    for c in candidates:
        if c.is_file():
            found = str(c)
            break
    if found is None:
        found = shutil.which("rg")
    _RG_CACHE = (now, found)
    return found


def _search_with_rg(
    rg_exe: str,
    root: Path,
    cwd: Path,
    pattern: str,
    glob: str,
    ignore_case: bool,
    cap: int,
    chars: int,
) -> tuple[list[str], str] | None:
    """Sub-20ms Rust ripgrep search with strict privacy and binary-file exclusions."""
    cmd = [
        rg_exe,
        "--line-number",
        "--no-heading",
        "--with-filename",
        "--color",
        "never",
        "--no-ignore",
        "--max-filesize",
        f"{SEARCH_BYTES}",
        "--max-count",
        str(cap),
    ]
    if ignore_case:
        cmd.append("--ignore-case")
    for skip in sorted(SKIP_DIRS):
        cmd += ["--glob", f"!**/{skip}/**"]
    for ext in (*DOCUMENTS, *OLD_DOCUMENTS, *PICTURES):
        cmd += ["--glob", f"!**/*{ext}"]
    if glob:
        cmd += ["--glob", glob]
    cmd += ["--", pattern, str(root)]
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=SEARCH_SECONDS,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if res.returncode not in (0, 1):  # 0=matches found, 1=no matches, 2=regex/error -> fall back
        return None

    hits: list[str] = []
    used = 0
    stopped = ""
    for raw in res.stdout.splitlines():
        # Format on Windows: C:\path\file.tsv:26:matched line (drive letter has colon at index 1)
        m = re.match(r"^([A-Za-z]:[^:\n]+|[^:\n]+):(\d+):(.*)$", raw)
        if not m:
            continue
        fpath = Path(m.group(1))
        try:
            real = fpath.resolve()
            if is_private(real, cwd):
                continue
        except OSError:
            continue
        lineno = m.group(2)
        snippet = m.group(3).strip()[:HIT_CHARS]
        row = f"{_shown(fpath, cwd)}:{lineno}: {snippet}"
        hits.append(row)
        used += len(row) + 1
        if len(hits) >= cap or used >= chars:
            stopped = "more may exist: narrow the search or raise max_results"
            break
    return hits, stopped

READ_CHARS = 30_000  # characters one read_file call returns (a caller with a small model passes less)
READ_LINES = 2000
WHOLE_BYTES = 20_000_000  # a larger text file is not loaded to be read or searched
SEARCH_RESULTS, SEARCH_RESULTS_MAX = 100, 500
SEARCH_FILES = 20_000  # files one search looks into
SEARCH_SECONDS = 20
SEARCH_BYTES = 5_000_000
HIT_CHARS = 300

DOCUMENTS = (".docx", ".pptx", ".xlsx", ".xlsm", ".pdf")  # read as text by office.read_office; never written or edited as text
OLD_DOCUMENTS = (".doc", ".xls", ".ppt")
PICTURES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff")
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".next", "ui_data", "secrets", "$recycle.bin", "system volume information"}

# Matched against a path with forward slashes: the application's private data, and files that hold keys or logins.
PRIVATE = re.compile(r"(?i)((^|/)(ui_data|secrets|\.ssh|\.aws|\.gnupg)(/|$)|(^|/)\.env(\.[\w.-]+)?(/|$)|(^|/)(providers\.json|\.netrc|\.git-credentials|\.npmrc|\.pypirc)$|"
                     r"chatgpt_auth|(^|/)\.codex/auth\.json$|(^|/)\.claude/\.credentials\.json$|(^|/)id_(rsa|ed25519|ecdsa|dsa)$)")
PRIVATE_TEXT = "Refused: that path is part of the application's private data or holds keys or logins. Work with the project files instead."

NAMES = ("read_file", "search_files", "edit_file", "write_file")
WRITERS = ("edit_file", "write_file")

_TITLE = {"type": "string", "description": "A short human title of this step, in the user's language."}
SPECS: list[dict[str, Any]] = [
    {
        "type": "function",
        "name": "read_file",
        "description": ("Read a file: text and code with line numbers, and the text of Word, Excel, PowerPoint, PDF and CSV files. A long file comes in parts: the note at the end "
                        "says how to read on. Use this instead of Python or shell code to look at a file. Several files can be read in the same round."),
        "parameters": {
            "type": "object",
            "properties": {
                "title": _TITLE,
                "path": {"type": "string", "description": "The file, relative to the current folder or absolute."},
                "offset": {"type": "integer", "description": "The line to start from (text files). Default 1."},
                "limit": {"type": "integer", "description": f"How many lines (default {READ_LINES})."},
                "start_char": {"type": "integer", "description": "The character to start from (documents, and a file with very long lines)."},
            },
            "required": ["title", "path"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "search_files",
        "description": ("Find text in files (a regular expression, with file and line of each hit), or find files by name (give only `glob`). Searches the current folder and below "
                        "unless `path` says otherwise. Text files only: read a Word, Excel, PowerPoint or PDF file with read_file."),
        "parameters": {
            "type": "object",
            "properties": {
                "title": _TITLE,
                "pattern": {"type": "string", "description": "Regular expression to look for. Leave out to list files by name."},
                "path": {"type": "string", "description": "Folder or file to search. Default: the current folder."},
                "glob": {"type": "string", "description": "Only files whose name or relative path matches, e.g. *.py or results/*.csv."},
                "ignore_case": {"type": "boolean", "description": "Ignore upper and lower case. Default false."},
                "max_results": {"type": "integer", "description": f"Default {SEARCH_RESULTS}, at most {SEARCH_RESULTS_MAX}."},
            },
            "required": ["title"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "edit_file",
        "description": ("Change a text file by replacing an exact piece of it. old_text must be copied from the file as it is (without the line numbers) and appear once, unless "
                        "replace_all is true. Read the file first."),
        "parameters": {
            "type": "object",
            "properties": {
                "title": _TITLE,
                "path": {"type": "string"},
                "old_text": {"type": "string", "description": "The text to replace, exactly as in the file."},
                "new_text": {"type": "string", "description": "The text to put in its place (may be empty)."},
                "replace_all": {"type": "boolean", "description": "Replace every occurrence. Default false."},
            },
            "required": ["title", "path", "old_text", "new_text"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "write_file",
        "description": "Create a text file (or replace its whole content): code, Markdown, CSV, JSON, HTML. For Word, Excel, PowerPoint or PDF use Python or the Office tools.",
        "parameters": {
            "type": "object",
            "properties": {"title": _TITLE, "path": {"type": "string"}, "content": {"type": "string", "description": "The whole content of the file."}},
            "required": ["title", "path", "content"],
            "additionalProperties": False,
        },
    },
]


class Refused(Exception):
    """A path the tool may not touch; the message is what the model is told."""


def _slashed(path: Path) -> str:
    return "/".join(part.rstrip(" .") or part for part in str(path).replace("\\", "/").split("/"))  # Windows ignores trailing dots and spaces in a name


_ALLOWED_UI_DATA = re.compile(r"(?i)(^|/)ui_data/(workspace_data|uploads|results|papers_pdf|profile_cv)(/|$)")
_HARD_PRIVATE = re.compile(r"(?i)((^|/)(secrets|\.ssh|\.aws|\.gnupg)(/|$)|(^|/)\.env(\.[\w.-]+)?(/|$)|(^|/)(providers\.json|account\.json|settings\.json|prefs\.json|\.netrc|\.git-credentials|\.npmrc|\.pypirc)$|"
                           r"chatgpt_auth|(^|/)\.codex/auth\.json$|(^|/)\.claude/\.credentials\.json$|(^|/)id_(rsa|ed25519|ecdsa|dsa)$)")


def is_private(path: Path, cwd: Path) -> bool:
    """True for a private file. User files inside ui_data/workspace_data (uploads/results), papers_pdf, or profile_cv are allowed."""
    try:
        slashed = _slashed(path.relative_to(Path(cwd).resolve()))
    except ValueError:
        slashed = _slashed(path)
    if _HARD_PRIVATE.search(slashed):
        return True
    if _ALLOWED_UI_DATA.search(slashed):
        return False
    return bool(PRIVATE.search(slashed))


def resolve(raw: Any, cwd: Path) -> Path:
    text = str(raw or "").strip().strip('"')
    if not text:
        raise Refused("A path is needed.")
    if "\x00" in text or ":" in text[2:]:  # a second colon names a hidden data stream of a file on Windows
        raise Refused("Refused: that is not a plain file path.")
    path = Path(os.path.expanduser(text))
    path = path if path.is_absolute() else Path(cwd) / path
    try:
        path = path.resolve()
    except (OSError, RuntimeError) as e:
        raise Refused(f"That path cannot be used: {type(e).__name__}.") from e
    if is_private(path, cwd):
        raise Refused(PRIVATE_TEXT)
    return path


def writable(raw: Any, cwd: Path) -> Path:
    path = resolve(raw, cwd)
    if action_rules._inside(str(path), cwd):
        return path
    shown = path.as_posix()
    probe = re.sub(r"^[a-z]:", "", shown.lower())
    tier = action_rules.current_tier()
    if tier == "system":
        return path
    if probe.startswith(action_rules._SYSTEM_DIRS):
        reason = f"it writes into a system folder ({shown})"
    elif tier == "full":
        return path
    else:
        reason = f"it writes outside this conversation's folder ({shown})"
    action_rules.record(f"write_file {shown}", action_rules.DENY, reason, tier)
    raise Refused(action_rules.refusal(reason, tier))


def _shown(path: Path, cwd: Path) -> str:
    try:
        return path.relative_to(Path(cwd).resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _decode(raw: bytes) -> tuple[str, str] | None:
    """(text, encoding), or None for a binary file."""
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return raw.decode("utf-16"), "utf-16"
        except UnicodeDecodeError:
            return None
    if b"\x00" in raw[:8192]:
        return None
    if raw[:3] == b"\xef\xbb\xbf":
        return raw.decode("utf-8-sig", errors="replace"), "utf-8-sig"
    for encoding in ("utf-8", "gbk"):
        try:
            return raw.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    return None


def _number(value: Any, default: int, low: int, high: int) -> int:
    """A numeric argument within bounds. Models fill the arguments they do not need with 0, which means "not given"."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return min(max(number, low), high) if number > 0 else default


def read_file(cwd: Path, path: Any, offset: Any = None, limit: Any = None, start_char: Any = None, chars: int = READ_CHARS, by_chars: bool = False) -> str:
    target = resolve(path, cwd)
    name = _shown(target, cwd)
    if target.is_dir():
        entries = sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        rows = [f"{p.name}/" if p.is_dir() else f"{p.name} ({p.stat().st_size} bytes)" for p in entries[:300] if not is_private(p, cwd)]
        more = f"\n…({len(entries) - 300} more)" if len(entries) > 300 else ""
        return f"{name} is a folder:\n" + "\n".join(rows) + more
    if not target.is_file():
        return f"File not found: {name}. Use search_files with a glob to find it."
    suffix = target.suffix.lower()
    if suffix in PICTURES:
        return f"{name} is a picture: look at it with look_at_image (when offered), or show it in the answer as ![caption]({name})."
    if suffix in DOCUMENTS or suffix in OLD_DOCUMENTS:
        from biomni_ui import office

        text = office.read_office(str(target), _number(start_char, 0, 0, 10**9), chars)
        return text.replace("call again with start=", "call read_file again with start_char=")
    size = target.stat().st_size
    if size > WHOLE_BYTES:
        return f"{name} is {size} bytes, too large to read whole. Search it with search_files, or process it in Python."
    raw = target.read_bytes()
    decoded = _decode(raw)
    if decoded is None and b"\x00" in raw[:8192]:
        return f"{name} is a binary file ({size} bytes); read it with Python if its format is known."
    text = decoded[0] if decoded is not None else raw.decode("utf-8", errors="replace")  # text in another encoding is still shown (it is not edited)
    if not text:
        return f"{name} is empty."
    if _number(start_char, 0, 1, max(len(text), 1)) or by_chars:
        begin = _number(start_char, 0, 1, len(text))
        piece = text[begin:begin + chars]
        end = begin + len(piece)
        more = f" Continue with start_char={end}." if end < len(text) else " That is the end of the file."
        return f"{name}\n{piece}\n[characters {begin} to {end} of {len(text)}.{more}]"
    lines = text.splitlines()
    first = _number(offset, 1, 1, max(len(lines), 1))
    count = _number(limit, READ_LINES, 1, 100_000)
    out: list[str] = []
    used = 0
    last = first - 1
    for number in range(first, min(len(lines), first + count - 1) + 1):
        row = f"{number}\t{lines[number - 1]}"
        if used + len(row) + 1 > chars:
            break
        out.append(row)
        used += len(row) + 1
        last = number
    if not out:  # one line longer than a whole page: it is read by characters
        begin = sum(len(x) for x in text.splitlines(keepends=True)[: first - 1])
        return read_file(cwd, path, start_char=begin, chars=chars, by_chars=True)
    note = f"[lines {first} to {last} of {len(lines)}." + (f" Continue with offset={last + 1}.]" if last < len(lines) else " That is the end of the file.]")
    return f"{name}\n" + "\n".join(out) + f"\n{note}"


def _walk(root: Path, cwd: Path):
    if root.is_file():
        yield root
        return
    for folder, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d.lower() not in SKIP_DIRS and not is_private(Path(folder) / d, cwd))
        for name in sorted(files):
            yield Path(folder) / name


def search_files(cwd: Path, pattern: Any = None, path: Any = None, glob: Any = None, ignore_case: Any = False, max_results: Any = None, chars: int = READ_CHARS) -> str:
    root = resolve(path or ".", cwd)
    if not root.exists():
        return f"Folder not found: {_shown(root, cwd)}"
    pattern, glob = str(pattern or ""), str(glob or "").replace("\\", "/").strip()
    if not pattern and not glob:
        return "Give a pattern to look for, or a glob to list files by name."
    try:
        wanted = re.compile(pattern, re.IGNORECASE if ignore_case is True else 0) if pattern else None
    except re.error as e:
        return f"That is not a valid regular expression: {e}. Escape special characters such as ( [ . with a backslash."
    cap = _number(max_results, SEARCH_RESULTS, 1, SEARCH_RESULTS_MAX)
    rg_exe = rg_path() if wanted is not None else None
    if rg_exe is not None:
        rg_res = _search_with_rg(rg_exe, root, cwd, pattern, glob, ignore_case is True, cap, chars)
        if rg_res is not None:
            try:
                from biomni_ui.core import perf_stats

                perf_stats.record_search(used_rg=True)
            except Exception:
                pass
            hits, stopped = rg_res
            if not hits:
                return f"No match under {_shown(root, cwd) or '.'}."
            note = f" ({stopped})" if stopped else ""
            body = "\n".join(hits)
            if len(body) > chars:
                body = body[:chars].rsplit("\n", 1)[0]
            return f"{body}\n[{len(hits)} matches{note}]"
    try:
        from biomni_ui.core import perf_stats

        perf_stats.record_search(used_rg=False)
    except Exception:
        pass
    hits: list[str] = []
    used = looked = skipped = 0
    stopped = ""
    t0 = time.time()
    for file in _walk(root, cwd):
        if time.time() - t0 > SEARCH_SECONDS:
            stopped = f"stopped after {SEARCH_SECONDS} seconds"
        elif looked >= SEARCH_FILES:
            stopped = f"stopped after {SEARCH_FILES} files"
        if stopped:
            break
        rel = _shown(file, root if root.is_dir() else root.parent)
        if glob and not (fnmatch.fnmatch(file.name.lower(), glob.lower()) or fnmatch.fnmatch(rel.lower(), glob.lower().removeprefix("**/"))):
            continue
        try:
            real = file.resolve()
            if is_private(real, cwd):  # a link that leads to a private file
                continue
            looked += 1
            if wanted is None:
                row = f"{_shown(file, cwd)} ({real.stat().st_size} bytes)"
                hits.append(row)
                used += len(row) + 1
            else:
                if real.suffix.lower() in DOCUMENTS + OLD_DOCUMENTS + PICTURES or real.stat().st_size > SEARCH_BYTES:
                    skipped += 1
                    continue
                decoded = _decode(real.read_bytes())
                if decoded is None:
                    continue
                for number, line in enumerate(decoded[0].splitlines(), 1):
                    found = wanted.search(line)
                    if not found:
                        continue
                    begin = max(0, found.start() - HIT_CHARS // 3)
                    row = f"{_shown(file, cwd)}:{number}: {line[begin:begin + HIT_CHARS].strip()}"
                    hits.append(row)
                    used += len(row) + 1
                    if len(hits) >= cap or used >= chars:
                        break
        except OSError:
            continue
        if len(hits) >= cap or used >= chars:
            stopped = "more may exist: narrow the search or raise max_results"
            break
    note = (f" ({stopped})" if stopped else "") + (f" {skipped} documents, pictures or very large files were not searched." if skipped else "")
    if not hits:
        return f"No match in {looked} files under {_shown(root, cwd) or '.'}.{note}"
    body = "\n".join(hits)
    if len(body) > chars:
        body = body[:chars].rsplit("\n", 1)[0]
    return f"{body}\n[{len(hits)} {'files' if wanted is None else 'matches'}{note}]"


def _save(path: Path, data: bytes) -> None:
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def edit_file(cwd: Path, path: Any, old_text: Any, new_text: Any, replace_all: Any = False) -> str:
    target = writable(path, cwd)
    name = _shown(target, cwd)
    if not target.is_file():
        return f"File not found: {name}. Create it with write_file."
    if target.suffix.lower() in DOCUMENTS + OLD_DOCUMENTS + PICTURES:
        return f"{name} is not a text file: change it with Python or the Office tools."
    if target.stat().st_size > WHOLE_BYTES:
        return f"{name} is too large to edit here; change it with Python."
    decoded = _decode(target.read_bytes())
    if decoded is None:
        return f"{name} is a binary file or in an encoding that cannot be kept; it was not changed."
    text, encoding = decoded
    old, new = str(old_text or ""), str(new_text if new_text is not None else "")
    if not old:
        return "old_text is empty. To create a file or replace all of it, use write_file."
    if old == new:
        return "old_text and new_text are the same; nothing was changed."
    if old not in text and "\r\n" in text:  # the file has Windows line ends
        old, new = old.replace("\r\n", "\n").replace("\n", "\r\n"), new.replace("\r\n", "\n").replace("\n", "\r\n")
    found = text.count(old)
    if not found:
        return f"old_text was not found in {name}; nothing was changed. Read the file again and copy the text exactly, without the line numbers."
    if found > 1 and replace_all is not True:
        return f"old_text appears {found} times in {name}; nothing was changed. Include more of the surrounding text, or set replace_all."
    line = text[: text.index(old)].count("\n") + 1
    changed = text.replace(old, new) if replace_all is True else text.replace(old, new, 1)
    try:
        data = changed.encode(encoding)
    except UnicodeEncodeError:
        return f"The new text cannot be written in the file's encoding ({encoding}); nothing was changed."
    _save(target, data)
    return f"Edited {name}: {found if replace_all is True else 1} replacement(s), the first at line {line}."


def write_file(cwd: Path, path: Any, content: Any) -> str:
    target = writable(path, cwd)
    name = _shown(target, cwd)
    if target.is_dir():
        return f"{name} is a folder."
    if target.suffix.lower() in DOCUMENTS + OLD_DOCUMENTS + PICTURES:
        return f"write_file writes plain text only: make {name} with Python or the Office tools."
    if not isinstance(content, str):
        return "content must be text. Nothing was written."
    existed = target.stat().st_size if target.is_file() else None
    target.parent.mkdir(parents=True, exist_ok=True)
    data = content.encode("utf-8")
    _save(target, data)
    return f"{'Replaced' if existed is not None else 'Created'} {name} ({len(data)} bytes" + (f", it had {existed}" if existed is not None else "") + ")."


def run(name: str, args: dict[str, Any], cwd: Path, chars: int = READ_CHARS) -> str:
    """One call of a file tool. A refusal or a failure comes back as the result's text."""
    try:
        if name == "read_file":
            return read_file(cwd, args.get("path"), args.get("offset"), args.get("limit"), args.get("start_char"), chars)
        if name == "search_files":
            return search_files(cwd, args.get("pattern"), args.get("path"), args.get("glob"), args.get("ignore_case"), args.get("max_results"), chars)
        if name == "edit_file":
            return edit_file(cwd, args.get("path"), args.get("old_text"), args.get("new_text"), args.get("replace_all"))
        if name == "write_file":
            return write_file(cwd, args.get("path"), args.get("content"))
    except Refused as e:
        return str(e)
    except OSError as e:
        return f"{name} failed: {type(e).__name__}: {str(e)[:200]}"
    return f"No such file tool: {name}."
