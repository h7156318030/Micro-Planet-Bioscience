"""Who the user is and how they like to work: stored locally, and turned into a short briefing for every new task.

Nothing here is decoration: each field ends up in the text the agent receives (see `briefing`), or changes what the
page does (theme, automatic review).
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from biomni_ui.core.retention import CHOICES as KEEP_CHOICES, DEFAULT as KEEP_DEFAULT  # S6-3: how long the task list keeps conversations in view

# Research areas saved by earlier versions in Chinese map to the English names.
LEGACY_AREAS = {"基因组学": "Genomics", "转录组学": "Transcriptomics", "蛋白质组学": "Proteomics", "结构生物学": "Structural biology", "药物发现": "Drug discovery", "CRISPR / 基因编辑": "CRISPR / gene editing", "人类遗传学": "Human genetics", "免疫学": "Immunology", "神经科学": "Neuroscience", "代谢组学": "Metabolomics", "单细胞": "Single-cell", "临床研究": "Clinical research", "生物信息学": "Bioinformatics", "其他": "Other"}
AREAS = [
    "Genomics", "Transcriptomics", "Proteomics", "Structural biology", "Drug discovery", "CRISPR / gene editing", "Human genetics",
    "Immunology", "Neuroscience", "Metabolomics", "Single-cell", "Clinical research", "Bioinformatics", "Other",
]
LANGUAGES = ("any", "python", "r")
IMAGE_FORMATS = ("any", "png", "svg")
STYLES = ("classic", "modern")
APPEARANCES = ("auto", "light", "dark")
# Colour palettes for the page (the accent and the paper tones; globals.css has the values). "default" is the original look.
BALL_MODES = ("desktop", "page", "off")  # where the floating ball shows: on the whole desktop, only inside the page, or nowhere (Settings → Proactive agent)
CLOSE_ACTIONS = ("ask", "tray", "quit")  # what happens when closing the desktop window: ask every time, minimize to system tray, or quit completely
PALETTES = ("default", "white", "sage", "sea", "rose", "sand", "slate", "teal", "plum", "indigo")
MAX_SECTIONS = 20  # the modules the user adds to the profile
MAX_SECTION_ITEMS = 100
MAX_SECTION_CHARS = 400
# Action tiers (T19, docs/PERMISSION_TIERS_DESIGN_2026-11-13.md). manual: ask before each action that changes something; auto: writes and
# sends are checked by rule, the rest runs; full: no checks. Outward actions and permanent deletes always ask. The setting is stored here
# first; the behaviour follows in the next step of the design.
TIERS = ("manual", "auto", "full", "system")
DEFAULT_TIER = "auto"  # chosen by the user (recommended in the design)

MAX_INSTRUCTIONS = 20
MAX_INSTRUCTION_CHARS = 500
MAX_CONTEXT_CHARS = 4000

BRIEF_DEFAULTS: dict[str, Any] = {"enabled": True, "time": "08:00", "quiet_start": "22:00", "quiet_end": "07:00", "cap": 3,
                                  "prepare_literature": False}

DEFAULTS: dict[str, Any] = {
    # One profile for the whole app: the account fields, what the user is working on, and what the app has learned (see profile.py).
    "profile": {
        "first_name": "", "last_name": "", "institution": "", "position": "",
        "scholar": "", "website": "", "orcid": "", "areas": [],
        "goals": "", "languages": "", "interests": [], "projects": [], "skills": [], "background": [], "publications": [], "deadlines": [],
        "custom_sections": [],  # modules the user added: {title, items}
        "learned": [], "dismissed": [], "learned_at": 0.0, "updated": 0.0,
        "proposed": [], "rejected": [],  # dates found in your conversations, waiting for your yes or no (commitments.py)
    },
    "prefs": {
        "language": "any", "ui_lang": "en", "image_format": "any", "style": "classic", "appearance": "auto", "palette": "default", "action_tier": DEFAULT_TIER, "history_keep": KEEP_DEFAULT,
        "instructions": [], "use_last_results": True, "auto_review": False,
        "agent_framework": "self",  # the engine that runs tasks: the built-in Self-Bioscience Agent, or an installed Claude Agent, Codex, OpenCode, CodeBuddy or Pi (agent/external_agents.py)
        "remove_failed_downloads": False,  # a download that saved an error message under a file's name: kept (the default) or deleted when the task ends (delivery.py)
        "verify_answers": True,  # check cited DOIs and PMIDs, recompute reported statistics, and require the methods to be disclosed (verify.py)
        "brief": dict(BRIEF_DEFAULTS),  # the morning brief (brief.py)
        "proactive": True,  # one switch for everything the app does on its own (Settings → Proactive agent)
        "ball_mode": "desktop",  # BALL_MODES; "off" also switches `proactive` off (they are set together, see server.put_ball)
        "close_action": "ask",  # CLOSE_ACTIONS: ask | tray | quit when clicking the window close button
        "welcome_completed": False,  # shown once on first launch: CV import / smart search profile onboarding (no verification code)
        "notify": {"done": True, "failed": True},  # desktop notices when a task finishes or fails (Settings → Notifications)
    },
}

_TEXT_LIMITS = {"first_name": 40, "last_name": 40, "institution": 120, "position": 80, "scholar": 300, "website": 300, "orcid": 40,
                "goals": 600, "languages": 120}
_LIST_LIMITS = {"interests": (30, 300), "projects": (30, 300), "skills": (30, 300), "background": (30, 300),
                "publications": (300, 600), "dismissed": (100, 80)}  # a publication list is long: its own limits
_CLOCK = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _text(v: Any, limit: int) -> str:
    return " ".join(str(v or "").split())[:limit]


def _sections(value: Any) -> list[dict[str, Any]]:
    """The modules the user added to the profile: each {title, items}. A module with no title is dropped; blank items are dropped."""
    if not isinstance(value, list):
        return []
    out: list[dict[str, Any]] = []
    for s in value[:MAX_SECTIONS]:
        if not isinstance(s, dict):
            continue
        title = _text(s.get("title"), 40)
        if not title:
            continue
        items = _lines(s.get("items"), MAX_SECTION_ITEMS, MAX_SECTION_CHARS)
        out.append({"title": title, "items": items})
    return out


def _lines(v: Any, max_items: int, max_chars: int) -> list[str]:
    if not isinstance(v, list):
        return []
    out = []
    for x in v:
        t = " ".join(str(x or "").split())[:max_chars]
        if t and t not in out:
            out.append(t)
    return out[:max_items]


def _deadlines(value: Any) -> list[dict[str, str]]:
    out = []
    for d in value if isinstance(value, list) else []:
        if not isinstance(d, dict):
            continue
        day = str(d.get("date", "")).strip()
        what = _text(d.get("what"), 200)
        if not _DATE.match(day) or not what:
            continue
        try:
            datetime.strptime(day, "%Y-%m-%d")
        except ValueError:
            continue
        out.append({"id": hashlib.sha1(f"{day}|{what}".encode("utf-8")).hexdigest()[:10], "date": day, "what": what})
    return sorted(out, key=lambda d: d["date"])[:30]


def _proposed(value: Any) -> list[dict[str, Any]]:
    out = []
    for p in value if isinstance(value, list) else []:
        if not isinstance(p, dict):
            continue
        day = str(p.get("date", "")).strip()
        what = _text(p.get("what"), 200)
        if not _DATE.match(day) or not what:
            continue
        try:
            datetime.strptime(day, "%Y-%m-%d")
        except ValueError:
            continue
        out.append({"id": str(p.get("id", ""))[:20], "date": day, "what": what, "task_id": str(p.get("task_id", ""))[:40]})
    return out[:30]


def _learned(value: Any) -> list[dict[str, Any]]:
    out = []
    for t in value if isinstance(value, list) else []:
        if isinstance(t, dict) and str(t.get("topic", "")).strip():
            sources = t.get("sources") if isinstance(t.get("sources"), dict) else {}
            out.append({"topic": _text(t["topic"], 80).lower(), "count": int(t.get("count") or 0),
                        "sources": {str(k): int(v) for k, v in sources.items() if isinstance(v, int)}})
    return out[:12]


def _brief(value: Any) -> dict[str, Any]:
    raw = value if isinstance(value, dict) else {}
    out = dict(BRIEF_DEFAULTS)
    out["enabled"] = bool(raw.get("enabled", out["enabled"]))
    out["prepare_literature"] = bool(raw.get("prepare_literature", out["prepare_literature"]))
    for key in ("time", "quiet_start", "quiet_end"):
        value = str(raw.get(key, out[key]))
        if _CLOCK.match(value):
            out[key] = value
    try:
        out["cap"] = min(10, max(1, int(raw.get("cap", out["cap"]))))
    except (TypeError, ValueError):
        pass
    return out


def _notify(value: Any) -> dict[str, bool]:
    raw = value if isinstance(value, dict) else {}
    return {"done": bool(raw.get("done", True)), "failed": bool(raw.get("failed", True))}


def clean(data: dict[str, Any]) -> dict[str, Any]:
    """Keep only known fields with sane values; anything else in `data` is dropped."""
    profile_in = data.get("profile") if isinstance(data.get("profile"), dict) else {}
    prefs_in = data.get("prefs") if isinstance(data.get("prefs"), dict) else {}
    profile = {k: _text(profile_in.get(k), n) for k, n in _TEXT_LIMITS.items()}
    # the predefined areas and any the user typed in (a research area not on the list is kept as the user wrote it)
    profile["areas"] = [LEGACY_AREAS.get(a, a) for a in _lines(profile_in.get("areas"), 60, 40)]
    profile["custom_sections"] = _sections(profile_in.get("custom_sections"))
    for key, (count, chars) in _LIST_LIMITS.items():
        if key != "dismissed":
            profile[key] = _lines(profile_in.get(key), count, chars)
    profile["dismissed"] = [str(x).strip().lower()[:80] for x in _lines(profile_in.get("dismissed"), 100, 80)]
    profile["deadlines"] = _deadlines(profile_in.get("deadlines"))
    profile["learned"] = _learned(profile_in.get("learned"))
    profile["proposed"] = _proposed(profile_in.get("proposed"))
    profile["rejected"] = [str(x)[:40] for x in _lines(profile_in.get("rejected"), 200, 40)]
    try:
        profile["learned_at"] = float(profile_in.get("learned_at") or 0.0)
        profile["updated"] = float(profile_in.get("updated") or 0.0)
    except (TypeError, ValueError):
        profile["learned_at"] = profile["updated"] = 0.0

    def choice(key: str, allowed: tuple[str, ...]) -> str:
        v = str(prefs_in.get(key, DEFAULTS["prefs"][key])).lower()
        return v if v in allowed else DEFAULTS["prefs"][key]

    prefs = {
        "language": choice("language", LANGUAGES),
        "ui_lang": choice("ui_lang", ("en", "zh")),
        "image_format": choice("image_format", IMAGE_FORMATS),
        "style": choice("style", STYLES),
        "appearance": choice("appearance", APPEARANCES),
        "palette": choice("palette", PALETTES),
        "instructions": _lines(prefs_in.get("instructions"), MAX_INSTRUCTIONS, MAX_INSTRUCTION_CHARS),
        "use_last_results": bool(prefs_in.get("use_last_results", DEFAULTS["prefs"]["use_last_results"])),
        "auto_review": bool(prefs_in.get("auto_review", DEFAULTS["prefs"]["auto_review"])),
        "remove_failed_downloads": bool(prefs_in.get("remove_failed_downloads", DEFAULTS["prefs"]["remove_failed_downloads"])),
        "agent_framework": str(prefs_in.get("agent_framework")) if str(prefs_in.get("agent_framework")) in ("self", "claude", "codex", "hermes", "opencode", "codebuddy", "pi") else "self",
        "verify_answers": bool(prefs_in.get("verify_answers", DEFAULTS["prefs"]["verify_answers"])),
        "brief": _brief(prefs_in.get("brief")),
        "proactive": bool(prefs_in.get("proactive", DEFAULTS["prefs"]["proactive"])),
        "ball_mode": choice("ball_mode", BALL_MODES),
        "close_action": choice("close_action", CLOSE_ACTIONS),
        "welcome_completed": bool(prefs_in.get("welcome_completed", DEFAULTS["prefs"]["welcome_completed"])),
        "action_tier": choice("action_tier", TIERS),
        "history_keep": choice("history_keep", KEEP_CHOICES),
        "notify": _notify(prefs_in.get("notify")),
    }
    return {"profile": profile, "prefs": prefs}


def clean_project_settings(data: dict[str, Any]) -> dict[str, Any]:
    return {
        "context": str(data.get("context") or "").strip()[:MAX_CONTEXT_CHARS],
        "instructions": _lines(data.get("instructions"), MAX_INSTRUCTIONS, MAX_INSTRUCTION_CHARS),
        "skills": _lines(data.get("skills"), 20, 60),
        "files": _lines(data.get("files"), 20, 200),  # upload names the project's tasks can read
        "tools_off": [t for t in dict.fromkeys(str(x) for x in (data.get("tools_off") or [])) if t in _toggleable()][:10],
        "memory_on": bool(data.get("memory_on", True)),  # off: nothing remembered is used in this project's tasks
        "task_mode": clean_task_mode(data.get("task_mode")),  # "" follows the Settings choice; otherwise the project's default for new tasks
        "subagent_count": clean_subagent_count(data.get("subagent_count")),  # None follows the Settings value
        "effort": clean_effort(data.get("effort")),  # "" follows the page's reasoning level
    }


TASK_MODES = ("plan", "ask", "auto")


def clean_task_mode(value: Any) -> str:
    """A task mode the project may set as its default, or "" for none. Anything else is dropped rather than guessed."""
    return value if isinstance(value, str) and value in TASK_MODES else ""


EFFORTS = ("low", "medium", "high", "xhigh", "max")


def clean_effort(value: Any) -> str:
    """A reasoning level the project sets for its tasks, or "" to follow the page."""
    return value if isinstance(value, str) and value in EFFORTS else ""


def clean_subagent_count(value: Any) -> int | None:
    """How many sub-agents run at once by default in the project (1 to 6), or None for the Settings value."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if 1 <= value <= 6 else None


