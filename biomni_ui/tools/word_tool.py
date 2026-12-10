"""Live control of Microsoft Word for the agent: the documents the researcher has open in Word, read and edited the way a co-author would.

Word is reached through its COM interface (pywin32). The agent attaches to a Word that is already running; it never starts Word itself, except to make a new empty
document with `create_document`. The rules the tools keep (they are in the code, not left to the model):

- Read before writing. Every edit names the exact text it changes (`old`); the text must be found once in the document as it reads now (tracked deletions are not part of it).
  Not found, or found more than once, nothing is changed and the reply says why.
- Tracked by default. An edit, an insertion or a deleted picture is made with Word's revision tracking on, so the researcher sees it as a revision they can accept or reject, and
  only the words that differ are marked. The document's own tracking switch is put back afterwards.
- Read back after every write. The reply carries the paragraph as it now reads, and the counts of revisions, comments and pictures before and after.
- Documents are taken by name, never by position. A document that has no file yet is never saved by `save_document` unless the caller gives a new path that does not exist.
- A Word that does not answer (a dialog is open in it) is reported after 25 seconds instead of hanging the task; one that is busy for a moment (the researcher is typing) is retried.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any, Callable

from biomni_ui.tools.outcome import Failed

MAX_READ = 40000  # characters of a document returned by one read
MAX_INSERT = 20000  # characters added by one insert
TIMEOUT = 25.0  # seconds a Word call may take before it is reported as blocked
BUSY = (-2147418111, -2147417846)  # RPC_E_CALL_REJECTED, RPC_E_SERVERCALL_RETRYLATER: Word is busy for a moment
IMAGES = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".emf", ".wmf", ".svg")
WD_INSERT, WD_DELETE = 1, 2


# ---- pure helpers (no Word) ---------------------------------------------------------------------------------------------------------

def final_text(raw: str, deleted: list[tuple[int, int]]) -> tuple[str, list[int]]:
    """The text as it reads without the tracked deletions, and for each character of it the position it has in `raw` (offsets inside the paragraph)."""
    skip: set[int] = set()
    for a, b in deleted:
        skip.update(range(max(0, a), min(len(raw), b)))
    keep = [i for i in range(len(raw)) if i not in skip]
    return "".join(raw[i] for i in keep), keep


def locate(text: str, old: str) -> list[int]:
    """Every start position of `old` in `text`."""
    out, at = [], text.find(old)
    while old and at != -1:
        out.append(at)
        at = text.find(old, at + 1)
    return out


def _word_char(ch: str) -> bool:
    return ch.isascii() and ch.isalnum()


def trim_edit(old: str, new: str) -> tuple[int, int, str]:
    """Only the part of an edit that differs: (characters kept in front, characters kept behind, the new middle). The cut keeps whole words, so a revision mark never starts
    inside an English word. For `old` = "the cat sat" and `new` = "the dog sat" the result keeps "the " and " sat" and replaces "cat" by "dog"."""
    p = 0
    while p < len(old) and p < len(new) and old[p] == new[p]:
        p += 1
    while p > 0 and _word_char(old[p - 1]) and ((p < len(old) and _word_char(old[p])) or (p < len(new) and _word_char(new[p]))):
        p -= 1
    s = 0
    while s < len(old) - p and s < len(new) - p and old[len(old) - 1 - s] == new[len(new) - 1 - s]:
        s += 1
    while s > 0 and _word_char(old[len(old) - s]) and ((len(old) - s - 1 >= p and _word_char(old[len(old) - s - 1])) or (len(new) - s - 1 >= p and _word_char(new[len(new) - s - 1]))):
        s -= 1
    return p, s, new[p:len(new) - s]


def _short(text: str, n: int = 120) -> str:
    one = " ".join(str(text).split())
    return one if len(one) <= n else one[: n - 1] + "…"


# ---- reaching Word --------------------------------------------------------------------------------------------------------------------

def _word() -> Any:
    """The Word that is already running, or None. Nothing is started."""
    import pythoncom
    import win32com.client

    pythoncom.CoInitialize()
    try:
        return win32com.client.GetActiveObject("Word.Application")
    except Exception:
        return None


class NoWord(Exception):
    pass


class Refused(Exception):
    """A step that was not done, with the reason as the agent should read it."""


def _no_word() -> str:
    return "Word is not open. Start it with computer_open_program (name: Word) and open the document there first."


def _busy(e: Exception) -> bool:
    return getattr(e, "hresult", None) in BUSY or (e.args and e.args[0] in BUSY)


def _retry(fn: Callable[[], Any], tries: int = 8) -> Any:
    """Word refuses a call while it is busy (the researcher is typing, a dialog is closing): try again for a few seconds."""
    for i in range(tries):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            if i < tries - 1 and _busy(e):
                time.sleep(0.4)
                continue
            raise


_local = threading.local()  # what the job on this thread must put back before it ends (the researcher's own view of the document)


def _show_all_markup(doc: Any) -> Any:
    """Word's default view of a document with tracked changes ("Simple markup") hides the deleted text from Range.Text while the positions still count it, so a paragraph with a tracked
    deletion reads wrongly and an edit lands in the wrong place. For the length of the job the view is "All markup" (what the text and the positions agree on); it is put back at the end."""
    try:
        view = doc.ActiveWindow.View
        saved = (view.RevisionsFilter.Markup, view.RevisionsFilter.View, view.ShowRevisionsAndComments)
        view.ShowRevisionsAndComments = True
        view.RevisionsFilter.Markup = 2
        view.RevisionsFilter.View = 0

        def put_back() -> None:
            try:
                view.RevisionsFilter.Markup, view.RevisionsFilter.View, view.ShowRevisionsAndComments = saved
            except Exception:  # noqa: BLE001 - the window may be gone
                pass

        if not hasattr(_local, "restores"):
            _local.restores = []
        _local.restores.append(put_back)
    except Exception:  # noqa: BLE001 - a stand-in document in a test has no window
        pass
    return doc


def _guarded(job: Callable[[Any], str]) -> str:
    """Run one job against Word on its own thread, with a time limit; every failure comes back as text."""
    box: dict[str, Any] = {}

    def work() -> None:
        try:
            import pythoncom

            pythoncom.CoInitialize()
        except Exception:  # noqa: BLE001 - a stand-in Word in tests needs no COM
            pass
        try:
            app = _word()
            if app is None:
                raise NoWord()
            box["out"] = job(app)
        except NoWord:
            box["out"] = Failed(_no_word())
        except Refused as e:
            box["out"] = Failed(str(e))
        except Exception as e:  # noqa: BLE001
            box["out"] = Failed(f"Word could not do this: {type(e).__name__}: {str(e)[:200]}")
        finally:
            for put_back in getattr(_local, "restores", []):
                put_back()
            _local.restores = []

    t = threading.Thread(target=work, daemon=True, name="word-com")
    t.start()
    t.join(TIMEOUT)
    if t.is_alive():
        return Failed(f"Word did not answer within {int(TIMEOUT)} seconds. A dialog is probably open in Word (Save As, a macro or protected-view warning). "
                      "Ask the researcher to close it, then try again. Nothing is known to have changed.")
    out = box.get("out", "")
    return out if isinstance(out, str) else str(out)


# ---- finding things in a document ------------------------------------------------------------------------------------------------------

def _find(app: Any, name: str) -> Any:
    """The open document whose name or full path contains the text; the active document when no name is given. It is shown with all markup while the job runs (_show_all_markup)."""
    return _show_all_markup(_find_doc(app, name))


def _find_doc(app: Any, name: str) -> Any:
    docs = list(app.Documents)
    if not name.strip():
        try:
            return app.ActiveDocument
        except Exception:
            if docs:
                return docs[0]
            raise Refused("Word is open with no document.")
    words = name.strip().lower()
    exact = [d for d in docs if words in (str(d.Name).lower(), str(d.FullName).lower())]
    near = exact or [d for d in docs if words in str(d.Name).lower() or words in str(d.FullName).lower()]
    if len(near) > 1:
        raise Refused(f"More than one open document matches “{name}”: " + ", ".join(str(d.Name) for d in near) + ". Give more of the name.")
    if not near:
        raise Refused(f"No open Word document matches “{name}”. Use word_list to see the open documents.")
    return near[0]


def _deleted_spans(para: Any) -> list[tuple[int, int]]:
    """The tracked deletions inside one paragraph, as offsets from the paragraph's start."""
    base = para.Range.Start
    out = []
    try:
        for r in para.Range.Revisions:
            if int(r.Type) == WD_DELETE:
                out.append((int(r.Range.Start) - base, int(r.Range.End) - base))
    except Exception:  # noqa: BLE001 - a paragraph without revisions
        pass
    return out


