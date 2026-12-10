"""Which engine speaks and which one hears: the settings choose, and a choice that cannot be used says how to fix it."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.core import voice_settings
from biomni_ui.voice import engines, service


class Choice(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        patch = mock.patch.object(voice_settings, "BASE", Path(self.tmp.name))
        patch.start()
        self.addCleanup(patch.stop)

    def cfg(self, **kw):
        return {**voice_settings.load(), **kw}

    # -- settings ---------------------------------------------------------------------------------------------------------------

    def test_the_new_choices_are_accepted_and_others_are_refused(self):
        out = voice_settings.save({"output": "system", "input": "local"})
        self.assertEqual((out["output"], out["input"]), ("system", "local"))
        with self.assertRaises(ValueError):
            voice_settings.save({"output": "local"})
        with self.assertRaises(ValueError):
            voice_settings.save({"input": "system"})

    # -- speaking ---------------------------------------------------------------------------------------------------------------

    def test_the_system_voice_speaks_through_the_engine(self):
        with mock.patch.object(engines, "speak_system", return_value=b"RIFFwav") as speak:
            audio, kind = service.speak(self.cfg(output="system"), "你好")
        self.assertEqual((audio, kind), (b"RIFFwav", "audio/wav"))
        self.assertEqual(speak.call_args.args[0], "你好")

    def test_the_browser_choice_is_not_a_server_voice(self):
        with self.assertRaises(service.Unavailable):
            service.speak(self.cfg(output="browser"), "hi")

    def test_the_audio_api_needs_its_key(self):
        with self.assertRaises(service.Unavailable) as ctx:
            service.speak(self.cfg(output="api", api_key=""), "hi")
        self.assertIn("API key", str(ctx.exception))

    # -- hearing ----------------------------------------------------------------------------------------------------------------

    def test_the_offline_pack_hears_when_it_is_installed(self):
        with mock.patch.object(engines, "recognition_ready", return_value=True), mock.patch.object(engines, "transcribe", return_value="查一下文献") as t:
            self.assertEqual(service.hear(self.cfg(input="local"), b"audio"), "查一下文献")
        t.assert_called_once_with(b"audio")

    def test_the_offline_pack_that_is_not_installed_says_where_to_install_it(self):
        with mock.patch.object(engines, "recognition_ready", return_value=False):
            with self.assertRaises(service.Unavailable) as ctx:
                service.hear(self.cfg(input="local"), b"audio")
        self.assertIn("Settings → Voice", str(ctx.exception))

    def test_the_browser_input_is_not_a_server_input(self):
        with self.assertRaises(service.Unavailable):
            service.hear(self.cfg(input="browser"), b"audio")

    def test_something_that_must_hear_audio_takes_the_best_engine_that_is_ready(self):
        with mock.patch.object(engines, "recognition_ready", return_value=True), mock.patch.object(engines, "transcribe", return_value="本地"):
            self.assertEqual(service.can_hear(), "local")
            self.assertEqual(service.hear_any(b"x"), "本地")  # whatever the browser setting is
        voice_settings.save({"api_key": "sk-test-key-123456"})
        with mock.patch.object(engines, "recognition_ready", return_value=False), \
                mock.patch.object(service.voice_api, "transcribe", return_value="云端") as api:
            self.assertEqual(service.can_hear(), "api")
            self.assertEqual(service.hear_any(b"x"), "云端")
        self.assertTrue(api.called)

    def test_with_no_engine_ready_the_reason_is_clear(self):
        with mock.patch.object(engines, "recognition_ready", return_value=False):
            self.assertEqual(service.can_hear(), "")
            with self.assertRaises(service.Unavailable) as ctx:
                service.hear_any(b"x")
        self.assertIn("No speech recognition is set up", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
