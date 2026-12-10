"""Checks a company dossier answer for the fixed fields of the company-dossier skill (T17). Plain text checks, no model.

A field counts as present when its heading (Chinese or English) appears in the answer. The pipeline table must have a
registry-number column. A field may be missing only if the answer says so, so "not found" is required, not silence.
"""

from __future__ import annotations

import re

# (name, headings that count as the field)
FIELDS: list[tuple[str, tuple[str, ...]]] = [
    ("basic information", ("基本信息", "Basic information")),
    ("founders and team", ("创始人", "核心团队", "Founders", "management team", "Leadership")),
    ("financing", ("融资", "Financing", "Funding")),
    ("technology platform", ("技术平台", "技术", "Technology platform", "Platform")),
    ("pipeline", ("管线", "Pipeline")),
    ("partnerships", ("合作", "授权", "Partnerships", "Licensing")),
    ("recent events", ("近期", "重大事项", "Recent", "Timeline")),
    ("information gaps", ("信息缺口", "Information gaps", "Gaps")),
    ("sources", ("来源", "Sources")),
]
REGISTRY_COLUMN = re.compile(r"登记号|NCT\d*|CTR\d*|Registry|Registration", re.I)


def missing(answer: str) -> list[str]:
    """The names of the fields the answer does not show (in the order of FIELDS), plus 'pipeline registry column' when the
    pipeline table has no registry column. An empty list means every field is there."""
    text = answer or ""
    out: list[str] = []
    for name, headings in FIELDS:
        if not any(h.lower() in text.lower() for h in headings):
            out.append(name)
    if "pipeline" not in out and not REGISTRY_COLUMN.search(text):
        out.append("pipeline registry column")
    return out


def uses_dossier(events: list[dict]) -> bool:
    """True when the task loaded the company-dossier skill (a use_skill call naming it, or the skill's file name in a code event)."""
    for e in events:
        if e.get("type") == "code" and "company-dossier" in str(e.get("code") or ""):
            return True
        if e.get("type") == "tool" and "company-dossier" in str(e.get("tool") or "") + str(e.get("text") or ""):
            return True
    return False


def request_text(name_list: list[str]) -> str:
    """The message sent back when fields are missing: say which ones, and what the answer must do instead."""
    shown = ", ".join(name_list)
    return (f"The dossier is missing: {shown}. Add each of these fields. If a field really cannot be found, write 'not found' under it and name "
            "the sources you checked for it. Do not drop a field.")