def _para_text(para: Any) -> tuple[str, str, list[int]]:
    """(raw text without its paragraph mark, the text as it reads now, the raw position of each character of it)."""
    raw = str(para.Range.Text or "")
    if raw.endswith(("\r", "\x07")):
        raw = raw[:-1]
    final, keep = final_text(raw, _deleted_spans(para))
    return raw, final, keep


def _paragraph_count(doc: Any) -> int:
    return int(doc.Paragraphs.Count)


def _paragraph_of(doc: Any, position: int) -> int:
    """The number (from 1) of the paragraph that holds a character position."""
    n = _paragraph_count(doc)
    if position <= 0 or n <= 1:
        return 1
    idx = max(1, min(int(doc.Range(0, position).Paragraphs.Count), n))
    if int(doc.Paragraphs.Item(idx).Range.End) <= position and idx < n:
        idx += 1
    return idx


def _counts(doc: Any) -> dict[str, int]:
    out = {"revisions": 0, "comments": 0, "pictures": 0}
    for key, attr in (("revisions", "Revisions"), ("comments", "Comments"), ("pictures", "InlineShapes")):
        try:
            out[key] = int(getattr(doc, attr).Count)
        except Exception:  # noqa: BLE001
            pass
    return out


def _delta(before: dict[str, int], after: dict[str, int]) -> str:
    return "revisions {}→{}, comments {}→{}, pictures {}→{}".format(before["revisions"], after["revisions"], before["comments"], after["comments"], before["pictures"], after["pictures"])


def _locate_in(doc: Any, old: str, paragraph: int) -> tuple[int, int, int]:
    """(raw start, raw end, paragraph number) of `old`, found exactly once as the document reads now; a Refused with the reason otherwise."""
    if not old:
        raise Refused("Give the exact text to change (old). Read the document first with word_read.")
    n = _paragraph_count(doc)
    rng = [paragraph] if paragraph else list(range(1, n + 1))
    if paragraph and not 1 <= paragraph <= n:
        raise Refused(f"The document has {n} paragraphs; there is no paragraph {paragraph}.")
    hits: list[tuple[int, int, int]] = []
    for i in rng:
        para = doc.Paragraphs.Item(i)
        _, final, keep = _para_text(para)
        for at in locate(final, old):
            start = int(para.Range.Start) + keep[at]
            end = int(para.Range.Start) + keep[at + len(old) - 1] + 1
            hits.append((start, end, i))
    if not hits:
        raise Refused(f"The text “{_short(old, 60)}” is not in {'paragraph ' + str(paragraph) if paragraph else 'the document'} as it reads now. Read it again with word_read; "
                      "it may have been changed, or the wording differs. Nothing was changed.")
    if len(hits) > 1:
        where = ", ".join(str(h[2]) for h in hits[:8])
        raise Refused(f"The text “{_short(old, 60)}” appears {len(hits)} times (paragraphs {where}). Give the paragraph number, or more of the surrounding words. Nothing was changed.")
    return hits[0]


_CREATED: set[str] = set()  # names of the documents word_create made and that have no file yet: the writing in them is the agent's own


def is_own_new_document(name: str) -> bool:
    """True when `name` is a document this program made and that has not been saved (the writing in it is the agent's own, so an untracked change needs no question)."""
    n = (name or "").strip()
    return bool(n) and any(n == c or n in c or c in n for c in _CREATED)


def _want_track(doc: Any, track: bool | None) -> bool:
    """Whether a change is made as a tracked revision. Asked for either way, it is as asked. When it is not said, it is tracked, because the document is the researcher's and they
    review what changes; the one exception is a document this program just created for them and that has no file yet: writing a draft from nothing is not a revision of anything, and
    marking every paragraph of it as an insertion only buries the text (seen when an agent wrote a whole article)."""
    if track is not None:
        return bool(track)
    try:
        return not (str(doc.Name) in _CREATED and not str(doc.Path or ""))
    except Exception:  # noqa: BLE001
        return True


