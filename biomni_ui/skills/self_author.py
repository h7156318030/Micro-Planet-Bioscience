"""L2 Controlled User-Space Self-Authoring (Skills & Custom Python Connectors).

Strictly confined to upgrade-safe user-space directories:
  - Skills:       `ui_data/user_skills/<skill_id>.md`
  - Custom tools: `ui_data/custom_tools/<tool_name>.py`

Every custom Python connector undergoes:
  1. Strict AST safety validation (no subprocess, ctypes, shutil, destructive os ops,
     eval/exec/__import__, or core app source mutation).
  2. Isolated subprocess sandbox self-test (15s timeout, temp cwd) — written to
     active `ui_data/custom_tools/` ONLY if the sandbox test exits 0.
  3. Hot-reload via `mpb.load_custom_tools()` into `mpb.custom.<tool_name>`.
"""

from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
USER_SKILLS_DIR = ROOT / "ui_data" / "user_skills"
CUSTOM_TOOLS_DIR = ROOT / "ui_data" / "custom_tools"
USER_PACKAGES_DIR = ROOT / "ui_data" / "packages"

_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,47}$")
_SKILL_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")

_BLOCKED_MODULES = frozenset({
    "subprocess",
    "ctypes",
    "shutil",
    "pty",
    "signal",
    "multiprocessing",
    "winreg",
    "msvcrt",
    "fcntl",
    "resource",
})

_BLOCKED_CALLS = frozenset({
    "eval",
    "exec",
    "compile",
    "__import__",
})

_BLOCKED_ATTR_CALLS = frozenset({
    ("os", "system"),
    ("os", "popen"),
    ("os", "remove"),
    ("os", "unlink"),
    ("os", "rmdir"),
    ("os", "removedirs"),
    ("os", "rename"),
    ("os", "replace"),
    ("os", "chmod"),
    ("os", "chown"),
    ("os", "kill"),
    ("os", "execv"),
    ("os", "execl"),
    ("os", "spawnl"),
    ("socket", "socket"),
    ("socket", "create_server"),
})


def validate_tool_code(code: str) -> tuple[bool, str]:
    """AST safety validator for user-space custom Python tools."""
    src = str(code or "").strip()
    if not src:
        return False, "Tool code cannot be empty."
    if len(src) > 64_000:
        return False, "Tool code exceeds 64 KB limit."
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        return False, f"SyntaxError at line {e.lineno}: {e.msg}"

    # Collect imported aliases for os / socket / blocked modules
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_mod = alias.name.split(".")[0]
                if root_mod in _BLOCKED_MODULES:
                    return False, f"Blocked module import: {root_mod}"
                aliases[alias.asname or root_mod] = root_mod
        elif isinstance(node, ast.ImportFrom):
            mod = (node.module or "").split(".")[0]
            if mod in _BLOCKED_MODULES:
                return False, f"Blocked module import: {mod}"
            for alias in node.names:
                if mod == "os" and alias.name in ("system", "popen", "remove", "unlink", "rmdir", "removedirs", "kill"):
                    return False, f"Blocked os function import: os.{alias.name}"
                if mod == "socket" and alias.name in ("socket", "create_server"):
                    return False, f"Blocked socket function import: socket.{alias.name}"
                if mod == "builtins" and alias.name in _BLOCKED_CALLS:
                    return False, f"Blocked builtin import: {alias.name}"
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in _BLOCKED_CALLS:
                return False, f"Blocked builtin call: {node.func.id}()"
            if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
                base = aliases.get(node.func.value.id, node.func.value.id)
                if (base, node.func.attr) in _BLOCKED_ATTR_CALLS:
                    return False, f"Blocked call: {base}.{node.func.attr}()"
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            norm = node.value.replace("\\", "/").lower()
            if "biomni_ui/" in norm and ("open(" in src or "write_text" in src or "write_bytes" in src):
                return False, "Custom tools cannot write into core biomni_ui/ source files."

    return True, "ok"


