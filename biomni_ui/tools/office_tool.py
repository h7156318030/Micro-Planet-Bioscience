"""Live control of Excel and PowerPoint for the agent, with the same rules as word_tool.py: attach to the program that is already running (nothing is started), take workbooks and
presentations by name, read before writing, change only what is named, read back after every write, and report a program that does not answer instead of hanging.

Excel has no tracked changes, so a write there is made safe another way: it refuses to overwrite cells that already hold something unless the caller says overwrite, and the reply
carries what the cells held before. PowerPoint has none either: an edit names the exact text and must find it once.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any, Callable

from biomni_ui.tools.outcome import Failed
from biomni_ui.tools.word_tool import BUSY, Refused

TIMEOUT = 25.0
MAX_CELLS = 2000  # cells returned by one read, or written by one step
MAX_TEXT = 20000  # characters of text added to a slide by one edit


class NoApp(Exception):
    pass


def _short(text: Any, n: int = 120) -> str:
    one = " ".join(str(text).split())
    return one if len(one) <= n else one[: n - 1] + "…"


def _attach(progid: str) -> Any:
    import pythoncom
    import win32com.client

    pythoncom.CoInitialize()
    try:
        return win32com.client.GetActiveObject(progid)
    except Exception:
        return None


def guarded(progid: str, label: str, job: Callable[[Any], str]) -> str:
    """Run one job against a running Office program on its own thread, with a time limit; every failure comes back as text."""
    box: dict[str, str] = {}

    def work() -> None:
        try:
            import pythoncom

            pythoncom.CoInitialize()
        except Exception:  # noqa: BLE001
            pass
        try:
            app = _attach(progid)
            if app is None:
                raise NoApp()
            for i in range(8):  # busy for a moment (the researcher is typing in a cell): try again
                try:
                    box["out"] = job(app)
                    return
                except Refused:
                    raise
                except Exception as e:  # noqa: BLE001
                    if i < 7 and (getattr(e, "hresult", None) in BUSY or (e.args and e.args[0] in BUSY)):
                        time.sleep(0.4)
                        continue
                    raise
        except NoApp:
            box["out"] = Failed(f"{label} is not open. Start it with computer_open_program (name: {label}) and open the file there first.")
        except Refused as e:
            box["out"] = Failed(str(e))
        except Exception as e:  # noqa: BLE001
            box["out"] = Failed(f"{label} could not do this: {type(e).__name__}: {str(e)[:200]}")

    t = threading.Thread(target=work, daemon=True, name=f"{label}-com")
    t.start()
    t.join(TIMEOUT)
    if t.is_alive():
        return Failed(f"{label} did not answer within {int(TIMEOUT)} seconds. A dialog is probably open in it. Ask the researcher to close it, then try again. Nothing is known to have changed.")
    return box.get("out", "")


def _pick(items: list[Any], name: str, what: str, listing: str) -> Any:
    """The item whose name or full path matches; the active one when no name is given."""
    if not items:
        raise Refused(f"No {what} is open.")
    words = name.strip().lower()
    if not words:
        return items[0]
    exact = [x for x in items if words in (str(x.Name).lower(), str(x.FullName).lower())]
    near = exact or [x for x in items if words in str(x.Name).lower() or words in str(x.FullName).lower()]
    if len(near) > 1:
        raise Refused(f"More than one open {what} matches “{name}”: " + ", ".join(str(x.Name) for x in near) + ". Give more of the name.")
    if not near:
        raise Refused(f"No open {what} matches “{name}”. Use {listing} to see what is open.")
    return near[0]


# ---- Excel -------------------------------------------------------------------------------------------------------------------------

def _book(app: Any, name: str) -> Any:
    if not name.strip():
        try:
            return app.ActiveWorkbook
        except Exception:  # noqa: BLE001
            pass
    return _pick(list(app.Workbooks), name, "workbook", "excel_list")


def _sheet(book: Any, name: str) -> Any:
    if not name.strip():
        return book.ActiveSheet
    for s in book.Worksheets:
        if str(s.Name).lower() == name.strip().lower():
            return s
    raise Refused("No sheet called “" + name + "”. Sheets: " + ", ".join(str(s.Name) for s in book.Worksheets) + ".")


def _grid(value: Any) -> list[list[Any]]:
    """A cell range's Value as rows of cells (Excel gives a bare value for one cell, and a tuple of tuples otherwise)."""
    if isinstance(value, tuple):
        return [list(r) if isinstance(r, tuple) else [r] for r in value]
    return [[value]]


