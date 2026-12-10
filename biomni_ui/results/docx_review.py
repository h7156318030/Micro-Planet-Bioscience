"""Reading and reviewing a Word file in the page: its text with comments and tracked changes shown, and comments and tracked changes added or settled.

The file stays an ordinary Word file: comments are Word comments and edits are Word revisions (w:ins / w:del), so Word shows them as its own. Before the first
change a copy of the file as it was is kept beside it ("name（原件）.docx"). Text in text boxes, headers, footers and footnotes is not shown here; the printed
pages show them.
"""

from __future__ import annotations

import base64
import copy
import datetime as dt
import os
import re
import shutil
from pathlib import Path
from typing import Any, Iterator

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from docx.text.run import Run

SUFFIXES = (".docx", ".docm")
BACKUP_MARK = "（原件）"
MAX_BYTES = 40_000_000
MAX_PICTURE = 2_000_000
MAX_PICTURES = 10_000_000
_INSERTED = ("w:ins", "w:moveTo")
_DELETED = ("w:del", "w:moveFrom")
_WRAPPERS = ("w:hyperlink", "w:smartTag", "w:sdt", "w:sdtContent", "w:fldSimple", "w:customXml")
_CHANGES = ("w:pPrChange", "w:rPrChange", "w:tblPrChange", "w:trPrChange", "w:tcPrChange", "w:sectPrChange")


class ReviewError(ValueError):
    """Something the person can be told: the file or the requested change cannot be handled."""


class Changed(ReviewError):
    """The file changed since the page read it."""


def _tags(*names: str) -> set[str]:
    return {qn(n) for n in names}


def _open(path: Path):
    if path.suffix.lower() not in SUFFIXES:
        raise ReviewError("Only .docx files can be reviewed here. Save an older .doc file as .docx in Word first.")
    if path.stat().st_size > MAX_BYTES:
        raise ReviewError("The file is too large to review here; open it in Word.")
    try:
        return Document(str(path))
    except Exception as e:
        raise ReviewError(f"The file could not be read as a Word document: {type(e).__name__}: {str(e)[:160]}") from e


def _paragraphs(container) -> Iterator[Any]:
    """The paragraphs of the body in reading order, those inside tables and content controls included: the same numbering for reading and for changing."""
    for child in container.iterchildren():
        if child.tag == qn("w:p"):
            yield child
        elif child.tag in _tags("w:tbl", "w:tr", "w:tc", "w:sdt", "w:sdtContent", "w:customXml", "w:ins", "w:moveTo"):
            yield from _paragraphs(child)


def _runs(element, state: str = "") -> Iterator[tuple[Any, str, str, str]]:
    """(run, "" | "ins" | "del", change id, author) for every run of a paragraph, comment range marks yielded as (mark, "mark", id, kind)."""
    for child in element.iterchildren():
        tag = child.tag
        if tag == qn("w:r"):
            wrapper = child.getparent()
            yield child, state, wrapper.get(qn("w:id"), "") if state else "", wrapper.get(qn("w:author"), "") if state else ""
        elif tag in _tags(*_INSERTED):
            for run, inner, ident, author in _runs(child, "ins"):
                yield run, inner, ident or child.get(qn("w:id"), ""), author or child.get(qn("w:author"), "")
        elif tag in _tags(*_DELETED):
            for run, inner, ident, author in _runs(child, "del"):
                yield run, "mark" if inner == "mark" else "del", ident if inner == "mark" else child.get(qn("w:id"), ""), author or child.get(qn("w:author"), "")
        elif tag in _tags(*_WRAPPERS):
            yield from _runs(child, state)
        elif tag in _tags("w:commentRangeStart", "w:commentRangeEnd"):
            yield child, "mark", child.get(qn("w:id"), ""), "start" if tag == qn("w:commentRangeStart") else "end"


def _text(run) -> str:
    out = []
    for child in run.iterchildren():
        tag = child.tag
        if tag in _tags("w:t", "w:delText"):
            out.append(child.text or "")
        elif tag == qn("w:tab"):
            out.append("\t")
        elif tag in _tags("w:br", "w:cr"):
            out.append("\n")
        elif tag == qn("w:noBreakHyphen"):
            out.append("-")
    return "".join(out)