def test_tool_in_sandbox(code: str, tool_name: str, test_code: str = "", timeout_s: int = 15) -> tuple[bool, str]:
    """Write candidate tool to a temp directory and run its test in an isolated subprocess."""
    with tempfile.TemporaryDirectory(prefix="mpb_sandbox_") as tmp:
        tmp_path = Path(tmp)
        mod_file = tmp_path / f"{tool_name}.py"
        mod_file.write_text(code, encoding="utf-8")

        runner = f"import {tool_name}\n"
        if test_code.strip():
            runner += test_code.strip() + "\n"
        else:
            runner += f"print('Loaded', {tool_name}.__name__)\n"
        test_file = tmp_path / "_run_test.py"
        test_file.write_text(runner, encoding="utf-8")

        pp_parts = [str(tmp_path)]
        if USER_PACKAGES_DIR.is_dir():
            pp_parts.append(str(USER_PACKAGES_DIR))
        pp_parts.append(str(ROOT))
        env = {
            **os.environ,
            "PYTHONPATH": os.pathsep.join(pp_parts),
            "PYTHONIOENCODING": "utf-8",
            "PYTHONUTF8": "1",
        }
        try:
            proc = subprocess.run(
                [sys.executable, "-X", "utf8", str(test_file)],
                cwd=str(tmp_path),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=max(2, min(int(timeout_s), 30)),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired:
            return False, f"Sandbox test timed out after {timeout_s}s."
        out = ((proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")).strip()
        if proc.returncode != 0:
            return False, f"Sandbox test failed (exit {proc.returncode}): {out[:800]}"
        return True, out[:800] or "Sandbox test passed."


def author_custom_tool(
    name: str,
    code: str,
    *,
    description: str = "",
    test_code: str = "",
    tools_dir: Path | None = None,
) -> dict[str, Any]:
    """Validate, sandbox-test, save to ui_data/custom_tools/, and hot-load into mpb.custom."""
    tool_name = str(name or "").strip().lower()
    if not _NAME_RE.match(tool_name):
        return {"ok": False, "error": "Tool name must match ^[a-z][a-z0-9_]{1,47}$ (lowercase, letters/digits/underscores)."}

    ok, reason = validate_tool_code(code)
    if not ok:
        return {"ok": False, "stage": "ast_validation", "error": reason}

    if test_code.strip():
        t_ok, t_reason = validate_tool_code(test_code)
        if not t_ok:
            return {"ok": False, "stage": "test_validation", "error": t_reason}

    sb_ok, sb_out = test_tool_in_sandbox(code, tool_name, test_code=test_code)
    if not sb_ok:
        return {"ok": False, "stage": "sandbox_test", "error": sb_out}

    target_dir = tools_dir if tools_dir is not None else CUSTOM_TOOLS_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    header = f'"""Custom user tool: {tool_name}\n{description.strip()}\n"""\n\n' if description.strip() and not code.lstrip().startswith(('"""', "'''")) else ""
    dest = target_dir / f"{tool_name}.py"
    dest.write_text(header + code.strip() + "\n", encoding="utf-8")

    # Hot-reload into mpb SDK in the current process
    loaded: list[str] = []
    try:
        from biomni_ui.tools import mpb_sdk

        loaded = mpb_sdk.load_custom_tools(tools_dir=target_dir)
    except Exception:
        pass

    return {
        "ok": True,
        "kind": "tool",
        "name": tool_name,
        "path": str(dest),
        "sandbox_output": sb_out,
        "usage": f"mpb.custom.{tool_name}",
        "loaded_tools": loaded,
    }


def author_user_skill(
    skill_id: str,
    title: str,
    body: str,
    *,
    description: str = "",
    category: str = "User",
    when_to_use: str = "",
    uses: str = "",
    skills_dir: Path | None = None,
) -> dict[str, Any]:
    """Write a reusable Markdown skill into ui_data/user_skills/ (persists across upgrades)."""
    sid = str(skill_id or "").strip().lower()
    if not _SKILL_ID_RE.match(sid):
        return {"ok": False, "error": "Skill ID must match ^[a-z0-9][a-z0-9_-]{0,47}$."}
    if not str(title or "").strip():
        return {"ok": False, "error": "Skill title cannot be empty."}
    if not str(body or "").strip():
        return {"ok": False, "error": "Skill body cannot be empty."}

    from biomni_ui.skills import skills as _skills

    meta = {
        "title": title.strip(),
        "description": description.strip(),
        "category": category.strip() or "User",
        "when_to_use": when_to_use.strip(),
        "uses": uses.strip(),
        "status": "active",
    }
    target_dir = skills_dir if skills_dir is not None else USER_SKILLS_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    dest = target_dir / f"{sid}.md"
    dest.write_text(_skills.dump(meta, body), encoding="utf-8")
    return {"ok": True, "kind": "skill", "id": sid, "title": title.strip(), "path": str(dest)}


def list_custom_tools(*, tools_dir: Path | None = None) -> list[dict[str, Any]]:
    target_dir = tools_dir if tools_dir is not None else CUSTOM_TOOLS_DIR
    if not target_dir.is_dir():
        return []
    rows: list[dict[str, Any]] = []
    for p in sorted(target_dir.glob("*.py")):
        if p.name.startswith("_"):
            continue
        desc = ""
        try:
            tree = ast.parse(p.read_text(encoding="utf-8", errors="replace"))
            desc = (ast.get_docstring(tree) or "").splitlines()[0].strip()[:180] if ast.get_docstring(tree) else ""
        except Exception:
            pass
        rows.append({
            "name": p.stem,
            "path": str(p),
            "size_bytes": p.stat().st_size,
            "description": desc,
            "usage": f"mpb.custom.{p.stem}",
        })
    return rows


def delete_custom_tool(name: str, *, tools_dir: Path | None = None) -> bool:
    tool_name = str(name or "").strip().lower()
    if not _NAME_RE.match(tool_name):
        return False
    target_dir = tools_dir if tools_dir is not None else CUSTOM_TOOLS_DIR
    dest = target_dir / f"{tool_name}.py"
    if not dest.is_file():
        return False
    dest.unlink()
    try:
        from biomni_ui.tools import mpb_sdk

        mpb_sdk.load_custom_tools(tools_dir=target_dir)
    except Exception:
        pass
    return True