class _Tracking:
    """Revision tracking on for the length of a block, and the document's own setting put back after."""

    def __init__(self, doc: Any, on: bool) -> None:
        self.doc, self.on = doc, on
        self.prev = None

    def __enter__(self) -> "_Tracking":
        try:
            self.prev = bool(self.doc.TrackRevisions)
            self.doc.TrackRevisions = self.on
        except Exception:  # noqa: BLE001
            self.prev = None
        return self

    def __exit__(self, *exc: Any) -> None:
        if self.prev is not None:
            try:
                self.doc.TrackRevisions = self.prev
            except Exception:  # noqa: BLE001
                pass


def _readback(doc: Any, number: int) -> str:
    n = _paragraph_count(doc)
    number = max(1, min(number, n))
    _, final, _ = _para_text(doc.Paragraphs.Item(number))
    return f"Paragraph {number} now reads: {_short(final, 400)}"


# ---- the tools ----------------------------------------------------------------------------------------------------------------------

def list_documents() -> str:
    def job(app: Any) -> str:
        docs = list(app.Documents)
        if not docs:
            return "Word is open with no document."
        try:
            active = str(app.ActiveDocument.FullName)
        except Exception:  # noqa: BLE001
            active = ""
        lines = []
        for d in docs:
            c = _counts(d)
            saved = "has a file" if d.Path else "new, no file yet"
            state = "unsaved changes" if not getattr(d, "Saved", True) else "no unsaved changes"
            try:
                tracking = "tracking on" if d.TrackRevisions else "tracking off"
            except Exception:  # noqa: BLE001
                tracking = ""
            lines.append(f"- {d.Name} ({saved}; {state}; {tracking}; {_paragraph_count(d)} paragraphs, {c['comments']} comments, {c['revisions']} revisions, {c['pictures']} pictures)"
                         + (" [active]" if str(d.FullName) == active else "") + f": {d.FullName}")
        return "Open Word documents:\n" + "\n".join(lines)

    return _guarded(job)


def read_document(name: str = "", max_chars: int = MAX_READ, first: int = 1, last: int = 0) -> str:
    """The document as numbered paragraphs (as it reads now: tracked deletions are left out), then its comments and revisions. Paragraphs marked with a highlighter, a text colour, an underline or a
    strikethrough carry a ⚑. The text, the marks and the counts come from the document's XML in one call to Word; asking Word paragraph by paragraph (the fallback) costs seconds per paragraph."""

    def job(app: Any) -> str:
        doc = _find_doc(app, name)
        limit = max(500, min(int(max_chars or MAX_READ), MAX_READ))
        parsed = None
        try:
            parsed = _doc_xml(doc, MARK_KINDS)
            n = _paragraph_count(doc)
            if len(parsed["paras"]) != n or n > MAX_FLAG_PARAGRAPHS * 50:
                parsed = None  # the XML and Word do not number the paragraphs alike (an unusual structure): ask Word, slower but right
        except Exception:  # noqa: BLE001 - no XML from this Word (or a stand-in): the old way
            parsed = None
        lines, used, cut, flagged = [], 0, None, 0
        if parsed is not None:
            a = max(1, int(first or 1))
            b = min(n, int(last) if last else n)
            for i in range(a, b + 1):
                text, marks = parsed["paras"][i - 1]
                flagged += bool(marks)
                line = f"[{i}] {'⚑ ' if marks else ''}{text}"
                if used + len(line) > limit:
                    cut = i
                    break
                lines.append(line)
                used += len(line) + 1
            c = {"comments": int(doc.Comments.Count), "revisions": parsed["revisions"], "pictures": parsed["pictures"]}
        else:
            doc = _show_all_markup(doc)
            n = _paragraph_count(doc)
            a = max(1, int(first or 1))
            b = min(n, int(last) if last else n)
            marked = _flagged_paragraphs(doc, n)
            for i in range(a, b + 1):
                _, final, _ = _para_text(doc.Paragraphs.Item(i))
                mark = i in marked
                flagged += mark
                line = f"[{i}] {'⚑ ' if mark else ''}{final}"
                if used + len(line) > limit:
                    cut = i
                    break
                lines.append(line)
                used += len(line) + 1
            c = _counts(doc)
        head = f"Document: {doc.Name} ({n} paragraphs; {c['comments']} comments, {c['revisions']} revisions, {c['pictures']} pictures; tracking {'on' if doc.TrackRevisions else 'off'})"
        out = [head, "", *lines]
        if flagged:
            out.append(f"⚑ marks {flagged} paragraph(s) with a highlighter, coloured text, an underline or a strikethrough: word_marked says which passages and in which colour.")
        if cut:
            out.append(f"[Cut at paragraph {cut} of {n}: read on with first={cut}.]")
        if c["comments"] or c["revisions"]:
            doc = _show_all_markup(doc)
        if c["comments"]:
            threads = _threads(doc)
            out += ["", "Comments (numbered by thread: replies sit under their comment and do not change the numbers):"]
            for k, (cm, replies) in enumerate(threads, 1):
                if k > 40:
                    out.append(f"… {len(threads) - 40} more")
                    break
                where = _paragraph_of(doc, int(cm.Scope.Start))
                out.append(f"- #{k} (paragraph {where}) {cm.Author}: “{_short(cm.Range.Text, 160)}” on “{_short(cm.Scope.Text, 60)}”" + (" [resolved]" if getattr(cm, "Done", False) else ""))
                for rp in replies:
                    out.append(f"    ↳ reply by {rp.Author}: “{_short(rp.Range.Text, 160)}”")
        if c["revisions"]:
            out += ["", "Tracked revisions:"]
            for k, r in enumerate(doc.Revisions, 1):
                if k > 40:
                    out.append(f"… {c['revisions'] - 40} more")
                    break
                kind = {1: "inserted", 2: "deleted"}.get(int(r.Type), f"type {int(r.Type)}")
                out.append(f"- #{k} (paragraph {_paragraph_of(doc, int(r.Range.Start))}) {r.Author} {kind}: “{_short(r.Range.Text, 100)}”")
        return "\n".join(out)

    return _guarded(job)