def _cell_text(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def excel_list() -> str:
    def job(app: Any) -> str:
        books = list(app.Workbooks)
        if not books:
            return "Excel is open with no workbook."
        lines = []
        for b in books:
            sheets = ", ".join(f"{s.Name} ({s.UsedRange.Address.replace('$', '')})" for s in b.Worksheets)
            lines.append(f"- {b.Name} ({'has a file' if b.Path else 'new, no file yet'}; {'no unsaved changes' if b.Saved else 'unsaved changes'}): sheets {sheets}")
        return "Open Excel workbooks:\n" + "\n".join(lines)

    return guarded("Excel.Application", "Excel", job)


def excel_read(name: str = "", sheet: str = "", cells: str = "") -> str:
    """The values of a range as a table (the sheet's used range when none is given), and the formulas in it."""

    def job(app: Any) -> str:
        book = _book(app, name)
        ws = _sheet(book, sheet)
        rng = ws.Range(cells) if cells.strip() else ws.UsedRange
        n = int(rng.Cells.Count)
        if n > MAX_CELLS:
            raise Refused(f"{rng.Address.replace('$', '')} holds {n} cells; ask for at most {MAX_CELLS} at a time (for example the first rows).")
        grid = _grid(rng.Value)
        first_row, first_col = int(rng.Row), int(rng.Column)
        lines = [f"{book.Name} / {ws.Name} / {rng.Address.replace('$', '')} ({n} cells)"]
        for i, row in enumerate(grid):
            lines.append(f"{first_row + i}\t" + "\t".join(_cell_text(c) for c in row))
        formulas = []
        try:
            fgrid = _grid(rng.Formula)
            for i, row in enumerate(fgrid):
                for j, f in enumerate(row):
                    if isinstance(f, str) and f.startswith("="):
                        formulas.append(f"{ws.Cells(first_row + i, first_col + j).Address.replace('$', '')}: {f}")
        except Exception:  # noqa: BLE001
            pass
        if formulas:
            lines += ["", "Formulas:"] + [f"- {x}" for x in formulas[:30]] + ([f"… {len(formulas) - 30} more"] if len(formulas) > 30 else [])
        return "\n".join(lines)

    return guarded("Excel.Application", "Excel", job)


MAX_MARK_SECONDS = 25.0
EXCEL_KINDS = ("fill", "color", "strike", "note")
EXCEL_OPTIONAL = ("bold",)


def _block_labels(r: Any, kinds: tuple[str, ...]) -> list[str] | None:
    """The marks that hold for EVERY cell of a block, or None when the block is mixed (Excel answers None for a property that differs inside a range). A few calls for the whole block, not a few
    per cell: reading seven properties of each of 100 cells took 13 seconds; this finds the marked cells of a sheet by halving the blocks that are mixed."""
    from biomni_ui.tools import office_colors as oc

    out: list[str] = []
    if "fill" in kinds:
        ci = r.Interior.ColorIndex
        if ci is None:
            return None
        if int(ci) != -4142:  # xlNone
            col = r.Interior.Color
            if col is None:
                return None
            out.append(oc.rgb_name(int(col)) + " fill")
    if "color" in kinds:
        fc = r.Font.Color
        if fc is None:
            return None
        if not oc.is_default_text_color(int(fc)):
            out.append(oc.rgb_name(int(fc)) + " text")
    if "strike" in kinds:
        st = r.Font.Strikethrough
        if st is None:
            return None
        if st:
            out.append("struck through")
    if "bold" in kinds:
        bd = r.Font.Bold
        if bd is None:
            return None
        if bd:
            out.append("bold")
    return out


def _scan_marks(ws: Any, box: tuple[int, int, int, int], kinds: tuple[str, ...], found: dict[str, list[tuple[str, int]]], deadline: float, calls: list[int]) -> bool:
    """Collect the marked blocks of a block of cells (first row, first column, last row, last column) into `found`: label -> [(address, cell count)]. Returns False when it stopped for time. The
    halves are made with ws.Range(ws.Cells(..), ws.Cells(..)): Range.Resize and Range.Offset take arguments, which Python's COM layer reads as an index instead (Resize(2, 3) came back as one cell)."""
    import time

    if time.time() > deadline:
        return False
    r1, c1, r2, c2 = box
    r = ws.Range(ws.Cells(r1, c1), ws.Cells(r2, c2))
    calls[0] += 1
    labels = _block_labels(r, kinds)
    if labels is not None:
        for lab in labels:
            found.setdefault(lab, []).append((str(r.Address).replace("$", ""), (r2 - r1 + 1) * (c2 - c1 + 1)))
        return True
    if r2 > r1:
        mid = (r1 + r2) // 2
        return _scan_marks(ws, (r1, c1, mid, c2), kinds, found, deadline, calls) and _scan_marks(ws, (mid + 1, c1, r2, c2), kinds, found, deadline, calls)
    mid = (c1 + c2) // 2
    return _scan_marks(ws, (r1, c1, r2, mid), kinds, found, deadline, calls) and _scan_marks(ws, (r1, mid + 1, r2, c2), kinds, found, deadline, calls)


def excel_marked(name: str = "", sheet: str = "", cells: str = "", kinds: str = "fill,color,strike,note") -> str:
    """The cells a person coloured: fill colour, text colour, strikethrough (and bold when asked for), and cells with a note, grouped by mark with their addresses and values. The values of a range do
    not say which cells were marked. The sheet is searched by blocks: a block whose cells all look alike is judged in a few calls, a mixed block is halved."""
    import time

    chosen = tuple(k.strip() for k in str(kinds or "").lower().replace(" ", "").split(",") if k.strip() in (*EXCEL_KINDS, *EXCEL_OPTIONAL)) or EXCEL_KINDS

    def job(app: Any) -> str:
        book = _book(app, name)
        ws = _sheet(book, sheet)
        rng = ws.Range(cells) if cells.strip() else ws.UsedRange
        found: dict[str, list[tuple[str, int]]] = {}
        calls = [0]
        first_row, first_col = int(rng.Row), int(rng.Column)
        box = (first_row, first_col, first_row + int(rng.Rows.Count) - 1, first_col + int(rng.Columns.Count) - 1)
        done = _scan_marks(ws, box, chosen, found, time.time() + MAX_MARK_SECONDS, calls)
        notes: list[str] = []
        if "note" in chosen:
            try:
                for cm in ws.Comments:
                    addr = str(cm.Parent.Address).replace("$", "")
                    notes.append(f"{addr}: {_short(cm.Text(), 80)}")
            except Exception:  # noqa: BLE001
                pass
        head = f"Marked cells in {book.Name} / {ws.Name} / {str(rng.Address).replace('$', '')} (looked for: {', '.join(chosen)})"
        if not found and not notes:
            return head + ": none. No fill, text colour, strikethrough or note was found." + ("" if done else " (Stopped for time: ask for a smaller range.)")
        lines = [head + ":"]
        for lab in sorted(found, key=lambda k: -sum(n for _, n in found[k])):
            items = found[lab]
            total = sum(n for _, n in items)
            shown = []
            for addr, count in items[:30]:
                if count == 1:
                    try:
                        v = _cell_text(ws.Range(addr).Value)
                        shown.append(f"{addr}" + (f" = {_short(v, 40)}" if v else ""))
                    except Exception:  # noqa: BLE001
                        shown.append(addr)
                else:
                    shown.append(f"{addr} ({count} cells)")
            lines.append(f"{lab} ({total} cell{'s' if total != 1 else ''}): " + "; ".join(shown) + (f"; … {len(items) - 30} more blocks" if len(items) > 30 else ""))
        if notes:
            lines.append(f"cells with a note ({len(notes)}): " + "; ".join(notes[:20]))
        if not done:
            lines.append("(Stopped for time before the whole range was searched: ask for a smaller range.)")
        return "\n".join(lines)

    return guarded("Excel.Application", "Excel", job)


def excel_write(name: str, sheet: str, cell: str, values: Any, overwrite: bool = False) -> str:
    """Put a value, or rows of values, into the cells from `cell` on. A text that starts with = is a formula. Cells that already hold something are not overwritten unless overwrite."""

    def job(app: Any) -> str:
        if values is None or values == "":
            raise Refused("Nothing to write: values is empty.")
        rows = values if isinstance(values, list) and values and isinstance(values[0], list) else [values] if isinstance(values, list) else [[values]]
        rows = [r if isinstance(r, list) else [r] for r in rows]
        height, width = len(rows), max(len(r) for r in rows)
        if height * width > MAX_CELLS:
            raise Refused(f"That is {height * width} cells; at most {MAX_CELLS} per step.")
        book = _book(app, name)
        ws = _sheet(book, sheet)
        top = ws.Range(cell)
        target = ws.Range(ws.Cells(int(top.Row), int(top.Column)), ws.Cells(int(top.Row) + height - 1, int(top.Column) + width - 1))
        held = [[_cell_text(c) for c in r] for r in _grid(target.Value)]
        if not overwrite and any(c for r in held for c in r):
            raise Refused(f"{target.Address.replace('$', '')} already holds data (first cells: {_short(held[0], 80)}). Nothing was changed. Choose empty cells, or set overwrite to replace it.")
        for i, r in enumerate(rows):
            for j, v in enumerate(r):
                c = ws.Cells(int(top.Row) + i, int(top.Column) + j)  # (Range.Offset misbehaves through late binding)
                if isinstance(v, str) and v.startswith("="):
                    c.Formula = v
                else:
                    c.Value = v
        now = [[_cell_text(c) for c in r] for r in _grid(target.Value)]
        was = "" if not any(c for r in held for c in r) else f" It held: {_short(held, 120)}."
        return f"Wrote {height * width} cells to {book.Name} / {ws.Name} / {target.Address.replace('$', '')}.{was} They now read: {_short(now, 200)}. Not saved yet."

    return guarded("Excel.Application", "Excel", job)


def excel_save(name: str = "", path: str = "") -> str:
    def job(app: Any) -> str:
        book = _book(app, name)
        if path.strip():
            target = Path(path).expanduser()
            if target.suffix.lower() not in (".xlsx", ".xlsm", ".csv"):
                raise Refused("The path must end in .xlsx.")
            if target.exists():
                raise Refused(f"{target} already exists, so it was not overwritten. Give another name.")
            if not target.parent.is_dir():
                raise Refused(f"The folder {target.parent} does not exist.")
            book.SaveAs(str(target))
            return f"Saved {book.Name} as {target}."
        if not book.Path:
            raise Refused(f"{book.Name} has no file yet, so it was not saved. Give a new path to save it to.")
        book.Save()
        return f"Saved {book.Name} to {book.FullName}."

    return guarded("Excel.Application", "Excel", job)


# ---- PowerPoint --------------------------------------------------------------------------------------------------------------------

def _deck(app: Any, name: str) -> Any:
    if not name.strip():
        try:
            return app.ActivePresentation
        except Exception:  # noqa: BLE001
            pass
    return _pick(list(app.Presentations), name, "presentation", "ppt_list")


def _shape_text(shape: Any) -> str:
    try:
        if shape.HasTextFrame and shape.TextFrame.HasText:
            return str(shape.TextFrame.TextRange.Text)
    except Exception:  # noqa: BLE001
        pass
    return ""


def ppt_list() -> str:
    def job(app: Any) -> str:
        decks = list(app.Presentations)
        if not decks:
            return "PowerPoint is open with no presentation."
        return "Open presentations:\n" + "\n".join(
            f"- {d.Name} ({'has a file' if d.Path else 'new, no file yet'}; {'no unsaved changes' if d.Saved else 'unsaved changes'}; {int(d.Slides.Count)} slides): {d.FullName}" for d in decks)

    return guarded("PowerPoint.Application", "PowerPoint", job)


def ppt_read(name: str = "", slide: int = 0) -> str:
    """The text of the slides, shape by shape, with the speaker notes."""

    def job(app: Any) -> str:
        deck = _deck(app, name)
        n = int(deck.Slides.Count)
        rng = [int(slide)] if slide else list(range(1, n + 1))
        if slide and not 1 <= int(slide) <= n:
            raise Refused(f"The presentation has {n} slides; there is no slide {slide}.")
        lines = [f"Presentation: {deck.Name} ({n} slides)"]
        for i in rng:
            s = deck.Slides.Item(i)
            lines.append(f"\nSlide {i}:")
            for k, sh in enumerate(s.Shapes, 1):
                text = _shape_text(sh)
                kind = "picture" if int(getattr(sh, "Type", 0)) == 13 else "text" if text else "shape"
                lines.append(f"  [{k}] {sh.Name} ({kind})" + (f": {_short(text, 400)}" if text else ""))
            try:
                notes = ""
                for x in s.NotesPage.Shapes:
                    if _shape_text(x) and x.Name.lower().startswith("notes"):
                        notes += _shape_text(x)
                if notes.strip():
                    lines.append(f"  Notes: {_short(notes, 300)}")
            except Exception:  # noqa: BLE001
                pass
        return "\n".join(lines)

    return guarded("PowerPoint.Application", "PowerPoint", job)


def ppt_marked(name: str = "", slide: int = 0) -> str:
    """The text a person coloured on the slides: runs with an RGB text colour (not the theme's), a highlighter, bold or underline, and shapes with a fill colour, grouped by mark with the slide
    and shape. The text of a slide does not say which words were coloured."""
    from biomni_ui.tools import office_colors as oc

    def job(app: Any) -> str:
        deck = _deck(app, name)
        n = int(deck.Slides.Count)
        rng = [int(slide)] if slide else list(range(1, n + 1))
        if slide and not 1 <= int(slide) <= n:
            raise Refused(f"The presentation has {n} slides; there is no slide {slide}.")
        groups: dict[str, list[str]] = {}
        for i in rng:
            for k, sh in enumerate(deck.Slides.Item(i).Shapes, 1):
                where = f"slide {i} shape {k} ({sh.Name})"
                try:
                    if int(sh.Fill.Visible) and int(sh.Fill.Type) == 1 and int(sh.Fill.ForeColor.Type) == 1:
                        groups.setdefault(oc.rgb_name(int(sh.Fill.ForeColor.RGB)) + " fill", []).append(where + (f": {_short(_shape_text(sh), 60)}" if _shape_text(sh) else ""))
                except Exception:  # noqa: BLE001
                    pass
                try:
                    if not (sh.HasTextFrame and sh.TextFrame.HasText):
                        continue
                    for run in sh.TextFrame.TextRange.Runs():
                        text = str(run.Text or "").strip()
                        if not text:
                            continue
                        f = run.Font
                        if int(f.Color.Type) == 1 and not oc.is_default_text_color(int(f.Color.RGB)):  # msoColorTypeRGB: set by hand, not the theme's
                            groups.setdefault(oc.rgb_name(int(f.Color.RGB)) + " text", []).append(f"{where}: “{_short(text, 120)}”")
                        if f.Bold and len(text) < 200 and len(sh.TextFrame.TextRange.Runs()) > 1:
                            groups.setdefault("bold", []).append(f"{where}: “{_short(text, 120)}”")
                        if f.Underline:
                            groups.setdefault("underlined", []).append(f"{where}: “{_short(text, 120)}”")
                    try:
                        hl = sh.TextFrame2.TextRange.Font.Highlight
                        if int(hl.Type) == 1:
                            groups.setdefault(oc.rgb_name(int(hl.RGB)) + " highlight", []).append(f"{where}: “{_short(_shape_text(sh), 120)}”")
                    except Exception:  # noqa: BLE001 - older PowerPoint has no highlighter
                        pass
                except Exception:  # noqa: BLE001
                    continue
        head = f"Marked text in {deck.Name} (slides {rng[0]}-{rng[-1]})"
        if not groups:
            return head + ": none. No text colour set by hand, highlighter, underline or filled shape was found."
        lines = [head + ":"]
        for lab in sorted(groups, key=lambda k: -len(groups[k])):
            items = groups[lab]
            lines.append(f"{lab} ({len(items)}):")
            lines += [f"  - {x}" for x in items[:30]] + ([f"  … {len(items) - 30} more"] if len(items) > 30 else [])
        return "\n".join(lines)

    return guarded("PowerPoint.Application", "PowerPoint", job)


def ppt_edit(name: str, old: str, new: str, slide: int = 0) -> str:
    """Change `old` to `new` in a slide's text, keeping the formatting. The text must be found once (in the slide, or in the whole presentation when no slide is given)."""

    def job(app: Any) -> str:
        if not old:
            raise Refused("Give the exact text to change (old). Read the presentation first with ppt_read.")
        if len(new) > MAX_TEXT:
            raise Refused(f"The new text is too long ({len(new)} characters).")
        deck = _deck(app, name)
        n = int(deck.Slides.Count)
        if slide and not 1 <= int(slide) <= n:
            raise Refused(f"The presentation has {n} slides; there is no slide {slide}.")
        hits = []
        for i in ([int(slide)] if slide else range(1, n + 1)):
            for k, sh in enumerate(deck.Slides.Item(i).Shapes, 1):
                text = _shape_text(sh)
                for _ in range(text.count(old)):
                    hits.append((i, k, sh))
        if not hits:
            raise Refused(f"The text “{_short(old, 60)}” is not in {'slide ' + str(slide) if slide else 'the presentation'}. Read it again with ppt_read. Nothing was changed.")
        if len(hits) > 1:
            raise Refused(f"The text “{_short(old, 60)}” appears {len(hits)} times (slides {', '.join(str(h[0]) for h in hits[:8])}). Give the slide number, or more of the surrounding words. Nothing was changed.")
        i, k, sh = hits[0]
        sh.TextFrame.TextRange.Replace(old, new)
        return f"Changed “{_short(old, 60)}” to “{_short(new, 60)}” on slide {i} of {deck.Name} (shape {k}). It now reads: {_short(_shape_text(sh), 300)}. This is not a tracked change. Not saved yet."

    return guarded("PowerPoint.Application", "PowerPoint", job)


def ppt_save(name: str = "", path: str = "") -> str:
    def job(app: Any) -> str:
        deck = _deck(app, name)
        if path.strip():
            target = Path(path).expanduser()
            if target.suffix.lower() not in (".pptx", ".pdf"):
                raise Refused("The path must end in .pptx (or .pdf).")
            if target.exists():
                raise Refused(f"{target} already exists, so it was not overwritten. Give another name.")
            if not target.parent.is_dir():
                raise Refused(f"The folder {target.parent} does not exist.")
            deck.SaveAs(str(target))
            return f"Saved {deck.Name} as {target}."
        if not deck.Path:
            raise Refused(f"{deck.Name} has no file yet, so it was not saved. Give a new path to save it to.")
        deck.Save()
        return f"Saved {deck.Name} to {deck.FullName}."

    return guarded("PowerPoint.Application", "PowerPoint", job)
