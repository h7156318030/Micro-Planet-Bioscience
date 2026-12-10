"""The film maker as this app runs it: the session handed over, the model's questions answered, progress and cancelling, and the player made ready to open anywhere. A stand-in script
plays the part of the Node film maker, so there is no model, no voice and no network."""

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.film import aipoch, component
from biomni_ui.film.testing import CONVERSATION, write_fake_maker

HAVE_NODE = shutil.which("node") is not None


class SessionSource(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.dir, ignore_errors=True))

    def test_the_session_becomes_messages_and_ordered_evidence(self):
        data = aipoch.session_source(CONVERSATION, self.dir, "replay")
        self.assertEqual([m["role"] for m in data["messages"]], ["user", "agent"])
        self.assertEqual(data["provenance"]["mode"], "operation-replay")
        kinds = [e["kind"] for e in data["replay"]["events"]]
        self.assertEqual(kinds, ["human-input", "execution", "execution", "result", "agent-message"])
        run = data["replay"]["events"][1]
        self.assertEqual(run["execution"]["code"].splitlines()[0], "# Load the three cohorts")  # the code is the code
        self.assertEqual(run["execution"]["output"], "(1204, 18)")
        self.assertTrue((self.dir / "session.json").is_file())
        self.assertEqual(json.loads((self.dir / "session.json").read_text(encoding="utf-8"))["sessionTitle"], CONVERSATION["title"])

    def test_an_explanation_carries_the_messages_and_no_replay_evidence(self):
        data = aipoch.session_source(CONVERSATION, self.dir, "explain")
        self.assertNotIn("replay", data)
        self.assertEqual(data["provenance"]["mode"], "research-explanation")

    def test_a_picture_the_session_made_is_copied_next_to_the_source(self):
        picture = self.dir / "ws.png"
        picture.write_bytes(b"\x89PNG-not-really")
        conversation = json.loads(json.dumps(CONVERSATION))
        conversation["tasks"][0]["events"][6]["artifacts"] = [{"name": "fit.png", "path": str(picture), "kind": "image"}]
        aipoch.session_source(conversation, self.dir, "replay")
        self.assertEqual([p.suffix for p in (self.dir / "files").iterdir()], [".png"])


class Player(unittest.TestCase):
    PLAYER = '<!doctype html><html lang="en"><meta charset="utf-8"><title>Operation replay</title><style>x</style><body>b</body>'

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.dir, ignore_errors=True))
        self.file = self.dir / "player.html"
        self.file.write_text(self.PLAYER, encoding="utf-8")

    def test_the_helper_is_defined_after_the_charset_and_the_page_stays_in_standards_mode(self):
        aipoch.patch_player(self.file)
        text = self.file.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("<!doctype html>"))  # nothing before the doctype
        self.assertLess(text.index('<meta charset="utf-8">'), text.index("window.__name="))

    def test_patching_twice_changes_nothing_more(self):
        aipoch.patch_player(self.file, "zh", "标题")
        once = self.file.read_text(encoding="utf-8")
        aipoch.patch_player(self.file, "zh", "标题")
        self.assertEqual(once, self.file.read_text(encoding="utf-8"))

    def test_a_chinese_film_says_so_and_the_page_gets_the_films_title(self):
        aipoch.patch_player(self.file, "zh", "A & B <film>")
        text = self.file.read_text(encoding="utf-8")
        self.assertIn('<html lang="zh-CN">', text)
        self.assertIn('window.FILM_LANG="zh"', text)
        self.assertIn("<title>A &amp; B &lt;film&gt;</title>", text)

    def test_an_english_film_sets_no_language_marker(self):
        aipoch.patch_player(self.file, "en", "Title")
        self.assertNotIn("FILM_LANG", self.file.read_text(encoding="utf-8"))