MARK_KINDS = ("highlight", "color", "underline", "strike", "shade")
OPTIONAL_KINDS = ("bold", "italic")
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MAX_FLAG_PARAGRAPHS = 800


def _split_words(val: str) -> str:
    import re

    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", val or "").lower()


def _run_labels(rpr: Any, kinds: tuple[str, ...]) -> set[str]:
    """The marks one run carries, read from its run properties in the document's XML (w:highlight, w:color, w:u, w:strike, w:shd): the name of each, such as “yellow highlight”."""
    from biomni_ui.tools import office_colors as oc

    out: set[str] = set()
    if rpr is None:
        return out
    for el in rpr:
        tag = el.tag.replace(_W, "")
        val = str(el.attrib.get(_W + "val") or "")
        if tag == "highlight" and "highlight" in kinds and val and val != "none":
            out.add(_split_words(val) + " highlight")
        elif tag == "color" and "color" in kinds and val and val.lower() not in ("auto", "000000"):
            try:
                r, g, b = int(val[0:2], 16), int(val[2:4], 16), int(val[4:6], 16)
                out.add(f"{oc.color_word(r, g, b)} #{val.upper()} text")
            except ValueError:
                out.add(f"colour {val} text")
        elif tag == "u" and "underline" in kinds and val not in ("", "none"):
            out.add("underlined")
        elif tag in ("strike", "dstrike") and "strike" in kinds and val.lower() not in ("0", "false", "off"):
            out.add("struck through")
        elif tag == "shd" and "shade" in kinds:
            fill = str(el.attrib.get(_W + "fill") or "")
            if fill and fill.lower() not in ("auto", "ffffff"):
                try:
                    out.add(f"{oc.color_word(int(fill[0:2], 16), int(fill[2:4], 16), int(fill[4:6], 16))} #{fill.upper()} shading")
                except ValueError:
                    out.add(f"shading {fill}")
        elif tag == "b" and "bold" in kinds and val.lower() not in ("0", "false", "off"):
            out.add("bold")
        elif tag == "i" and "italic" in kinds and val.lower() not in ("0", "false", "off"):
            out.add("italic")
    return out


def _walk_paragraphs(el: Any) -> Any:
    """The paragraphs of the document body in the order Word numbers them: those of table cells included, and one more for the end of each table row (Word counts that mark as a paragraph)."""
    for ch in el:
        if ch.tag == _W + "p":
            yield ch
        elif ch.tag == _W + "tr":
            yield from _walk_paragraphs(ch)
            yield None
        elif ch.tag in (_W + "tbl", _W + "tc", _W + "sdt", _W + "sdtContent", _W + "customXml"):
            yield from _walk_paragraphs(ch)


def _xml_parse(xml: str, kinds: tuple[str, ...]) -> dict[str, Any]:
    """Everything word_read and word_marked need from the document's own XML (Range.WordOpenXML), in one pass: for each paragraph, in Word's numbering, its text (as it reads now: tracked
    deletions are in w:delText, so they are not in it) and its marked passages (consecutive runs with the same mark are one passage); and the number of tracked changes and of pictures."""
    import xml.etree.ElementTree as ET

    root = ET.fromstring(xml)
    body = next((e for e in root.iter() if e.tag == _W + "body"), None)
    paras: list[tuple[str, list[tuple[str, str]]]] = []
    if body is not None:
        for p in _walk_paragraphs(body):
            if p is None:
                paras.append(("", []))
                continue
            open_: dict[str, list[str]] = {}
            found: list[tuple[str, str]] = []
            whole: list[str] = []
            for r in p.iter(_W + "r"):
                text = "".join((x.text or "") if x.tag == _W + "t" else "\t" if x.tag == _W + "tab" else " " for x in r if x.tag in (_W + "t", _W + "tab", _W + "br", _W + "noBreakHyphen"))
                if not text:
                    continue
                whole.append(text)
                labels = _run_labels(r.find(_W + "rPr"), kinds)
                for lab in list(open_):
                    if lab not in labels:
                        found.append((lab, "".join(open_.pop(lab)).strip()))
                for lab in labels:
                    open_.setdefault(lab, []).append(text)
            for lab, parts in open_.items():
                found.append((lab, "".join(parts).strip()))
            paras.append(("".join(whole), [f for f in found if f[1]]))
    revisions = sum(1 for e in root.iter() if e.tag in (_W + "ins", _W + "del", _W + "moveFrom", _W + "moveTo"))
    pictures = sum(1 for e in root.iter() if e.tag in (_W + "drawing", _W + "pict"))
    return {"paras": paras, "revisions": revisions, "pictures": pictures}


def _doc_xml(doc: Any, kinds: tuple[str, ...]) -> dict[str, Any]:
    xml = doc.Content.WordOpenXML
    if not isinstance(xml, str):
        raise TypeError("no XML")
    return _xml_parse(xml, kinds)


def _mark_table(xml: str, kinds: tuple[str, ...]) -> list[list[tuple[str, str]]]:
    return [marks for _, marks in _xml_parse(xml, kinds)["paras"]]


def marked_passages(name: str = "", kinds: str = "highlight,color,underline,strike,shade", first: int = 1, last: int = 0) -> str:
    """The passages a person marked with a highlighter, a text colour, an underline, a strikethrough or a shading, grouped by mark with their paragraph numbers. The text of a document does not
    say which sentences were coloured. Word's own description of the formatting of the whole document is asked for in ONE call (Range.WordOpenXML, about half a second) and read here: asking a
    paragraph and a word at a time takes minutes in a long document, because every call to Word costs time."""
    chosen = tuple(k.strip() for k in str(kinds or "").lower().replace(" ", "").split(",") if k.strip() in (*MARK_KINDS, *OPTIONAL_KINDS)) or MARK_KINDS

    def job(app: Any) -> str:
        doc = _find_doc(app, name)
        n = _paragraph_count(doc)
        a, b = max(1, int(first or 1)), min(n, int(last) if last else n)
        table = [marks for _, marks in _doc_xml(doc, chosen)["paras"]]
        groups: dict[str, list[tuple[int, str]]] = {}
        for i in range(a, min(b, len(table)) + 1):
            for lab, text in table[i - 1]:
                groups.setdefault(lab, []).append((i, text))
        head = f"Marked passages in {doc.Name} (paragraphs {a}-{b}; looked for: {', '.join(chosen)})"
        if not groups:
            return head + ": none. No highlighter, coloured text, underline, strikethrough or shading was found."
        lines = [head + ":"]
        shown = 0
        for lab in sorted(groups, key=lambda k: -len(groups[k])):
            lines.append(f"{lab} ({len(groups[lab])}):")
            for para, text in groups[lab]:
                if shown >= 80:
                    break
                lines.append(f"  - paragraph {para}: “{_short(text, 200)}”")
                shown += 1
        if shown >= 80:
            lines.append("… more marked passages than are listed here: ask for a range of paragraphs (first, last).")
        if len(table) != n:
            lines.append("(Paragraph numbers may be off by a few where there are tables or text boxes: the quoted text finds the place.)")
        return "\n".join(lines)

    return _guarded(job)


