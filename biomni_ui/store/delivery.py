"""Does a produced file hold what its name promises? A generated file can exist and still be empty.

The v4 comparison found a Word report with five headings and no body text, while the chat answer described a one-page
report. "The file was written" is not "the deliverable was made", so each deliverable is opened and looked at here.

Standard library only (zipfile and xml), so no office package has to be installed to check a file.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

# Below this many characters of body text, a Word report is treated as empty (headings and a line or two do not count).
MIN_DOCX_BODY_CHARS = 80
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
# A slide deck with less text than this on all its slides is treated as empty.
MIN_PPTX_TEXT_CHARS = 20
_PPTX_TEXT = re.compile(r"<a:t[^>]*>([^<]*)</a:t>")


def _docx_body_chars(path: Path) -> int | None:
    """Characters of text outside heading and title paragraphs. None when the file is not a readable .docx."""
    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml")
    except (KeyError, OSError, zipfile.BadZipFile):
        return None
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return None
    total = 0
    for para in root.iter(f"{_W}p"):
        style = para.find(f"{_W}pPr/{_W}pStyle")
        name = (style.get(f"{_W}val") or "") if style is not None else ""
        if re.match(r"(?i)^(heading|title|subtitle)", name):
            continue
        text = "".join(t.text or "" for t in para.iter(f"{_W}t"))
        total += len(re.sub(r"\s", "", text))
    return total


_CJK = re.compile(r"[㐀-鿿]")
_LATIN_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9'’-]*")
CJK_PER_PAGE, WORDS_PER_PAGE = 1500, 500  # a page of Chinese or of English text, as a rule of thumb
SHORT_BY = 0.4  # a file shorter than this share of what the answer says is reported


def _docx_stats(path: Path) -> dict[str, Any] | None:
    """Size of a Word file: characters, CJK characters, Latin words, estimated pages, and the tables with no text in any cell. None when unreadable."""
    try:
        with zipfile.ZipFile(path) as z:
            root = ET.fromstring(z.read("word/document.xml"))
    except (KeyError, OSError, zipfile.BadZipFile, ET.ParseError):
        return None
    text = "".join(t.text or "" for t in root.iter(f"{_W}t"))
    cjk = len(_CJK.findall(text))
    words = len(_LATIN_WORD.findall(_CJK.sub(" ", text)))
    tables = list(root.iter(f"{_W}tbl"))
    empty = [i for i, tbl in enumerate(tables, 1) if not "".join(t.text or "" for t in tbl.iter(f"{_W}t")).strip()]
    return {"chars": len(re.sub(r"\s", "", text)), "cjk": cjk, "words": words, "pages": round(cjk / CJK_PER_PAGE + words / WORDS_PER_PAGE, 1),
            "tables": len(tables), "empty_tables": empty}


_CLAIM_PAGES = re.compile(r"(?:约|大约|about|around|approximately|roughly|~)?\s*(\d+(?:\.\d+)?)\s*[- ]?(?:页|pages?\b)", re.IGNORECASE)
_CLAIM_WORDS = re.compile(r"(\d[\d,]*)\s*(?:个)?\s*(?:words?\b|单词)", re.IGNORECASE)
_CLAIM_CHARS = re.compile(r"(\d[\d,]*)\s*(?:个)?\s*(?:字符|字|characters?\b)", re.IGNORECASE)
_DOC_WORDS = re.compile(r"report|document|docx|(?-i:\bWord\b)|manuscript|paper|essay|protocol|报告|文档|文件|论文|方案|稿|结果段|综述", re.IGNORECASE)


def _names_file(sentence: str, path: Path) -> bool:
    """The sentence names the file: its full name, or its name without the suffix when that is a real word (4+ characters, whole word)."""
    if path.name.lower() in sentence.lower():
        return True
    stem = path.stem
    return len(stem) >= 4 and re.search(rf"(?<![A-Za-z0-9_]){re.escape(stem)}(?![A-Za-z0-9_])", sentence, re.IGNORECASE) is not None


def claim_problems(answer: str, paths: list[Path]) -> list[dict[str, object]]:
    """Where the answer says a Word file is longer than it is ("about 1 page", "2,000 words", "800字") and the file holds less than 40%
    of that. With several Word files, a claim counts for a file only when its sentence names the file. Shortfalls only: a file longer than
    said is not a problem."""
    docs = [(p, _docx_stats(p)) for p in paths if p.suffix.lower() == ".docx" and p.is_file()]
    docs = [(p, s) for p, s in docs if s is not None]
    if not docs or not answer:
        return []
    found: list[dict[str, object]] = []
    for sentence in re.split(r"(?<=[。！？!?.])\s+|\n+", answer):
        claims = []
        for m in _CLAIM_PAGES.finditer(sentence):
            claims.append(("pages", float(m.group(1))))
        for m in _CLAIM_WORDS.finditer(sentence):
            claims.append(("words", float(m.group(1).replace(",", ""))))
        for m in _CLAIM_CHARS.finditer(sentence):
            claims.append(("chars", float(m.group(1).replace(",", ""))))
        if not claims:
            continue
        if len(docs) == 1:
            if not _DOC_WORDS.search(sentence) and not _names_file(sentence, docs[0][0]):
                continue
            targets = docs
        else:
            targets = [(p, s) for p, s in docs if _names_file(sentence, p)]
        for p, stats in targets:
            for kind, said in claims:
                actual = {"pages": stats["pages"], "words": stats["words"] + stats["cjk"], "chars": stats["chars"]}[kind]
                if said > 0 and actual < SHORT_BY * said:
                    unit = {"pages": "pages", "words": "words", "chars": "characters"}[kind]
                    problem = {"file": p.name, "problem": f"The answer says {said:g} {unit}, but the Word file holds about {actual:g} {unit} ({stats['chars']} characters of text)."}
                    if problem not in found:
                        found.append(problem)
    return found


def _cell_has_value(cell: ET.Element) -> bool:
    v = cell.find(f"{_S}v")
    if v is not None and (v.text or "").strip():
        return True
    inline = cell.find(f"{_S}is")
    return inline is not None and bool("".join(t.text or "" for t in inline.iter(f"{_S}t")).strip())


def _xlsx_rows_with_values(path: Path) -> int | None:
    """Rows that hold at least one value, over all sheets. None when the file is not a readable .xlsx."""
    try:
        with zipfile.ZipFile(path) as z:
            sheets = [n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n)]
            rows = 0
            for name in sheets:
                root = ET.fromstring(z.read(name))
                rows += sum(1 for row in root.iter(f"{_S}row") if any(_cell_has_value(c) for c in row.iter(f"{_S}c")))
    except (KeyError, OSError, zipfile.BadZipFile, ET.ParseError):
        return None
    return rows


def _pptx_text(path: Path) -> tuple[int, int] | None:
    """(number of slides, characters of text on them). None when the file is not a readable .pptx."""
    try:
        with zipfile.ZipFile(path) as z:
            slides = [n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)]
            chars = 0
            for name in slides:
                xml = z.read(name).decode("utf-8", errors="replace")
                chars += len(re.sub(r"\s", "", "".join(_PPTX_TEXT.findall(xml))))
    except (KeyError, OSError, zipfile.BadZipFile):
        return None
    return len(slides), chars


def check_file(path: Path) -> dict[str, object] | None:
    """A problem record for a deliverable that is empty or unreadable, else None. Other kinds of file are not checked."""
    suffix = path.suffix.lower()
    if suffix not in (".docx", ".png", ".csv", ".xlsx", ".pptx", ".pdf", ".md"):
        return None
    name = path.name
    if not path.is_file():
        return {"file": name, "problem": "The file is missing."}
    if path.stat().st_size == 0:
        return {"file": name, "problem": "The file is empty (0 bytes)."}
    if suffix == ".docx":
        chars = _docx_body_chars(path)
        if chars is None:
            return {"file": name, "problem": "The Word file cannot be opened; it may be damaged."}
        if chars < MIN_DOCX_BODY_CHARS:
            return {"file": name, "problem": f"The Word file has only headings and no body text ({chars} characters of text)."}
        stats = _docx_stats(path)
        if stats and stats["empty_tables"]:  # a results table that was laid out and never filled
            which = ", ".join(str(i) for i in stats["empty_tables"])
            return {"file": name, "problem": f"The Word file has {'a table' if len(stats['empty_tables']) == 1 else 'tables'} with no text in any cell (table {which})."}
        return None
    if suffix == ".png":
        with path.open("rb") as fh:
            head = fh.read(len(_PNG_SIGNATURE))
        if head != _PNG_SIGNATURE:
            return {"file": name, "problem": "The image is not a valid PNG."}
        return None
    if suffix == ".xlsx":
        rows = _xlsx_rows_with_values(path)
        if rows is None:
            return {"file": name, "problem": "The workbook cannot be opened; it may be damaged."}
        if rows < 2:  # a header row alone is not a result table
            return {"file": name, "problem": f"The workbook has no data rows ({rows} rows with values; a header alone does not count)."}
        return None
    if suffix == ".pptx":
        found = _pptx_text(path)
        if found is None:
            return {"file": name, "problem": "The slide deck cannot be opened; it may be damaged."}
        slides, chars = found
        if slides == 0:
            return {"file": name, "problem": "The slide deck has no slides."}
        if chars < MIN_PPTX_TEXT_CHARS:
            return {"file": name, "problem": f"The slide deck has no text ({chars} characters on {slides} slides)."}
        return None
    if suffix == ".pdf":
        size = path.stat().st_size
        with path.open("rb") as fh:
            head = fh.read(8)
            fh.seek(max(0, size - 1024))
            tail = fh.read()
        if not head.startswith(b"%PDF-"):
            return {"file": name, "problem": "The file is not a valid PDF (no %PDF header)."}
        if b"%%EOF" not in tail:
            return {"file": name, "problem": "The PDF looks truncated (no end marker)."}
        return None
    if suffix == ".md":
        text = path.read_text(encoding="utf-8", errors="replace")
        if not re.sub(r"\s", "", text):
            return {"file": name, "problem": "The Markdown file is empty (only whitespace)."}
        return None
    # .csv
    try:
        text = path.read_text(encoding="utf-8-sig", errors="strict")
    except UnicodeDecodeError:
        return {"file": name, "problem": "The CSV is not valid UTF-8 text."}
    rows = [r for r in csv.reader(io.StringIO(text)) if any(c.strip() for c in r)]
    if len(rows) < 2:
        return {"file": name, "problem": "The CSV has a header and no data rows."}
    return None


# A download that failed leaves a few bytes of an error page ("Not found") under the name of the file that was asked for. It is not a deliverable the
# task failed to finish; it is debris, and sending the task back to "finish the file" makes the agent write a report nobody asked for.
FAILED_DOWNLOAD_BYTES = 2048
_BINARY_NAMES = (".pdf", ".png", ".jpg", ".jpeg", ".gif", ".docx", ".xlsx", ".pptx", ".zip", ".gz")


def is_failed_download(path: Path) -> bool:
    """True for a tiny file with a binary file's name whose content is plain text or an HTML error page (a download that did not deliver the file)."""
    try:
        if path.suffix.lower() not in _BINARY_NAMES or not path.is_file() or path.stat().st_size > FAILED_DOWNLOAD_BYTES:
            return False
        head = path.read_bytes()
    except OSError:
        return False
    if not head or head.startswith((b"%PDF", _PNG_SIGNATURE, b"PK\x03\x04", b"\xff\xd8", b"GIF8", b"\x1f\x8b")):
        return False  # a real file's signature (a real tiny file is the other checks' business)
    try:
        text = head.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return all(c.isprintable() or c in "\r\n\t" for c in text)


