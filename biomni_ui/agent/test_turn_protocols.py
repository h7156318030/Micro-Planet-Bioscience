import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

from biomni_ui.agent import chat_api, messages_api, responses_api, turn

ITEMS = [
    {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "What is TP53?"}]},
    {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "Checking."}]},
    {"type": "function_call", "name": "lookup_gene", "call_id": "call_a", "arguments": "{\"symbol\":\"TP53\"}"},
    {"type": "function_call_output", "call_id": "call_a", "output": "TP53: tumour protein p53"},
]
TOOLS = [{"type": "function", "name": "lookup_gene", "description": "Look up a gene.",
          "parameters": {"type": "object", "properties": {"symbol": {"type": "string"}}, "required": ["symbol"]}},
         {"type": "web_search"}]


def sse(*events: dict | str) -> bytes:
    return "".join(f"data: {e if isinstance(e, str) else json.dumps(e)}\n\n" for e in events).encode()


CHAT_REPLY = sse(
    {"choices": [{"delta": {"content": "Looking it up."}}]},
    {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "call_1", "function": {"name": "lookup_gene", "arguments": "{\"symbol\":"}}]}}]},
    {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "\"TP53\"}"}}]}}]},
    {"choices": [], "usage": {"prompt_tokens": 11, "completion_tokens": 7}}, "[DONE]")

