"""The speech engines that run on this computer: audio conversion, the system voice, and the optional recognition pack (its install, its
removal and the use of its recognizer). The model download and the library install are stood in for; the audio and the voice are real."""

from __future__ import annotations

import io
import os
import tempfile
import time
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

from biomni_ui.voice import engines


def tone_wav(seconds: float = 1.0, rate: int = 8000) -> bytes:
    t = np.arange(int(seconds * rate)) / rate
    pcm = (0.3 * np.sin(2 * np.pi * 440 * t) * 32767).astype(np.int16).tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


class Audio(unittest.TestCase):
    def test_a_recording_becomes_16k_mono_pcm(self):
        pcm = engines.to_pcm16k(tone_wav(1.0, 8000))
        self.assertAlmostEqual(len(pcm), 16000 * 2, delta=800)  # one second at 16 kHz, 2 bytes a sample

    def test_something_that_is_not_audio_is_refused_with_a_reason(self):
        with self.assertRaises(RuntimeError) as ctx:
            engines.to_pcm16k(b"this is not audio at all")
        self.assertIn("could not be read as audio", str(ctx.exception))
        with self.assertRaises(RuntimeError):
            engines.to_pcm16k(b"")

    def test_pcm_becomes_a_wav_file(self):
        wav = engines.pcm_to_wav(b"\x00\x00" * 1600)
        with wave.open(io.BytesIO(wav)) as w:
            self.assertEqual((w.getnchannels(), w.getframerate(), w.getnframes()), (1, 16000, 1600))

    def test_speakable_drops_code_links_and_marks(self):
        text = "## 结果\n\n**CRS** 发生率高，见 [指南](https://example.com/a)。\n\n```python\nprint(1)\n```\n- 第二点 `x`"
        said = engines.speakable(text)
        self.assertNotIn("http", said)
        self.assertNotIn("print", said)
        self.assertNotIn("*", said)
        self.assertNotIn("#", said)
        self.assertIn("CRS", said)
        self.assertIn("指南", said)


@unittest.skipUnless(os.name == "nt", "the system voice is the Windows one")
class SystemVoice(unittest.TestCase):
    def test_the_system_voice_speaks_a_short_text_as_wav(self):
        if not engines.system_voices():
            self.skipTest("this Windows has no speech voice")
        try:
            wav = engines.speak_system("你好，今天有两项任务在运行。")
        except RuntimeError as e:
            if "in time" in str(e):  # a cold, busy machine: the real voice is slow to start, which says nothing about the code
                self.skipTest("the system voice did not start in time")
            raise
        self.assertEqual(wav[:4], b"RIFF")
        with wave.open(io.BytesIO(wav)) as w:
            self.assertGreater(w.getnframes() / w.getframerate(), 0.8)  # a spoken sentence, not silence

    def test_nothing_to_say_is_refused(self):
        with self.assertRaises(RuntimeError):
            engines.speak_system("```code only```")


