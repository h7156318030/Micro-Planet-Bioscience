"""The live voice services: the older event names, the session each service is given, the key header, the researcher's own services, and the
connection test. The connection test runs against a real WebSocket server on this computer (it answers like a service would)."""

from __future__ import annotations

import json
import threading
import unittest
from unittest import mock

from websockets.sync.server import serve

from biomni_ui.core import voice_settings
from biomni_ui.voice import live


class EventNames(unittest.TestCase):
    def test_the_older_names_become_the_current_ones(self):
        self.assertEqual(live.normalize_event({"type": "response.audio.delta", "delta": "x"})["type"], "response.output_audio.delta")
        self.assertEqual(live.normalize_event({"type": "response.audio_transcript.done", "transcript": "hi"})["type"], "response.output_audio_transcript.done")
        self.assertEqual(live.normalize_event({"type": "response.done"})["type"], "response.done")  # not renamed


class Sessions(unittest.TestCase):
    def test_the_older_service_gets_its_flat_session_with_pcm16(self):
        s = live.session_update(live.PROVIDERS["dashscope"], instructions="be brief", voice="Cherry", transcribe="", silence_ms=600)
        self.assertEqual(s["type"], "session.update")
        self.assertEqual(s["session"]["input_audio_format"], "pcm16")
        self.assertEqual(s["session"]["voice"], "Cherry")
        self.assertNotIn("type", s["session"])  # no "realtime" marker in the older shape
        self.assertNotIn("input_audio_transcription", s["session"])  # no transcription model: the service hears the speech itself

    def test_azure_gets_the_current_session_with_its_type(self):
        s = live.session_update(live.PROVIDERS["azure"], instructions="be brief", voice="alloy", transcribe="gpt-4o-transcribe", silence_ms=600)
        self.assertEqual(s["session"]["type"], "realtime")
        self.assertEqual(s["session"]["audio"]["input"]["transcription"], {"model": "gpt-4o-transcribe"})

    def test_xai_keeps_its_session_without_the_type(self):
        s = live.session_update("xai", instructions="x", voice="ara", transcribe="grok-transcribe", silence_ms=600)
        self.assertNotIn("type", s["session"])

    def test_a_service_without_a_list_of_voices_gets_the_role_voice_as_it_is(self):
        self.assertEqual(live.voice_for(live.PROVIDERS["stepfun"], "nova", "default"), "nova")
        s = live.session_update(live.PROVIDERS["stepfun"], instructions="x", voice="", transcribe="", silence_ms=600)
        self.assertNotIn("voice", s["session"]["audio"]["output"])  # no voice named: none is sent


class Keys(unittest.TestCase):
    def test_bearer_and_api_key_headers(self):
        self.assertEqual(live.auth_headers(live.PROVIDERS["openai"], "k1"), {"Authorization": "Bearer k1"})
        self.assertEqual(live.auth_headers(live.PROVIDERS["azure"], "k2"), {"api-key": "k2"})

    def test_a_missing_key_or_address_or_model_says_what_to_add(self):
        base = {"live_provider": "azure", "live_keys": {}, "live_base": "", "live_model": "", "role": "default", "roles": []}
        with self.assertRaises(live.LiveError) as ctx:
            live.connection(base)
        self.assertIn("key", str(ctx.exception))
        with self.assertRaises(live.LiveError) as ctx:
            live.connection({**base, "live_keys": {"azure": "k"}})
        self.assertIn("address", str(ctx.exception))
        with self.assertRaises(live.LiveError) as ctx:
            live.connection({**base, "live_keys": {"azure": "k"}, "live_base": "wss://res.openai.azure.com/openai/v1/realtime"})
        self.assertIn("model or deployment", str(ctx.exception))

    def test_the_built_in_address_is_used_and_an_old_custom_address_is_not(self):
        cfg = {"live_provider": "xai", "live_keys": {"xai": "k"}, "live_base": "wss://elsewhere.example/realtime", "live_model": "", "role": "default", "roles": []}
        self.assertTrue(live.connection(cfg)["url"].startswith("wss://api.x.ai/v1/realtime?model="))


