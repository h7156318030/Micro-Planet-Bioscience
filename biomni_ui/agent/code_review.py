"""P1-3: a risk review of Python code before the `python` tool runs it.

action_rules.py judges shell commands; the Python session was not covered. This reads the code (ast, nothing is run) and lists the
steps that cannot be undone or that leave the conversation's folder:

- delete:    os.remove / unlink / rmdir / shutil.rmtree / Path.unlink ... (permanent deletion)
- overwrite: open() for writing, or a save call (to_csv, savefig, write_text ...), whose path is a literal outside the folder
- upload:    requests/httpx post/put with files or data from an open file, scp-style commands
- command:   os.system / subprocess with a literal command that action_rules.classify would hold or refuse
- system:    changes to the registry, accounts, scheduled tasks, or writes into system folders

A finding of kind delete, overwrite, upload or command is shown to the researcher as a permission card before the step runs; without
a yes it is not run. A system change is never run. This is a guard against mistakes, not a sandbox: it cannot see a path that is
only known at run time (a variable), nor what an imported module does. Network access is limited separately (network_policy.py).
Decisions are appended to ui_data/code_review.jsonl.
"""

from __future__ import annotations

import ast
import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from biomni_ui.agent import action_rules

ROOT = Path(__file__).resolve().parent.parent.parent
LOG = ROOT / "ui_data" / "code_review.jsonl"

_DELETE_ATTRS = {"remove", "unlink", "rmdir", "removedirs", "rmtree"}  # `remove` counts only on os (list.remove is harmless)
_DELETE_CALLS = {"os.remove", "os.unlink", "os.rmdir", "os.removedirs", "shutil.rmtree", "send2trash.send2trash", "send2trash"}
_WRITE_MODES = ("w", "a", "x", "+")
_SAVE_ATTRS = {"to_csv", "to_excel", "to_parquet", "to_json", "to_pickle", "savefig", "write_text", "write_bytes", "save", "dump"}
_SHELL_CALLS = {"os.system", "os.popen", "subprocess.run", "subprocess.call", "subprocess.check_call", "subprocess.check_output", "subprocess.Popen"}
_UPLOAD_CALLS = {"requests.post", "requests.put", "httpx.post", "httpx.put", "session.post", "session.put"}


@dataclass(frozen=True)
class Finding:
    kind: str  # delete | overwrite | upload | command | system
    line: int
    detail: str


def _dotted(node: ast.AST) -> str:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def _literal(node: ast.AST | None) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _command_text(node: ast.AST | None) -> str | None:
    """The command of a shell call when it is written out in the code: a string, or a list of strings joined with spaces."""
    text = _literal(node)
    if text is not None:
        return text
    if isinstance(node, (ast.List, ast.Tuple)):
        parts = [_literal(e) for e in node.elts]
        if parts and all(p is not None for p in parts):
            return " ".join(p for p in parts if p is not None)
    return None


def _open_mode(call: ast.Call) -> str:
    mode = _literal(call.args[1]) if len(call.args) > 1 else None
    for kw in call.keywords:
        if kw.arg == "mode":
            mode = _literal(kw.value) or mode
    return mode or "r"


def _outside(path: str, workdir: Path | str) -> bool:
    return not action_rules._inside(path, workdir)


def _system_dir(path: str, workdir: Path | str) -> bool:
    probe = re.sub(r"^[a-z]:", "", path.lower().replace("\\", "/"))
    return probe.startswith(action_rules._SYSTEM_DIRS) and not action_rules._inside(path, workdir)


_R_DELETE = re.compile(r"\b(unlink|file\.remove|file_delete|dir_delete)\s*\(")
_R_SHELL = re.compile(r"""\b(system2?|shell|shell\.exec)\s*\(\s*(?:command\s*=\s*)?(?:(["'])(.*?)\2)?""")
_R_WRITE = re.compile(
    r"""\b(write\.csv|write\.table|write_csv|write_tsv|saveRDS|writeLines|ggsave|png|pdf|jpeg|tiff|svg|save|sink)\s*\([^)\n]*?["']"""
    r"""([A-Za-z]:[\\/][^"']*|/[^"']*|\.\.[\\/][^"']*)["']""")