def remove_failed_downloads_chosen() -> bool:
    """The switch in Settings → Memory → Files from tasks (ui_data/prefs.json, "remove_failed_downloads"). Off when nothing is saved: nothing the agent
    downloaded is deleted unless the user chose that."""
    import json

    from biomni_ui.agent import action_rules

    try:
        return bool(json.loads(action_rules.PREFS.read_text(encoding="utf-8-sig")).get("prefs", {}).get("remove_failed_downloads", False))
    except (OSError, ValueError, AttributeError):
        return False


def discard_failed_downloads(paths: list[Path]) -> list[Path]:
    """Delete the failed downloads among `paths` and return them, so they are neither delivered nor sent back as unfinished work."""
    gone = []
    for p in paths:
        if is_failed_download(p):
            try:
                p.unlink()
                gone.append(p)
            except OSError:
                pass
    return gone


def check_all(paths: list[Path]) -> list[dict[str, object]]:
    """Problems found in the given files, in order. Files that are fine are not listed."""
    problems = []
    for p in paths:
        problem = check_file(p)
        if problem:
            problems.append(problem)
    return problems


def request_text(problems: list[dict[str, object]]) -> str:
    """The request sent back to the agent once, when a deliverable it made did not pass the check (M0-2)."""
    lines = [f"- {p['file']}: {p['problem']}" for p in problems]
    return ("A file you made for this task did not pass the delivery check:\n" + "\n".join(lines)
            + "\nWrite its complete content now with your tools (the body text, not only headings), then give the complete answer again. "
            "Keep the parts that were right.")
