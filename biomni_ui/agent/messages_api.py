"""P2-1: one streamed call to an Anthropic Messages endpoint (POST {base}/messages), with tool use.

Same contract as chat_api.call_chat: the loop speaks in items (messages, function calls, function call outputs); this module turns them
into Messages blocks, makes one call, and turns the reply back into items, so the same loop, tools and prompt run on Claude models
through the native protocol (tool use, thinking) and not through a compatibility layer.

How the item shapes map:
- instructions -> the top-level `system`; a system-role item is folded into it (Messages has no system role);
- assistant message + function calls -> one assistant message: text block, then tool_use blocks;
- function call outputs -> tool_result blocks in the next user message (parallel results share one message);
- thinking: a block that comes with a signature is kept as an "anthropic_thinking" item and sent back first in the assistant message, as
  Messages requires when thinking is on and a tool was used. Reasoning text without a signature cannot be sent back and is dropped.

Not tested against the live API in this repository (it needs a key); the mapping is tested against recorded stream shapes.
"""

from __future__ import annotations

import atexit
import copy
import importlib.util
import json
import threading
import time
from typing import Any, Callable

import httpx

_H2_OK = importlib.util.find_spec("h2") is not None
_POOL_LOCK = threading.Lock()
_CLIENTS: dict[int, httpx.Client] = {}


def _get_client(timeout: int) -> httpx.Client:
    """Persistent pooled httpx.Client keyed by timeout (reuses TCP/TLS + HTTP/2 across turns)."""
    with _POOL_LOCK:
        client = _CLIENTS.get(timeout)
        if client is None or client.is_closed:
            client = httpx.Client(
                timeout=httpx.Timeout(timeout, connect=30),
                limits=httpx.Limits(max_connections=20, max_keepalive_connections=10, keepalive_expiry=120.0),
                http2=_H2_OK,
            )
            _CLIENTS[timeout] = client
        return client


def _close_clients() -> None:
    with _POOL_LOCK:
        for c in _CLIENTS.values():
            try:
                c.close()
            except Exception:
                pass
        _CLIENTS.clear()


atexit.register(_close_clients)


def apply_cache_breakpoints(
    system: str,
    messages: list[dict[str, Any]],
    fn_tools: list[dict[str, Any]],
) -> tuple[Any, list[dict[str, Any]], list[dict[str, Any]]]:
    """Attach Anthropic ephemeral prompt-cache breakpoints in strict prefix order: tools -> system -> messages."""
    cc = {"type": "ephemeral"}
    tools_out = [dict(t) for t in fn_tools]
    if tools_out:
        tools_out[-1]["cache_control"] = cc

    sys_out: Any = [{"type": "text", "text": system, "cache_control": cc}] if system else ""

    msgs_out = copy.deepcopy(messages)
    # Place a rolling breakpoint on the last non-final message so turns 2..N reuse the entire prefix.
    if len(msgs_out) >= 2:
        target = msgs_out[-2]
        content = target.get("content")
        if isinstance(content, list) and content:
            last_blk = content[-1]
            if isinstance(last_blk, dict):
                last_blk["cache_control"] = cc
        elif isinstance(content, str) and content:
            target["content"] = [{"type": "text", "text": content, "cache_control": cc}]
    return sys_out, msgs_out, tools_out

from biomni_ui.agent.chat_api import ToolsUnsupported, _NO_TOOLS, _text

VERSION = "2023-06-01"
DEFAULT_MAX_TOKENS = 16000