_R_NETWORK = re.compile(
    r"""(\b(download\.file|install\.packages|install_github|BiocManager::install|curl_download)\s*\(|\b(httr2?|curl|RCurl|jsonlite::fromJSON)\b\s*(::|\()|"""
    r"""\b(read\.csv|read\.table|readLines|read_csv|readRDS|fromJSON|url)\s*\(\s*(?:file\s*=\s*)?["']https?://|\blibrary\s*\(\s*(httr2?|curl|RCurl)\s*\))""")


def network_blocked_r(code: str) -> str | None:
    """Why R code is refused while the network allowlist is on: the allowlist guards the Python session only, and R code that reaches
    the network cannot be held to it. None when the allowlist is off or the code does not reach out."""
    from biomni_ui.core import network_policy

    mode = network_policy.load()["mode"]
    if mode != "off" and _R_NETWORK.search(code):
        return (f"Not run: the network allowlist is on ({mode} mode) and cannot be applied to R, and this R code reaches the network. "
                "Fetch the data with Python (python tool) so the allowlist applies, then analyse it in R from the saved file.")
    return None


def review_r(code: str, workdir: Path | str) -> list[Finding]:
    """R code is read with patterns, not parsed: a best-effort look for the same kinds of step as the Python review."""
    found: list[Finding] = []
    for number, text in enumerate(code.splitlines(), 1):
        if _R_DELETE.search(text):
            found.append(Finding("delete", number, text.strip()[:80]))
        m = _R_SHELL.search(text)
        if m:
            command = m.group(3)
            if command is None:
                found.append(Finding("command", number, "runs a program with a command that is built when the code runs"))
            else:
                decision, reason = action_rules.classify(command, workdir)
                if decision == action_rules.DENY:
                    found.append(Finding("system", number, f"{m.group(1)}: {reason}"))
                elif decision == action_rules.ASK:
                    found.append(Finding("command", number, f"{m.group(1)}: {reason}"))
        w = _R_WRITE.search(text)
        if w:
            target = w.group(2)
            if _system_dir(target, workdir):
                found.append(Finding("system", number, f"writes into a system folder ({target})"))
            elif _outside(target, workdir):
                found.append(Finding("overwrite", number, f"{w.group(1)} writes {target}, outside this conversation's folder"))
    return found


def review(code: str, workdir: Path | str, language: str = "python") -> list[Finding]:
    """The risky steps in the code, in line order. Code that does not parse yields no finding (it will fail on its own)."""
    if language == "r":
        return review_r(code, workdir)
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    found: list[Finding] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = _dotted(node.func)
        line = getattr(node, "lineno", 0)
        attr = node.func.attr if isinstance(node.func, ast.Attribute) else ""
        if name in _DELETE_CALLS or (attr in _DELETE_ATTRS and attr != "remove") or (attr == "remove" and name.startswith("os.")):
            target = _literal(node.args[0]) if node.args else None
            found.append(Finding("delete", line, f"{name or attr}({target!r})" if target else f"{name or attr}(...)"))
            continue
        if name in ("open", "io.open", "codecs.open") and node.args:
            target = _literal(node.args[0])
            mode = _open_mode(node)
            if target is not None and any(m in mode for m in _WRITE_MODES):
                if _system_dir(target, workdir):
                    found.append(Finding("system", line, f"writes into a system folder ({target})"))
                elif _outside(target, workdir):
                    found.append(Finding("overwrite", line, f"opens {target} for writing, outside this conversation's folder"))
            continue
        if attr in _SAVE_ATTRS and node.args:
            target = _literal(node.args[0])
            if target is not None and (Path(target).is_absolute() or ".." in Path(target).parts):
                if _system_dir(target, workdir):
                    found.append(Finding("system", line, f"writes into a system folder ({target})"))
                elif _outside(target, workdir):
                    found.append(Finding("overwrite", line, f"{attr}({target!r}) writes outside this conversation's folder"))
            continue
        if name in _SHELL_CALLS and node.args:
            command = _command_text(node.args[0])
            if command is not None:
                decision, reason = action_rules.classify(command, workdir)
                if decision == action_rules.DENY:
                    found.append(Finding("system", line, f"{name}: {reason}"))
                elif decision == action_rules.ASK:
                    found.append(Finding("command", line, f"{name}: {reason}"))
            continue
        if name in _UPLOAD_CALLS and any(kw.arg == "files" for kw in node.keywords):
            found.append(Finding("upload", line, f"{name} sends a local file to another machine"))
    found.sort(key=lambda f: (f.line, f.kind))
    return found


