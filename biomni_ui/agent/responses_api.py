"""P2-1: one streamed call to an OpenAI Responses endpoint (POST {base}/responses) with an API key, with function calling.

The loop's items already have the Responses shape (that is what the ChatGPT account backend speaks), so this is mostly a pass-through:
the items go in as `input`, the function tools go in flat, and the reply's finished items come back. What it removes: reasoning items
of earlier turns and the loop's own `chat_reasoning` / `anthropic_thinking` items (they belong to other protocols, and a stored
reasoning item cannot be sent back without server-side storage; the call is made with store=false).

Same contract as chat_api.call_chat: returns (output items, {"seconds", "usage"}).
Not tested against the live API in this repository (it needs a key); the mapping is tested against recorded stream shapes.
"""

from __future__ import annotations

import json
import time
from typing import Any, Callable

import httpx

from biomni_ui.agent.chat_api import ToolsUnsupported, _NO_TOOLS, _explain, _text

_DROP = {"reasoning", "chat_reasoning", "anthropic_thinking", "web_search_call"}


def response_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"type": "function", "name": t["name"], "description": t.get("description", ""), "parameters": t.get("parameters") or {"type": "object", "properties": {}}}
            for t in tools if t.get("type") == "function" and t.get("name")]


def to_input(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The items to send: messages, function calls and their outputs, with unanswered calls and orphan outputs removed."""
    kept = [dict(it) for it in items if it.get("type") not in _DROP]
    answered = {it.get("call_id") for it in kept if it.get("type") == "function_call_output"}
    called = {it.get("call_id") for it in kept if it.get("type") == "function_call"}
    out = []
    for it in kept:
        if it.get("type") == "function_call" and it.get("call_id") not in answered:
            continue
        if it.get("type") == "function_call_output" and it.get("call_id") not in called:
            continue
        it.pop("id", None)  # server-side ids refer to stored items; with store=false they would be refused
        it.pop("status", None)
        out.append(it)
    return out


def call_responses(base_url: str, api_key: str, model: str, instructions: str, items: list[dict[str, Any]], tools: list[dict[str, Any]],
                   on_text: Callable[[str], None] | None = None, extra: dict[str, Any] | None = None, timeout: int = 600,
                   client_factory: Callable[[], httpx.Client] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    body: dict[str, Any] = {"model": model, "instructions": instructions, "input": to_input(items), "stream": True, "store": False}
    fn_tools = response_tools(tools)
    if fn_tools:
        body.update(tools=fn_tools, tool_choice="auto")
    body.update(extra or {})  # for example {"reasoning": {"effort": "medium"}}
    from biomni_ui.models.providers import auth_headers

    headers = {**auth_headers(api_key), "Content-Type": "application/json", "Accept": "text/event-stream"}
    base = base_url.rstrip("/")
    url = base if base.endswith("/responses") else base + "/responses"
    t0 = time.time()
    last: Exception | None = None
    for attempt in range(3):
        done: list[dict[str, Any]] = []
        streamed = ""
        usage: dict[str, Any] = {}
        try:
            with (client_factory() if client_factory else httpx.Client(timeout=httpx.Timeout(timeout, connect=30))) as client:
                with client.stream("POST", url, json=body, headers=headers) as resp:
                    if resp.status_code != 200:
                        resp.read()
                        detail = _explain(resp.status_code, resp.text)
                        if resp.status_code in (400, 404, 422) and any(w in detail.lower() for w in _NO_TOOLS):
                            raise ToolsUnsupported(detail)
                        if resp.status_code in (429, 500, 502, 503, 504) and attempt < 2:
                            raise ConnectionError(detail)
                        raise RuntimeError(detail)
                    for line in resp.iter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        try:
                            event = json.loads(data)
                        except ValueError:
                            continue
                        kind = event.get("type")
                        if kind == "response.output_text.delta":
                            streamed += event.get("delta", "")
                            if on_text:
                                on_text(streamed)
                        elif kind == "response.output_item.done":
                            done.append(event.get("item") or {})
                        elif kind in ("response.completed", "response.incomplete"):
                            usage = ((event.get("response") or {}).get("usage")) or {}
                        elif kind in ("response.failed", "error"):
                            err = (event.get("response") or {}).get("error") or event.get("error") or event
                            raise RuntimeError(str(err.get("message") if isinstance(err, dict) else err)[:300])
            out: list[dict[str, Any]] = []
            for it in done:
                if it.get("type") == "message":
                    text = _text([{"text": c.get("text", "")} for c in it.get("content") or [] if c.get("type") == "output_text"])
                    if text.strip():
                        out.append({"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]})
                elif it.get("type") == "function_call" and it.get("name"):
                    out.append({"type": "function_call", "name": it["name"], "call_id": it.get("call_id") or f"call_{len(out)}_{int(t0)}", "arguments": it.get("arguments") or "{}"})
            detail = usage.get("output_tokens_details") or {}
            return out, {"seconds": round(time.time() - t0, 1), "usage": {"input_tokens": usage.get("input_tokens"), "output_tokens": usage.get("output_tokens"),
                                                                           "output_tokens_details": {"reasoning_tokens": detail.get("reasoning_tokens")}}}
        except (httpx.TransportError, ConnectionError) as e:
            last = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"Connecting to the model API failed: {type(last).__name__}: {str(last)[:200]}")
