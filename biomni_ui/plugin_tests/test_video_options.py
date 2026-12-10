"""The video plugin's options: the drawing style, the online Doubao narration and the key it needs.

The online service is stubbed in every test: nothing here sends text to Volcengine, and the key used is a dummy value."""

from __future__ import annotations

import base64
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from biomni_ui.core import secrets_store
from biomni_ui.skills import plugins

DUMMY_KEY = "key-TEST-only-1234"


def ffmpeg_exe():
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        for name, path in (("PLUGIN_SETTINGS", root / "settings.json"), ("SWITCHES", root / "switches.json")):
            patcher = mock.patch.object(plugins, name, path)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(secrets_store, "DEFAULT_DIR", root / "secrets")  # never the real secrets folder
        patcher.start()
        self.addCleanup(patcher.stop)
        plugins._loaded = None
        self.addCleanup(setattr, plugins, "_loaded", None)
        self.mod = plugins.capability_module("video")
        self.engine = sys.modules["biomni_plugin_video_code"]
        self._cwd = os.getcwd()
        os.chdir(root)
        self.addCleanup(os.chdir, self._cwd)

    def fake_speak(self, text, out, voice, work):
        """Stands in for the Windows voice: a silent two-second narration."""
        self.engine._pad_wav(None, out, 2.0)
        return 2.0


class Options(Base):
    def test_the_style_and_the_narration_engine_are_checked_against_their_choices(self):
        with self.assertRaises(ValueError):
            plugins.save_plugin_settings("video", {"style": "neon"})
        with self.assertRaises(ValueError):
            plugins.save_plugin_settings("video", {"voice_engine": "cloud"})
        with self.assertRaises(ValueError):
            plugins.save_plugin_settings("video", {"doubao_voice": "not-a-voice"})
        saved = plugins.save_plugin_settings("video", {"style": "lineart", "voice_engine": "doubao"})
        self.assertEqual((saved["style"], saved["voice_engine"]), ("lineart", "doubao"))

    def test_an_unknown_style_is_drawn_as_classic(self):
        # the settings never hold an unknown style (they are checked on save); this covers a value left over from an older manifest
        with mock.patch("biomni_ui.skills.plugins.plugin_settings", return_value={"style": "neon"}):
            report = self.engine.make_video("Talk", [{"heading": "A", "seconds": 3}], filename="odd", voice="none")
        self.assertIn("classic style", report)

    def test_the_agent_cannot_choose_the_style_or_the_online_voice(self):
        declared = {p["name"] for s in self.mod.SCHEMAS for p in s["required_parameters"] + s["optional_parameters"]}
        self.assertFalse(declared & {"style", "voice_engine", "doubao_voice", "doubao_key"})


class LineArt(Base):
    def test_lineart_is_a_different_picture_and_is_drawn_the_same_every_time(self):
        theme = self.engine.load_theme("lab")
        scene = {"heading": "Mechanism", "bullets": ["air rises", "air cools"]}

        def frame(style):
            return self.engine.draw_frame(scene, theme, (640, 360), 2, ["air rises"], 0, 1, "Talk", None, style).tobytes()

        self.assertEqual(frame("lineart"), frame("lineart"))
        self.assertNotEqual(frame("lineart"), frame("classic"))

    def test_lineart_video_is_made_with_the_style_in_its_report(self):
        if not ffmpeg_exe():
            self.skipTest("ffmpeg (imageio-ffmpeg) is not installed")
        plugins.save_plugin_settings("video", {"style": "lineart"})
        report = self.engine.make_video("Talk", [{"heading": "A", "bullets": ["x"], "seconds": 3}], filename="ink", voice="none")
        self.assertIn("lineart style", report)
        self.assertTrue(Path("ink.mp4").exists())