@unittest.skipUnless(HAVE_NODE, "Node is not installed")
class RunningTheMaker(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.dir, ignore_errors=True))
        self.job = self.dir / "job"
        self.job.mkdir()
        self.maker = write_fake_maker(self.dir)
        for p in (mock.patch.object(aipoch, "RUNNER", self.maker), mock.patch.object(aipoch, "available", lambda variant="adapted": (True, "")),
                  mock.patch.object(component, "build_variants", lambda: None), mock.patch.object(component, "variant_dir", lambda v: self.dir / f"pkg-{v}")):
            p.start()
            self.addCleanup(p.stop)

    def run_maker(self, mode="ok", cancelled=lambda: False, **kw):
        phases = []
        with mock.patch.dict(os.environ, {"FAKE_MAKER_MODE": mode}):
            result = aipoch.run(self.job, lambda system, user: f"{system} | {user}", lambda name, p: phases.append(name), cancelled, **kw)
        return result, phases

    def test_the_makers_model_question_is_answered_by_ours_and_progress_comes_back(self):
        result, phases = self.run_maker(language="en", variant="adapted")
        self.assertIn("writing", phases)
        self.assertIn("voice", phases)
        self.assertEqual(result["duration"], 12.5)
        # the system prompt reached our model function, the payload was sent as JSON, and the answer went back to the maker
        self.assertTrue(result["title"].startswith("Said: SYSTEM for en/pkg-adapted | "))
        self.assertIn('"hello": "world"', result["title"])

    def test_the_variant_and_the_language_reach_the_maker(self):
        result, _ = self.run_maker(language="zh", variant="standard")
        self.assertIn("SYSTEM for zh/pkg-standard", result["title"])
        config = json.loads((self.job / "config.json").read_text(encoding="utf-8"))
        self.assertEqual((config["language"], config["voice"]), ("zh", "auto"))

    def test_the_makers_own_failure_is_the_error(self):
        with self.assertRaisesRegex(RuntimeError, "The model refused."):
            self.run_maker("fail")

    def test_cancelling_stops_the_maker_and_says_so(self):
        import threading
        import time

        stop = threading.Event()
        threading.Timer(1.0, stop.set).start()
        t0 = time.time()
        with self.assertRaises(InterruptedError):
            self.run_maker("cancel", cancelled=stop.is_set)
        self.assertLess(time.time() - t0, 20)  # not the minute the stand-in would have waited

    def test_a_film_that_cannot_be_made_here_says_why_before_anything_starts(self):
        with mock.patch.object(aipoch, "available", lambda variant="adapted": (False, "The film component is not installed yet.")):
            with self.assertRaisesRegex(RuntimeError, "not installed"):
                aipoch.run(self.job, lambda s, u: "", lambda n, p: None, lambda: False)


class Available(unittest.TestCase):
    def status(self, **parts):
        base = {"installed": all(parts.get(k, True) for k in ("node", "dependencies", "package", "model")), "supported": parts.get("supported", True),
                "parts": {k: parts.get(k, True) for k in ("node", "dependencies", "package", "model")}, "node": "20.1.0", "node_needed": "22.13"}
        return base

    def test_each_reason_has_its_own_words(self):
        with mock.patch.object(component, "status", lambda: self.status(supported=False)):
            self.assertIn("not available for this computer", aipoch.available()[1])
        with mock.patch.object(component, "status", lambda: self.status(node=False)):
            ok, why = aipoch.available()
            self.assertFalse(ok)
            self.assertIn("Node.js 22.13", why)
            self.assertIn("20.1.0", why)
        with mock.patch.object(component, "status", lambda: self.status(model=False)):
            self.assertEqual(aipoch.available(), (False, "The film component is not installed yet."))
        with mock.patch.object(component, "status", lambda: self.status()):
            self.assertEqual(aipoch.available(), (True, ""))

    def test_require_raises_the_error_the_page_turns_into_the_download_offer(self):
        with mock.patch.object(component, "status", lambda: self.status(model=False)):
            with self.assertRaises(aipoch.NotInstalled):
                aipoch.require("adapted", "en")


if __name__ == "__main__":
    unittest.main()
