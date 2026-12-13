"""S7-1: the rules behind the action tiers for shell commands (docs/PERMISSION_TIERS_DESIGN_2026-11-13.md, section 4).

Every shell command the agent runs is decided here before it starts:
- allow: reading and computing, and writing inside the conversation's own folder;
- ask: an upload of a local file to another machine, publishing (git push, npm publish, gh release ...), a permanent deletion,
  or a write outside the conversation's folder. In the tiers that ask, nothing can be asked mid-task, so the command is not run
  and the answer says what was not done;
- deny: changes to the system (registry, machine-wide settings, Windows or Program Files folders). No tier allows these.

The tier comes from the saved preferences (ui_data/prefs.json, "action_tier"). manual and auto refuse every ask. full runs the
publishing, upload and outside-folder commands, but a permanent deletion is still refused, because it always needs a yes.

Limits, stated plainly: this reads the command text. It does not see what a script written by the command does, nor the
Python session (the python tool), which is not covered yet. It is a guard against mistakes, not a sandbox (see
SANDBOX_EVALUATION.md). Decisions are appended to ui_data/action_rules.jsonl.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
PREFS = ROOT / "ui_data" / "prefs.json"
LOG = ROOT / "ui_data" / "action_rules.jsonl"
TIERS = ("manual", "auto", "full", "system")
ALLOW, ASK, DENY = "allow", "ask", "deny"

# Upload of a local file to another machine (design section 4: curl -F, scp and the like).
_UPLOAD = re.compile(
    r"(?i)(\bcurl\b[^\n]*?(?:\s-F\b|\s--form\b|\s-T\b|\s--upload-file\b|\s--data-binary\s+@|\s-d\s+@|\s--data\s+@|\s--json\s+@|\s-X\s+(?:PUT|POST)[^\n]*@)"
    r"|\bscp\s|\bsftp\s|\bftp\s|\bnc\s|\brsync\b[^\n]*:|\bwget\b[^\n]*--post-file)"
)
# Publishing: sends work outside the machine.
_PUBLISH = re.compile(r"(?i)(\bgit\s+push\b|\bnpm\s+publish\b|\btwine\s+upload\b|\bdocker\s+push\b|\bgh\s+(?:release|gist|pr|issue)\s+create\b)")
# Permanent deletion: needs a yes in every tier. Recursive or single-file, both count.
_DELETE = re.compile(r"(?i)((?:^|[;&|(\s])(?:rm|del|erase|rmdir|unlink|shred)\s|\bRemove-Item\b)")
# Changes to the system: no tier allows them.
_SYSTEM = re.compile(r"(?i)(\breg\s+(?:add|delete|import)\b|\bsetx?\s+/m\b|\bnet\s+(?:user|localgroup)\b|\bschtasks\b|\bsc\s+(?:create|config|delete)\b|\bbcdedit\b|\bdiskpart\b)")
# Write targets: `>`, `>>`, Out-File, Set-Content, Add-Content, tee.
_TARGET = re.compile(
    r"""(?i)(?:>>?|\bOut-File\s+(?:-FilePath\s+)?|\bSet-Content\s+(?:-Path\s+)?|\bAdd-Content\s+(?:-Path\s+)?|\btee\s+(?:-a\s+)?)\s*["']?([^\s"';|&<>]+)"""
)
_NULL_DEVICES = {"/dev/null", "nul", "NUL", "/dev/stdout", "/dev/stderr"}
_SYSTEM_DIRS = ("/windows", "/program files", "/programdata", "/etc", "/usr", "/system32")  # lower case, after the drive letter is removed


def classify(command: str, workdir: Path | str) -> tuple[str, str]:
    """(ALLOW | ASK | DENY, reason) for one shell command, before any tier is applied."""
    if _SYSTEM.search(command):
        return DENY, "it changes the system (registry, machine-wide settings, accounts or scheduled tasks)"
    for m in _TARGET.finditer(command):
        target = m.group(1).rstrip("/\\")
        if target in _NULL_DEVICES:
            continue
        probe = re.sub(r"^[a-z]:", "", target.lower().replace("\\", "/"))  # the path without its drive letter
        if probe.startswith(_SYSTEM_DIRS) and not _inside(target, workdir):
            return DENY, f"it writes into a system folder ({target})"
    if _UPLOAD.search(command):
        return ASK, "it uploads a local file to another machine"
    if _PUBLISH.search(command):
        return ASK, "it publishes or sends work outside this machine"
    if _DELETE.search(command):
        return ASK, "it permanently deletes files"
    for m in _TARGET.finditer(command):
        target = m.group(1)
        if target in _NULL_DEVICES:
            continue
        if not _inside(target, workdir):
            return ASK, f"it writes outside this conversation's folder ({target})"
    return ALLOW, ""


def _inside(target: str, workdir: Path | str) -> bool:
    """True when the target is inside the folder; a relative target is taken from that folder, so ../ can leave it."""
    try:
        base = Path(workdir).resolve()
        path = Path(target)
        path = path if path.is_absolute() else base / path
        path.resolve().relative_to(base)
        return True
    except (ValueError, OSError):
        return False


def current_tier() -> str:
    """The tier saved in the preferences; auto when nothing is saved or the value is unknown (the default)."""
    try:
        tier = json.loads(PREFS.read_text(encoding="utf-8-sig")).get("prefs", {}).get("action_tier", "auto")
    except (OSError, ValueError, AttributeError):
        return "auto"
    return tier if tier in TIERS else "auto"


def is_system_operator() -> bool:
    """True when the user has enabled OS-level highest-privilege System Operator mode."""
    return current_tier() == "system"


def decide(command: str, workdir: Path | str, tier: str | None = None) -> tuple[str, str]:
    """(ALLOW | DENY, reason) for the tier: what the command may do now."""
    tier = tier if tier in TIERS else current_tier()
    if tier == "system":
        try:
            from biomni_ui.tools import os_operator

            if os_operator.is_paused():
                return DENY, "OS Operator emergency pause is active"
        except Exception:
            pass
        return ALLOW, ""
    decision, reason = classify(command, workdir)
    if decision == ALLOW:
        return ALLOW, ""
    if decision == DENY:
        return DENY, reason
    if tier == "full" and not reason.startswith("it permanently deletes"):
        return ALLOW, ""
    return DENY, reason


def refusal(reason: str, tier: str) -> str:
    """The text the agent sees when a command is not run."""
    return (f"Not run: {reason}. The action tier is '{tier}'. This needs your yes: run it yourself, or change the tier in "
            "Settings → Permissions, then ask again.")


def record(command: str, decision: str, reason: str, tier: str) -> None:
    """Keep the decision in ui_data/action_rules.jsonl (best effort: a failed write never stops a command)."""
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": time.time(), "tier": tier, "decision": decision, "reason": reason, "command": command[:300]}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def gate(command: str, workdir: Path | str, tier: str | None = None) -> dict[str, Any] | None:
    """None when the command may run; otherwise {"tier", "reason", "text"} for the refusal."""
    tier = tier if tier in TIERS else current_tier()
    decision, reason = decide(command, workdir, tier)
    if decision == ALLOW:
        return None
    record(command, decision, reason, tier)
    return {"tier": tier, "reason": reason, "text": refusal(reason, tier)}