class DoubaoNarration(Base):
    def setUp(self):
        super().setUp()
        plugins.save_plugin_settings("video", {"voice_engine": "doubao"})

    def test_without_a_saved_key_nothing_is_sent_and_the_windows_voice_is_used(self):
        scene = {"heading": "研究", "narration": "血脑屏障限制大分子进入。", "seconds": 3}
        with mock.patch.object(self.engine, "_speak", side_effect=self.fake_speak) as speak, \
                mock.patch("urllib.request.urlopen", side_effect=AssertionError("nothing may be sent without a key")) as call:
            report = self.mod.make_video("Talk", [scene], filename="nokey", voice="auto")
        call.assert_not_called()
        speak.assert_called()
        self.assertIn("no key is saved", report)
        self.assertIn("narrated", report)

    def test_with_a_saved_key_the_chinese_line_goes_to_doubao_and_the_key_is_not_reported(self):
        ff = ffmpeg_exe()
        if not ff:
            self.skipTest("ffmpeg (imageio-ffmpeg) is not installed")
        plugins.save_plugin_settings("video", {"doubao_key": DUMMY_KEY, "doubao_voice": "zh_male_taocheng_uranus_bigtts"})
        subprocess.run([ff, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=1.5", "-b:a", "64k", "tone.mp3"],
                       check=True)
        mp3 = Path("tone.mp3").read_bytes()
        sent = []

        def answer(req, timeout=None):
            sent.append(req)
            lines = [json.dumps({"code": 0, "data": base64.b64encode(mp3).decode("ascii")}), json.dumps({"code": 20000000})]
            return io.BytesIO(("\n".join(lines) + "\n").encode("utf-8"))

        scene = {"heading": "研究", "narration": "血脑屏障限制大分子进入。", "seconds": 3}
        with mock.patch("urllib.request.urlopen", side_effect=answer), \
                mock.patch.object(self.engine, "_speak", side_effect=self.fake_speak) as speak:
            report = self.mod.make_video("Talk", [scene], filename="online", voice="auto")
        self.assertEqual(len(sent), 1)
        req = sent[0]
        headers = {k.lower(): v for k, v in req.headers.items()}
        self.assertEqual(headers["x-api-key"], DUMMY_KEY)
        self.assertEqual(headers["x-api-resource-id"], "seed-tts-2.0")
        body = json.loads(req.data.decode("utf-8"))
        self.assertEqual(body["req_params"]["speaker"], "zh_male_taocheng_uranus_bigtts")
        self.assertIn("血脑屏障", body["req_params"]["text"])
        speak.assert_not_called()
        self.assertIn("narrated (Doubao: 1 scenes)", report)
        self.assertNotIn(DUMMY_KEY, report)
        self.assertTrue(Path("online.mp4").exists())

    def test_a_refused_key_stops_the_online_voice_after_one_note_and_the_windows_voice_takes_over(self):
        plugins.save_plugin_settings("video", {"doubao_key": DUMMY_KEY})
        sent = []

        def refused(req, timeout=None):
            sent.append(req)
            raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {},
                                         io.BytesIO(b'{"code":45000030,"message":"requested resource not granted"}'))

        scenes = [{"heading": "甲", "narration": "第一句。", "seconds": 3}, {"heading": "乙", "narration": "第二句。", "seconds": 3}]
        with mock.patch("urllib.request.urlopen", side_effect=refused), \
                mock.patch.object(self.engine, "_speak", side_effect=self.fake_speak):
            report = self.mod.make_video("Talk", scenes, filename="refused", voice="auto")
        self.assertEqual(len(sent), 1)  # the second scene does not try the service again
        self.assertIn("stopped at scene 1", report)
        self.assertIn("activate it in the Volcengine console", report)
        self.assertIn("narrated", report)
        self.assertNotIn(DUMMY_KEY, report)

    def test_the_settings_choose_the_engine_and_the_style_when_the_agent_does_not_say(self):
        plugins.save_plugin_settings("video", {"style": "lineart", "voice_engine": "windows"})
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("the Windows engine must not call the online service")), \
                mock.patch.object(self.engine, "_speak", side_effect=self.fake_speak):
            report = self.mod.make_video("Talk", [{"heading": "研究", "narration": "一句话。", "seconds": 3}], filename="prefs", voice="auto")
        self.assertIn("lineart style", report)
        self.assertNotIn("Doubao", report)


class SecretKeys(Base):
    def test_the_key_is_kept_out_of_the_settings_file_and_out_of_every_listing(self):
        plugins.save_plugin_settings("video", {"doubao_key": f"  {DUMMY_KEY}  "})
        self.assertEqual(plugins.capability_secret("video", "doubao_key"), DUMMY_KEY)
        self.assertNotIn("doubao_key", plugins.plugin_settings("video"))
        settings_file = Path(plugins.PLUGIN_SETTINGS)
        self.assertTrue(not settings_file.exists() or DUMMY_KEY not in settings_file.read_text(encoding="utf-8"))
        status = plugins.status()["plugins"]
        setting = next(s for s in next(p for p in status if p["id"] == "video")["settings"] if s["key"] == "doubao_key")
        self.assertTrue(setting["set"])
        self.assertIsNone(setting["value"])
        self.assertNotIn(DUMMY_KEY, json.dumps(status, ensure_ascii=False))

    def test_an_empty_text_keeps_the_key_and_null_removes_it(self):
        plugins.save_plugin_settings("video", {"doubao_key": DUMMY_KEY})
        plugins.save_plugin_settings("video", {"doubao_key": "   "})
        self.assertEqual(plugins.capability_secret("video", "doubao_key"), DUMMY_KEY)
        plugins.save_plugin_settings("video", {"doubao_key": None})
        self.assertIsNone(plugins.capability_secret("video", "doubao_key"))
        status = plugins.status()["plugins"]
        setting = next(s for s in next(p for p in status if p["id"] == "video")["settings"] if s["key"] == "doubao_key")
        self.assertFalse(setting["set"])

    def test_a_key_must_be_text_of_reasonable_length(self):
        with self.assertRaises(ValueError):
            plugins.save_plugin_settings("video", {"doubao_key": 12345})
        with self.assertRaises(ValueError):
            plugins.save_plugin_settings("video", {"doubao_key": "x" * 501})
        self.assertIsNone(plugins.capability_secret("video", "doubao_key"))

    def test_only_a_secret_setting_gives_a_secret(self):
        plugins.save_plugin_settings("video", {"doubao_key": DUMMY_KEY})
        self.assertIsNone(plugins.capability_secret("video", "theme"))
        self.assertIsNone(plugins.capability_secret("no-such-plugin", "doubao_key"))


if __name__ == "__main__":
    unittest.main()