def _flagged_paragraphs(doc: Any, n: int) -> set[int]:
    """The numbers of the paragraphs that carry a mark (one call to Word for all of them); empty when the document is large or Word will not say."""
    if n > MAX_FLAG_PARAGRAPHS:
        return set()
    try:
        return {i for i, (_, marks) in enumerate(_doc_xml(doc, MARK_KINDS)["paras"], 1) if marks}
    except Exception:  # noqa: BLE001
        return set()


def selection(name: str = "") -> str:
    """What the researcher has selected in the document (or where the cursor is), with the paragraph around it."""

    def job(app: Any) -> str:
        doc = _find(app, name)
        sel = doc.ActiveWindow.Selection
        start, end = int(sel.Start), int(sel.End)
        number = _paragraph_of(doc, start)
        _, final, _ = _para_text(doc.Paragraphs.Item(number))
        if start == end:
            return f"No text is selected in {doc.Name}. The cursor is in paragraph {number}: {_short(final, 400)}"
        chosen = str(sel.Text or "")
        return f"Selected in {doc.Name} (paragraph {number}): “{_short(chosen, 1000)}”\nThe paragraph reads: {_short(final, 600)}"

    return _guarded(job)


def edit_text(name: str, old: str, new: str, paragraph: int = 0, track: bool | None = None) -> str:
    """Change `old` to `new` in place. Only the words that differ are replaced, so a tracked edit shows exactly what changed."""

    def job(app: Any) -> str:
        if old == new:
            raise Refused("Nothing to change: old and new are the same.")
        if len(new) > MAX_INSERT:
            raise Refused(f"The new text is too long ({len(new)} characters; at most {MAX_INSERT} per step).")
        doc = _find(app, name)
        tr = _want_track(doc, track)
        start, end, number = _locate_in(doc, old, int(paragraph or 0))
        before = _counts(doc)
        p, s, middle = trim_edit(old, new)
        a, b = start + p, end - s
        with _Tracking(doc, tr):
            rng = doc.Range(a, b)
            if a == b:
                rng.InsertAfter(middle)
            elif middle:
                rng.Text = middle
            else:
                rng.Delete()
        after = _counts(doc)
        how = "as a tracked change" if tr else "directly (not tracked)"
        return f"Changed “{_short(old, 60)}” to “{_short(new, 60)}” in {doc.Name} {how}. {_readback(doc, number)} ({_delta(before, after)}). Not saved yet."

    return _guarded(job)


def insert_text(name: str, text: str, where: str = "end", paragraph: int = 0, after: str = "", track: bool | None = None) -> str:
    """Add text: at the end of the document (default), at the end of a paragraph, as a new paragraph after one, or right after a piece of text."""
    if not text:
        return "Nothing to add: the text is empty."
    if len(text) > MAX_INSERT:
        return f"The text is too long ({len(text)} characters; at most {MAX_INSERT} per step). Split it into several steps."

    def job(app: Any) -> str:
        doc = _find(app, name)
        tr = _want_track(doc, track)
        n = _paragraph_count(doc)
        before = _counts(doc)
        mode = (where or "end").strip().lower()
        with _Tracking(doc, tr):
            if mode == "end":
                doc.Content.InsertAfter(text)
                number = _paragraph_count(doc)
            elif mode in ("paragraph_end", "after_paragraph"):
                if not 1 <= int(paragraph or 0) <= n:
                    raise Refused(f"Give a paragraph number from 1 to {n}.")
                para = doc.Paragraphs.Item(int(paragraph))
                if mode == "paragraph_end":
                    pos = int(para.Range.End) - 1
                    doc.Range(pos, pos).InsertAfter(text)
                    number = int(paragraph)
                else:
                    pos = int(para.Range.End)
                    doc.Range(pos - 1, pos - 1).InsertAfter("\r" + text)
                    number = int(paragraph) + 1
            elif mode == "after_text":
                _, end, number = _locate_in(doc, after, int(paragraph or 0))
                doc.Range(end, end).InsertAfter(text)
            else:
                raise Refused("where must be end, paragraph_end, after_paragraph or after_text.")
        return f"Added {len(text)} characters ({mode.replace('_', ' ')}) in {doc.Name}{' as a tracked change' if tr else ''}. {_readback(doc, number)} ({_delta(before, _counts(doc))}). Not saved yet."

    return _guarded(job)


def add_comment(name: str, text: str, on: str, paragraph: int = 0) -> str:
    """A comment in the margin, anchored on a piece of text (found exactly once)."""
    if not text.strip():
        return "Nothing to say: the comment is empty."

    def job(app: Any) -> str:
        doc = _find(app, name)
        start, end, number = _locate_in(doc, on, int(paragraph or 0))
        before = _counts(doc)
        doc.Comments.Add(doc.Range(start, end), text)
        return f"Added a comment on “{_short(on, 60)}” (paragraph {number}) in {doc.Name}: “{_short(text, 160)}” ({_delta(before, _counts(doc))}). Not saved yet."

    return _guarded(job)


