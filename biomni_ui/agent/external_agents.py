"""Agent frameworks: the engine that runs a task can be chosen.

The built-in engine is the Self-Bioscience Agent: this app's own loop (native_agent.py), with its libraries, skills, connectors, plan files and track record. When it is not
good enough for a task, a mature coding-agent runtime that is installed on this computer can run the task instead: Claude Agent (Claude Code), Codex, OpenCode, CodeBuddy or
Pi. The choice is in Settings → Agent. Nothing is installed by the app: a framework that is not installed shows how to install it, and "recheck" finds it afterwards.

An external framework runs in its own process in the task's folder, with the question and a short brief of the conversation so far. It does not have this app's libraries,
skills, connectors or track record; it has its own tools. How much it may do follows the action tier of Settings → Permissions: manual (look things up, change nothing),
auto (read and write in the task's folder, run commands except deleting) and full (no permission checks, the framework's own judgement). Its steps are shown in the task like
the built-in agent's. If it cannot start or fails, the task runs on the Self-Bioscience Agent instead and says so.
"""

from __future__ import annotations

import json
import os
import queue
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable

SELF = "self"
SELF_NAME = "Self-Bioscience Agent"

# adapter: "claude" and "codex" read the framework's JSON event stream (steps are shown one by one); "text" runs it in print mode and shows its answer. `verified` says the
# adapter was run against the real program: claude and codex were; the others are written from the programs' documentation and have not been run here.
FRAMEWORKS: list[dict[str, Any]] = [
    {"id": SELF, "name": SELF_NAME, "builtin": True, "vendor": "Self-Bioscience",
     "description": "This app's own agent: its libraries, skills, connectors, plan files and the track record of what works. No installation needed.", "binaries": [], "adapter": "self", "verified": True},
    {"id": "claude", "name": "Claude Agent", "vendor": "Anthropic", "binaries": ["claude"], "adapter": "claude", "verified": True,
     "description": "Anthropic's coding agent for the terminal (Claude Code). It needs to be signed in: run `claude /login` once.", "home": "https://github.com/anthropics/claude-code",
     "install": "npm install -g @anthropic-ai/claude-code", "extra_paths": ["~/.local/bin/claude.exe", "~/.local/bin/claude"]},
    {"id": "codex", "name": "Codex", "vendor": "OpenAI", "binaries": ["codex"], "adapter": "codex", "verified": True,
     "description": "OpenAI's coding agent for the terminal (Codex CLI), signed in with a ChatGPT account or an API key.", "home": "https://github.com/openai/codex",
     "install": "npm install -g @openai/codex"},
    {"id": "hermes", "name": "Hermes", "vendor": "Nous Research", "binaries": ["hermes"], "adapter": "text", "verified": False,
     "description": "Nous Research's Hermes Agent: a tool-calling agent with memory, skills and many toolsets. One-shot mode prints its final answer.",
     "home": "https://github.com/NousResearch/hermes-agent", "install": "See the install guide in the project's README",
     "extra_paths": ["~/AppData/Local/hermes/bin/hermes.exe", "~/.local/bin/hermes"]},
    {"id": "opencode", "name": "OpenCode", "vendor": "Open source", "binaries": ["opencode"], "adapter": "text", "verified": False,
     "description": "An open-source coding agent for the terminal that works with many model providers.", "home": "https://opencode.ai/docs",
     "install": "npm install -g opencode-ai", "text_args": ["run"]},
    {"id": "codebuddy", "name": "CodeBuddy", "vendor": "Tencent", "binaries": ["codebuddy"], "adapter": "text", "verified": False,
     "description": "Tencent's command-line coding agent.", "home": "https://www.codebuddy.ai", "install": "npm install -g @tencent-ai/codebuddy-code", "text_args": ["-p"]},
    {"id": "pi", "name": "Pi", "vendor": "Open source", "binaries": ["pi"], "adapter": "text", "verified": False,
     "description": "A minimal, extensible terminal coding agent.", "home": "https://github.com/badlogic/pi-mono", "install": "npm install -g @mariozechner/pi-coding-agent",
     "text_args": ["-p"]},
]
BY_ID = {f["id"]: f for f in FRAMEWORKS}
SESSIONS_FILE = Path(__file__).resolve().parent.parent.parent / "ui_data" / "external_sessions.json"
RUN_SECONDS = 3600  # an external run that has gone on this long is stopped (a safety net for a hung process; the user's Stop works at any time)
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_CACHE: dict[str, Any] = {"at": 0.0, "rows": None}


