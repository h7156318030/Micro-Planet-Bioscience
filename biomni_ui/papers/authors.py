"""Authors as data, not as text: each author is {family, particle, given, suffix, literal, guess}.

A paper's authors used to be one string ("C de Wolf, M van den Bovenkamp") and every export guessed again where the surname starts, so "de Wolf" came
out as "Wolf, C. D." and "Le Blanc" as "Blanc". Reference managers (Zotero, EndNote) keep the surname and the given names apart; this module does
the same. A name is split once, where it enters the library, from the source's own fields when the source has them (RIS "Family, Given", BibTeX,
CSL-JSON, EndNote XML, Zotero, Crossref) and from the text only as a last resort. A name split from text is marked `guess`, and the library
shows those so the user can confirm them.

- family: the surname without its particle ("Bovenkamp"); particle: the lowercase non-dropping particle ("van den"); given: given names or initials
  ("M", "JA", "John A."); suffix: "Jr"; literal: a name that is not a person's ("The Consortium").
- A particle written with a capital ("Le Blanc", "De Luca") belongs to the surname as written and stays in `family`.

No imports from the rest of the app: this is used by the importers, the exports and the Zotero sync alike.
"""

from __future__ import annotations

import json
import re
from typing import Any

PARTICLES = {"van", "von", "de", "der", "den", "da", "di", "del", "della", "des", "du", "dos", "das", "do", "le", "la", "lo", "ter", "ten", "te",
             "al", "el", "bin", "ibn", "bint", "op", "zu", "zum", "zur", "af", "av", "st", "saint", "dal", "dalla", "degli", "dei", "della"}
CAPITAL_PARTICLES = {"le", "la", "lo", "de", "di", "da", "van", "von", "del", "della", "du", "des", "ter", "den", "der"}
SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "jr.", "sr."}
GROUP_WORDS = re.compile(r"\b(consortium|collaboration|collaborative|group|network|investigators|committee|association|society|initiative|working party|"
                         r"organi[sz]ation|institute|council|task force|study group|trial group|team)\b", re.IGNORECASE)
# The commonest Chinese surnames in pinyin: a two-word name that starts with one and does not end with one may be written surname first.
CN_SURNAMES = {"wang", "li", "zhang", "liu", "chen", "yang", "huang", "zhao", "wu", "zhou", "xu", "sun", "ma", "zhu", "hu", "guo", "he", "gao", "lin",
               "luo", "zheng", "liang", "xie", "song", "tang", "han", "feng", "deng", "cao", "peng", "zeng", "xiao", "tian", "dong", "pan", "yuan", "cai",
               "jiang", "yu", "du", "ye", "cheng", "wei", "su", "lu", "ding", "ren", "yao", "shen", "zhong", "cui", "tan", "fan", "liao", "shi", "jin",
               "hao", "kong", "bai", "qin", "qian", "yan", "xue", "lei", "duan", "hou", "long", "wan", "fu", "dai", "jia", "xiong", "meng", "gu", "mao"}
KEYS = ("family", "particle", "given", "suffix", "literal", "guess")


def blank() -> dict[str, Any]:
    return {"family": "", "particle": "", "given": "", "suffix": "", "literal": "", "guess": False}


def _clean(text: str) -> str:
    return " ".join(str(text or "").replace("{", "").replace("}", "").split())


def _is_initials(token: str) -> bool:
    """'J', 'JA', 'J.A.' and 'J.' read as initials; a longer or lower-case word does not."""
    bare = token.replace(".", "").replace("-", "")
    return bool(bare) and bare.isalpha() and bare.isupper() and len(bare) <= 4 and (len(token.replace(".", "")) <= 3 or "." in token)