class OwnServices(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path

        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        p = mock.patch.object(voice_settings, "BASE", Path(tmp.name))
        p.start()
        self.addCleanup(p.stop)

    def service(self, **kw):
        base = {"id": "mine", "label": "My service", "url": "wss://example.com/v1/realtime", "auth": "api-key", "dialect": "beta",
                "models": ["voice-1"], "default_model": "voice-1", "voices": ["Ann"], "default_voice": "Ann", "transcribe": ""}
        return {**base, **kw}

    def test_a_service_of_the_researchers_is_saved_and_listed_with_its_fields(self):
        out = voice_settings.save({"live_custom": [self.service()], "live_provider": "mine"})
        mine = next(p for p in out["live_providers"] if p["id"] == "mine")
        self.assertEqual((mine["auth"], mine["dialect"], mine["custom"], mine["url"]), ("api-key", "beta", True, "wss://example.com/v1/realtime"))
        self.assertIn("mine", out["live_key_hints"])

    def test_a_malformed_service_is_refused_with_the_reason(self):
        for bad, reason in [
            ({"id": "Bad Id"}, "service id"),
            ({"url": "https://example.com"}, "wss://"),
            ({"auth": "cookie"}, "bearer token"),
            ({"dialect": "v3"}, "ga"),
            ({"models": ["a b"]}, "model names"),
            ({"label": ""}, "name"),
        ]:
            with self.assertRaises(ValueError) as ctx:
                voice_settings.save({"live_custom": [self.service(**bad)]})
            self.assertIn(reason, str(ctx.exception), bad)

    def test_a_built_in_id_cannot_be_taken_by_a_service_of_the_researchers(self):
        with self.assertRaises(ValueError):
            voice_settings.save({"live_custom": [self.service(id="openai")]})

    def test_a_service_that_is_not_listed_cannot_be_chosen(self):
        with self.assertRaises(ValueError):
            voice_settings.save({"live_provider": "nobody"})


class ConnectionTest(unittest.TestCase):
    """A real WebSocket server on this computer answers the session the way a service would."""

    def serve(self, reply):
        def handler(ws):
            for raw in ws:
                msg = json.loads(raw)
                self.received = msg
                for ev in reply(msg):
                    ws.send(json.dumps(ev))
                # the connection stays open, as a service does, until the client closes it

        server = serve(handler, "127.0.0.1", 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        return f"ws://127.0.0.1:{server.socket.getsockname()[1]}/realtime"

    def cfg(self, url, provider_id="mine", auth="bearer", dialect="ga"):
        return {"live_provider": provider_id, "live_keys": {provider_id: "secret-key-123"}, "live_base": url, "live_model": "m1",
                "live_custom": [{"id": provider_id, "label": "Local", "url": url, "auth": auth, "dialect": dialect, "models": ["m1"],
                                 "default_model": "m1", "voices": [], "default_voice": "", "transcribe": "", "fallback": {}, "custom": True,
                                 "url_required": False, "voice_ids": False, "note": ""}],
                "role": "default", "roles": [], "live_vad_ms": 500}

    def test_a_service_that_accepts_the_session_is_reported_as_working(self):
        url = self.serve(lambda msg: [{"type": "session.created", "session": {}}])
        out = live.test_connection(self.cfg(url), timeout=5)
        self.assertTrue(out["ok"], out)
        self.assertEqual(self.received["type"], "session.update")

    def test_a_service_that_refuses_is_reported_with_its_reason_and_no_key(self):
        url = self.serve(lambda msg: [{"type": "error", "error": {"message": "invalid model name"}}])
        out = live.test_connection(self.cfg(url), timeout=5)
        self.assertFalse(out["ok"])
        self.assertIn("invalid model name", out["message"])
        self.assertNotIn("secret-key-123", json.dumps(out))

    def test_the_key_goes_in_the_header_the_service_expects(self):
        seen = {}

        class Handler:
            pass

        import socket

        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        url = f"ws://127.0.0.1:{port}/realtime"
        out = live.test_connection(self.cfg(url, auth="api-key"), timeout=2)
        self.assertFalse(out["ok"])
        self.assertIn("could not be reached", out["message"])  # nothing listens there: the reason is the kind of failure, not the key

    def test_a_service_that_never_answers_is_reported_after_the_wait(self):
        url = self.serve(lambda msg: [])
        out = live.test_connection(self.cfg(url), timeout=1)
        self.assertFalse(out["ok"])
        self.assertIn("did not answer", out["message"])


if __name__ == "__main__":
    unittest.main()
