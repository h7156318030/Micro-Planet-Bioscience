"""Write the identifiers of an answer plainly, so the page and the checks can find them.

A model often dresses an identifier up: "PMID **41602161**", "**PMID**: 41602161", "PMID：41602161", "PMID `41602161`", "PMIDs 41602161、38164158".
The patterns that make the citation chips, the reference list and the existence checks need the label and the number side by side, so such a mention
got no link, no entry in the list and no check. The page has the same rule (web/src/lib/cite-tokens.ts, normalizeIds); keep the two together.
"""

from __future__ import annotations

import re

_SP = r"[ \t 　]"
_MARKS = r"(?:\*\*|__|\*|_|`)"
_DOI_CHAR = r"""(?:(?![;,](?:\s|$|https?://|10\.\d{4,9}/))(?!https?://)(?!10\.\d{4,9}/)[^\s"'<>)\]}，。；、（）【】《》［］“”‘’：*|｜\\])"""
_DRESSED = re.compile(
    r"((?:" + _MARKS + r")*)(?<![A-Za-z0-9])(PMIDs?|DOI)((?:" + _SP + r"|" + _MARKS + r"|[:：#]|(?:ID|编?号)(?![A-Za-z]))*?)"
    r"(\d{6,9}(?!\d)|10\.\d{4,9}/(?:(?!`|__)" + _DOI_CHAR + r")+)((?:" + _MARKS + r")*)",
    re.IGNORECASE,
)
# More numbers after the first one. Seven or eight digits only, so a year or a sample size that follows is not read as a paper.
_MORE = re.compile(
    r"(PMID \d{6,9})" + _SP + r"*(,|，|、|;|；|和|及|与|and(?![A-Za-z])|&)" + _SP + r"*((?:\*\*|__|`)?)(\d{7,8})(?![\d.%]|" + _SP + r"*(?:例|个|名|人|条|次))\3",
    re.IGNORECASE,
)
_DRESSING = re.compile(r"[*_`：#]|ID|号", re.IGNORECASE)
_MARK = re.compile(_MARKS)
_OPENING = re.compile(r"(?:^|[ \t 　:：])" + _MARKS + r"$")
_FENCE = re.compile(r"(```[\s\S]*?```)")


def _plain_one(m: re.Match) -> str:
    lead, label, gap, ident, trail = m.groups()
    if not _DRESSING.search(gap) and label.upper() != "PMIDS":
        return m.group(0)  # "PMID 123", also with bold around the whole mention, is already readable
    # emphasis marks are only taken away in pairs: one left over belongs to a longer span, which must stay closed
    marks = [x for part in (lead, gap, trail) for x in _MARK.findall(part)]
    before = after = ""
    for kind in dict.fromkeys(marks):
        if marks.count(kind) % 2 == 0:
            continue
        if kind in lead or _OPENING.search(gap):
            before += kind
        else:
            after += kind
    name = "PMID" if label.upper().startswith("PMID") else "DOI"
    return f"{before}{name} {ident}{after}"


def _next(m: re.Match) -> str:
    first, sep, ident = m.group(1), m.group(2), m.group(4)
    joint = f" {sep} " if re.match(r"[A-Za-z&]", sep) else (f"{sep} " if sep in ",;" else sep)
    return f"{first}{joint}PMID {ident}"


def normalize_ids(text: str) -> str:
    """The text with every dressed-up PMID / DOI mention written plainly ("PMID 123"). Fenced code blocks are left as they are."""
    parts = _FENCE.split(text or "")
    for i in range(0, len(parts), 2):
        out = _DRESSED.sub(_plain_one, parts[i])
        for _ in range(8):
            changed = _MORE.sub(_next, out)
            if changed == out:
                break
            out = changed
        parts[i] = out
    return "".join(parts)