def split_particle(family_text: str) -> tuple[str, str]:
    """'van den Bovenkamp' -> ('van den', 'Bovenkamp'): leading lower-case particles are the particle, the rest the family name.
    'Le Blanc' and 'Luna de Abia' stay whole (a capital particle, or a particle in the middle, is part of the name as written)."""
    tokens = family_text.split()
    cut = 0
    while cut < len(tokens) - 1 and tokens[cut].lower() in PARTICLES and tokens[cut] == tokens[cut].lower():
        cut += 1
    return " ".join(tokens[:cut]), " ".join(tokens[cut:])


def make(family: str = "", given: str = "", *, particle: str = "", suffix: str = "", literal: str = "", guess: bool = False) -> dict[str, Any]:
    """An author from fields the source gave separately. A particle still inside the family name ("van den Bovenkamp") is moved out."""
    a = blank()
    if literal:
        a["literal"] = _clean(literal)
        return a
    family = _clean(family)
    if not particle:
        particle, family = split_particle(family)
    a.update({"family": family, "particle": _clean(particle), "given": _clean(given), "suffix": _clean(suffix).rstrip("."), "guess": bool(guess)})
    return a


def parse_name(text: str, hint: str = "") -> dict[str, Any] | None:
    """One author from text. `hint` = "pubmed" says the text is PubMed's "Family Initials" (never a guess). Comma forms ("Family, Given",
    "Family, Jr, Given") are reliable; "Given Family" and "Family Given" without a comma are guesses unless the initials show the order."""
    s = _clean(text)
    if not s:
        return None
    if "," in s:
        parts = [p.strip() for p in s.split(",") if p.strip()]
        family, rest = parts[0], parts[1:]
        suffix = next((p for p in rest if p.lower() in SUFFIXES), "")
        given = " ".join(p for p in rest if p.lower() not in SUFFIXES)
        if GROUP_WORDS.search(s) and not given:
            return make(literal=s)
        return make(family, given, suffix=suffix)
    if GROUP_WORDS.search(s):
        return make(literal=s)
    tokens = s.split()
    suffix = ""
    if len(tokens) > 1 and tokens[-1].lower() in SUFFIXES:
        suffix = tokens.pop()
    if len(tokens) == 1:
        return make(tokens[0], suffix=suffix)
    if _is_initials(tokens[-1]):  # "Smith JA", "van den Bovenkamp M": the initials come last, so the order is known
        return make(" ".join(tokens[:-1]), tokens[-1], suffix=suffix)
    # "Given ... Family": the surname is the last word with any lower-case particles before it
    cut = len(tokens) - 1
    while cut - 1 >= 1 and tokens[cut - 1].lower() in PARTICLES and tokens[cut - 1] == tokens[cut - 1].lower():
        cut -= 1
    guess = hint != "pubmed"
    # a capital particle before the last word ("K Le Blanc") belongs to the surname as written; it cannot be told from a given name for sure
    capital_particle = False
    if cut == len(tokens) - 1 and cut - 1 >= 1 and tokens[cut - 1].lower() in CAPITAL_PARTICLES:
        cut -= 1
        capital_particle = True
    if _is_initials(tokens[0]):
        guess = False  # "J Smith", "C de Wolf": given names written as initials come first, so the order is known
    if len(tokens) == 2 and tokens[0].lower() in CN_SURNAMES and tokens[1].lower() not in CN_SURNAMES:
        guess = True  # "Zhang Wei": surname first is likely, but "Wei Zhang" and "Zhang Wei" cannot be told apart from the text
    if capital_particle:
        guess = True  # "K Le Blanc": the capital particle may belong to the given names or to the surname
    given = " ".join(tokens[:cut])
    return make(" ".join(tokens[cut:]), given, suffix=suffix, guess=guess)


def split_text(text: str) -> list[str]:
    """The names in an author text: one per line or per semicolon when the text has them (the form that keeps "Family, Given" whole),
    else separated by ", " as the library has always written them. A trailing "and others" is dropped."""
    s = str(text or "").replace(" and others", "").replace(", et al.", "").replace(" et al.", "")
    if "\n" in s or ";" in s or "；" in s:
        parts = re.split(r"[\n;；]+", s)
    else:
        parts = re.split(r",\s+| and (?=[A-Z])", s)
    return [p.strip() for p in parts if p.strip()]


