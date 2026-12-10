"""The agent's own way to change the user's profile (Settings → Profile): the details of the CV, research areas, publications, the modules
the user added and dates the user gave.

The user asks in chat ("my position is now Associate Professor", "add this paper to my publications") and the agent calls `update_profile`
with only the fields that change. Every value goes through `profile.save`, so the same limits and checks as the form apply, and a value
the form would refuse is not saved. The reply shows what changed, so the user can see it. The app's own fields (learned topics, dismissed
ones, the brief settings) are not changed here: they have their own screens.
"""

from __future__ import annotations

import json
from typing import Any

from biomni_ui.core import profile

# The fields the agent may change. Anything else is reported back and left alone.
ALLOWED = (*profile.TEXT_FIELDS, *profile.LIST_FIELDS, "custom_sections", "deadlines")
SHOWN = 3  # entries of a list that the reply names
SHOWN_CHARS = 80  # characters of one value that the reply shows


def _one(value: Any) -> str:
    """One value as text. A module {title, items} shows its title, a deadline {date, what} its description."""
    if isinstance(value, dict):
        value = value.get("title") or value.get("what") or value.get("date") or ""
    s = " ".join(str(value or "").split())
    return s if len(s) <= SHOWN_CHARS else s[: SHOWN_CHARS - 1] + "…"


def _describe(value: Any) -> str:
    """A value for the reply: text as it is, a list as its count and its first entries."""
    if isinstance(value, list):
        if not value:
            return "none"
        n = len(value)
        head = "; ".join(_one(v) for v in value[:SHOWN])
        more = f" (+{n - SHOWN} more)" if n > SHOWN else ""
        return f"{n} {'entry' if n == 1 else 'entries'}: {head}{more}"
    return _one(value) or "empty"


def _parse(fields: Any) -> dict[str, Any] | str:
    """The changes as a dict, or the reason they could not be read."""
    if isinstance(fields, dict):
        return fields
    if not isinstance(fields, str):
        return 'Pass one JSON object with the profile fields that change, for example {"position": "Associate Professor"}.'
    try:
        patch = json.loads(fields)
    except json.JSONDecodeError as e:
        return f'The fields could not be read as JSON ({e.msg} at character {e.pos}). Pass one JSON object, for example {{"position": "Associate Professor"}}.'
    if not isinstance(patch, dict):
        return 'Pass one JSON object with the profile fields that change, for example {"position": "Associate Professor"}.'
    return patch


def update_profile(fields: str) -> str:
    """Change the user's profile. `fields` is one JSON object of the fields that change; a list field replaces the whole list."""
    patch = _parse(fields)
    if isinstance(patch, str):
        return patch
    if not patch:
        return "Nothing to change: pass the profile fields that change."
    refused = sorted(k for k in patch if k not in ALLOWED)
    patch = {k: v for k, v in patch.items() if k in ALLOWED}
    if not patch:
        return f"Not changed: {', '.join(refused)} cannot be set here. The profile fields are: {', '.join(ALLOWED)}."
    before = profile.load()
    try:
        after = profile.save(patch)
    except ValueError as e:
        return f"Not saved, the profile is unchanged: {e}."
    changed = [k for k in patch if before.get(k) != after.get(k)]
    lines: list[str] = []
    if changed:
        lines.append("Profile updated. The next task is given the new details.")
        for k in changed:
            lines.append(f"- {k}: {_describe(before.get(k))} -> {_describe(after.get(k))}")
    else:
        lines.append("Saved. The profile already had these values, so nothing changed.")
    if refused:
        lines.append(f"Not changed (not profile fields): {', '.join(refused)}. Learned topics and the brief settings are changed in Settings.")
    return "\n".join(lines)