def messages_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Function tools in the Messages shape. A provider-side tool such as the ChatGPT web search has no equivalent here and is dropped."""
    return [{"name": t["name"], "description": t.get("description", ""), "input_schema": t.get("parameters") or {"type": "object", "properties": {}}}
            for t in tools if t.get("type") == "function" and t.get("name")]


def _input(arguments: Any) -> dict[str, Any]:
    try:
        value = json.loads(arguments) if isinstance(arguments, str) else arguments
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def to_messages(instructions: str, items: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    """(system text, messages). Consecutive user turns are merged, and a tool call with no result (or a result with no call) is dropped,
    because Messages refuses both."""
    system = [instructions] if instructions else []
    messages: list[dict[str, Any]] = []
    assistant: list[dict[str, Any]] | None = None

    def flush() -> None:
        nonlocal assistant
        if assistant:
            messages.append({"role": "assistant", "content": assistant})
        assistant = None

    def user_blocks(blocks: list[dict[str, Any]]) -> None:
        if messages and messages[-1]["role"] == "user":
            messages[-1]["content"].extend(blocks)
        else:
            messages.append({"role": "user", "content": list(blocks)})

    for it in items:
        kind = it.get("type")
        if kind == "anthropic_thinking":
            if it.get("signature"):
                assistant = assistant or []
                assistant.append({"type": "thinking", "thinking": str(it.get("thinking") or ""), "signature": it["signature"]})
        elif kind == "message":
            role = it.get("role", "user")
            text = _text(it.get("content")).strip()
            if role == "assistant":
                if text:
                    assistant = assistant or []
                    assistant.append({"type": "text", "text": text})
            elif role == "system":
                if text:
                    system.append(text)
            else:
                flush()
                if text:
                    user_blocks([{"type": "text", "text": text}])
        elif kind == "function_call":
            assistant = assistant or []
            assistant.append({"type": "tool_use", "id": it.get("call_id") or f"call_{len(messages)}", "name": it.get("name", ""), "input": _input(it.get("arguments"))})
        elif kind == "function_call_output":
            flush()
            user_blocks([{"type": "tool_result", "tool_use_id": it.get("call_id"), "content": str(it.get("output", ""))}])
    flush()
    return "\n\n".join(system), _repair(messages)


def _repair(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop the half pairs a stopped task or a trimmed history leaves behind, then make sure the list starts with a user turn."""
    answered = {b.get("tool_use_id") for m in messages if m["role"] == "user" for b in m["content"] if b.get("type") == "tool_result"}
    called = {b.get("id") for m in messages if m["role"] == "assistant" for b in m["content"] if b.get("type") == "tool_use"}
    out: list[dict[str, Any]] = []
    for m in messages:
        if m["role"] == "assistant":
            blocks = [b for b in m["content"] if b.get("type") != "tool_use" or b.get("id") in answered]
            if not any(b.get("type") in ("text", "tool_use") for b in blocks):
                continue
            out.append({"role": "assistant", "content": blocks})
        else:
            blocks = [b for b in m["content"] if b.get("type") != "tool_result" or b.get("tool_use_id") in called]
            if blocks:
                out.append({"role": "user", "content": blocks})
    merged: list[dict[str, Any]] = []
    for m in out:  # two turns of the same role in a row are one turn
        if merged and merged[-1]["role"] == m["role"]:
            merged[-1]["content"] = merged[-1]["content"] + m["content"]
        else:
            merged.append(m)
    while merged and merged[0]["role"] != "user":
        merged.pop(0)
    return merged


def _explain(status: int, text: str) -> str:
    try:
        err = json.loads(text).get("error", {})
        msg = err.get("message") if isinstance(err, dict) else str(err)
    except ValueError:
        msg = text[:300]
    return f"{status}: {str(msg or text)[:300]}"


