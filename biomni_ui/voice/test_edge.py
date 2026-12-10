import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.core import voice_settings as vs
from biomni_ui.voice import engines, service


class EdgeVoice(unittest.TestCase):
    def setUp(self):
        import tempfile

        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        vs.BASE = Path(d.name)
        self.addCleanup(setattr, vs, "BASE", None)

    def test_the_replies_are_read_by_the_chosen_edge_voice(self):
        vs.save({"output": "edge", "edge_voice": "zh-CN-YunxiNeural"})
        with mock.patch.object(engines, "speak_edge", return_value=b"mp3") as speak:
            audio, media = service.speak(vs.load(), "你好")
        self.assertEqual((audio, media), (b"mp3", "audio/mpeg"))
        self.assertEqual(speak.call_args.args[1], "zh-CN-YunxiNeural")

    def test_when_the_network_voice_fails_the_windows_voice_still_reads_the_reply(self):
        vs.save({"output": "edge"})
        with mock.patch.object(engines, "speak_edge", side_effect=RuntimeError("offline")), \
                mock.patch.object(engines, "speak_system", return_value=b"wav") as system, \
                mock.patch.object(service, "os") as os_mod:
            os_mod.name = "nt"
            audio, media = service.speak(vs.load(), "你好")
        self.assertEqual((audio, media), (b"wav", "audio/wav"))
        system.assert_called_once()

    def test_a_voice_name_that_is_not_an_edge_voice_is_refused(self):
        with self.assertRaises(ValueError):
            vs.save({"edge_voice": "alloy"})

    def test_the_settings_offer_the_edge_voices(self):
        self.assertIn("zh-CN-XiaoxiaoNeural", [v["id"] for v in vs.public()["edge_voices"]])


if __name__ == "__main__":
    unittest.main()


class VolcVoice(unittest.TestCase):
    """The Doubao voice reads the replies with the Volcengine key of the live voice; when it cannot, the Edge voice reads instead."""

    def test_without_a_key_it_says_so(self):
        with self.assertRaises(RuntimeError):
            engines.speak_volc("你好", "")

    def test_the_voice_ids_are_checked_and_the_list_is_valid(self):
        self.assertTrue(all(engines.VOLC_VOICE_RE.fullmatch(v["id"]) for v in engines.VOLC_VOICES))
        self.assertIn(engines.DEFAULT_VOLC_VOICE, [v["id"] for v in engines.VOLC_VOICES])

    def test_the_service_reads_with_the_live_key_and_falls_back_to_edge(self):
        from unittest import mock

        from biomni_ui.voice import service

        cfg = {"output": "volc", "live_keys": {"volc": "k"}, "volc_voice": engines.DEFAULT_VOLC_VOICE, "edge_voice": engines.DEFAULT_EDGE_VOICE}
        with mock.patch.object(engines, "speak_volc", return_value=b"doubao") as v:
            self.assertEqual(service.speak(cfg, "你好"), (b"doubao", "audio/mpeg"))
            self.assertEqual(v.call_args[0][1], "k")
        with mock.patch.object(engines, "speak_volc", side_effect=RuntimeError("down")), mock.patch.object(engines, "speak_edge", return_value=b"edge"):
            self.assertEqual(service.speak(cfg, "你好"), (b"edge", "audio/mpeg"))