def _on(props, name: str) -> bool:
    el = props.find(qn(name)) if props is not None else None
    return el is not None and el.get(qn("w:val"), "true") not in ("0", "false", "none", "off")


def _look(run) -> dict[str, Any]:
    props = run.find(qn("w:rPr"))
    out: dict[str, Any] = {k: 1 for k, name in (("b", "w:b"), ("i", "w:i"), ("u", "w:u"), ("s", "w:strike")) if _on(props, name)}
    align = props.find(qn("w:vertAlign")) if props is not None else None
    if align is not None and align.get(qn("w:val")) in ("superscript", "subscript"):
        out["v"] = "sup" if align.get(qn("w:val")) == "superscript" else "sub"
    return out


def _pictures(run, part, room: list[int]) -> list[dict[str, str]]:
    found = []
    for blip in run.iter(qn("a:blip")):
        rid = blip.get(qn("r:embed"))
        target = part.related_parts.get(rid) if rid else None
        if target is None:
            continue
        kind = getattr(target, "content_type", "")
        blob = target.blob
        if kind in ("image/png", "image/jpeg", "image/gif", "image/bmp") and len(blob) <= MAX_PICTURE and len(blob) <= room[0]:
            room[0] -= len(blob)
            found.append({"src": f"data:{kind};base64,{base64.b64encode(blob).decode('ascii')}"})
        else:
            found.append({"src": "", "kind": kind})
    return found


def _paragraph(p, index: int, names: dict[str, str], part, room: list[int]) -> dict[str, Any]:
    props = p.find(qn("w:pPr"))
    style_el = props.find(qn("w:pStyle")) if props is not None else None
    style = names.get(style_el.get(qn("w:val")), "") if style_el is not None else ""
    level = re.match(r"(?i)(?:heading|标题)\s*(\d)", style)
    jc = props.find(qn("w:jc")) if props is not None else None
    numbered = props.find(qn("w:numPr")) if props is not None else None
    ilvl = numbered.find(qn("w:ilvl")) if numbered is not None else None
    runs: list[dict[str, Any]] = []
    open_comments: list[str] = []
    for element, state, ident, author in _runs(p):
        if state == "mark":
            if author == "start":
                open_comments.append(ident)
            elif ident in open_comments:
                open_comments.remove(ident)
            continue
        text = _text(element)
        for picture in _pictures(element, part, room):
            runs.append({"img": picture, **({"change": state, "id": ident} if state else {})})
        if text:
            runs.append({"t": text, **_look(element), **({"change": state, "id": ident, "by": author} if state else {}), **({"c": list(open_comments)} if open_comments else {})})
    return {
        "type": "p", "n": index, "runs": runs,
        **({"heading": int(level.group(1))} if level else {"heading": 0} if style.lower() in ("title", "标题") else {}),
        **({"list": int(ilvl.get(qn("w:val"), "0")) if ilvl is not None else 0} if numbered is not None or style.lower().startswith("list") else {}),
        **({"align": jc.get(qn("w:val"))} if jc is not None and jc.get(qn("w:val")) in ("center", "right", "both") else {}),
    }


def _changes(body, order: dict[Any, int]) -> list[dict[str, Any]]:
    found: dict[tuple[str, str], dict[str, Any]] = {}
    for element in body.iter(*_tags(*_INSERTED, *_DELETED, *_CHANGES)):
        kind = "format" if element.tag in _tags(*_CHANGES) else "ins" if element.tag in _tags(*_INSERTED) else "del"
        ident = element.get(qn("w:id"), "")
        node = element
        while node is not None and node.tag != qn("w:p"):
            node = node.getparent()
        row = found.setdefault((kind, ident), {"id": ident, "type": kind, "author": element.get(qn("w:author"), ""), "date": element.get(qn("w:date"), ""), "text": "",
                                               "para": order.get(node, -1)})
        if kind != "format":
            row["text"] += "".join(_text(r) for r in element.iter(qn("w:r"))) or ("¶" if element.getparent().tag == qn("w:rPr") else "")
    return list(found.values())