def _threads(doc: Any) -> list[tuple[Any, list[Any]]]:
    """The comments of the document as threads: each comment of a person with the replies under it. Word lists a reply right after its comment in `Comments`, so counting that
    flat list made every reply push the numbers of the comments after it one up (an agent answering #1, #2, #3 in turn answered its own replies). The numbers here are the
    numbers of the threads and do not move when a reply is added."""
    threads: list[tuple[Any, list[Any]]] = []
    by_index: dict[int, list[Any]] = {}
    for i, cm in enumerate(doc.Comments, 1):
        try:
            parent = getattr(cm, "Ancestor", None)
        except Exception:  # noqa: BLE001 - not every Word has it
            parent = None
        if parent is None:
            threads.append((cm, []))
            by_index[i] = threads[-1][1]
        else:
            try:
                where = int(parent.Index)
            except Exception:  # noqa: BLE001
                where = 0
            (by_index.get(where) or (threads[-1][1] if threads else [])).append(cm)
    return threads


def review_marks(name: str, action: str, number: int = 0, text: str = "", author: str = "") -> str:
    """Deal with the marks a person left in the document, as a reviewer does. `number` is the # that word_read shows.
    - reply: answer comment #number with `text` (the reply sits under the comment);
    - resolve: mark comment #number as done;
    - accept / reject: accept or reject tracked revision #number; with number 0, every revision of `author` (every revision when no author is given), from the last to the first so the numbers hold."""
    action = (action or "").strip().lower()
    if action not in ("reply", "resolve", "accept", "reject"):
        return "The action is reply, resolve, accept or reject."
    if action == "reply" and not text.strip():
        return "Nothing to say: the reply is empty."

    def job(app: Any) -> str:
        doc = _find(app, name)
        if action in ("reply", "resolve"):
            threads = _threads(doc)
            total = len(threads)
            if not 1 <= int(number or 0) <= total:
                return f"There is no comment #{number} in {doc.Name} (it has {total}). Read it first: word_read lists them with their numbers."
            cm = threads[int(number) - 1][0]  # numbered by thread, so an earlier reply never moves the numbers
            if action == "reply":
                cm.Replies.Add(cm.Scope, text)
                return f"Replied to comment #{number} by {cm.Author} in {doc.Name}: “{_short(text, 160)}”. Not saved yet."
            cm.Done = True
            return f"Marked comment #{number} by {cm.Author} in {doc.Name} as resolved. Not saved yet."
        total = int(doc.Revisions.Count)
        if number:
            if not 1 <= int(number) <= total:
                return f"There is no revision #{number} in {doc.Name} (it has {total}). Read it first: word_read lists them with their numbers."
            picks = [int(number)]
        else:
            picks = [k for k in range(total, 0, -1) if not author or str(doc.Revisions.Item(k).Author).lower() == author.strip().lower()]
            if not picks:
                return f"No tracked revision {'by ' + author if author else ''} in {doc.Name}."
        kept = 0
        for k in sorted(picks, reverse=True):
            rev = doc.Revisions.Item(k)
            rev.Accept() if action == "accept" else rev.Reject()
            kept += 1
        return f"{'Accepted' if action == 'accept' else 'Rejected'} {kept} tracked revision(s) in {doc.Name}. Not saved yet."

    return _guarded(job)


MAX_BATCH = 30


def edit_many(name: str, edits: list[dict[str, Any]], track: bool | None = None) -> str:
    """Several in-place edits in one step: [{old, new, paragraph?}]. Each is done as word_edit does it, in order, so a later edit sees the text of an earlier one; one that cannot be done
    (text not found, found twice) is reported and the others still go on. A review round of five comments is five edits: one call, not five."""
    rows = [e for e in (edits or []) if isinstance(e, dict)][:MAX_BATCH]
    if not rows:
        return "Nothing to edit: give edits, a list of {old, new, paragraph?}."
    lines, done = [], 0
    for i, e in enumerate(rows, 1):
        out = edit_text(name, str(e.get("old") or ""), str(e.get("new") or ""), int(e.get("paragraph") or 0), track)
        ok = out.startswith("Changed")
        done += ok
        lines.append(f"{i}. {out if not ok else out.split(' (revisions')[0]}")
    return f"{done} of {len(rows)} edits done.\n" + "\n".join(lines)


def reply_many(name: str, replies: list[dict[str, Any]]) -> str:
    """Answer several comments in one step: [{number, text}] (the # that word_read shows; threads are numbered, so one reply does not move the others)."""
    rows = [r for r in (replies or []) if isinstance(r, dict)][:MAX_BATCH]
    if not rows:
        return "Nothing to reply: give replies, a list of {number, text}."
    lines, done = [], 0
    for r in rows:
        out = review_marks(name, "reply", int(r.get("number") or 0), str(r.get("text") or ""))
        done += out.startswith("Replied")
        lines.append(f"#{r.get('number')}: {out}")
    return f"{done} of {len(rows)} replies done.\n" + "\n".join(lines)


def _picture_path(path: str) -> str:
    p = Path(path).expanduser()
    if p.suffix.lower() not in IMAGES:
        raise Refused("That is not a picture file (png, jpg, gif, bmp, tif, emf, wmf or svg).")
    if not p.is_file():
        raise Refused(f"There is no file at {path}.")
    return str(p.resolve())


def _text_width_pt(doc: Any) -> float:
    try:
        ps = doc.PageSetup
        return float(ps.PageWidth) - float(ps.LeftMargin) - float(ps.RightMargin)
    except Exception:  # noqa: BLE001
        return 451.0  # A4 with 3 cm margins


def _size_picture(doc: Any, shape: Any, width_cm: float) -> None:
    """The width asked for, or (not asked) 90% of the text width, with the proportions kept and the picture's paragraph centred. A figure that arrived a few centimetres wide is
    unreadable, and a figure with several panels is read at full width."""
    try:
        width = float(width_cm) * 28.3465 if float(width_cm or 0) > 0 else _text_width_pt(doc) * 0.9
        width = min(width, _text_width_pt(doc))
        shape.LockAspectRatio = True
        ratio = float(shape.Height) / max(float(shape.Width), 1.0)
        shape.Width = width
        shape.Height = width * ratio
        shape.Range.ParagraphFormat.Alignment = 1
    except Exception:  # noqa: BLE001 - a picture that cannot be resized stays as it was put in
        pass