def _toggleable() -> tuple[str, ...]:
    from biomni_ui import agents

    return agents.TOGGLEABLE_TOOLS


class PrefsStore:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()

    def load(self) -> dict[str, Any]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            raw = {}
        return clean(raw if isinstance(raw, dict) else {})

    def save(self, data: dict[str, Any]) -> dict[str, Any]:
        """Save what was sent, and keep what was not sent: a form that knows only some fields (the account form) does not erase the others."""
        with self._lock:
            current = self.load()
            incoming = data if isinstance(data, dict) else {}
            profile_in = incoming.get("profile") if isinstance(incoming.get("profile"), dict) else {}
            prefs_in = incoming.get("prefs") if isinstance(incoming.get("prefs"), dict) else {}
            brief_in = prefs_in.get("brief") if isinstance(prefs_in.get("brief"), dict) else {}
            value = clean({
                "profile": {**current["profile"], **profile_in},
                "prefs": {**current["prefs"], **prefs_in, "brief": {**current["prefs"]["brief"], **brief_in}},
            })
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
        return value


def _upcoming(deadlines: list[dict[str, Any]], today: str) -> list[str]:
    """The dates within the next thirty days, as short phrases with the days left."""
    try:
        base = datetime.strptime(today, "%Y-%m-%d").date()
    except ValueError:
        return []
    out = []
    for d in deadlines:
        try:
            days = (datetime.strptime(str(d.get("date")), "%Y-%m-%d").date() - base).days
        except ValueError:
            continue
        if 0 <= days <= 30:
            out.append(f"{d['date']} {d.get('what', '')} ({days} days)")
    return out