def parse_list(text: str, hint: str = "") -> list[dict[str, Any]]:
    return [a for a in (parse_name(p, hint) for p in split_text(text)) if a]


def clean_list(value: Any) -> list[dict[str, Any]]:
    """A list of authors as stored or sent: unknown keys dropped, strings trimmed, `guess` a bool."""
    out = []
    for a in value if isinstance(value, list) else []:
        if not isinstance(a, dict):
            continue
        b = blank()
        for k in KEYS:
            if k == "guess":
                b[k] = bool(a.get(k))
            else:
                b[k] = _clean(a.get(k, ""))[:200]
        if b["family"] or b["literal"] or b["given"]:
            out.append(b)
    return out


def dumps(authors: list[dict[str, Any]]) -> str:
    return json.dumps(clean_list(authors), ensure_ascii=False, separators=(",", ":"))


def loads(raw: str) -> list[dict[str, Any]]:
    try:
        return clean_list(json.loads(raw)) if raw else []
    except ValueError:
        return []


def display(a: dict[str, Any]) -> str:
    """'John A. van den Bovenkamp Jr' (given names first), as the text field reads."""
    if a.get("literal"):
        return a["literal"]
    return " ".join(x for x in (a.get("given", ""), a.get("particle", ""), a.get("family", ""), a.get("suffix", "")) if x)


def text_of(authors: list[dict[str, Any]]) -> str:
    return ", ".join(display(a) for a in authors)


def surname(a: dict[str, Any]) -> str:
    """The name written before the comma, particle included: 'van den Bovenkamp'."""
    return a["literal"] if a.get("literal") else " ".join(x for x in (a.get("particle", ""), a.get("family", "")) if x)


def reversed_name(a: dict[str, Any]) -> str:
    """'van den Bovenkamp, M' or 'Smith, John, Jr' (the form BibTeX and RIS read, and the one the editing box shows)."""
    if a.get("literal"):
        return a["literal"]
    return ", ".join(x for x in (surname(a), a.get("given", ""), a.get("suffix", "")) if x)


def initials(given: str) -> list[str]:
    """The initials of given names: 'JA' -> J, A; 'John Adam' -> J, A; 'Jean-Luc' -> J, L; 'J.A.' -> J, A."""
    g = (given or "").strip()
    if not g:
        return []
    squeezed = g.replace(".", "").replace(" ", "")
    if " " not in g.replace(".", " ").strip() and squeezed.isupper() and len(squeezed) <= 4:
        return list(squeezed)
    return [w[0].upper() for w in re.split(r"[\s.\-]+", g) if w and w[0].isalpha()]


def to_csl(a: dict[str, Any]) -> dict[str, str]:
    """A CSL-JSON name: the particle goes in non-dropping-particle so a style can place or demote it as its language does."""
    if a.get("literal"):
        return {"literal": a["literal"]}
    out = {"family": a.get("family", ""), "given": a.get("given", "")}
    if a.get("particle"):
        out["non-dropping-particle"] = a["particle"]
    if a.get("suffix"):
        out["suffix"] = a["suffix"]
    return {k: v for k, v in out.items() if v}


def from_csl(name: Any) -> dict[str, Any] | None:
    if not isinstance(name, dict):
        return parse_name(str(name)) if name else None
    if name.get("literal"):
        return make(literal=name["literal"])
    particle = " ".join(x for x in (name.get("dropping-particle", ""), name.get("non-dropping-particle", "")) if x)
    if not (name.get("family") or name.get("given")):
        return None
    return make(name.get("family", ""), name.get("given", ""), particle=particle, suffix=name.get("suffix", ""))


def guessed(authors: list[dict[str, Any]]) -> int:
    return sum(1 for a in authors if a.get("guess"))