def call_messages(base_url: str, api_key: str, model: str, instructions: str, items: list[dict[str, Any]], tools: list[dict[str, Any]],
                  on_text: Callable[[str], None] | None = None, extra: dict[str, Any] | None = None, timeout: int = 600,
                  client_factory: Callable[[], httpx.Client] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """One streamed call. Returns (output items, {"seconds", "usage"}) like chat_api.call_chat."""
    extra = dict(extra or {})
    enable_cache = bool(extra.pop("prompt_cache", True))
    system, messages = to_messages(instructions, items)
    fn_tools = messages_tools(tools)
    if enable_cache:
        sys_payload, msg_payload, tools_payload = apply_cache_breakpoints(system, messages, fn_tools)
    else:
        sys_payload, msg_payload, tools_payload = system, messages, fn_tools
    body: dict[str, Any] = {"model": model, "max_tokens": extra.pop("max_tokens", DEFAULT_MAX_TOKENS), "messages": msg_payload, "stream": True}
    if sys_payload:
        body["system"] = sys_payload
    if tools_payload:
        body.update(tools=tools_payload, tool_choice={"type": "auto"})
    body.update(extra)  # for example {"thinking": {"type": "enabled", "budget_tokens": 8000}}
    headers = {"x-api-key": api_key, "anthropic-version": VERSION, "content-type": "application/json", "accept": "text/event-stream"}
    base = base_url.rstrip("/")
    url = base if base.endswith("/messages") else base + "/messages"
    t0 = time.time()
    last: Exception | None = None
    for attempt in range(3):
        blocks: dict[int, dict[str, Any]] = {}
        order: list[int] = []
        usage: dict[str, Any] = {"input_tokens": None, "output_tokens": None, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
        ttft_ms: float | None = None
        try:
            if client_factory is not None:
                with client_factory() as client:
                    stream_ctx = client.stream("POST", url, json=body, headers=headers)
                    with stream_ctx as resp:
                        if resp.status_code != 200:
                            resp.read()
                            detail = _explain(resp.status_code, resp.text)
                            if resp.status_code in (400, 404, 422) and any(w in detail.lower() for w in _NO_TOOLS):
                                raise ToolsUnsupported(detail)
                            if resp.status_code in (429, 500, 502, 503, 504, 529) and attempt < 2:
                                raise ConnectionError(detail)
                            raise RuntimeError(detail)
                        text_so_far = ""
                        for line in resp.iter_lines():
                            if not line.startswith("data:"):
                                continue
                            try:
                                event = json.loads(line[5:].strip())
                            except ValueError:
                                continue
                            kind = event.get("type")
                            if kind == "error":
                                raise RuntimeError(str(event.get("error"))[:300])
                            if kind == "message_start":
                                mu = (event.get("message") or {}).get("usage") or {}
                                usage["input_tokens"] = mu.get("input_tokens")
                                usage["cache_read_input_tokens"] = mu.get("cache_read_input_tokens") or 0
                                usage["cache_creation_input_tokens"] = mu.get("cache_creation_input_tokens") or 0
                            elif kind == "content_block_start":
                                if ttft_ms is None:
                                    ttft_ms = round((time.time() - t0) * 1000.0, 1)
                                i = int(event.get("index") or 0)
                                block = dict(event.get("content_block") or {})
                                blocks[i] = {"type": block.get("type"), "id": block.get("id", ""), "name": block.get("name", ""), "text": block.get("text", ""),
                                             "json": "", "thinking": block.get("thinking", ""), "signature": block.get("signature", "")}
                                order.append(i)
                            elif kind == "content_block_delta":
                                if ttft_ms is None:
                                    ttft_ms = round((time.time() - t0) * 1000.0, 1)
                                i = int(event.get("index") or 0)
                                slot = blocks.setdefault(i, {"type": "text", "id": "", "name": "", "text": "", "json": "", "thinking": "", "signature": ""})
                                delta = event.get("delta") or {}
                                if delta.get("type") == "text_delta":
                                    slot["text"] += delta.get("text", "")
                                    text_so_far = "".join(b["text"] for b in blocks.values() if b["type"] == "text")
                                    if on_text:
                                        on_text(text_so_far)
                                elif delta.get("type") == "input_json_delta":
                                    slot["json"] += delta.get("partial_json", "")
                                elif delta.get("type") == "thinking_delta":
                                    slot["thinking"] += delta.get("thinking", "")
                                elif delta.get("type") == "signature_delta":
                                    slot["signature"] += delta.get("signature", "")
                            elif kind == "message_delta":
                                usage["output_tokens"] = (event.get("usage") or {}).get("output_tokens", usage["output_tokens"])
                            elif kind == "message_stop":
                                break
            else:
                client = _get_client(timeout)
                with client.stream("POST", url, json=body, headers=headers) as resp:
                    if resp.status_code != 200:
                        resp.read()
                        detail = _explain(resp.status_code, resp.text)
                        if resp.status_code in (400, 404, 422) and any(w in detail.lower() for w in _NO_TOOLS):
                            raise ToolsUnsupported(detail)
                        if resp.status_code in (429, 500, 502, 503, 504, 529) and attempt < 2:
                            raise ConnectionError(detail)
                        raise RuntimeError(detail)
                    text_so_far = ""
                    for line in resp.iter_lines():
                        if not line.startswith("data:"):
                            continue
                        try:
                            event = json.loads(line[5:].strip())
                        except ValueError:
                            continue
                        kind = event.get("type")
                        if kind == "error":
                            raise RuntimeError(str(event.get("error"))[:300])
                        if kind == "message_start":
                            mu = (event.get("message") or {}).get("usage") or {}
                            usage["input_tokens"] = mu.get("input_tokens")
                            usage["cache_read_input_tokens"] = mu.get("cache_read_input_tokens") or 0
                            usage["cache_creation_input_tokens"] = mu.get("cache_creation_input_tokens") or 0
                        elif kind == "content_block_start":
                            if ttft_ms is None:
                                ttft_ms = round((time.time() - t0) * 1000.0, 1)
                            i = int(event.get("index") or 0)
                            block = dict(event.get("content_block") or {})
                            blocks[i] = {"type": block.get("type"), "id": block.get("id", ""), "name": block.get("name", ""), "text": block.get("text", ""),
                                         "json": "", "thinking": block.get("thinking", ""), "signature": block.get("signature", "")}
                            order.append(i)
                        elif kind == "content_block_delta":
                            if ttft_ms is None:
                                ttft_ms = round((time.time() - t0) * 1000.0, 1)
                            i = int(event.get("index") or 0)
                            slot = blocks.setdefault(i, {"type": "text", "id": "", "name": "", "text": "", "json": "", "thinking": "", "signature": ""})
                            delta = event.get("delta") or {}
                            if delta.get("type") == "text_delta":
                                slot["text"] += delta.get("text", "")
                                text_so_far = "".join(b["text"] for b in blocks.values() if b["type"] == "text")
                                if on_text:
                                    on_text(text_so_far)
                            elif delta.get("type") == "input_json_delta":
                                slot["json"] += delta.get("partial_json", "")
                            elif delta.get("type") == "thinking_delta":
                                slot["thinking"] += delta.get("thinking", "")
                            elif delta.get("type") == "signature_delta":
                                slot["signature"] += delta.get("signature", "")
                        elif kind == "message_delta":
                            usage["output_tokens"] = (event.get("usage") or {}).get("output_tokens", usage["output_tokens"])
                        elif kind == "message_stop":
                            break
            out: list[dict[str, Any]] = []
            for i in order:
                b = blocks[i]
                if b["type"] == "thinking" and b["signature"]:
                    out.append({"type": "anthropic_thinking", "thinking": b["thinking"], "signature": b["signature"]})
            text = "".join(blocks[i]["text"] for i in order if blocks[i]["type"] == "text")
            if text.strip():
                out.append({"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]})
            for i in order:
                b = blocks[i]
                if b["type"] == "tool_use" and b["name"]:
                    out.append({"type": "function_call", "name": b["name"], "call_id": b["id"] or f"call_{i}_{int(t0)}", "arguments": b["json"] or "{}"})
            try:
                from biomni_ui.core import perf_stats

                perf_stats.record_llm(
                    ttft_ms=ttft_ms,
                    input_tokens=usage.get("input_tokens"),
                    cache_read_tokens=usage.get("cache_read_input_tokens"),
                    cache_creation_tokens=usage.get("cache_creation_input_tokens"),
                )
            except Exception:
                pass
            return out, {"seconds": round(time.time() - t0, 1), "ttft_ms": ttft_ms, "usage": {**usage, "output_tokens_details": {"reasoning_tokens": None}}}
        except (httpx.TransportError, ConnectionError) as e:  # a dropped connection or a busy endpoint: try again
            last = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"Connecting to the model API failed: {type(last).__name__}: {str(last)[:200]}")
