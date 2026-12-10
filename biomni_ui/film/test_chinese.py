"""A Chinese film: the model's text cut into words for the film maker (Node), the voice worker that speaks it (Python), and the adapted package's narration timing for a voice that cannot
measure a part of a sentence."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.film import speech, speech_worker

HERE = Path(__file__).resolve().parent / "aipoch"
NODE = shutil.which("node")


def node(expression: str):
    code = f"import {{ segmentWords, segmentScript, inChinese }} from {json.dumps((HERE / 'chinese.mjs').as_uri())};\nprocess.stdout.write(JSON.stringify({expression}));"
    done = subprocess.run([NODE, "--input-type=module", "-e", code], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@unittest.skipUnless(NODE, "Node is not installed")
class Words(unittest.TestCase):
    def test_chinese_is_cut_into_words_with_spaces_and_marks_stay_on_the_word_before(self):
        out = node("segmentWords('我们看到检索结果，然后筛选。')")
        self.assertEqual(out.replace(" ", ""), "我们看到检索结果，然后筛选。")  # nothing lost
        self.assertGreater(out.count(" "), 3)
        self.assertNotIn(" ，", out)  # a mark is not cut from its word
        self.assertNotIn(" 。", out)

    def test_latin_words_keep_their_own_spaces_and_hyphens(self):
        out = node("segmentWords('基于 CAR-T 细胞（CAR-T）治疗，PubMed检索返回 23 篇。')")
        self.assertIn("CAR-T", out.split())  # not cut at the hyphen
        self.assertIn("PubMed", out.split())  # a Latin word next to Chinese is its own word
        self.assertIn("23", out.split())
        self.assertIn("（CAR-T）", out.split())  # the brackets stay with their word

    def test_text_without_chinese_is_returned_as_it_came(self):
        self.assertEqual(node("segmentWords('Hello world. It is 3 p.m.')"), "Hello world. It is 3 p.m.")
        self.assertEqual(node("segmentWords('')"), "")

    def test_a_script_has_its_spoken_text_cut_and_nothing_else_changed(self):
        replay = json.dumps({"schemaVersion": 1, "title": "标题不变", "scenes": [{"id": "s1", "evidenceIds": ["e1"], "narration": "我们从请求开始。"}]}, ensure_ascii=False)
        out = json.loads(node(f"segmentScript({json.dumps(replay, ensure_ascii=False)})"))
        self.assertEqual(out["title"], "标题不变")
        self.assertEqual(out["scenes"][0]["evidenceIds"], ["e1"])
        self.assertEqual(out["scenes"][0]["narration"].replace(" ", ""), "我们从请求开始。")
        self.assertIn(" ", out["scenes"][0]["narration"])
        explain = json.dumps({"scenes": [{"id": "a", "lines": [{"caption": "智能体检索文献", "say": "智能体检索文献。"}], "panels": [{"type": "title", "text": "面板文字不切"}]}]}, ensure_ascii=False)
        out2 = json.loads(node(f"segmentScript({json.dumps(explain, ensure_ascii=False)})"))
        self.assertEqual(out2["scenes"][0]["panels"][0]["text"], "面板文字不切")  # what is drawn on the screen is left as it was
        self.assertIn(" ", out2["scenes"][0]["lines"][0]["caption"])

    def test_an_answer_that_is_not_a_script_is_not_touched(self):
        js = "function draw(k){ k.text('中文 标签', 10, 10) }"
        self.assertEqual(node(f"segmentScript({json.dumps(js, ensure_ascii=False)})"), js)
        self.assertEqual(node("segmentScript('not json at all 中文')"), "not json at all 中文")

    def test_the_model_is_told_the_film_is_chinese(self):
        out = node("inChinese('Create an English research explanation. English narration.')")
        self.assertNotIn("English research", out)
        self.assertIn("Simplified Chinese research explanation", out)
        self.assertIn("LANGUAGE OVERRIDE", out)


class VoiceWorker(unittest.TestCase):
    def test_spaces_between_chinese_characters_are_not_read(self):
        self.assertEqual(speech_worker.desegment("我们 看到 检索 结果， 然后 筛选。"), "我们看到检索结果，然后筛选。")
        self.assertEqual(speech_worker.desegment("基于 CAR-T 细胞 的 PubMed 检索"), "基于 CAR-T 细胞的 PubMed 检索")  # Latin words keep theirs
        self.assertEqual(speech_worker.desegment(""), "")

    def test_a_request_is_answered_with_the_wav_the_voice_made(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            seen = {}

            def say(text, lang, wav, engine="auto", **kw):
                seen.update(text=text, lang=lang, engine=engine)
                wav.write_bytes(b"RIFFfake")
                return "edge", 1.0

            with mock.patch.object(speech, "say", say):
                reply = speech_worker.handle({"id": 7, "text": "你好 世界。", "language": "zh", "voice": "edge"}, Path(tmp))
            self.assertEqual(reply["id"], 7)
            self.assertEqual(__import__("base64").b64decode(reply["wav"]), b"RIFFfake")
            self.assertEqual(seen, {"text": "你好世界。", "lang": "zh", "engine": "edge"})
            self.assertEqual(list(Path(tmp).iterdir()), [])  # the file is gone

    def test_a_voice_that_fails_is_an_error_for_that_request_only(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            def say(*a, **k):
                raise RuntimeError("No voice could speak this.")

            with mock.patch.object(speech, "say", say):
                reply = speech_worker.handle({"id": 3, "text": "x", "language": "zh"}, Path(tmp))
        self.assertEqual(reply["id"], 3)
        self.assertIn("No voice could speak this.", reply["error"])
        self.assertNotIn("wav", reply)


class Voices(unittest.TestCase):
    def test_a_named_voice_is_tried_then_windows_and_automatic_prefers_doubao(self):
        with mock.patch.object(speech, "available", lambda: {"edge": True, "doubao": True, "windows": True}):
            self.assertEqual(speech.choose("auto", "zh"), ["doubao", "edge", "windows"])
            self.assertEqual(speech.choose("edge", "zh"), ["edge", "windows"])
            self.assertEqual(speech.choose("windows", "zh"), ["windows"])
        with mock.patch.object(speech, "available", lambda: {"edge": True, "doubao": False, "windows": True}):
            self.assertEqual(speech.choose("auto", "zh"), ["edge", "windows"])
            self.assertEqual(speech.choose("doubao", "zh"), ["windows"])  # not available: the plain voice

    def test_the_first_voice_that_works_speaks_and_a_failure_falls_through(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, mock.patch.object(speech, "available", lambda: {"edge": True, "doubao": False, "windows": True}):
            def broken_edge(text, voice):
                raise RuntimeError("The neural voice did not answer.")

            wav = Path(tmp) / "a.wav"
            with mock.patch.object(speech, "_to_wav", lambda data, suffix, out: (out.write_bytes(data), 0.5)[1]):
                name, seconds = speech.say("你好", "zh", wav, "auto", edge=broken_edge, system=lambda text: b"RIFFwin")
            self.assertEqual((name, seconds), ("windows", 0.5))
            self.assertEqual(wav.read_bytes(), b"RIFFwin")

    def test_when_every_voice_fails_the_error_says_so(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, mock.patch.object(speech, "available", lambda: {"edge": False, "doubao": False, "windows": True}):
            def broken(text):
                raise OSError("no audio device")

            with self.assertRaisesRegex(RuntimeError, "No voice could speak this"):
                speech.say("你好", "zh", Path(tmp) / "a.wav", "auto", system=broken)


@unittest.skipUnless(NODE, "Node is not installed")
class TimingInThePackage(unittest.TestCase):
    """The installed adapted package's narration code, run on its own with a stand-in voice: a Chinese sentence is timed by the length of its words, with no extra synthesis."""

    def test_the_words_share_the_time_by_their_length_and_a_pause_follows_a_mark(self):
        from biomni_ui.film import component

        if not component._dependencies_present():
            self.skipTest("the film component's libraries are not installed")
        component.build_variants()  # the installed adapted copy, made again when the overlay changed
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            copy = component.variant_dir("adapted")
            script = f"""
import {{ prepareVideoNarration }} from {json.dumps((copy / 'dist' / 'shared-AXS5Y247.js').as_uri())};
let calls = 0;
const synthesizer = {{ identity: 'x', estimateOnly: true, async synthesize(text) {{ calls++; return {{ samples: new Float32Array(24000 * 2), sampleRate: 24000 }}; }} }};
const spec = {{ scenes: [{{ id: 's1', msg: 0, lines: [{{ caption: '我们 看到 检索 结果， 然后 筛选。' }}], panels: [] }}] }};
const out = {json.dumps(str(Path(tmp) / 'voice'))};
const r = await prepareVideoNarration({{ spec, synthesizer, outputDirectory: out, signal: new AbortController().signal }});
process.stdout.write(JSON.stringify({{ calls, words: r.voices.s1_0.words, duration: r.voices.s1_0.duration }}));
"""
            done = subprocess.run([NODE, "--input-type=module", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=120)
            self.assertEqual(done.returncode, 0, done.stderr[-500:])
            data = json.loads(done.stdout)
        self.assertEqual(data["calls"], 1)  # one synthesis for the sentence; nothing to measure the parts of it
        words = data["words"]
        self.assertEqual(len(words), 6)  # one time for each word of the caption
        self.assertAlmostEqual(words[0][0], 0.0, places=3)
        self.assertAlmostEqual(words[-1][1], 2.0, places=2)  # the last word ends with the audio
        for a, b in zip(words, words[1:]):
            self.assertLessEqual(a[1], b[0] + 1e-6)  # in order, no overlap


if __name__ == "__main__":
    unittest.main()
