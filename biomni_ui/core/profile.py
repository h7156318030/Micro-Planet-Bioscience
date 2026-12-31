"""The user's profile: what you tell the app about yourself, what you are working on, and what the app has learned from your own work.

There is one profile. It is stored with the other preferences in ui_data/prefs.json (see prefs.py), and every new task is given a short
briefing built from it (prefs.briefing), so the agent knows who it works for. Nothing from a résumé is kept until you confirm it:
`resume_proposal` only proposes. Learned topics are listed in the profile and can be removed; a removed topic is not learned again.
Nothing here is sent anywhere except the model you asked to read a résumé.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from biomni_ui.core import prefs

STORE = Path(__file__).resolve().parent.parent.parent / "ui_data" / "prefs.json"  # the same file as the Settings page uses
TEXT_FIELDS = ("first_name", "last_name", "institution", "position", "scholar", "website", "orcid", "goals", "languages")
LIST_FIELDS = ("areas", "interests", "projects", "skills", "background", "publications")
MANAGED = ("learned", "dismissed", "learned_at", "updated", "proposed", "rejected")  # set by the app, never by a form
MAX_ITEMS = 30
MAX_CHARS = 300
# A publication list is long (a researcher's whole output), so it has its own limits. Other lists keep the small ones.
LIST_LIMITS = {"publications": (300, 600)}  # key -> (most entries, most characters an entry)


def _limits(key: str) -> tuple[int, int]:
    return LIST_LIMITS.get(key, (MAX_ITEMS, MAX_CHARS))
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CLOCK = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def _store() -> prefs.PrefsStore:
    return prefs.PrefsStore(STORE)


def proactive_on() -> bool:
    """The one switch for the background work: inbox checks, the brief, learning, preparation, digests, reviews and the date scan."""
    try:
        return bool(_store().load()["prefs"].get("proactive", True))
    except (OSError, ValueError, KeyError):
        return True


def ball_mode() -> str:
    """Where the floating ball shows: "desktop", "page" or "off". The proactive switch being off means off, whatever was chosen before."""
    if not proactive_on():
        return "off"
    try:
        return str(_store().load()["prefs"].get("ball_mode", "desktop"))
    except (OSError, ValueError, KeyError):
        return "desktop"


def load() -> dict[str, Any]:
    """The whole profile, flat, with the brief settings under "brief"."""
    data = _store().load()
    out = dict(data["profile"])
    out["brief"] = dict(data["prefs"]["brief"])
    return out


# ---- validation (a form that sends a wrong value gets the reason, not a silent change) -----------------------------------

def _text(value: Any, key: str) -> str:
    s = str(value or "").strip()
    limit = prefs._TEXT_LIMITS.get(key, MAX_CHARS)
    if len(s) > limit:
        raise ValueError(f"{key}: at most {limit} characters")
    return s


def _items(value: Any, key: str) -> list[str]:
    if not isinstance(value, list):
        raise ValueError(f"{key} must be a list")
    most_items, most_chars = _limits(key)
    out: list[str] = []
    for x in value:
        s = str(x or "").strip()
        if s and s not in out:
            if len(s) > most_chars:
                raise ValueError(f"{key}: at most {most_chars} characters an entry")
            out.append(s)
    if len(out) > most_items:
        raise ValueError(f"{key}: at most {most_items} entries")
    return out


def _deadlines(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        raise ValueError("deadlines must be a list")
    out = []
    for d in value:
        if not isinstance(d, dict):
            raise ValueError("each deadline is {date, what}")
        day = str(d.get("date", "")).strip()
        if not DATE.match(day):
            raise ValueError(f"deadline date {day!r} must be YYYY-MM-DD")
        datetime.strptime(day, "%Y-%m-%d")  # a real date, not 2026-02-31
        what = str(d.get("what", "")).strip()
        if not what or len(what) > 200:
            raise ValueError("a deadline needs a description of at most 200 characters")
        out.append({"date": day, "what": what})
    if len(out) > MAX_ITEMS:
        raise ValueError(f"deadlines: at most {MAX_ITEMS} entries")
    return out


def _brief(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("brief must be an object")
    out: dict[str, Any] = {}
    for key, val in value.items():
        if key not in prefs.BRIEF_DEFAULTS:
            raise ValueError(f"brief: unknown setting {key}")
        if key in ("enabled", "prepare_literature"):
            if not isinstance(val, bool):
                raise ValueError(f"brief.{key} must be true or false")
            out[key] = val
        elif key == "cap":
            if not isinstance(val, int) or isinstance(val, bool) or not 1 <= val <= 10:
                raise ValueError("brief.cap must be a whole number from 1 to 10")
            out[key] = val
        else:
            if not CLOCK.match(str(val)):
                raise ValueError(f"brief.{key} must look like 08:00")
            out[key] = str(val)
    return out


def save(patch: dict[str, Any]) -> dict[str, Any]:
    """Change the fields the profile form sends. Unknown fields are refused; the app's own fields cannot be set from outside."""
    profile_patch: dict[str, Any] = {}
    brief_patch: dict[str, Any] = {}
    for key, value in patch.items():
        if key in MANAGED:
            continue
        if key in TEXT_FIELDS:
            profile_patch[key] = _text(value, key)
        elif key in LIST_FIELDS:
            profile_patch[key] = _items(value, key)
        elif key == "deadlines":
            profile_patch["deadlines"] = _deadlines(value)
        elif key == "custom_sections":  # the modules the user added: {title, items}
            if not isinstance(value, list):
                raise ValueError("custom_sections must be a list")
            profile_patch["custom_sections"] = prefs._sections(value)
        elif key == "brief":
            brief_patch = _brief(value)
        else:
            raise ValueError(f"unknown field {key}")
    _store().save({"profile": profile_patch, "prefs": {"brief": brief_patch}})
    return load()