class Pack(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name) / "voice-packs" / "sensevoice-int8"
        patches = [mock.patch.object(engines, "pack_dir", return_value=self.dir),
                   mock.patch.object(engines, "MODEL_FILES", [("model.int8.onnx", 1000), ("tokens.txt", 10)])]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        engines._set(state="idle", step="", done=0, total=0, error="")
        engines._cancel.clear()
        engines._recognizer = None
        self.addCleanup(self.finish_thread)

    def finish_thread(self):
        """An install thread of this test must be over before the next test starts: it would write into the shared state."""
        thread = engines._thread
        if thread is not None:
            thread.join(5)

    def wait(self, seconds: float = 5.0):
        end = time.time() + seconds
        while time.time() < end:
            if engines.status()["install"]["state"] != "running":
                break
            time.sleep(0.02)

    def test_the_pack_is_not_installed_until_the_researcher_installs_it(self):
        s = engines.status()
        self.assertFalse(s["installed"])
        self.assertFalse(s["model"])
        self.assertEqual(s["install"]["state"], "idle")  # nothing is downloaded on its own

    def test_installing_downloads_the_model_and_marks_the_pack_ready(self):
        def fake_download(name, minimum):
            self.dir.mkdir(parents=True, exist_ok=True)
            (self.dir / name).write_bytes(b"x" * max(minimum, 1))
        with mock.patch.object(engines, "library_ready", return_value=True), mock.patch.object(engines, "_download", side_effect=fake_download):
            engines.start_install()
            self.wait()
            s = engines.status()
        self.assertEqual(s["install"]["state"], "done")
        self.assertTrue(s["model"])
        self.assertTrue(s["installed"])

    def test_a_missing_library_is_installed_first_and_a_failure_is_reported(self):
        with mock.patch.object(engines, "library_ready", return_value=False), \
                mock.patch.object(engines, "_pip_install", side_effect=RuntimeError("The recognition library could not be installed: no network")):
            engines.start_install()
            self.wait()
            s = engines.status()
        self.assertEqual(s["install"]["state"], "error")
        self.assertIn("could not be installed", s["install"]["error"])
        self.assertFalse(s["installed"])

    def test_a_failed_download_says_so_and_the_install_can_be_started_again(self):
        with mock.patch.object(engines, "library_ready", return_value=True), mock.patch.object(engines, "_download", side_effect=RuntimeError("The model could not be downloaded.")):
            engines.start_install()
            self.wait()
            self.assertEqual(engines.status()["install"]["state"], "error")

            def ok(name, minimum):
                self.dir.mkdir(parents=True, exist_ok=True)
                (self.dir / name).write_bytes(b"x" * max(minimum, 1))
            with mock.patch.object(engines, "_download", side_effect=ok):
                engines.start_install()
                self.wait()
        self.assertEqual(engines.status()["install"]["state"], "done")

    def test_removing_the_pack_deletes_only_its_own_folder(self):
        self.dir.mkdir(parents=True)
        (self.dir / "model.int8.onnx").write_bytes(b"x" * 1000)
        keep = self.dir.parent / "other-pack"
        keep.mkdir()
        (keep / "file").write_text("keep")
        engines.remove_pack()
        self.assertFalse(self.dir.exists())
        self.assertTrue((keep / "file").exists())

    def test_the_recognizer_hears_the_words_and_drops_its_tags(self):
        class Stream:
            def __init__(self):
                self.result = SimpleNamespace(text="")

            def accept_waveform(self, rate, samples):
                self.n = len(samples)

        class Rec:
            def create_stream(self):
                return Stream()

            def decode_stream(self, stream):
                stream.result.text = "<|zh|><|NEUTRAL|><|Speech|>你好，查一下文献。"

        pcm = (np.zeros(16000 * 2, dtype=np.int16)).tobytes()
        with mock.patch.object(engines, "recognition_ready", return_value=True), mock.patch.object(engines, "_get_recognizer", return_value=Rec()):
            self.assertEqual(engines.transcribe_pcm(pcm), "你好，查一下文献。")

    def test_a_long_recording_is_read_in_pieces(self):
        calls = []

        class Rec:
            def create_stream(self):
                s = SimpleNamespace(result=SimpleNamespace(text=""))
                s.accept_waveform = lambda rate, samples: calls.append(len(samples))
                return s

            def decode_stream(self, stream):
                stream.result.text = "段"

        pcm = np.zeros(16000 * 120, dtype=np.int16).tobytes()  # two minutes
        with mock.patch.object(engines, "recognition_ready", return_value=True), mock.patch.object(engines, "_get_recognizer", return_value=Rec()):
            text = engines.transcribe_pcm(pcm)
        self.assertEqual(len(calls), 3)  # 50 s + 50 s + 20 s
        self.assertEqual(text, "段 段 段")

    def test_without_the_pack_nothing_is_heard_and_the_reason_is_clear(self):
        with self.assertRaises(RuntimeError) as ctx:
            engines.transcribe_pcm(b"\x00\x00" * 16000)
        self.assertIn("not installed", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
