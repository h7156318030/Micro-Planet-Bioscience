"""The video plugin (plugins/video/engine.py), loaded through the capability loader as the agent gets it.

The tests work in a temporary folder (the task folder of a run) and read the MP4s back with ffmpeg itself. The narration test runs only
on Windows, where the built-in voice is. Settings and switch files are temporary, so the user's data is not touched."""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from biomni_ui.skills import plugins


def ffmpeg_exe():
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def probe(path, ff):
    """ffmpeg's report for a file: its duration, whether it has audio, its size and its chapters."""
    text = subprocess.run([ff, "-hide_banner", "-i", str(path)], capture_output=True, text=True).stderr
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", text)
    seconds = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else None
    size = re.search(r"Video: .*?, (\d{3,4})x(\d{3,4})", text)
    return {"seconds": seconds, "audio": "Audio:" in text, "video": "Video:" in text,
            "size": (int(size.group(1)), int(size.group(2))) if size else None, "chapters": text.count("Chapter #")}


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        for name, path in (("PLUGIN_SETTINGS", Path(self._tmp.name) / "settings.json"),
                           ("SWITCHES", Path(self._tmp.name) / "switches.json")):
            patcher = mock.patch.object(plugins, name, path)
            patcher.start()
            self.addCleanup(patcher.stop)
        plugins._loaded = None
        self.addCleanup(setattr, plugins, "_loaded", None)
        self.mod = plugins.capability_module("video")
        self.engine = sys.modules["biomni_plugin_video_code"]
        self._cwd = os.getcwd()
        os.chdir(self._tmp.name)
        self.addCleanup(os.chdir, self._cwd)
        Image.new("RGB", (640, 420), (200, 230, 220)).save("fig1.png")


class Geometry(Base):
    def test_resolutions_and_aspects_give_even_frame_sizes(self):
        e = self.engine
        self.assertEqual(e.frame_size("1080p", "16:9"), (1920, 1080))
        self.assertEqual(e.frame_size("720p", "16:9"), (1280, 720))
        self.assertEqual(e.frame_size("1080p", "9:16"), (1080, 1920))
        self.assertEqual(e.frame_size("720p", "1:1"), (720, 720))
        for res in ("720p", "1080p", "2160p"):
            for asp in ("16:9", "9:16", "1:1"):
                w, h = e.frame_size(res, asp)
                self.assertEqual((w % 2, h % 2), (0, 0))

    def test_a_missing_theme_falls_back_to_the_app_palette(self):
        self.assertEqual(self.engine.load_theme("does-not-exist")["accent"], "#2b6b5a")
        self.assertEqual(self.engine.load_theme("dark")["paper"], "#131310")

    def test_the_bullets_appear_one_by_one_and_the_scene_length_is_kept(self):
        scene = {"heading": "H", "bullets": ["a", "b", "c"]}
        steps = self.engine._timeline(scene, 10.0, True)
        self.assertEqual([s[0] for s in steps], [0, 1, 2, 3])  # heading only, then one more bullet each step
        self.assertAlmostEqual(sum(s[2] for s in steps), 10.0, places=6)
        self.assertEqual(self.engine._timeline(scene, 10.0, False), [(3, 0.0, 10.0)])

    def test_a_title_card_is_one_still(self):
        self.assertEqual(self.engine._timeline({"kind": "title", "heading": "T", "bullets": ["a"]}, 4.0, True), [(1, 0.0, 4.0)])

    def test_subtitles_are_two_lines_when_bilingual(self):
        srt = self.engine._srt([(0.0, 2.5, ["中文", "English"]), (2.5, 5.0, ["one line"])])
        self.assertIn("00:00:00,000 --> 00:00:02,500\n中文\nEnglish\n", srt)
        self.assertIn("00:00:02,500 --> 00:00:05,000\none line\n", srt)