# ---- reading a résumé (the model only proposes) -------------------------------------------------------------------------

RESUME_SYSTEM = (
    "You read a researcher's CV, résumé or career presentation and pull out facts for a research assistant. The text may come from slides, "
    "so take facts from every page. Reply with one JSON object only, with these keys: "
    "first_name (given name); last_name (family name; for a Chinese name the family name is its first character, and the rest is the given name); "
    "name (the full name as written); position (the current job title); institution (the current employer or university, the most recent one "
    "the text names); scholar (a Google Scholar link, if the text gives one); orcid (an ORCID iD, if given); website (a personal or lab website, "
    "if given); languages (working languages as one string); interests (research topics, as short phrases); projects (current or recent "
    "projects); skills (methods, tools, languages); background (education and positions as short strings); publications (the papers the person wrote, each as 'Title. Journal, year.', up to 200, only those the text names). "
    "Write each value in the language the text uses. Fill every key the text supports, and leave a value empty only when the text does not give it."
)
FENCED_JSON = re.compile(r"```(?:json)?\s*(\{.*\})\s*```", re.S)
CJK_NAME = re.compile(r"^[一-鿿]{2,4}$")


def _reply_text(reply: Any) -> str:
    """The text of a model's answer. Some providers answer with a list of content blocks rather than one string."""
    content = getattr(reply, "content", reply)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [part if isinstance(part, str) else str(part.get("text") or "") for part in content if isinstance(part, (str, dict))]
        return "".join(parts)
    return str(content)


THINK_TAG = re.compile(r"<think>.*?</think>", re.S | re.I)
ORCID_RE = re.compile(r"\b\d{4}-\d{4}-\d{4}-\d{3}[\dX]\b", re.I)
SCHOLAR_RE = re.compile(r"https?://scholar\.google\.[^\s,;)\]]+", re.I)
URL_RE = re.compile(r"https?://[^\s,;)\]]+", re.I)


def _parse_json(reply: str) -> dict[str, Any]:
    """The JSON object in a model's answer: the whole answer, a fenced block, or the text from the first { to the last }."""
    text = THINK_TAG.sub("", (reply or "")).strip()
    candidates = [text]
    fenced = FENCED_JSON.search(text)
    if fenced:
        candidates.append(fenced.group(1))
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        candidates.append(text[start:end + 1])
    if not any("{" in c for c in candidates):
        raise ValueError("The model's answer had no JSON object. Paste the CV again, or fill the fields by hand.")
    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(data, dict):
            return data
    raise ValueError("The model's answer could not be read. Paste the CV again, or fill the fields by hand.")


