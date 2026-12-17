"""Pluggable ExecutionPort Abstraction for Multi-Harness Delegation (Open-Science delegation/ pattern).

Defaults to Micro-Planet Bioscience's built-in fast multi-model biomedical Harness (`native`),
while detecting locally installed external coding/agent Harnesses (`claude`, `codex`, `pi`, `opencode`)
so power users can optionally delegate isolated sub-tasks without vendor lock-in.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class HarnessPort:
    id: str
    label: str
    binary: str | None
    kind: str  # "builtin" | "external_cli"
    available: bool
    description: str


_EXTERNAL_SPECS = (
    ("claude_code", "Claude Code CLI", "claude", "Delegate deep multi-file coding or analysis tasks to local Claude Code CLI."),
    ("codex_cli", "OpenAI Codex CLI", "codex", "Delegate isolated shell/coding sub-tasks to local OpenAI Codex CLI."),
    ("pi_cli", "Pi Coding Agent", "pi", "Delegate lightweight fast-boot tasks to local Pi agent."),
    ("opencode_cli", "OpenCode CLI", "opencode", "Delegate multi-provider coding sub-tasks to local OpenCode CLI."),
)


def list_execution_ports() -> list[dict[str, Any]]:
    ports: list[HarnessPort] = [
        HarnessPort(
            id="native",
            label="Micro-Planet Native Harness",
            binary=None,
            kind="builtin",
            available=True,
            description="Built-in multi-model biomedical Harness with 4-way parallel connectors, TTL HTTP cache, warm PyKernel, and auto-compaction.",
        )
    ]
    for pid, label, bin_name, desc in _EXTERNAL_SPECS:
        found = shutil.which(bin_name)
        ports.append(
            HarnessPort(
                id=pid,
                label=label,
                binary=found,
                kind="external_cli",
                available=bool(found),
                description=desc,
            )
        )
    return [
        {
            "id": p.id,
            "label": p.label,
            "binary": p.binary,
            "kind": p.kind,
            "available": p.available,
            "description": p.description,
        }
        for p in ports
    ]


def run_external_port(port_id: str, prompt: str, cwd: Path, timeout_s: int = 180) -> dict[str, Any]:
    """Execute a bounded, non-interactive sub-task on a locally installed external Harness CLI."""
    spec = next((s for s in _EXTERNAL_SPECS if s[0] == port_id), None)
    if spec is None:
        raise ValueError(f"Unknown external execution port: {port_id}")
    binary = shutil.which(spec[2])
    if not binary:
        raise RuntimeError(f"External harness '{spec[1]}' ({spec[2]}) is not installed on PATH.")

    if port_id == "claude_code":
        cmd = [binary, "-p", prompt, "--output-format", "text"]
    elif port_id == "codex_cli":
        cmd = [binary, "exec", prompt]
    elif port_id == "pi_cli":
        cmd = [binary, "-p", prompt]
    else:
        cmd = [binary, "run", prompt]

    r = subprocess.run(
        cmd,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_s,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return {
        "port": port_id,
        "exit_code": r.returncode,
        "stdout": (r.stdout or "")[:24_000],
        "stderr": (r.stderr or "")[:4_000],
    }
