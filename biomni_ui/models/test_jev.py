import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import httpx

from biomni_ui.core import classification
from biomni_ui.models import jev


class FakeStore:
    def __init__(self):
        self.data = {"classification": {"api_key": "tsk-test"}}

    def load_json(self, name, base=None):
        return self.data.get(name)

    def save_json(self, name, obj, base=None):
        self.data[name] = obj

    def delete(self, name, base=None):
        self.data.pop(name, None)


def serve(handler):
    """A client whose requests go to `handler(request) -> httpx.Response`."""
    return lambda: httpx.Client(transport=httpx.MockTransport(handler), timeout=2.0)


ANSWERS = {"answers": {"lane": {"type": "choice", "choice": "direct", "confidence": 0.9, "probabilities": {"direct": 0.93, "standard": 0.05, "deep": 0.02}}, "fresh": {"type": "noul", "noul": 0.04}}, "model": "jev-1.14.0", "usage": {"input_tokens": 120, "output_tokens": 12}}


class Client(unittest.TestCase):
    def setUp(self):
        self._store = classification.secrets_store
        classification.secrets_store = FakeStore()
        self._env = os.environ.pop(classification.ENV_KEY, None)
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._log = jev.LOG
        jev.LOG = Path(self.tmp.name) / "classification.jsonl"
        jev.reset()

    def tearDown(self):
        classification.secrets_store = self._store
        jev._client_factory = None
        jev.LOG = self._log
        jev.reset()
        self.tmp.cleanup()
        if self._env is not None:
            os.environ[classification.ENV_KEY] = self._env

    def test_a_request_has_the_documented_shape_and_the_answers_are_returned(self):
        seen = {}

        def handler(request):
            seen["url"] = str(request.url)
            seen["auth"] = request.headers["authorization"]
            seen["body"] = json.loads(request.content)
            return httpx.Response(200, json=ANSWERS)

        jev._client_factory = serve(handler)
        answers = jev.classify("What is a p-value?", {"lane": jev.choice("Which?", {"direct": "a", "standard": "b"}), "fresh": jev.noul("Fresh?")}, purpose="route")
        self.assertEqual(seen["url"], "https://api.typesafe.ai/v1/systemone")
        self.assertEqual(seen["auth"], "Bearer tsk-test")
        self.assertEqual(seen["body"]["model"], "jev-1.14.0")
        self.assertEqual(seen["body"]["state"], "What is a p-value?")
        self.assertEqual(seen["body"]["questions"]["lane"]["type"], "choice")
        self.assertEqual(seen["body"]["questions"]["fresh"], {"type": "noul", "instructions": "Fresh?"})
        self.assertEqual(answers["fresh"]["noul"], 0.04)
        self.assertEqual(jev.stats()["ok"], 1)

    def test_only_the_first_part_of_a_long_message_is_sent(self):
        seen = {}

        def handler(request):
            seen["state"] = json.loads(request.content)["state"]
            return httpx.Response(200, json=ANSWERS)

        jev._client_factory = serve(handler)
        jev.classify("x" * 5000, {"a": jev.noul("?")})
        self.assertEqual(len(seen["state"]), jev.MAX_TEXT)

    def test_the_log_holds_numbers_and_never_the_text(self):
        jev._client_factory = serve(lambda r: httpx.Response(200, json=ANSWERS))
        jev.classify("A SECRET UNPUBLISHED SENTENCE", {"a": jev.noul("?")}, purpose="route")
        jev.mark_decision("route", "direct", "jev")
        raw = jev.LOG.read_text(encoding="utf-8")
        self.assertNotIn("SECRET", raw)
        rows = jev.recent()
        self.assertEqual(rows[0]["decision"], "direct")  # newest first
        self.assertEqual(rows[1]["answers"]["lane"], {"choice": "direct", "p": 0.93})
        self.assertEqual(rows[1]["answers"]["fresh"], 0.04)
        self.assertEqual(rows[1]["model"], "jev-1.14.0")

    def test_a_refused_key_is_a_rejection_and_a_server_error_is_unavailable(self):
        jev._client_factory = serve(lambda r: httpx.Response(401, json={"detail": "bad key"}))
        with self.assertRaises(jev.JevRejected):
            jev.classify("x", {"a": jev.noul("?")})
        jev._client_factory = serve(lambda r: httpx.Response(503, text="down"))
        with self.assertRaises(jev.JevUnavailable):
            jev.classify("x", {"a": jev.noul("?")})

    def test_an_overload_is_asked_once_more_and_can_then_succeed(self):
        calls = []

        def handler(request):
            calls.append(1)
            return httpx.Response(529, headers={"retry-after": "0"}, text="busy") if len(calls) == 1 else httpx.Response(200, json=ANSWERS)

        jev._client_factory = serve(handler)
        self.assertIn("fresh", jev.classify("x", {"a": jev.noul("?")}))
        self.assertEqual(len(calls), 2)

    def test_after_three_failures_in_a_row_the_service_is_left_alone_for_a_while(self):
        calls = []

        def handler(request):
            calls.append(1)
            return httpx.Response(500, text="boom")

        jev._client_factory = serve(handler)
        for _ in range(jev.FAILURES_TO_OPEN):
            with self.assertRaises(jev.JevError):
                jev.classify("x", {"a": jev.noul("?")})
        self.assertFalse(jev.available())
        before = len(calls)
        with self.assertRaises(jev.JevUnavailable):
            jev.classify("x", {"a": jev.noul("?")})
        self.assertEqual(len(calls), before)  # no request was made
        jev.reset()
        self.assertTrue(jev.available())

    def test_a_network_error_and_an_unreadable_answer_are_unavailable(self):
        def broken(request):
            raise httpx.ConnectError("no route")

        jev._client_factory = serve(broken)
        with self.assertRaises(jev.JevUnavailable):
            jev.classify("x", {"a": jev.noul("?")})
        jev._client_factory = serve(lambda r: httpx.Response(200, json={"nope": 1}))
        with self.assertRaises(jev.JevUnavailable):
            jev.classify("x", {"a": jev.noul("?")})

    def test_without_a_key_no_request_is_made(self):
        classification.secrets_store = type("S", (), {"load_json": lambda self, n, base=None: None, "save_json": lambda *a, **k: None, "delete": lambda *a, **k: None})()
        called = []
        jev._client_factory = serve(lambda r: called.append(1) or httpx.Response(200, json=ANSWERS))
        with self.assertRaises(jev.JevUnavailable):
            jev.classify("x", {"a": jev.noul("?")})
        self.assertEqual(called, [])


if __name__ == "__main__":
    unittest.main()