def picture(name: str, path: str, paragraph: int = 0, replace: int = 0, track: bool | None = None, width_cm: float = 0) -> str:
    """Insert a picture at the end of a paragraph (or the end of the document), or replace picture number `replace`."""

    def job(app: Any) -> str:
        file = _picture_path(path)
        doc = _find(app, name)
        tr = _want_track(doc, track)
        before = _counts(doc)
        with _Tracking(doc, tr):
            if replace:
                shapes = doc.InlineShapes
                if not 1 <= int(replace) <= int(shapes.Count):
                    raise Refused(f"The document has {int(shapes.Count)} pictures; there is no picture {replace}.")
                old = shapes.Item(int(replace))
                pos = int(old.Range.Start)
                old.Delete()
                shape = doc.InlineShapes.AddPicture(file, False, True, doc.Range(pos, pos))
                _size_picture(doc, shape, width_cm)
                note = f"Replaced picture {replace}"
                where = _paragraph_of(doc, pos)
            else:
                n = _paragraph_count(doc)
                if paragraph and not 1 <= int(paragraph) <= n:
                    raise Refused(f"Give a paragraph number from 1 to {n}.")
                pos = int(doc.Paragraphs.Item(int(paragraph)).Range.End) - 1 if paragraph else int(doc.Content.End) - 1
                shape = doc.InlineShapes.AddPicture(file, False, True, doc.Range(pos, pos))
                _size_picture(doc, shape, width_cm)
                note = "Inserted a picture"
                where = int(paragraph) if paragraph else n
            size = f"{int(shape.Width)}×{int(shape.Height)} pt"
        after = _counts(doc)
        tracked = " Pictures are not always shown as tracked changes; a deleted picture can stay in the document until the revision is accepted." if tr and replace else ""
        return f"{note} in {doc.Name} (paragraph {where}, {size}; {_delta(before, after)}). Not saved yet.{tracked}"

    return _guarded(job)


STYLES = {"normal": -1, "title": -63, "subtitle": -75, "heading 1": -2, "heading 2": -3, "heading 3": -4, "quote": -181, "caption": -35, "list bullet": -49, "list number": -50}
ALIGN = {"left": 0, "center": 1, "centre": 1, "right": 2, "justify": 3}


def _format_one(doc: Any, spec: dict[str, Any]) -> str:
    n = _paragraph_count(doc)
    first, last = int(spec.get("first") or 0), int(spec.get("last") or spec.get("first") or 0)
    if not (1 <= first <= last <= n):
        raise Refused(f"Give paragraph numbers from 1 to {n} (first, and last if more than one).")
    style, align, color = str(spec.get("style") or ""), str(spec.get("align") or ""), str(spec.get("color") or "")
    st = None
    if style:
        st = STYLES.get(style.strip().lower())
        if st is None:
            raise Refused("The style is one of: " + ", ".join(STYLES) + ".")
    al = None
    if align:
        al = ALIGN.get(align.strip().lower())
        if al is None:
            raise Refused("The alignment is left, center, right or justify.")
    rgb = None
    if color:
        c = color.strip().lstrip("#")
        if len(c) != 6 or any(ch not in "0123456789abcdefABCDEF" for ch in c):
            raise Refused("The colour is six hex digits, for example 1F4E79.")
        rgb = int(c[0:2], 16) + int(c[2:4], 16) * 256 + int(c[4:6], 16) * 65536
    bold, italic = spec.get("bold"), spec.get("italic")
    size = float(spec.get("size") or 0)
    space_after = spec.get("space_after")
    for k in range(first, last + 1):
        para = doc.Paragraphs.Item(k)
        if st is not None:
            para.Style = st
        rng = doc.Range(int(para.Range.Start), max(int(para.Range.Start), int(para.Range.End) - 1))
        if bold is not None:
            rng.Font.Bold = 1 if bold else 0
        if italic is not None:
            rng.Font.Italic = 1 if italic else 0
        if size > 0:
            rng.Font.Size = size
        if rgb is not None:
            rng.Font.Color = rgb
        if al is not None:
            para.Alignment = al
        if space_after is not None and float(space_after) >= 0:
            para.SpaceAfter = float(space_after)
    return f"{first}-{last}" if last > first else str(first)


def format_paragraphs(name: str, first: int = 0, last: int = 0, style: str = "", bold: bool | None = None, italic: bool | None = None, size: float = 0, align: str = "",
                      color: str = "", space_after: float = -1, track: bool | None = None, ops: list[dict[str, Any]] | None = None) -> str:
    """Style and format paragraphs: a style (title, subtitle, heading 1-3, quote, caption, list bullet, list number, normal), bold, italic, a size in points, an alignment, a colour
    (RRGGBB) and the space after. Without it every paragraph a program writes is the same plain body text. `ops` is a list of such settings (each with `first`, and `last` if more than one
    paragraph), all done in one step: a title, the headings and the captions of a whole piece go in one call."""
    specs: list[dict[str, Any]] = [dict(o) for o in (ops or []) if isinstance(o, dict)]
    if first:
        specs.insert(0, {"first": first, "last": last, "style": style, "bold": bold, "italic": italic, "size": size, "align": align, "color": color, "space_after": space_after if space_after >= 0 else None})
    if not specs:
        return "Nothing to format: give first (and the settings) or ops."

    def job(app: Any) -> str:
        doc = _find(app, name)
        with _Tracking(doc, _want_track(doc, track)):
            done = [_format_one(doc, sp) for sp in specs]
        n = _paragraph_count(doc)
        return f"Formatted paragraphs {', '.join(done[:12])}{' …' if len(done) > 12 else ''} of {doc.Name} ({n} paragraphs). Not saved yet."

    return _guarded(job)


def create_document(text: str = "") -> str:
    """A new empty document in the running Word (never saved by this step). An empty, unsaved document that is already open (the blank one Word opens with, or one made a moment ago) is
    used instead of opening a second: a task that started Word and then created a document ended with two."""

    def job(app: Any) -> str:
        doc = None
        reused = False
        for d in list(app.Documents):
            try:
                if not str(d.Path or "") and bool(d.Saved) and len(str(d.Content.Text or "").strip()) == 0 and int(d.Comments.Count) == 0 and int(d.InlineShapes.Count) == 0:
                    doc, reused = d, True
                    break
            except Exception:  # noqa: BLE001
                continue
        if doc is None:
            doc = app.Documents.Add()
        _CREATED.add(str(doc.Name))
        if text:
            doc.Content.InsertAfter(text[:MAX_INSERT])
        try:
            doc.Activate()
        except Exception:  # noqa: BLE001
            pass
        how = "Used the empty document that was already open" if reused else "Created a new document"
        return f"{how}: {doc.Name} (no file yet; {_paragraph_count(doc)} paragraphs). It is not saved: save_document with a new path saves it."

    return _guarded(job)