def summary(findings: list[Finding]) -> str:
    """One line for the permission card."""
    return "; ".join(f"line {f.line}: {f.detail}" for f in findings[:3]) + (f" (+{len(findings) - 3} more)" if len(findings) > 3 else "")


def _record(code: str, findings: list[Finding], verdict: str) -> None:
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": time.time(), "verdict": verdict, "findings": [f.__dict__ for f in findings], "code": code[:300]}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def recent(limit: int = 100, log: Path | None = None) -> dict:
    """The newest decisions first: {"entries": [{ts, verdict, findings [{kind, line, detail}], code}], "total": n}. Read-only; a missing
    or half-written file gives fewer rows, never an error."""
    path = log or LOG
    rows: list[dict] = []
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    rows.append({"ts": float(row.get("ts") or 0), "verdict": str(row.get("verdict", "")),
                                 "findings": [f for f in row.get("findings", []) if isinstance(f, dict)], "code": str(row.get("code", ""))})
    except OSError:
        pass
    rows.reverse()
    return {"entries": rows[: max(1, min(limit, 500))], "total": len(rows)}


def gate(code: str, workdir: Path | str, permit: Callable[[str, str], str] | None = None, call_id: str = "", tier: str | None = None,
         language: str = "python") -> str | None:
    """None when the code may run; otherwise the text the agent sees in place of the step's output.

    - A system change is refused in every tier.
    - Anything else risky asks the researcher (a permission card, once or deny) when a question can be asked. With nobody to ask, the
      tier decides as it does for shell commands: only the full tier lets publishing, upload and outside writes through, and a
      permanent deletion is never let through without a yes."""
    if language == "r":
        blocked = network_blocked_r(code)
        if blocked:
            _record(code, [], "refused (network allowlist)")
            return blocked
    findings = review(code, workdir, language)
    if not findings:
        return None
    tier = tier if tier in action_rules.TIERS else action_rules.current_tier()
    if tier == "system":
        _record(code, findings, "allow (system tier)")
        return None
    system = [f for f in findings if f.kind == "system"]
    if system:
        _record(code, findings, "refused")
        return f"Not run: this code changes the system ({summary(system)}). No setting allows this; do it yourself if it is really needed."
    deletes = [f for f in findings if f.kind == "delete"]
    if tier == "full" and not deletes:  # the full tier lets publishing, upload and outside writes run; a deletion still needs a yes
        _record(code, findings, "allow (full tier)")
        return None
    if permit is not None:
        verdict = permit("Python: " + summary(findings), call_id)
        _record(code, findings, verdict)
        if verdict == "allow":
            return None
        return f"Not run: the researcher did not allow this step ({summary(findings)}). Do not retry it; say what was not done."
    _record(code, findings, "refused")
    return (f"Not run: {summary(findings)}. The action tier is '{tier}' and nobody can be asked now. This needs your yes: run it yourself, "
            "or change the tier in Settings → Permissions, then ask again.")