class MakingTheVideo(Base):
    def scenes(self):
        return [
            {"kind": "title", "heading": "Talk", "text": "subtitle line"},
            {"heading": "Background", "bullets": ["one point", "another point"], "seconds": 5},
            {"heading": "Result", "bullets": ["a figure follows"], "image": "fig1.png", "caption": "Figure 1.", "seconds": 3},
            {"kind": "end", "heading": "Thanks"},
        ]

    def test_a_silent_video_has_the_size_length_and_chapters_asked_for(self):
        ff = ffmpeg_exe()
        if not ff:
            self.skipTest("ffmpeg (imageio-ffmpeg) is not installed")
        report = self.engine.make_video("Talk", self.scenes(), filename="talk", voice="none", resolution="720p", aspect="16:9")
        self.assertIn("talk.mp4", report)
        self.assertIn("silent", report)
        info = probe(Path("talk.mp4"), ff)
        self.assertTrue(info["video"])
        self.assertEqual(info["size"], (1280, 720))
        self.assertAlmostEqual(info["seconds"], 4 + 5 + 3 + 4, delta=0.8)  # title, two scenes, end card
        self.assertEqual(info["chapters"], 2)  # the two scene headings

    def test_bilingual_subtitles_and_the_srt_file(self):
        ff = ffmpeg_exe()
        if not ff:
            self.skipTest("ffmpeg (imageio-ffmpeg) is not installed")
        scenes = [{"heading": "研究", "bullets": ["甲", "乙"], "translation": "Study", "seconds": 4}]
        self.engine.make_video("Talk", scenes, filename="bi", voice="none", bilingual=True, chapters=False)
        srt = Path("bi.srt").read_text(encoding="utf-8")
        self.assertIn("Study", srt)
        self.assertIn("two languages", self.engine.make_video("Talk", scenes, filename="bi2", voice="none", bilingual=True, chapters=False))

    def test_ambient_music_adds_an_audio_track_to_a_silent_talk(self):
        ff = ffmpeg_exe()
        if not ff:
            self.skipTest("ffmpeg (imageio-ffmpeg) is not installed")
        report = self.engine.make_video("Talk", [{"heading": "A", "bullets": ["x"], "seconds": 4}], filename="music", voice="none",
                                        music="ambient", chapters=False)
        self.assertIn("with music", report)
        self.assertTrue(probe(Path("music.mp4"), ff)["audio"])

    def test_a_missing_music_file_is_reported_and_the_video_is_still_made(self):
        ff = ffmpeg_exe()
        if not ff:
            self.skipTest("ffmpeg (imageio-ffmpeg) is not installed")
        report = self.engine.make_video("Talk", [{"heading": "A", "seconds": 3}], filename="nomusic", voice="none", music="absent.mp3")
        self.assertIn("music file not found: absent.mp3", report)
        self.assertTrue(Path("nomusic.mp4").exists())

    def test_without_ffmpeg_the_video_is_still_written_with_opencv(self):
        try:
            import cv2  # noqa: F401
        except ImportError:
            self.skipTest("OpenCV is not installed")
        with mock.patch.object(self.engine, "_ffmpeg", return_value=None):
            report = self.engine.make_video("Talk", self.scenes(), filename="fallback", voice="none")
        self.assertIn("fallback.mp4", report)
        self.assertIn("ffmpeg is not installed", report)
        import cv2

        cap = cv2.VideoCapture("fallback.mp4")
        frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        cap.release()
        self.assertGreater(frames, 25 * 10)

    def test_the_settings_of_the_user_are_used_when_the_agent_does_not_say(self):
        ff = ffmpeg_exe()
        if not ff:
            self.skipTest("ffmpeg (imageio-ffmpeg) is not installed")
        plugins.save_plugin_settings("video", {"voice": "none", "aspect": "1:1", "resolution": "720p", "chapters": False})
        report = self.mod.make_video("Talk", [{"heading": "A", "bullets": ["x"], "seconds": 3}], filename="prefs")
        self.assertIn("720x720", report)
        self.assertTrue(Path("prefs.mp4").exists())
        self.assertEqual(probe(Path("prefs.mp4"), ff)["size"], (720, 720))

    def test_a_missing_picture_is_named_and_the_scene_is_kept(self):
        ff = ffmpeg_exe()
        if not ff:
            self.skipTest("ffmpeg (imageio-ffmpeg) is not installed")
        report = self.engine.make_video("Talk", [{"heading": "A", "image": "nope.png", "seconds": 3}], filename="pic", voice="none")
        self.assertIn("picture not found, scene 1: nope.png", report)

    def test_no_scenes_too_many_scenes_and_a_bad_scene_are_refused(self):
        self.assertIn("No scenes", self.engine.make_video("t", [], voice="none"))
        many = [{"heading": str(i)} for i in range(self.engine.MAX_SCENES + 1)]
        self.assertIn("At most", self.engine.make_video("t", many, voice="none"))
        self.assertIn("Scene 1 is not a dict", self.engine.make_video("t", ["text"], voice="none"))

    @unittest.skipUnless(sys.platform == "win32", "the narration uses the Windows voice")
    def test_narration_becomes_an_audio_track_and_the_chapters_follow_the_scenes(self):
        ff = ffmpeg_exe()
        if not ff:
            self.skipTest("ffmpeg (imageio-ffmpeg) is not installed")
        scenes = [{"heading": "研究背景", "bullets": ["血脑屏障限制大分子进入"], "narration": "血脑屏障限制大多数大分子进入脑组织。"},
                  {"heading": "Result", "narration": "The transport is saturable."}]
        report = self.engine.make_video("Talk", scenes, filename="spoken", voice="auto")
        if "narrated" not in report:
            self.skipTest("the Windows voice is not available: " + report)
        info = probe(Path("spoken.mp4"), ff)
        self.assertTrue(info["audio"])
        self.assertEqual(info["chapters"], 2)
        self.assertTrue(Path("spoken.srt").exists())


if __name__ == "__main__":
    unittest.main()