def _comments(doc) -> list[dict[str, str]]:
    part = next((rel.target_part for rel in doc.part.rels.values() if rel.reltype.endswith("/comments")), None)
    if part is None:
        return []
    root = part.element if hasattr(part, "element") else None
    if root is None:
        from lxml import etree

        root = etree.fromstring(part.blob)
    return [{"id": c.get(qn("w:id"), ""), "author": c.get(qn("w:author"), ""), "date": c.get(qn("w:date"), ""),
             "text": "\n".join("".join(_text(r) for r in p.iter(qn("w:r"))) for p in c.iter(qn("w:p"))).strip()} for c in root.iter(qn("w:comment"))]


def read(path: Path) -> dict[str, Any]:
    """The document as blocks for the page: paragraphs and tables, with comments, tracked changes and pictures, and a version to send back with a change."""
    doc = _open(path)
    body = doc.element.body
    names = {s.style_id: s.name for s in doc.styles if getattr(s, "style_id", None)}
    order = {p: n for n, p in enumerate(_paragraphs(body))}
    room = [MAX_PICTURES]

    def blocks(container) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for child in container.iterchildren():
            if child.tag == qn("w:p"):
                out.append(_paragraph(child, order[child], names, doc.part, room))
            elif child.tag == qn("w:tbl"):
                rows = []
                for tr in child.iter(qn("w:tr")):
                    if next(tr.iterancestors(qn("w:tbl"))) is not child:
                        continue
                    cells = []
                    for tc in tr.iterchildren(qn("w:tc")):
                        span = tc.find(f"{qn('w:tcPr')}/{qn('w:gridSpan')}")
                        merge = tc.find(f"{qn('w:tcPr')}/{qn('w:vMerge')}")
                        cells.append({"blocks": blocks(tc), "span": int(span.get(qn("w:val"), "1")) if span is not None else 1,
                                      **({"continued": True} if merge is not None and merge.get(qn("w:val"), "continue") == "continue" else {})})
                    rows.append(cells)
                out.append({"type": "table", "rows": rows})
            elif child.tag in _tags("w:sdt", "w:sdtContent", "w:customXml", "w:ins", "w:moveTo"):
                out.extend(blocks(child))
        return out

    return {"name": path.name, "version": str(path.stat().st_mtime_ns), "blocks": blocks(body), "comments": _comments(doc), "changes": _changes(body, order)}


# ---------------------------------------------------------------------------------------------- changing

def _split(run, offset: int):
    """Cuts a run at a character of its text; the run keeps what comes before, the returned new run (placed after it) what follows."""
    second = copy.deepcopy(run)
    seen = 0
    for keep, other in zip(list(run.iterchildren()), list(second.iterchildren())):
        if keep.tag == qn("w:rPr"):
            continue
        length = len(keep.text or "") if keep.tag == qn("w:t") else 1 if keep.tag in _tags("w:tab", "w:br", "w:cr", "w:noBreakHyphen") else 0
        if keep.tag == qn("w:t") and seen < offset < seen + length:
            text = keep.text or ""
            keep.text, other.text = text[: offset - seen], text[offset - seen:]
            for el in (keep, other):
                el.set(qn("xml:space"), "preserve")
        elif seen + length <= offset and not (length == 0 and seen == offset):
            second.remove(other)
        else:
            run.remove(keep)
        seen += length
    run.addnext(second)
    return second


def _live(p) -> list[tuple[Any, int, int]]:
    """(run, first character, end) of the runs whose text the reader sees as the paragraph's own (deleted text left out)."""
    out, at = [], 0
    for element, state, _, _ in _runs(p):
        if state in ("mark", "del"):
            continue
        length = len(_text(element))
        if length:
            out.append((element, at, at + length))
            at += length
    return out


def _range(p, start: int, quote: str) -> list[Any]:
    """The runs that hold exactly the quoted text at that place, cut so that they hold nothing else."""
    text = "".join(_text(r) for r, _, _ in _live(p))
    if not quote:
        raise ReviewError("Select the text first.")
    if text[start:start + len(quote)] != quote:
        found = text.find(quote)
        if found < 0 or text.find(quote, found + 1) >= 0:
            raise Changed("The selected text is no longer there. Read the file again and select it once more.")
        start = found
    end = start + len(quote)
    for at in (start, end):
        for run, a, b in _live(p):
            if a < at < b:
                _split(run, at - a)
                break
    return [r for r, a, b in _live(p) if a >= start and b <= end]