def heuristic_proposal(text: str) -> dict[str, Any]:
    """Deterministic local CV extractor (zero-LLM fallback): pulls name, position, institution, ORCID, website, scholar,
    research interests, skills, background, and publications directly from CV text."""
    raw = str(text or "").strip()
    lines = [ln.strip().lstrip("•-*·").strip() for ln in raw.splitlines() if ln.strip()]
    orcid_m = ORCID_RE.search(raw)
    scholar_m = SCHOLAR_RE.search(raw)
    website = ""
    for m in URL_RE.finditer(raw):
        u = m.group(0).rstrip(".")
        if "scholar.google." not in u.lower() and "orcid.org" not in u.lower():
            website = u[:200]
            break

    name = position = institution = languages = ""
    interests: list[str] = []
    skills: list[str] = []
    projects: list[str] = []
    background: list[str] = []
    publications: list[str] = []

    section = ""
    for idx, ln in enumerate(lines):
        low = ln.lower()
        if re.match(r"^(research\s+interests?|interests?|研究方向|研究兴趣)[:：]?\s*", low):
            val = re.split(r"[:：]", ln, maxsplit=1)[1].strip() if (":" in ln or "：" in ln) else ""
            if val:
                interests.extend(x.strip() for x in re.split(r"[,;，；、]", val) if x.strip())
            section = "interests"
            continue
        if re.match(r"^(skills?|methods?|techniques?|技能|实验技能|技术)[:：]?\s*", low):
            val = re.split(r"[:：]", ln, maxsplit=1)[1].strip() if (":" in ln or "：" in ln) else ""
            if val:
                skills.extend(x.strip() for x in re.split(r"[,;，；、]", val) if x.strip())
            section = "skills"
            continue
        if re.match(r"^(projects?|grants?|当前项目|科研项目|项目)[:：]?\s*", low):
            val = re.split(r"[:：]", ln, maxsplit=1)[1].strip() if (":" in ln or "：" in ln) else ""
            if val:
                projects.append(val[:300])
            section = "projects"
            continue
        if re.match(r"^(education|background|experience|教育背景|工作经历|学术背景|履历)[:：]?\s*", low):
            val = re.split(r"[:：]", ln, maxsplit=1)[1].strip() if (":" in ln or "：" in ln) else ""
            if val:
                background.append(val[:300])
            section = "background"
            continue
        if re.match(r"^(publications?|selected\s+publications?|papers?|代表作|发表论文|论文列表|论文)[:：]?\s*$", low):
            section = "publications"
            continue
        if re.match(r"^(languages?|工作语言|语言)[:：]", low):
            languages = re.split(r"[:：]", ln, maxsplit=1)[1].strip()[:120]
            continue

        if section == "publications":
            if len(ln) >= 12:
                publications.append(ln[:600])
            continue
        if section == "interests":
            interests.extend(x.strip() for x in re.split(r"[,;，；、]", ln) if x.strip())
            continue
        if section == "skills":
            skills.extend(x.strip() for x in re.split(r"[,;，；、]", ln) if x.strip())
            continue
        if section == "projects":
            projects.append(ln[:300])
            continue
        if section == "background":
            background.append(ln[:300])
            continue

        if not name and idx < 4 and not re.search(r"http|@|\d{4}-\d{4}|resume|curriculum|^page\s+\d+\b|^---\s*page\s+\d+|^#", low):
            cand = re.sub(r",?\s*(Ph\.?D\.?|M\.?D\.?|Dr\.?|Prof\.?)(?=\s|$|,)", "", ln, flags=re.I).strip(" ,;.-")
            if 2 <= len(cand) <= 60:
                name = cand
                continue
        if not position and not ln.startswith("#") and re.search(r"(professor|postdoc|fellow|scientist|researcher|phd|student|director|pi\b|engineer|clinician|教授|副教授|研究员|副研究员|博士后|博士|硕士|主任|工程师)", low):
            parts = [p.strip() for p in re.split(r"[,，|·]", ln) if p.strip()]
            position = parts[0][:80]
            if not institution:
                for p in parts[1:]:
                    if re.search(r"(university|institute|hospital|college|school|center|centre|lab|biotech|pharma|academy|大学|学院|研究院|研究所|医院|实验室|中心)", p, re.I):
                        institution = p[:120]
                        break
            continue
        if not institution and re.search(r"(university|institute|hospital|college|school|center|centre|academy|大学|学院|研究院|研究所|医院|实验室|中心)", ln, re.I):
            institution = ln[:120]

    first, last = _split_name(name)
    return {
        "name": name[:120],
        "first_name": first[:80],
        "last_name": last[:80],
        "position": position[:80],
        "institution": institution[:120],
        "languages": languages,
        "scholar": scholar_m.group(0).rstrip(".")[:200] if scholar_m else "",
        "orcid": orcid_m.group(0).upper() if orcid_m else "",
        "website": website,
        "interests": list(dict.fromkeys(interests))[:MAX_ITEMS],
        "projects": list(dict.fromkeys(projects))[:MAX_ITEMS],
        "skills": list(dict.fromkeys(skills))[:MAX_ITEMS],
        "background": list(dict.fromkeys(background))[:MAX_ITEMS],
        "publications": list(dict.fromkeys(publications))[:300],
        "source": "resume_local",
    }


