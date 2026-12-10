"""What network settings Biomni sees: the proxy variables, with any user name and password in them hidden (G8).

Read-only. Nothing here changes a setting; the proxy is set by the computer or by the user's own environment.
"""

from __future__ import annotations

import re
from typing import Any, Mapping

NAMES = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY")
_CREDENTIALS = re.compile(r"(//)[^/@\s]*@")


def mask(value: str) -> str:
    """The value with any user:password before an @ replaced, so a proxy URL can be shown safely."""
    return _CREDENTIALS.sub(r"\1***@", value)


def proxy_report(env: Mapping[str, str]) -> dict[str, Any]:
    """Each proxy variable (upper or lower case), its masked value or None, and whether any proxy is set."""
    rows = []
    for name in NAMES:
        raw = env.get(name) or env.get(name.lower())
        rows.append({"name": name, "value": mask(raw) if raw else None})
    return {"proxies": rows, "in_use": any(r["value"] for r in rows if r["name"] != "NO_PROXY")}