# A question that is about the user, their work history or a document written for them, or that looks a person up (their publications tell people with the same
# name apart): the whole background is useful. Any other question gets the short version, because the background is sent again with every model call.
ABOUT_THE_USER = re.compile(
    r"我的|我是|我在|我有|我做|本人|自己的|简历|履历|经历|背景|申请|面试|推荐信|自我介绍|个人陈述|求职|职位|职业|研究方向|作者|教授|教师|研究者|同名|发表|"
    r"\bmy\b|\bme\b|\bI am\b|\bI'm\b|\bI've\b|resume|CV\b|curriculum|cover letter|personal statement|interview|applicant|application|biosketch|bio\b|"
    r"author|faculty|professor|researcher|publication|h-index",
    re.IGNORECASE,
)


def about_the_user(question: str | None, profile: dict[str, Any] | None = None) -> bool:
    """True when the question is about the user: by its wording, or because it names them (their name as the profile writes it, in either order)."""
    q = question or ""
    if ABOUT_THE_USER.search(q):
        return True
    p = profile or {}
    first, last = str(p.get("first_name") or "").strip(), str(p.get("last_name") or "").strip()
    names = {n for n in (f"{last}{first}", f"{first}{last}", f"{first} {last}", f"{last} {first}") if len(n.strip()) >= 2}
    return any(n.lower() in q.lower() for n in names)


