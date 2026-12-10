import base64
import json
import tempfile
import os
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.core import voice_settings as vs
from biomni_ui.models import voice


class FakeReply:
    def __init__(self, status=200, content=b"", body=None):
        self.status_code = status
        self.content = content
        self._body = body if body is not None else {}

    def json(self):
        return self._body


class Settings(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._saved = vs.BASE
        vs.BASE = Path(self._tmp.name) / "secrets"

    def tearDown(self):
        vs.BASE = self._saved
        self._tmp.cleanup()

    def test_the_defaults_are_the_edge_voice_out_and_one_fixed_voice(self):
        cfg = vs.load()
        self.assertEqual((cfg["output"], cfg["input"]), ("edge", "browser"))  # speech out by Microsoft's natural voices (no key); speech in by the browser until the offline pack is installed
        self.assertEqual(cfg["edge_voice"], "zh-CN-XiaoxiaoNeural")
        self.assertEqual([r["id"] for r in cfg["roles"]], ["default"])  # one fixed voice: no speaking roles to choose from
        self.assertEqual(cfg["role"], "default")

    def test_the_key_is_saved_encrypted_and_only_its_end_is_shown(self):
        out = vs.save({"api_key": "sk-test-abcdef1234", "output": "api"})
        self.assertTrue(out["api_key_set"])
        self.assertEqual(out["api_key_hint"], "••••1234")
        self.assertNotIn("sk-test-abcdef1234", json.dumps(out))
        self.assertEqual(vs.load()["api_key"], "sk-test-abcdef1234")
        raw = (Path(self._tmp.name) / "secrets" / "voice.bin").read_bytes()
        self.assertNotIn(b"sk-test-abcdef1234", raw)  # encrypted on disk

    def test_there_is_one_fixed_voice_whatever_roles_are_sent(self):  # the speaking roles were removed: the settings keep one voice
        roles = [{"id": "coach", "name": "Coach", "voice": "fable", "speed": 1.2, "style": "Energetic."}]
        out = vs.save({"roles": roles, "role": "coach"})
        self.assertEqual([r["id"] for r in out["roles"]], ["default"])
        self.assertEqual(vs.role(vs.load())["id"], "default")
        with self.assertRaisesRegex(ValueError, "http"):
            vs.save({"api_base": "ftp://nowhere"})
        with self.assertRaisesRegex(ValueError, "output must be one of"):
            vs.save({"output": "satellite"})
        self.assertEqual(vs.load()["roles"][0]["id"], "default")  # the refused saves changed nothing

    def test_speech_is_requested_with_the_role_voice_speed_and_style(self):
        role = {"voice": "onyx", "speed": 0.9, "style": "Measured."}
        with mock.patch.object(voice.requests, "post", return_value=FakeReply(content=b"ID3mp3")) as post:
            out = voice.speak("https://api.example/v1/", "k-1", "gpt-4o-mini-tts", "Hello there", role)
        self.assertEqual(out, b"ID3mp3")
        url = post.call_args.args[0]
        self.assertEqual(url, "https://api.example/v1/audio/speech")
        body = post.call_args.kwargs["json"]
        self.assertEqual((body["voice"], body["speed"], body["instructions"], body["response_format"]), ("onyx", 0.9, "Measured.", "mp3"))
        self.assertEqual(post.call_args.kwargs["headers"], {"Authorization": "Bearer k-1"})

    def test_the_style_is_only_sent_to_the_speech_models_that_take_one(self):
        with mock.patch.object(voice.requests, "post", return_value=FakeReply(content=b"x")) as post:
            voice.speak("https://a", "k", "tts-1", "Hi", {"voice": "alloy", "speed": 1, "style": "Calm."})
        self.assertNotIn("instructions", post.call_args.kwargs["json"])

    def test_a_refused_speech_request_says_the_status_and_no_key(self):
        with mock.patch.object(voice.requests, "post", return_value=FakeReply(status=401)):
            with self.assertRaises(RuntimeError) as cm:
                voice.speak("https://a", "sk-secret-key", "tts-1", "Hi", {"voice": "alloy", "speed": 1})
        self.assertIn("401", str(cm.exception))
        self.assertNotIn("sk-secret-key", str(cm.exception))

    def test_transcription_posts_the_recording_and_returns_its_text(self):
        with mock.patch.object(voice.requests, "post", return_value=FakeReply(body={"text": " 你好，进度如何？ "})) as post:
            text = voice.transcribe("https://a/v1", "k", "gpt-4o-transcribe", b"audio-bytes", "speech.webm", language="zh")
        self.assertEqual(text, "你好，进度如何？")
        self.assertEqual(post.call_args.args[0], "https://a/v1/audio/transcriptions")
        self.assertEqual(post.call_args.kwargs["data"], {"model": "gpt-4o-transcribe", "language": "zh"})

    def test_an_unreachable_service_is_a_readable_error(self):
        import requests

        with mock.patch.object(voice.requests, "post", side_effect=requests.ConnectionError("boom https://a/v1?key=abc")):
            with self.assertRaisesRegex(RuntimeError, "could not be reached"):
                voice.speak("https://a/v1", "k", "tts-1", "Hi", {"voice": "alloy", "speed": 1})


if __name__ == "__main__":
    unittest.main()