def _split_name(name: str) -> tuple[str, str]:
    """(first name, last name) from a full name, for when the model gave none. A Chinese name's family name is its first character."""
    name = name.strip()
    if not name:
        return "", ""
    if CJK_NAME.match(name):
        return name[1:], name[:1]
    parts = name.split()
    if len(parts) == 1:
        return parts[0], ""
    return " ".join(parts[:-1]), parts[-1]


def _short(value: Any, limit: int) -> str:
    return str(value).strip()[:limit] if isinstance(value, str) else ""


def kept_text() -> str:
    """The text of the CV the user chose to keep, so its fields can be filled again. Empty when no CV is kept."""
    try:
        return str(json.loads((CV_DIR / "cv.json").read_text(encoding="utf-8")).get("text") or "")
    except (OSError, ValueError):
        return ""


CV_SUFFIXES = (".pdf", ".docx", ".pptx", ".txt", ".md")
CV_MAX_BYTES = 10 * 1024 * 1024
CV_MAX_CHARS = 20000  # the most text one proposal reads (see resume_proposal)
CV_MODEL_SECONDS = 120  # the longest the model may take on one CV; past this the upload stops waiting and says so


class CvModelTimeout(RuntimeError):
    """The model did not answer in time. The upload reports it instead of waiting without end."""


def read_cv_file(name: str, data: bytes) -> str:
    """The text of an uploaded CV, read the way the agent reads any document (office.read_office). The file is written to a temporary
    folder only while it is read, and removed straight after. Nothing is kept."""
    import tempfile

    from biomni_ui import office

    suffix = Path(name or "").suffix.lower()
    if suffix not in CV_SUFFIXES:
        raise ValueError("Upload a PDF, Word, PowerPoint or text file.")
    if not data:
        raise ValueError("The file is empty.")
    if len(data) > CV_MAX_BYTES:
        raise ValueError("The file is larger than 10 MB.")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / f"cv{suffix}"
        path.write_bytes(data)
        out = office.read_office(str(path), 0, CV_MAX_CHARS)
    if out.startswith(("Could not", "Not supported", "File not found")):
        raise ValueError(out[:200])
    body = out.split("\n\n", 1)[1] if "\n\n" in out else out  # drop the "name (N characters)" line
    body = body.split("\n\n[characters", 1)[0].strip().lstrip("﻿")  # a Notepad byte-order mark is not part of the CV
    if len(body) < 40:
        raise ValueError("No readable text in this file. A scanned PDF needs OCR first.")
    return body


def _ask_model(llm: Any, messages: list[Any], timeout: float | None) -> Any:
    """Ask the model, and stop waiting after `timeout` seconds (the call itself is left to finish in the background)."""
    if timeout is None:
        return llm.invoke(messages)
    import concurrent.futures

    pool = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="cv-model")
    try:
        return pool.submit(llm.invoke, messages).result(timeout=timeout)
    except concurrent.futures.TimeoutError:
        raise CvModelTimeout(f"The model did not finish reading this CV within {int(timeout)} seconds. Try again, or paste the text instead.") from None
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


# ---- the CV the user chose to keep (kept only on request, shown in the profile, and read by the agent) -----------------------------

CV_DIR = STORE.parent / "profile_cv"  # the file itself and cv.json (its text and when it was kept); not part of prefs.json
CV_TEXT_CHARS = 20000  # what is kept of the text
CV_BLOCK_CHARS = 3000  # what each task is given of the CV


def keep_cv(name: str, data: bytes, text: str, now: float | None = None) -> dict[str, Any]:
    """Keep the CV the user chose to save: the file and its text, for the agent to use. A CV kept earlier is replaced."""
    safe = re.sub(r"[^A-Za-z0-9._\u4e00-\u9fff-]+", "_", Path(name).name)[:120] or "cv"
    CV_DIR.mkdir(parents=True, exist_ok=True)
    for old in CV_DIR.glob("*"):
        if old.is_file():
            old.unlink()
    (CV_DIR / safe).write_bytes(data)
    info = {"name": safe, "chars": len(text), "saved_at": time.time() if now is None else now}
    (CV_DIR / "cv.json").write_text(json.dumps({**info, "text": text[:CV_TEXT_CHARS]}, ensure_ascii=False), encoding="utf-8")
    return info