def briefing(prefs: dict[str, Any], project: dict[str, Any] | None = None, recent_files: list[str] | None = None, today: str | None = None,
             question: str | None = None) -> str:
    """The background and preferences the agent should keep in mind, as plain text ("" when there is nothing to say). With a `question` that is not about
    the user, the long background lists (interests, projects, skills, history, publications, extra sections) are left out; the identity line, the
    standing instructions, the habits, the project background and the dates stay."""
    full = question is None or about_the_user(question, prefs["profile"])
    p, f = prefs["profile"], prefs["prefs"]
    today = today or datetime.now().strftime("%Y-%m-%d")
    lines: list[str] = []

    who = []
    name = f"{p['last_name']}{p['first_name']}".strip()
    if name:
        who.append(f"Name {name}")
    for label, key in (("Institution", "institution"), ("Position", "position"), ("ORCID", "orcid"), ("Google Scholar", "scholar"), ("Website", "website")):
        if p[key]:
            who.append(f"{label} {p[key]}")
    if p["areas"]:
        who.append("Research areas " + ", ".join(p["areas"]))
    if who:
        lines.append("User background: " + "; ".join(who) + ". (For example, when looking up an author's papers, this helps tell apart people with the same name.)")

    about = []
    for label, key in (("Goals", "goals"), ("Working languages", "languages")):
        if p.get(key):
            about.append(f"{label}: {p[key]}")
    for label, key in (("Research interests", "interests"), ("Current projects", "projects"), ("Skills and methods", "skills")):
        if full and p.get(key):
            about.append(f"{label}: " + "; ".join(p[key]))
    if full and p.get("background"):
        about.append("Background: " + "; ".join(p["background"][:12]))
    if full and p.get("publications"):  # the first few, so the agent can tell this person's papers from others with the same name
        about.append("Publications (first ones): " + "; ".join(p["publications"][:8]))
    for section in (p.get("custom_sections") or [])[:5] if full else []:  # the modules the user added, the first items of each
        if section.get("items"):
            about.append(f"{section['title']}: " + "; ".join(section["items"][:6]))
    if about:
        lines.append("About the user: " + " | ".join(about) + ".")
    soon = _upcoming(p.get("deadlines") or [], today)
    if soon:
        lines.append("Dates the user is working toward: " + "; ".join(soon) + ". Mention them only when they bear on the question.")

    habits = []
    if f["language"] != "any":
        habits.append(f"When writing code, prefer {'Python' if f['language'] == 'python' else 'R'}")
    if f["image_format"] != "any":
        habits.append(f"When saving images, prefer {f['image_format'].upper()} format")
    if habits:
        lines.append("Working habits: " + "; ".join(habits) + ".")

    if project and project.get("context"):
        lines.append("Project background: " + project["context"])

    rules = [*f["instructions"], *((project or {}).get("instructions") or [])]
    if rules:
        lines.append("Standing instructions (follow them, including requirements on answer format and content):\n" + "\n".join(f"{i}. {r}" for i, r in enumerate(rules, 1)))

    if f["use_last_results"] and recent_files:
        lines.append("Files this project produced earlier: " + ", ".join(recent_files[:8]) + ". Read them only when the user explicitly refers to “the last result”, “the earlier files” or “continue”; "
                     "For a new question, do not read them or treat them as evidence; query again each time.")

    if not lines:
        return ""
    return "The following is background and preferences the user set in Settings. Use the background only when it is relevant to the question, and do not repeat it in the answer. Standing instructions must be followed:\n" + "\n".join(lines)