MESSAGES_REPLY = sse(
    {"type": "message_start", "message": {"usage": {"input_tokens": 11}}},
    {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
    {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Looking it up."}},
    {"type": "content_block_stop", "index": 0},
    {"type": "content_block_start", "index": 1, "content_block": {"type": "tool_use", "id": "toolu_1", "name": "lookup_gene", "input": {}}},
    {"type": "content_block_delta", "index": 1, "delta": {"type": "input_json_delta", "partial_json": "{\"symbol\":"}},
    {"type": "content_block_delta", "index": 1, "delta": {"type": "input_json_delta", "partial_json": "\"TP53\"}"}},
    {"type": "content_block_stop", "index": 1},
    {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 7}},
    {"type": "message_stop"})

RESPONSES_REPLY = sse(
    {"type": "response.output_text.delta", "delta": "Looking it up."},
    {"type": "response.output_item.done", "item": {"type": "reasoning", "id": "rs_1", "summary": []}},
    {"type": "response.output_item.done", "item": {"type": "message", "id": "msg_1", "role": "assistant", "content": [{"type": "output_text", "text": "Looking it up."}]}},
    {"type": "response.output_item.done", "item": {"type": "function_call", "id": "fc_1", "call_id": "call_1", "name": "lookup_gene", "arguments": "{\"symbol\":\"TP53\"}"}},
    {"type": "response.completed", "response": {"usage": {"input_tokens": 11, "output_tokens": 7, "output_tokens_details": {"reasoning_tokens": 3}}}})


def server(reply: bytes, seen: list, status: int = 200):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append({"url": str(request.url), "headers": dict(request.headers), "body": json.loads(request.content)})
        return httpx.Response(status, content=reply, headers={"content-type": "text/event-stream"})
    return lambda: httpx.Client(transport=httpx.MockTransport(handler))


class SameResultOnEveryProtocol(unittest.TestCase):
    """P2-1 acceptance: one task runs on chat completions, Messages and Responses, and the tool call comes out the same."""

    def run_on(self, protocol: str, reply: bytes):
        seen: list = []
        texts: list[str] = []
        out, meta = turn.call_turn("https://example.test/v1", "KEY", "some-model", "Be exact.", ITEMS, TOOLS, texts.append, None,
                                   client_factory=server(reply, seen), protocol=protocol)
        return out, meta, seen[0], texts

    def check_result(self, out, meta, texts):
        message = next(i for i in out if i["type"] == "message")
        call = next(i for i in out if i["type"] == "function_call")
        self.assertEqual(message["content"][0]["text"], "Looking it up.")
        self.assertEqual(call["name"], "lookup_gene")
        self.assertEqual(json.loads(call["arguments"]), {"symbol": "TP53"})
        self.assertTrue(call["call_id"])
        self.assertEqual(meta["usage"]["input_tokens"], 11)
        self.assertEqual(meta["usage"]["output_tokens"], 7)
        self.assertEqual(texts[-1], "Looking it up.")
        self.assertEqual([i["type"] for i in out], ["message", "function_call"])

    def test_chat_completions(self):
        out, meta, req, texts = self.run_on("chat", CHAT_REPLY)
        self.check_result(out, meta, texts)
        self.assertTrue(req["url"].endswith("/v1/chat/completions"))
        self.assertEqual(req["headers"]["authorization"], "Bearer KEY")
        self.assertEqual([m["role"] for m in req["body"]["messages"]], ["system", "user", "assistant", "tool"])

    def test_messages(self):
        out, meta, req, texts = self.run_on("messages", MESSAGES_REPLY)
        self.check_result(out, meta, texts)
        self.assertTrue(req["url"].endswith("/v1/messages"))
        self.assertEqual(req["headers"]["x-api-key"], "KEY")
        self.assertEqual(req["headers"]["anthropic-version"], messages_api.VERSION)
        body = req["body"]
        self.assertEqual(body["system"], [{"type": "text", "text": "Be exact.", "cache_control": {"type": "ephemeral"}}])
        self.assertEqual(body["max_tokens"], messages_api.DEFAULT_MAX_TOKENS)
        self.assertEqual([m["role"] for m in body["messages"]], ["user", "assistant", "user"])
        self.assertEqual([b["type"] for b in body["messages"][1]["content"]], ["text", "tool_use"])
        self.assertEqual(body["messages"][1]["content"][1]["input"], {"symbol": "TP53"})
        self.assertEqual(body["messages"][2]["content"][0]["type"], "tool_result")
        self.assertEqual(body["messages"][2]["content"][0]["tool_use_id"], "call_a")
        self.assertEqual(body["tools"][0]["input_schema"]["required"], ["symbol"])
        self.assertEqual(len(body["tools"]), 1)  # the provider-side web search has no Messages form and is dropped

    def test_responses(self):
        out, meta, req, texts = self.run_on("responses", RESPONSES_REPLY)
        self.check_result(out, meta, texts)
        self.assertTrue(req["url"].endswith("/v1/responses"))
        self.assertEqual(req["headers"]["authorization"], "Bearer KEY")
        body = req["body"]
        self.assertEqual(body["instructions"], "Be exact.")
        self.assertFalse(body["store"])
        self.assertEqual([i["type"] for i in body["input"]], ["message", "message", "function_call", "function_call_output"])
        self.assertEqual(body["tools"], [{"type": "function", "name": "lookup_gene", "description": "Look up a gene.", "parameters": TOOLS[0]["parameters"]}])
        self.assertEqual(meta["usage"]["output_tokens_details"]["reasoning_tokens"], 3)


class MessagesMapping(unittest.TestCase):
    def test_parallel_results_share_one_user_message(self):
        items = [{"type": "message", "role": "user", "content": "go"},
                 {"type": "function_call", "name": "a", "call_id": "1", "arguments": "{}"},
                 {"type": "function_call", "name": "b", "call_id": "2", "arguments": "{}"},
                 {"type": "function_call_output", "call_id": "1", "output": "one"},
                 {"type": "function_call_output", "call_id": "2", "output": "two"}]
        _, messages = messages_api.to_messages("sys", items)
        self.assertEqual([m["role"] for m in messages], ["user", "assistant", "user"])
        self.assertEqual([b["tool_use_id"] for b in messages[2]["content"]], ["1", "2"])

    def test_a_call_with_no_result_and_a_result_with_no_call_are_dropped(self):
        items = [{"type": "message", "role": "user", "content": "go"},
                 {"type": "function_call", "name": "a", "call_id": "1", "arguments": "{}"},
                 {"type": "function_call_output", "call_id": "9", "output": "orphan"},
                 {"type": "message", "role": "user", "content": "still there?"}]
        _, messages = messages_api.to_messages("sys", items)
        self.assertEqual([m["role"] for m in messages], ["user"])
        self.assertEqual([b["text"] for b in messages[0]["content"]], ["go", "still there?"])

    def test_the_list_starts_with_a_user_turn(self):
        _, messages = messages_api.to_messages("sys", [{"type": "message", "role": "assistant", "content": "I began"}, {"type": "message", "role": "user", "content": "hi"}])
        self.assertEqual(messages[0]["role"], "user")

    def test_signed_thinking_goes_back_first_and_unsigned_thinking_is_dropped(self):
        items = [{"type": "message", "role": "user", "content": "go"},
                 {"type": "anthropic_thinking", "thinking": "hmm", "signature": "sig123"},
                 {"type": "chat_reasoning", "text": "unsigned"},
                 {"type": "function_call", "name": "a", "call_id": "1", "arguments": "{}"},
                 {"type": "function_call_output", "call_id": "1", "output": "ok"}]
        _, messages = messages_api.to_messages("sys", items)
        self.assertEqual([b["type"] for b in messages[1]["content"]], ["thinking", "tool_use"])
        self.assertEqual(messages[1]["content"][0]["signature"], "sig123")

    def test_a_system_item_joins_the_system_text(self):
        system, _ = messages_api.to_messages("base", [{"type": "message", "role": "system", "content": "extra rule"}, {"type": "message", "role": "user", "content": "hi"}])
        self.assertEqual(system, "base\n\nextra rule")

    def test_bad_json_arguments_become_an_empty_input(self):
        items = [{"type": "message", "role": "user", "content": "go"}, {"type": "function_call", "name": "a", "call_id": "1", "arguments": "{broken"},
                 {"type": "function_call_output", "call_id": "1", "output": "ok"}]
        _, messages = messages_api.to_messages("", items)
        self.assertEqual(messages[1]["content"][0]["input"], {})

    def test_a_thinking_block_in_the_reply_comes_back_as_an_item(self):
        reply = sse({"type": "message_start", "message": {"usage": {"input_tokens": 5}}},
                    {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": ""}},
                    {"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": "let me see"}},
                    {"type": "content_block_delta", "index": 0, "delta": {"type": "signature_delta", "signature": "sigXYZ"}},
                    {"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": ""}},
                    {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": "Answer."}},
                    {"type": "message_stop"})
        out, _ = messages_api.call_messages("https://x.test/v1", "k", "m", "s", ITEMS[:1], [], None, None, client_factory=server(reply, []))
        self.assertEqual(out[0], {"type": "anthropic_thinking", "thinking": "let me see", "signature": "sigXYZ"})
        self.assertEqual(out[1]["content"][0]["text"], "Answer.")


class ResponsesMapping(unittest.TestCase):
    def test_reasoning_items_and_server_ids_are_not_sent_back(self):
        items = [{"type": "reasoning", "id": "rs_1"}, {"type": "chat_reasoning", "text": "x"},
                 {"type": "message", "role": "user", "id": "m1", "content": [{"type": "input_text", "text": "hi"}]},
                 {"type": "function_call", "id": "fc1", "status": "completed", "call_id": "c1", "name": "a", "arguments": "{}"},
                 {"type": "function_call_output", "call_id": "c1", "output": "ok"},
                 {"type": "function_call", "call_id": "c2", "name": "b", "arguments": "{}"}]
        sent = responses_api.to_input(items)
        self.assertEqual([i["type"] for i in sent], ["message", "function_call", "function_call_output"])
        self.assertNotIn("id", sent[1])
        self.assertNotIn("status", sent[1])

    def test_a_failed_response_raises_with_its_message(self):
        reply = sse({"type": "response.failed", "response": {"error": {"message": "quota exceeded"}}})
        with self.assertRaisesRegex(RuntimeError, "quota exceeded"):
            responses_api.call_responses("https://x.test/v1", "k", "m", "s", ITEMS[:1], [], client_factory=server(reply, []))


class Errors(unittest.TestCase):
    def test_a_model_without_tool_use_raises_the_shared_error_on_every_protocol(self):
        body = json.dumps({"error": {"message": "this model does not support tool use"}}).encode()
        for protocol in ("chat", "messages", "responses"):
            with self.subTest(protocol), self.assertRaises(chat_api.ToolsUnsupported):
                turn.call_turn("https://x.test/v1", "k", "m", "s", ITEMS, TOOLS, client_factory=server(body, [], 400), protocol=protocol)

    def test_a_busy_endpoint_is_retried_and_then_works(self):
        replies = [httpx.Response(529, content=json.dumps({"error": {"message": "overloaded"}}).encode()),
                   httpx.Response(200, content=MESSAGES_REPLY, headers={"content-type": "text/event-stream"})]
        factory = lambda: httpx.Client(transport=httpx.MockTransport(lambda request: replies.pop(0)))  # noqa: E731
        with mock.patch("time.sleep"):
            out, _ = messages_api.call_messages("https://x.test/v1", "k", "m", "s", ITEMS, TOOLS, client_factory=factory)
        self.assertEqual(out[-1]["name"], "lookup_gene")

    def test_an_error_event_in_the_stream_raises(self):
        reply = sse({"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}})
        with self.assertRaisesRegex(RuntimeError, "Overloaded"):
            messages_api.call_messages("https://x.test/v1", "k", "m", "s", ITEMS, [], client_factory=server(reply, []))

    def test_a_url_that_already_ends_in_the_endpoint_is_not_doubled(self):
        seen: list = []
        messages_api.call_messages("https://x.test/v1/messages", "k", "m", "s", ITEMS[:1], [], client_factory=server(MESSAGES_REPLY, seen))
        self.assertTrue(seen[0]["url"].endswith("/v1/messages"))
        self.assertNotIn("/messages/messages", seen[0]["url"])


class Selection(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        patcher = mock.patch.object(turn, "FILE", Path(self._tmp.name) / "p.json")
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self._tmp.cleanup()

    def test_nothing_set_means_chat_completions_for_every_host(self):
        self.assertEqual(turn.protocol_for("https://api.anthropic.com/v1"), "chat")
        self.assertEqual(turn.protocol_for("https://api.deepseek.com/v1"), "chat")

    def test_a_saved_host_uses_its_protocol_and_only_that_host(self):
        turn.save({"https://api.anthropic.com/v1": "messages", "api.openai.com": "responses", "api.groq.com": "chat"})
        self.assertEqual(turn.protocol_for("https://api.anthropic.com/v1"), "messages")
        self.assertEqual(turn.protocol_for("https://api.openai.com/v1"), "responses")
        self.assertEqual(turn.protocol_for("https://api.groq.com/openai/v1"), "chat")
        self.assertNotIn("api.groq.com", turn.load())  # chat is the default: not stored

    def test_a_bad_protocol_or_host_is_refused(self):
        with self.assertRaises(ValueError):
            turn.save({"api.x.com": "soap"})
        with self.assertRaises(ValueError):
            turn.save({"": "chat"})

    def test_call_turn_routes_by_the_saved_protocol(self):
        turn.save({"x.test": "messages"})
        with mock.patch.object(messages_api, "call_messages", return_value=([], {})) as m, mock.patch.object(chat_api, "call_chat", return_value=([], {})) as c:
            turn.call_turn("https://x.test/v1", "k", "m", "s", [], [])
            turn.call_turn("https://other.test/v1", "k", "m", "s", [], [])
        self.assertEqual((m.call_count, c.call_count), (1, 1))

    def test_an_unknown_protocol_is_an_error(self):
        with self.assertRaises(ValueError):
            turn.call_turn("https://x.test/v1", "k", "m", "s", [], [], protocol="soap")


if __name__ == "__main__":
    unittest.main()