def _next_id(body) -> int:
    ids = [int(v) for el in body.iter() if (v := el.get(qn("w:id"), "")).lstrip("-").isdigit()]
    return max(ids, default=0) + 1


def _revision(tag: str, ident: int, author: str):
    el = OxmlElement(tag)
    el.set(qn("w:id"), str(ident))
    el.set(qn("w:author"), author)
    el.set(qn("w:date"), dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%SZ"))
    return el


def _new_run(text: str, like) -> Any:
    run = OxmlElement("w:r")
    props = like.find(qn("w:rPr")) if like is not None else None
    if props is not None:
        run.append(copy.deepcopy(props))
    for n, line in enumerate(text.split("\n")):
        if n:
            run.append(OxmlElement("w:br"))
        el = OxmlElement("w:t")
        el.text = line
        el.set(qn("xml:space"), "preserve")
        run.append(el)
    return run


def _tracked_replace(body, p, start: int, quote: str, replacement: str, author: str) -> None:
    ident = _next_id(body)
    if not quote:  # an insertion at the end of the paragraph
        if not replacement:
            raise ReviewError("Write the text to insert.")
        last = _live(p)[-1][0] if _live(p) else None
        added = _revision("w:ins", ident, author)
        added.append(_new_run(replacement, last))
        p.append(added)
        return
    runs = _range(p, start, quote)
    like = runs[0]
    groups: list[list[Any]] = []
    for run in runs:
        if groups and groups[-1][-1].getnext() is run:
            groups[-1].append(run)
        else:
            groups.append([run])
    removed = None
    for group in groups:
        removed = _revision("w:del", ident, author)
        ident += 1
        group[0].addprevious(removed)
        for run in group:
            removed.append(run)
            for el in run.iterchildren(qn("w:t"), qn("w:instrText")):
                el.tag = qn("w:delText") if el.tag == qn("w:t") else qn("w:delInstrText")
    if replacement:
        added = _revision("w:ins", ident, author)
        added.append(_new_run(replacement, like))
        anchor = removed
        while anchor.getparent().tag in _tags(*_INSERTED):  # an insertion cannot hold another one: it is cut in two and the new text goes between
            outer = anchor.getparent()
            following = list(anchor.itersiblings())
            if following:
                rest = OxmlElement("w:ins" if outer.tag == qn("w:ins") else "w:moveTo")
                for key, value in outer.attrib.items():
                    rest.set(key, value)
                rest.set(qn("w:id"), str(_next_id(body) + 1))
                for child in following:
                    rest.append(child)
                outer.addnext(rest)
            anchor = outer
        anchor.addnext(added)


def _unwrap(element) -> None:
    for child in list(element):
        element.addprevious(child)
    element.getparent().remove(element)


def _restore_text(element) -> None:
    for el in element.iter(qn("w:delText"), qn("w:delInstrText")):
        el.tag = qn("w:t") if el.tag == qn("w:delText") else qn("w:instrText")


def _settle(element, accept: bool) -> None:
    parent = element.getparent()
    if parent is None:
        return
    if element.tag in _tags(*_CHANGES):
        if not accept:  # the properties go back to the ones recorded in the change
            old = next((c for c in element if c.tag != qn("w:ins")), None)
            for child in list(parent):
                if child is not element and child.tag not in _tags("w:rPr", "w:sectPr"):
                    parent.remove(child)
            for child in list(old) if old is not None else []:
                element.addprevious(child)
        parent.remove(element)
        return
    inserted = element.tag in _tags(*_INSERTED)
    if parent.tag == qn("w:rPr") and parent.getparent() is not None and parent.getparent().tag == qn("w:pPr"):  # the paragraph break itself was added or removed
        paragraph = parent.getparent().getparent()
        parent.remove(element)
        goes = (inserted and not accept) or (not inserted and accept)
        if goes:  # the break disappears: what is left of this paragraph joins the next one
            following = paragraph.getnext()
            content = [c for c in paragraph if c.tag != qn("w:pPr")]
            if following is not None and following.tag == qn("w:p"):
                at = 1 if following.find(qn("w:pPr")) is not None else 0
                for n, child in enumerate(content):
                    following.insert(at + n, child)
                paragraph.getparent().remove(paragraph)
            elif not content:
                paragraph.getparent().remove(paragraph)
        return
    if parent.tag == qn("w:trPr"):  # a table row added or removed
        row = parent.getparent()
        parent.remove(element)
        if (inserted and not accept) or (not inserted and accept):
            row.getparent().remove(row)
        return
    if inserted == accept:  # keep the words
        if not inserted:
            _restore_text(element)
        _unwrap(element)
    else:
        parent.remove(element)


def _drop_comment(doc, ident: str) -> None:
    body = doc.element.body
    for mark in list(body.iter(qn("w:commentRangeStart"), qn("w:commentRangeEnd"), qn("w:commentReference"))):
        if mark.get(qn("w:id")) != ident:
            continue
        holder = mark.getparent()
        holder.remove(mark)
        if holder.tag == qn("w:r") and all(c.tag == qn("w:rPr") for c in holder):
            holder.getparent().remove(holder)
    for rel in doc.part.rels.values():
        if rel.reltype.endswith("/comments"):
            for comment in list(rel.target_part.element.iter(qn("w:comment"))):
                if comment.get(qn("w:id")) == ident:
                    comment.getparent().remove(comment)
            return
    raise ReviewError("That comment is not in the file.")


def backup_path(path: Path) -> Path:
    return path.with_name(f"{path.stem}{BACKUP_MARK}{path.suffix}")


def change(path: Path, op: str, *, version: str = "", para: int = -1, start: int = 0, quote: str = "", text: str = "", ident: str = "", author: str = "") -> dict[str, Any]:
    """Make one review change and save the file. op: comment, replace (a tracked edit; no quote: insert at the end of the paragraph), accept, reject, accept_all,
    reject_all, delete_comment. Returns the document as read afterwards."""
    if version and version != str(path.stat().st_mtime_ns):
        raise Changed("The file changed since it was opened here. It has been read again; make the change once more.")
    if path.stem.endswith(BACKUP_MARK):
        raise ReviewError("This is the kept original. Make changes in the file it was copied from.")
    doc = _open(path)
    body = doc.element.body
    author = " ".join(str(author or "").split())[:80] or "审阅者"
    text = str(text or "").replace("\r\n", "\n")[:20_000]
    if op in ("comment", "replace"):
        paragraphs = list(_paragraphs(body))
        if not 0 <= para < len(paragraphs):
            raise Changed("That paragraph is no longer there. Read the file again.")
        p = paragraphs[para]
        if op == "comment":
            if not text.strip():
                raise ReviewError("Write the comment.")
            runs = _range(p, start, quote) if quote else [r for r, _, _ in _live(p)]
            if not runs:
                raise ReviewError("There is no text here to comment on.")
            holder = Paragraph(p, doc._body)
            doc.add_comment([Run(runs[0], holder), Run(runs[-1], holder)], text=text, author=author, initials=author[:2])
        else:
            _tracked_replace(body, p, start, quote, text, author)
    elif op in ("accept", "reject"):
        targets = [el for el in body.iter(*_tags(*_INSERTED, *_DELETED, *_CHANGES)) if el.get(qn("w:id")) == str(ident)]
        if not targets:
            raise Changed("That change is no longer there.")
        for element in targets:
            _settle(element, op == "accept")
    elif op in ("accept_all", "reject_all"):
        targets = list(body.iter(*_tags(*_INSERTED, *_DELETED, *_CHANGES)))
        if not targets:
            raise ReviewError("There are no tracked changes in this file.")
        for element in reversed(targets):  # inner ones first
            _settle(element, op == "accept_all")
    elif op == "delete_comment":
        _drop_comment(doc, str(ident))
    else:
        raise ReviewError("Unknown change.")
    original = backup_path(path)
    temporary = path.with_name(f"~review-{os.getpid()}-{path.name}")
    try:
        if not original.exists():
            shutil.copy2(path, original)
        doc.save(str(temporary))
        os.replace(temporary, path)
    except PermissionError as e:
        raise ReviewError("The file could not be saved: it is open in Word (or another program). Close it there and try again.") from e
    finally:
        if temporary.exists():
            temporary.unlink(missing_ok=True)
    return read(path)