def _stop(proc: subprocess.Popen) -> None:
    """Stop a framework and what it started. On Windows a command shim (npm's .cmd) starts node as a child, so only the process tree is really stopped."""
    if proc.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        proc.kill()
    except OSError:
        pass


class ExternalError(RuntimeError):
    """The framework could not run the task; the message says why."""


# ---- finding the programs -------------------------------------------------------------------------------------------------------

def _locate(fw: dict[str, Any]) -> str | None:
    for name in fw.get("binaries", []):
        found = shutil.which(name)
        if found:
            return found
    for raw in fw.get("extra_paths", []):
        p = Path(raw).expanduser()
        if p.is_file():
            return str(p)
    npm = Path(os.environ.get("APPDATA", "")) / "npm"
    for name in fw.get("binaries", []):
        for suffix in (".cmd", ".exe", ""):
            p = npm / f"{name}{suffix}"
            if os.name == "nt" and p.is_file():
                return str(p)
    return None


def _version(path: str) -> str:
    try:
        out = subprocess.run([path, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=12, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        line = (out.stdout or out.stderr or "").strip().splitlines()
        return _ANSI.sub("", line[0]).strip()[:80] if line else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def detect(refresh: bool = False) -> list[dict[str, Any]]:
    """Every framework with whether it is installed here, its version and path, and whether it is the one chosen. Cached for 30 seconds."""
    now = time.time()
    if not refresh and _CACHE["rows"] is not None and now - _CACHE["at"] < 30:
        return _with_selected(_CACHE["rows"])
    rows = []
    for fw in FRAMEWORKS:
        if fw.get("builtin"):
            path, installed, version = "", True, ""
        else:
            path = _locate(fw) or ""
            installed = bool(path)
            version = _version(path) if installed else ""
        rows.append({"id": fw["id"], "name": fw["name"], "vendor": fw["vendor"], "builtin": bool(fw.get("builtin")), "description": fw["description"], "installed": installed,
                     "version": version, "path": path, "home": fw.get("home", ""), "install": fw.get("install", ""), "verified": bool(fw.get("verified")),
                     "adapter": fw["adapter"]})
    _CACHE["rows"], _CACHE["at"] = rows, now
    return _with_selected(rows)


def _with_selected(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    chosen = selected()
    return [{**r, "selected": r["id"] == chosen} for r in rows]


def selected() -> str:
    """The framework chosen in Settings → Agent (ui_data/prefs.json, "agent_framework"); the built-in agent when nothing valid is saved."""
    from biomni_ui.agent import action_rules

    try:
        value = str(json.loads(action_rules.PREFS.read_text(encoding="utf-8-sig")).get("prefs", {}).get("agent_framework", SELF))
    except (OSError, ValueError, AttributeError):
        return SELF
    return value if value in BY_ID else SELF


def tier() -> str:
    from biomni_ui.agent import action_rules

    try:
        value = str(json.loads(action_rules.PREFS.read_text(encoding="utf-8-sig")).get("prefs", {}).get("action_tier", "manual"))
    except (OSError, ValueError, AttributeError):
        return "manual"
    return value if value in ("manual", "auto", "full") else "manual"


# ---- what it may do ---------------------------------------------------------------------------------------------------------------

READ_ONLY_TOOLS = ["Read", "Grep", "Glob", "WebSearch", "WebFetch"]
WRITE_TOOLS = READ_ONLY_TOOLS + ["Edit", "Write", "NotebookEdit", "Bash"]
NEVER = ["Bash(rm:*)", "Bash(rmdir:*)", "Bash(del:*)", "Bash(rd:*)", "Bash(Remove-Item:*)", "Bash(format:*)", "Bash(shutdown:*)", "Bash(mkfs:*)"]


def claude_flags(level: str, bridge: list[str] | None = None) -> list[str]:
    flags = ["-p", "--output-format", "stream-json", "--verbose", *(bridge or [])]
    mcp = ["mcp__biomni"] if bridge else []  # every tool of the app's bridge (which offers the tools the tier allows)
    if level == "full":
        return flags + ["--dangerously-skip-permissions"]
    if level == "auto":
        return flags + ["--permission-mode", "acceptEdits", "--allowedTools", *WRITE_TOOLS, *mcp, "--disallowedTools", *NEVER]
    return flags + ["--permission-mode", "default", "--allowedTools", *READ_ONLY_TOOLS, *mcp]


def hermes_flags(level: str, cwd: Path, extra: list[str] | None = None) -> list[str]:
    """Hermes' one-shot mode (-z) bypasses its own approval prompts, so the action tier is applied by choosing its toolsets: manual (web, skills and planning only: it looks things
    up and changes nothing), auto (and file operations, but no terminal or code execution, so nothing can run a delete command), full (all its toolsets, and --yolo)."""
    flags = ["--in", str(cwd), *(extra or [])]
    if level == "full":
        return flags + ["--yolo", "-z"]
    return flags + ["-t", "web,skills,todo" if level == "manual" else "web,skills,todo,file", "-z"]


def codex_flags(level: str, cwd: Path, model: str, bridge: list[str] | None = None) -> list[str]:
    sandbox = {"full": "danger-full-access", "auto": "workspace-write"}.get(level, "read-only")
    return ["exec", "--json", "--skip-git-repo-check", "-s", sandbox, "-C", str(cwd), "-m", model, *(bridge or []), "-"]


# ---- the app's own resources, offered through MCP ------------------------------------------------------------------------------------

BRIDGED = ("codex", "claude")  # the frameworks that take an MCP server for one task; the others are told what matches in the prompt only


def bridge_flags(framework: str, level: str, cwd: Path, project: str = "") -> list[str]:
    """The flags that start the app's MCP bridge (bridge_mcp.py) with the framework for this task. Codex takes it as configuration overrides; Claude Code reads a config file,
    which is saved in the task's folder."""
    from biomni_ui.agent import bridge_mcp

    cmd = bridge_mcp.launch_command()
    env = {"BIOMNI_BRIDGE_LEVEL": level, "PYTHONIOENCODING": "utf-8", "BIOMNI_BRIDGE_PROJECT": project or "quick"}  # the project's mounts decide which skills and connectors it offers
    if framework == "codex":
        toml_env = "{" + ", ".join(f"{k} = {json.dumps(v)}" for k, v in env.items()) + "}"
        return ["-c", f"mcp_servers.biomni.command={json.dumps(cmd[0])}", "-c", f"mcp_servers.biomni.args={json.dumps(cmd[1:])}", "-c", f"mcp_servers.biomni.env={toml_env}",
                "-c", "mcp_servers.biomni.startup_timeout_sec=90", "-c", "mcp_servers.biomni.tool_timeout_sec=300"]
    if framework == "claude":
        folder = Path(cwd) / "execution_trace"
        folder.mkdir(parents=True, exist_ok=True)
        config = folder / "bridge-mcp.json"
        config.write_text(json.dumps({"mcpServers": {"biomni": {"command": cmd[0], "args": cmd[1:], "env": env}}}), encoding="utf-8")
        return ["--mcp-config", str(config)]
    return []


# ---- reading what a framework prints ----------------------------------------------------------------------------------------------

def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(b.get("text") or "") for b in content if isinstance(b, dict))
    return ""


class ClaudeStream:
    """Claude Code's stream-json: assistant messages (text and tool_use), user messages (tool_result) and a final result."""

    def __init__(self, emit: Callable[[dict[str, Any]], None]) -> None:
        self.emit, self.pending, self.answer, self.session, self.error, self.steps = emit, [], "", "", "", 0
        self.names: dict[str, tuple[str, float]] = {}
        self.usage: dict[str, int] = {}
        self.model = ""

    def feed(self, event: dict[str, Any]) -> None:
        kind = event.get("type")
        if event.get("session_id"):
            self.session = str(event["session_id"])
        if kind == "assistant":
            for block in (event.get("message") or {}).get("content") or []:
                if block.get("type") == "text" and str(block.get("text") or "").strip():
                    self.pending.append(str(block["text"]).strip())
                elif block.get("type") == "tool_use":
                    if self.pending:
                        self.emit({"type": "reasoning", "text": "\n".join(self.pending)})
                        self.pending = []
                    name, args = str(block.get("name") or "tool"), block.get("input") or {}
                    self.names[str(block.get("id"))] = (name, time.time())
                    self.steps += 1
                    if name in ("Bash", "PowerShell"):
                        self.emit({"type": "code", "language": "bash", "code": str(args.get("command") or "")})
                    else:
                        shown = {k: (v if len(str(v)) < 300 else str(v)[:300] + "…") for k, v in args.items()}
                        self.emit({"type": "code", "language": "text", "code": f"{name}({json.dumps(shown, ensure_ascii=False)})"})
        elif kind == "user":
            for block in (event.get("message") or {}).get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    _, t0 = self.names.get(str(block.get("tool_use_id")), ("", time.time()))
                    self.emit({"type": "observation", "text": _text_of(block.get("content"))[:20000], "files": [], "elapsed": round(time.time() - t0, 2)})
        elif kind == "result":
            u = event.get("usage") or {}
            self.usage = {"input": int(u.get("input_tokens") or 0) + int(u.get("cache_read_input_tokens") or 0) + int(u.get("cache_creation_input_tokens") or 0),
                          "cached": int(u.get("cache_read_input_tokens") or 0), "output": int(u.get("output_tokens") or 0)}
            self.answer = str(event.get("result") or "").strip()
            if event.get("is_error"):
                self.error = self.answer or "The framework reported an error."


class CodexStream:
    """Codex's `exec --json`: thread and turn events, and items (agent_message, reasoning, command_execution, ...)."""

    def __init__(self, emit: Callable[[dict[str, Any]], None]) -> None:
        self.emit, self.answer, self.session, self.error, self.steps = emit, "", "", "", 0
        self.usage: dict[str, int] = {}
        self.model = ""

    def feed(self, event: dict[str, Any]) -> None:
        kind = event.get("type")
        if kind == "thread.started":
            self.session = str(event.get("thread_id") or "")
        elif kind == "turn.completed":
            u = event.get("usage") or {}
            self.usage = {"input": self.usage.get("input", 0) + int(u.get("input_tokens") or 0), "cached": self.usage.get("cached", 0) + int(u.get("cached_input_tokens") or 0),
                          "output": self.usage.get("output", 0) + int(u.get("output_tokens") or 0)}
        elif kind in ("turn.failed", "error"):
            raw = str((event.get("error") or {}).get("message") if kind == "turn.failed" else event.get("message") or "")
            try:
                raw = str(json.loads(raw).get("error", {}).get("message") or raw)
            except (ValueError, AttributeError):
                pass
            self.error = raw[:400] or "The framework reported an error."
        elif kind == "item.completed":
            item = event.get("item") or {}
            itype = item.get("type")
            if itype == "agent_message":
                self.answer = str(item.get("text") or "").strip()
            elif itype == "reasoning" and str(item.get("text") or "").strip():
                self.emit({"type": "reasoning", "text": str(item["text"]).strip()})
            elif itype == "command_execution":
                self.steps += 1
                self.emit({"type": "code", "language": "bash", "code": str(item.get("command") or "")})
                out = str(item.get("aggregated_output") or "")
                code = item.get("exit_code")
                self.emit({"type": "observation", "text": (out + (f"\n(exit code {code})" if code not in (0, None) else ""))[:20000], "files": [], "elapsed": 0})
            elif itype in ("file_change", "mcp_tool_call", "web_search"):
                self.steps += 1
                self.emit({"type": "code", "language": "text", "code": f"{itype}: {json.dumps({k: v for k, v in item.items() if k not in ('id', 'type')}, ensure_ascii=False)[:400]}"})


# ---- running ------------------------------------------------------------------------------------------------------------------------

def _sessions() -> dict[str, str]:
    try:
        data = json.loads(SESSIONS_FILE.read_text(encoding="utf-8"))
        return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def remember_session(conversation_id: str, framework: str, session: str) -> None:
    if not session or not conversation_id:
        return
    data = _sessions()
    data[f"{framework}:{conversation_id}"] = session
    try:
        SESSIONS_FILE.parent.mkdir(parents=True, exist_ok=True)
        SESSIONS_FILE.write_text(json.dumps(data), encoding="utf-8")
    except OSError:
        pass


def build_command(fw: dict[str, Any], path: str, level: str, cwd: Path, model: str, session: str = "", extra: list[str] | None = None,
                  bridge: list[str] | None = None) -> list[str]:
    if fw["adapter"] == "claude":
        cmd = [path, *claude_flags(level, bridge)]
        return cmd + (["--resume", session] if session else [])
    if fw["adapter"] == "codex":
        return [path, *codex_flags(level, cwd, model, bridge)]
    if fw["id"] == "hermes":
        return [path, *hermes_flags(level, cwd, extra)]
    return [path, *fw.get("text_args", ["-p"])]


def run(framework: str, prompt: str, cwd: Path, emit: Callable[[dict[str, Any]], None], cancel: Callable[[], bool], conversation_id: str = "", model: str = "gpt-6-luna",
        level: str | None = None, timeout: float = RUN_SECONDS, project: str = "") -> dict[str, Any]:
    """Run one task on an installed framework. Returns {answer, steps, session}. Raises ExternalError when it cannot run or reports an error.
    Hermes uses the model set in its own configuration; when that model's provider does not answer (a free period that ended, a key that expired), it is run once more with
    this app's model through the OpenAI Codex provider, which this app already uses, and the task says so."""
    # The bridge is an extra: it needs the framework to take its MCP settings in the form this app writes, and a framework that is upgraded can change that. A run that fails for a
    # reason that looks like that (an option or configuration it does not accept, an MCP server that did not start) is run once more without the bridge: the question and what the
    # user's resources say about it are still in the prompt.
    bridge_error = re.compile(r"mcp|unexpected argument|unrecognized|unknown (?:option|flag|argument)|invalid (?:value|config)|config(?:uration)? (?:error|key)|override", re.IGNORECASE)
    try:
        return _run(framework, prompt, cwd, emit, cancel, conversation_id, model, level, timeout, project=project)
    except ExternalError as e:
        if cancel():
            raise
        if framework in BRIDGED and bridge_error.search(str(e)):
            emit({"type": "notice", "text": f"{BY_ID[framework]['name']} did not accept the connection to this app's library and skills ({' '.join(str(e).split())[:120]}). It runs again without it."})
            return _run(framework, prompt, cwd, emit, cancel, conversation_id, model, level, timeout, bridge_on=False, project=project)
        if framework != "hermes" or not re.search(r"provider|didn.t answer|HTTP \d{3}|api key|credential", str(e), re.IGNORECASE):
            raise
        emit({"type": "notice", "text": "Hermes' own model did not answer (" + " ".join(str(e).split())[:160] + "). It runs once more with this app's model through the OpenAI Codex provider."})
        return _run(framework, prompt, cwd, emit, cancel, conversation_id, model, level, timeout, extra=["--provider", "openai-codex", "-m", model], project=project)


def _run(framework: str, prompt: str, cwd: Path, emit: Callable[[dict[str, Any]], None], cancel: Callable[[], bool], conversation_id: str, model: str,
         level: str | None, timeout: float, extra: list[str] | None = None, bridge_on: bool = True, project: str = "") -> dict[str, Any]:
    fw = BY_ID.get(framework)
    if fw is None or fw.get("builtin"):
        raise ExternalError("That is not an external framework.")
    path = _locate(fw)
    if not path:
        raise ExternalError(f"{fw['name']} is not installed on this computer.")
    level = level or tier()
    session = _sessions().get(f"{framework}:{conversation_id}", "") if fw["adapter"] == "claude" else ""
    bridge = None
    if bridge_on and framework in BRIDGED:
        try:
            bridge = bridge_flags(framework, level, cwd, project)
        except Exception:  # noqa: BLE001 - the framework still runs, with the prompt only
            bridge = None
    cmd = build_command(fw, path, level, cwd, model, session, extra, bridge)
    stdin_prompt = fw["adapter"] in ("claude", "codex")
    if not stdin_prompt:
        cmd = cmd + [argument_prompt(path, prompt, cwd)]
    try:
        proc = subprocess.Popen(cmd, cwd=str(cwd), stdin=subprocess.PIPE if stdin_prompt else subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError as e:
        raise ExternalError(f"{fw['name']} could not be started: {e}") from e
    if stdin_prompt and proc.stdin is not None:
        try:
            proc.stdin.write(prompt)
            proc.stdin.close()
        except OSError:
            pass
    lines: queue.Queue[str | None] = queue.Queue()
    errors: list[str] = []  # what the framework wrote on stderr: kept apart from its answer, and shown only when the run fails

    def reader() -> None:
        assert proc.stdout is not None
        for line in proc.stdout:
            lines.put(line)
        lines.put(None)

    def err_reader() -> None:
        assert proc.stderr is not None
        for line in proc.stderr:
            if sum(len(x) for x in errors) < 6000:
                errors.append(_ANSI.sub("", line))

    threading.Thread(target=reader, daemon=True, name=f"{framework}-output").start()
    threading.Thread(target=err_reader, daemon=True, name=f"{framework}-errors").start()
    stream = ClaudeStream(emit) if fw["adapter"] == "claude" else CodexStream(emit) if fw["adapter"] == "codex" else None
    plain: list[str] = []
    started = time.time()
    try:
        while True:
            if cancel():
                _stop(proc)
                raise ExternalError("Stopped.")
            if time.time() - started > timeout:
                _stop(proc)
                raise ExternalError(f"{fw['name']} ran for more than {int(timeout // 60)} minutes and was stopped.")
            try:
                line = lines.get(timeout=0.5)
            except queue.Empty:
                continue
            if line is None:
                break
            if stream is None:
                plain.append(_ANSI.sub("", line))
                continue
            text = line.strip()
            if not text.startswith("{"):
                continue
            try:
                stream.feed(json.loads(text))
            except ValueError:
                continue
    finally:
        _stop(proc)
        try:
            proc.wait(timeout=5)
        except subprocess.SubprocessError:
            pass
        time.sleep(0.05)  # lets the stderr reader take the last lines
        for pipe in (proc.stdout, proc.stderr):
            try:
                if pipe is not None:
                    pipe.close()
            except (OSError, ValueError):
                pass
    said = " ".join("".join(errors).split())[-300:]
    if stream is not None:
        if stream.error:
            raise ExternalError(stream.error)
        if not stream.answer:
            raise ExternalError(f"{fw['name']} finished without an answer." + (f" It said: {said}" if said else ""))
        return {"answer": stream.answer, "steps": stream.steps, "session": stream.session, "usage": stream.usage, "seconds": round(time.time() - started, 1)}
    answer = "".join(plain).strip()
    if not answer or proc.returncode not in (0, None):
        raise ExternalError((answer or f"{fw['name']} exited with code {proc.returncode} and no output." + (f" It said: {said}" if said else ""))[:400])
    return {"answer": answer, "steps": 0, "session": "", "usage": {}, "seconds": round(time.time() - started, 1)}


def argument_prompt(path: str, prompt: str, cwd: Path) -> str:
    """The prompt as one command-line argument. A framework started through a .cmd or .bat shim (how npm installs commands on Windows) goes through cmd.exe, which treats & | % ^ and
    quotes in the text as commands: so the prompt is saved as a file in the task's folder and the argument only says to read it."""
    if not path.lower().endswith((".cmd", ".bat")):
        return prompt
    try:
        folder = Path(cwd) / "execution_trace"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "prompt.md").write_text(prompt, encoding="utf-8")
    except OSError:
        return re.sub(r'[&|<>^%"\r\n]', " ", prompt)[:6000]
    return "Read the file execution_trace/prompt.md in the current folder and do what it asks. It holds the whole task."


def compose_prompt(question: str, brief: str = "", context: str = "") -> str:
    """The question, with what the user's own resources say about it (external_context.py) and a short account of the conversation so far (the framework starts without this
    app's memory)."""
    head = (f"{context.strip()}\n\n" if context.strip() else "") + (f"{brief.strip()}\n\n" if brief.strip() else "")
    return (f"{head}Work in the current folder and save any files you make there. Answer in the language of the question, put the conclusion first, and give a source "
            f"(link, DOI, PMID or file) for every external fact. Do not invent sources.\n\nQuestion:\n{question}")