def cv_info() -> dict[str, Any] | None:
    """The kept CV's name, size and date (no text), or None when no CV is kept."""
    try:
        data = json.loads((CV_DIR / "cv.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return {k: data.get(k) for k in ("name", "chars", "saved_at")}


def cv_file() -> Path | None:
    """The kept CV file, for downloading it, or None."""
    info = cv_info()
    if not info or not info.get("name"):
        return None
    path = CV_DIR / str(info["name"])
    return path if path.is_file() else None


def remove_cv() -> None:
    """Forget the kept CV: the file and its text are deleted."""
    if CV_DIR.exists():
        for old in CV_DIR.glob("*"):
            if old.is_file():
                old.unlink()


CV_DIGEST_CHARS = 360  # what a task whose question is not about the user is given of the CV
# A question that is about the user, their work history or a document written for them: the whole CV is useful. Any other question gets the digest.
_ABOUT_THE_USER = prefs.ABOUT_THE_USER


def _tidy_cv(text: str) -> str:
    """A CV taken from a slide deck often has letter-spaced words ("I N T E R V I E W") and runs of blank lines: closed up, they cost a third less."""
    text = re.sub(r"(?<![A-Za-z])((?:[A-Za-z] ){3,}[A-Za-z])(?![A-Za-z])", lambda m: m.group(1).replace(" ", ""), text)
    text = re.sub(r"--- page \d+ ---\n?", "", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def cv_block(question: str | None = None) -> str:
    """What a task is given of the kept CV, so the agent knows the user's background. Empty when no CV is kept. With a `question`, the whole text
    goes only to a question that is about the user (their work, a letter or application written for them); any other question gets a short digest
    (the name and headline), because the whole CV is sent again with every model call and most questions do not need it."""
    try:
        text = str(json.loads((CV_DIR / "cv.json").read_text(encoding="utf-8")).get("text") or "")
    except (OSError, ValueError):
        return ""
    text = _tidy_cv(text)
    if not text:
        return ""
    try:
        mine = prefs.about_the_user(question, prefs.PrefsStore(STORE).load()["profile"]) if question is not None else True
    except Exception:  # the profile cannot be read: the wording alone decides
        mine = bool(question is None or _ABOUT_THE_USER.search(question))
    if not mine:
        digest = text[:CV_DIGEST_CHARS].rsplit("\n", 1)[0] if len(text) > CV_DIGEST_CHARS else text
        return "## About the user (from the CV they kept; the question below does not need more)\n" + digest.strip()
    return "## About the user (from the CV they kept)\n" + text[:CV_BLOCK_CHARS]


def resume_proposal(text: str, llm: Any, timeout: float | None = None) -> dict[str, Any]:
    """What the model finds in a résumé, shaped like the profile form. Nothing is saved: the user reviews it and presses Save."""
    from langchain_core.messages import HumanMessage, SystemMessage

    text = str(text or "").strip()
    if len(text) < 40:
        raise ValueError("Paste the text of the CV (at least a few lines).")
    reply = _ask_model(llm, [SystemMessage(content=RESUME_SYSTEM), HumanMessage(content=text[:20000])], timeout)
    raw = _parse_json(_reply_text(reply))
    name = _short(raw.get("name"), 120)
    first, last = _short(raw.get("first_name"), 80), _short(raw.get("last_name"), 80)
    if not (first or last):
        first, last = _split_name(name)
    proposal: dict[str, Any] = {"name": name, "first_name": first, "last_name": last}
    for key, limit in (("position", 80), ("institution", 120), ("languages", 120), ("scholar", 200), ("orcid", 40), ("website", 200)):
        proposal[key] = _short(raw.get(key), limit)
    for key in ("interests", "projects", "skills", "background", "publications"):
        value = raw.get(key)
        most_items, most_chars = _limits(key)
        cleaned: list[str] = []
        for x in value if isinstance(value, list) else []:
            s = str(x).strip()[:most_chars]
            if s and s not in cleaned:
                cleaned.append(s)
        proposal[key] = cleaned[:most_items]
    proposal["source"] = "resume"
    return proposal


# ---- what the app has learned (listed, and removable) --------------------------------------------------------------------

def set_learned(topics: list[dict[str, Any]], now: float | None = None) -> None:
    dismissed = set(load()["dismissed"])
    kept = [t for t in topics if t["topic"] not in dismissed][:12]
    _store().save({"profile": {"learned": kept, "learned_at": time.time() if now is None else now}})


def forget_topic(topic: str) -> dict[str, Any]:
    """Remove a learned topic and do not learn it again."""
    key = str(topic or "").strip().lower()[:80]
    if not key:
        raise ValueError("Give the topic to forget.")
    current = load()
    dismissed = list(current["dismissed"])
    if key not in dismissed:
        dismissed = (dismissed + [key])[-100:]
    learned = [t for t in current["learned"] if t["topic"] != key]
    _store().save({"profile": {"learned": learned, "dismissed": dismissed}})
    return load()


def deadline_id(day: str, what: str) -> str:
    return hashlib.sha1(f"{day}|{what}".encode("utf-8")).hexdigest()[:10]