BLOCK_STYLES = {"title": -63, "subtitle": -75, "heading": -3, "heading1": -2, "heading2": -3, "heading3": -4, "paragraph": -1, "bullet": -49, "number": -50, "quote": -181, "caption": -35, "note": -1}


def _plan_blocks(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = [b for b in (blocks or []) if isinstance(b, dict)][:200]
    if not rows:
        raise Refused("Give blocks: a list of {type, text} (type: title, subtitle, heading, paragraph, bullet, number, quote, caption, picture with path).")
    out = []
    for i, b in enumerate(rows, 1):
        kind = str(b.get("type") or "paragraph").strip().lower()
        if kind not in BLOCK_STYLES and kind != "picture":
            raise Refused(f"Block {i}: type “{kind}” is not one of: " + ", ".join([*BLOCK_STYLES, "picture"]) + ".")
        if kind == "picture":
            out.append({"kind": kind, "path": _picture_path(str(b.get("path") or "")), "width_cm": float(b.get("width_cm") or 0), "text": ""})
        else:
            text = str(b.get("text") or "").replace("\r", " ").replace("\n", " ").strip()
            out.append({"kind": kind, "text": text, "bold": b.get("bold"), "align": str(b.get("align") or ""), "size": float(b.get("size") or 0), "color": str(b.get("color") or "")})
    return out


def compose_document(blocks: list[dict[str, Any]]) -> str:
    """A whole piece in one step, in a new unsaved document (an empty one already open is used): the blocks in order, each a title, subtitle, heading, paragraph, bullet, quote, caption or picture, with its
    style set and the pictures fitted and centred. What took a create, an insert, a format call for every kind of paragraph and a picture call for every picture is one call; nothing is tracked
    (it is a new draft), and the reply says what the document holds so it need not be read back."""
    try:
        plan = _plan_blocks(blocks)
    except Refused as e:  # a bad block is said before Word is touched
        return str(e)

    def job(app: Any) -> str:
        doc = None
        for d in list(app.Documents):
            try:
                if not str(d.Path or "") and bool(d.Saved) and len(str(d.Content.Text or "").strip()) == 0 and int(d.Comments.Count) == 0 and int(d.InlineShapes.Count) == 0:
                    doc = d
                    break
            except Exception:  # noqa: BLE001
                continue
        if doc is None:
            doc = app.Documents.Add()
        _CREATED.add(str(doc.Name))
        try:
            doc.TrackRevisions = False
        except Exception:  # noqa: BLE001
            pass
        doc.Content.Text = "\r".join(b["text"] for b in plan)[: MAX_INSERT * 5]
        n = _paragraph_count(doc)
        done_pics = 0
        for k, b in enumerate(plan, 1):
            if k > n:
                break
            para = doc.Paragraphs.Item(k)
            if b["kind"] != "picture":
                para.Style = BLOCK_STYLES[b["kind"]]
                rng = doc.Range(int(para.Range.Start), max(int(para.Range.Start), int(para.Range.End) - 1))
                if b.get("bold") is not None:
                    rng.Font.Bold = 1 if b["bold"] else 0
                if b.get("size"):
                    rng.Font.Size = float(b["size"])
                if b.get("color") and len(b["color"].lstrip("#")) == 6:
                    c = b["color"].lstrip("#")
                    rng.Font.Color = int(c[0:2], 16) + int(c[2:4], 16) * 256 + int(c[4:6], 16) * 65536
                al = ALIGN.get(b.get("align", "").lower()) if b.get("align") else (1 if b["kind"] in ("title", "subtitle", "caption") else None)
                if al is not None:
                    para.Alignment = al
        for k in range(len(plan), 0, -1):  # pictures last, from the end, so the paragraph numbers above are still right
            b = plan[k - 1]
            if b["kind"] == "picture" and k <= n:
                para = doc.Paragraphs.Item(k)
                pos = int(para.Range.Start)
                shape = doc.InlineShapes.AddPicture(b["path"], False, True, doc.Range(pos, pos))
                _size_picture(doc, shape, b["width_cm"])
                done_pics += 1
        try:
            doc.Activate()
        except Exception:  # noqa: BLE001
            pass
        outline = "; ".join(f"{k}:{b['kind']}" + (f" “{b['text'][:14]}”" if b.get("text") else "") for k, b in enumerate(plan[:16], 1))
        pages = ""
        try:
            pages = f", {int(doc.ComputeStatistics(2))} pages"
        except Exception:  # noqa: BLE001
            pass
        return f"Composed {doc.Name}: {len(plan)} blocks, {done_pics} pictures{pages}, not tracked, not saved. Blocks: {outline}{' …' if len(plan) > 16 else ''}"

    return _guarded(job)


def save_document(name: str, path: str = "") -> str:
    """Save a document to its own file. A document with no file needs a new path, which must not exist yet (nothing is overwritten)."""

    def job(app: Any) -> str:
        doc = _find(app, name)
        if path.strip():
            target = Path(path).expanduser()
            if target.suffix.lower() not in (".docx", ".doc", ".docm", ".pdf", ".rtf", ".txt"):
                raise Refused("The path must end in .docx (or .pdf, .rtf, .txt).")
            if target.exists():
                raise Refused(f"{target} already exists, so it was not overwritten. Give another name.")
            if not target.parent.is_dir():
                raise Refused(f"The folder {target.parent} does not exist.")
            doc.SaveAs2(str(target))
            return f"Saved {doc.Name} as {target}."
        if not doc.Path:
            raise Refused(f"{doc.Name} has no file yet, so it was not saved. Give a new path to save it to, or ask the researcher where to save it.")
        doc.Save()
        return f"Saved {doc.Name} to {doc.FullName}."

    return _guarded(job)
