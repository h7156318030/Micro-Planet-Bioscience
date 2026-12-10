"""P2-1: the one way the loop makes a model call, whatever protocol the endpoint speaks.

    call_turn(base_url, api_key, model, instructions, items, tools, on_text, extra) -> (output items, {"seconds", "usage"})

Three protocols sit behind it, all with the same items in and out:
- "chat"      OpenAI-compatible chat completions (chat_api.py): OpenRouter, DeepSeek, Kimi, GLM, Qwen, local servers ... The default.
- "messages"  Anthropic Messages (messages_api.py): Claude models through the native protocol, with tool use and thinking.
- "responses" OpenAI Responses with an API key (responses_api.py).
(The ChatGPT account backend is a fourth path, native_agent.call_model, chosen by the sign-in and not by an address.)

Which protocol an endpoint uses is chosen by its host, from ui_data/model_protocols.json ({"api.anthropic.com": "messages"}); a host that is
not listed uses "chat", as before, so nothing changes until a host is set. A failure that names the wrong protocol is said plainly.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from biomni_ui.agent import chat_api, messages_api, responses_api

PROTOCOLS = ("chat", "messages", "responses")
FILE = Path(__file__).resolve().parent.parent.parent / "ui_data" / "model_protocols.json"
SUGGESTED = {"api.anthropic.com": "messages"}  # shown in Settings as a hint; never applied unless the researcher saves it


def host_of(base_url: str) -> str:
    return (urlparse(base_url if "://" in base_url else "https://" + base_url).hostname or "").lower()


def load() -> dict[str, str]:
    try:
        data = json.loads(FILE.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return {host_of(str(h)): p for h, p in data.items() if p in PROTOCOLS and host_of(str(h))} if isinstance(data, dict) else {}


def save(mapping: dict[str, str]) -> dict[str, str]:
    clean: dict[str, str] = {}
    for host, proto in mapping.items():
        name = host_of(str(host))
        if not name:
            raise ValueError(f"not a host: {host}")
        if proto not in PROTOCOLS:
            raise ValueError("The protocol must be chat, messages or responses.")
        if proto != "chat":  # chat is the default: only the exceptions are stored
            clean[name] = proto
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(FILE)
    return clean


def protocol_for(base_url: str) -> str:
    return load().get(host_of(base_url), "chat")


def call_turn(base_url: str, api_key: str, model: str, instructions: str, items: list[dict[str, Any]], tools: list[dict[str, Any]],
              on_text: Callable[[str], None] | None = None, extra: dict[str, Any] | None = None, timeout: int = 600,
              client_factory: Callable[..., Any] | None = None, protocol: str | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """One model call on the protocol the endpoint is set to (or the one asked for)."""
    proto = protocol or protocol_for(base_url)
    fn = {"chat": chat_api.call_chat, "messages": messages_api.call_messages, "responses": responses_api.call_responses}.get(proto)
    if fn is None:
        raise ValueError(f"unknown protocol {proto}")
    return fn(base_url, api_key, model, instructions, items, tools, on_text, extra, timeout, client_factory)
