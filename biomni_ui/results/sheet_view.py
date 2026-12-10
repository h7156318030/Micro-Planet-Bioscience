"""A spreadsheet as the page shows it: sheets, rows of cells with their look (bold, colours, alignment), column widths and merged cells, a page of rows at a
time, and a search over a whole sheet. Reading is instant compared with drawing the file as pages, and nothing is cut across page borders.

.xlsx and .xlsm are read with openpyxl (the values Excel saved; a formula with no saved value is shown as the formula), .csv and .tsv as text, and the old .xls
format after LibreOffice has turned a copy into .xlsx.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import itertools
import re
import subprocess
import tempfile
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any

PAGE_ROWS = 500
MAX_ROWS = 200_000  # rows of one sheet that are read
BLANK_ROWS_END = 5000  # after this many empty rows in a row the sheet is taken to have ended
MAX_COLS = 200
MAX_HITS = 200
STYLED_BYTES = 12_000_000  # a larger workbook is read without its looks (much faster, much less memory)
KEPT = 3  # workbooks held for paging through them
SUFFIXES = (".xlsx", ".xlsm", ".xls", ".csv", ".tsv")

_lock = threading.Lock()
_books: "OrderedDict[tuple[str, int, int], list[dict[str, Any]]]" = OrderedDict()


def _decimals(fmt: str) -> int:
    m = re.search(r"[0#]\.(0+)", fmt)
    return len(m.group(1)) if m else 0


def shown(value: Any, fmt: str = "General") -> str:
    """The text of a cell value, following the common number formats (percent, decimals, thousands, currency, dates)."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, dt.datetime):
        return value.strftime("%Y-%m-%d") if value.time() == dt.time() else value.strftime("%Y-%m-%d %H:%M")
    if isinstance(value, (dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, (int, float)):
        plain = (fmt or "General").split(";")[0]
        bare = re.sub(r'"[^"]*"|\\.|\[[^\]]*\]', "", plain)
        if "%" in bare:
            return f"{value * 100:.{_decimals(bare)}f}%"
        if re.search(r"[0#]E\+", bare, re.I):
            return f"{value:.{_decimals(bare)}E}"
        if re.search(r"[0#]", bare) and bare.lower() != "general":
            grouped = "," if "#,#" in bare or "0,0" in bare else ""
            text = f"{value:{grouped}.{_decimals(bare)}f}"
            money = next((c for c in ("¥", "￥", "$", "€", "£") if c in plain), "")
            return f"{money}{text}"
        if isinstance(value, float):
            return str(int(value)) if value.is_integer() and abs(value) < 1e15 else f"{value:.10g}"
        return str(value)
    return str(value)


def _colour(colour: Any) -> str:
    rgb = getattr(colour, "rgb", None) if colour is not None and getattr(colour, "type", None) == "rgb" else None
    if not isinstance(rgb, str) or len(rgb) != 8 or rgb[:2] == "00" and rgb[2:] == "000000":
        return ""
    return "#" + rgb[2:]


def _style(cell: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    font, fill, align = cell.font, cell.fill, cell.alignment
    if font is not None:
        if font.b:
            out["b"] = 1
        if font.i:
            out["i"] = 1
        if (c := _colour(font.color)) and c != "#000000":
            out["fc"] = c
    if fill is not None and fill.fill_type == "solid" and (c := _colour(fill.fgColor)) and c != "#000000":
        out["bg"] = c
    if align is not None:
        if align.horizontal in ("center", "right", "left"):
            out["a"] = align.horizontal[0]
        if align.wrap_text:
            out["w"] = 1
    return out


def _read_xlsx(path: Path) -> list[dict[str, Any]]:
    import openpyxl

    styled = path.stat().st_size <= STYLED_BYTES
    values = openpyxl.load_workbook(path, data_only=True, read_only=not styled)
    formulas = openpyxl.load_workbook(path, data_only=False, read_only=True)
    sheets: list[dict[str, Any]] = []
    try:
        for ws in values.worksheets:
            raw = formulas[ws.title]
            for read_only in (raw, ws):
                if hasattr(read_only, "reset_dimensions"):
                    read_only.reset_dimensions()  # some programs write a wrong used range, which would cut the rows short
            rows: list[list[Any]] = []
            styles: list[dict[str, Any]] = []
            seen: dict[tuple, int] = {}
            width = 0
            pairs = itertools.zip_longest(ws.iter_rows(), raw.iter_rows(), fillvalue=())
            blank = 0
            for row_v, row_f in itertools.islice(pairs, MAX_ROWS):
                cells: list[Any] = []
                for n, cell in enumerate(row_v[:MAX_COLS]):
                    value = cell.value
                    if value is None and n < len(row_f) and isinstance(row_f[n].value, str) and row_f[n].value.startswith("="):
                        text = row_f[n].value  # written by a program and never calculated: the formula is what there is
                    else:
                        text = shown(value, getattr(cell, "number_format", "General") or "General")
                    look = _style(cell) if styled else {}
                    if isinstance(value, (int, float)) and not isinstance(value, bool):
                        look.setdefault("a", "r")
                    if look:
                        key = tuple(sorted(look.items()))
                        if key not in seen:
                            seen[key] = len(styles)
                            styles.append(look)
                        cells.append([text, seen[key]])
                    else:
                        cells.append(text)
                while cells and cells[-1] == "":
                    cells.pop()
                width = max(width, len(cells))
                rows.append(cells)
                blank = 0 if cells else blank + 1
                if blank >= BLANK_ROWS_END:  # formatting that runs on to the bottom of the sheet: there is nothing more to read
                    break
            while rows and not rows[-1]:
                rows.pop()
            widths: dict[int, int] = {}
            merges: list[list[int]] = []
            frozen = {"row": 0, "col": 0}
            if styled:
                from openpyxl.utils import column_index_from_string, coordinate_to_tuple

                for letter, dim in ws.column_dimensions.items():
                    if dim.width:
                        first = dim.min or column_index_from_string(letter)
                        for col in range(first, min(dim.max or first, MAX_COLS) + 1):
                            widths[col - 1] = max(24, min(int(dim.width * 7 + 5), 600))
                merges = [[m.min_row - 1, m.min_col - 1, m.max_row - 1, m.max_col - 1] for m in ws.merged_cells.ranges if m.min_col <= MAX_COLS]
                if ws.freeze_panes:
                    r, c = coordinate_to_tuple(str(ws.freeze_panes))
                    frozen = {"row": r - 1, "col": c - 1}
                width = max([width, *(m[3] + 1 for m in merges)]) if merges else width
            sheets.append({"name": ws.title, "hidden": getattr(ws, "sheet_state", "visible") != "visible", "rows": rows, "cols": min(width, MAX_COLS), "styles": styles,
                           "widths": widths, "merges": merges, "frozen": frozen})
    finally:
        values.close()
        formulas.close()
    return sheets


def _read_delimited(path: Path, delimiter: str) -> list[dict[str, Any]]:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "gbk"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", errors="replace")
    csv.field_size_limit(10_000_000)
    rows = [r[:MAX_COLS] for r in csv.reader(text.splitlines(), delimiter=delimiter)]
    return [{"name": path.name, "hidden": False, "rows": rows, "cols": max((len(r) for r in rows), default=0), "styles": [], "widths": {}, "merges": [], "frozen": {"row": 0, "col": 0}}]


def _read_xls(path: Path) -> list[dict[str, Any]]:
    from biomni_ui import deck_render

    soffice = deck_render.find_soffice()
    if soffice is None:
        raise RuntimeError("Old .xls files are read with LibreOffice, which is not installed. Save the file as .xlsx to read it here.")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        try:
            made = deck_render.convert(soffice, path, "xlsx", tmp, 120)
        except subprocess.TimeoutExpired as e:
            raise RuntimeError("LibreOffice did not finish converting the old .xls file.") from e
        if made is None:
            raise RuntimeError("The old .xls file could not be converted.")
        return _read_xlsx(made)


def load(path: Path) -> list[dict[str, Any]]:
    st = path.stat()
    key = (str(path.resolve()), st.st_mtime_ns, st.st_size)
    with _lock:
        if key in _books:
            _books.move_to_end(key)
            return _books[key]
    suffix = path.suffix.lower()
    if suffix not in SUFFIXES:
        raise ValueError("This is not a spreadsheet the page can show.")
    if suffix in (".csv", ".tsv"):
        sheets = _read_delimited(path, "\t" if suffix == ".tsv" else ",")
    elif suffix == ".xls":
        sheets = _read_xls(path)
    else:
        sheets = _read_xlsx(path)
    with _lock:
        _books[key] = sheets
        while len(_books) > KEPT:
            _books.popitem(last=False)
    return sheets


def _text(cell: Any) -> str:
    return cell[0] if isinstance(cell, list) else cell


def view(path: Path, sheet: str = "", start: int = 0, count: int = PAGE_ROWS, query: str = "") -> dict[str, Any]:
    """One page of one sheet (the first visible one unless named), and where in the whole sheet a search text appears."""
    sheets = load(path)
    if not sheets:
        raise ValueError("The file has no sheets.")
    chosen = next((s for s in sheets if s["name"] == sheet), None) or next((s for s in sheets if not s["hidden"]), sheets[0])
    total = len(chosen["rows"])
    start = max(0, min(int(start), max(total - 1, 0)))
    count = max(1, min(int(count), PAGE_ROWS))
    rows = chosen["rows"][start:start + count]
    hits: list[list[int]] = []
    wanted = query.strip().lower()
    if wanted:
        for r, row in enumerate(chosen["rows"]):
            for c, cell in enumerate(row):
                if wanted in str(_text(cell)).lower():
                    hits.append([r, c])
                    if len(hits) >= MAX_HITS:
                        break
            if len(hits) >= MAX_HITS:
                break
    end = start + len(rows)
    return {
        "sheets": [{"name": s["name"], "rows": len(s["rows"]), "cols": s["cols"], "hidden": s["hidden"]} for s in sheets],
        "sheet": chosen["name"], "start": start, "total_rows": total, "total_cols": chosen["cols"], "page_rows": PAGE_ROWS,
        "widths": chosen["widths"], "frozen": chosen["frozen"], "styles": chosen["styles"], "rows": rows,
        "merges": [m for m in chosen["merges"] if m[2] >= start and m[0] < end], "hits": hits,
        "version": hashlib.sha1(f"{path.stat().st_mtime_ns}".encode()).hexdigest()[:8],
    }
