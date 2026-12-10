"""The step-by-step replay as one file: its steps, its safety (nothing in the session can run or close the page), its pictures and the endpoint that sends it."""

import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from biomni_ui import server as srv
from biomni_ui.film import replay_file
from biomni_ui.film.testing import CONVERSATION


def data_of(page: str) -> dict:
    return json.loads(re.search(r'<script id="data" type="application/json">(.*?)</script>', page, re.S).group(1).replace("<\\/", "</"))


class Steps(unittest.TestCase):
    def test_the_session_is_the_run_screen_not_a_log(self):
        steps = replay_file.steps(CONVERSATION)
        # the request, the plan, one run per piece of work (its code and output are one step), the answer; no thinking and no raw code
        self.assertEqual([s["k"] for s in steps], ["request", "plan", "run", "run", "answer"])
        self.assertEqual(steps[1]["items"][0], {"text": "Load the cohorts", "status": "done"})
        self.assertEqual([s["title"] for s in steps[2:4]], ["Load the three cohorts", "Fit both methods"])  # what each was for: its first comment
        self.assertEqual(steps[2]["elapsed"], 0.4)
        self.assertEqual([s["ts"] for s in steps][:2], [100.0, 100.2])  # the time each step had, for the pauses
        self.assertNotIn("df = load", json.dumps(steps))  # the code is not in the file
        self.assertNotIn("quantile: R2", json.dumps(steps[:4]))  # nor is the raw output

    def test_a_failed_piece_of_work_is_marked(self):
        conversation = json.loads(json.dumps(CONVERSATION))
        conversation["tasks"][0]["events"][4]["text"] = "Traceback (most recent call last):\n  File x\nValueError: bad"
        runs = [s for s in replay_file.steps(conversation) if s["k"] == "run"]
        self.assertEqual([r["failed"] for r in runs], [True, False])

    def test_a_tool_and_an_output_without_code_are_steps_too(self):
        conversation = {"id": "c", "title": "T", "tasks": [{"id": "t", "prompt": "go", "events": [
            {"type": "tool", "tool": "web_search", "query": "TP53 variants", "ts": 1},
            {"type": "observation", "text": "\nfound 3 pages", "elapsed": 2, "ts": 2}]}]}
        runs = [s for s in replay_file.steps(conversation) if s["k"] == "run"]
        self.assertEqual([r["title"] for r in runs], ["web_search · TP53 variants", "found 3 pages"])

    def test_long_text_is_cut_and_marked(self):
        conversation = json.loads(json.dumps(CONVERSATION))
        conversation["tasks"][0]["events"][3]["code"] = "# " + "x" * 500
        conversation["tasks"][0]["events"][7]["text"] = "word " * 6000
        steps = replay_file.steps(conversation)
        run = next(s for s in steps if s["k"] == "run")
        self.assertLessEqual(len(run["title"]), replay_file.MAX_TITLE)
        answer = next(s for s in steps if s["k"] == "answer")
        self.assertLessEqual(len(answer["text"]), replay_file.MAX_ANSWER)
        self.assertTrue(answer["cut"])

    def test_a_very_long_session_is_capped(self):
        conversation = {"id": "c", "title": "Long", "tasks": [{"id": "t", "prompt": "go", "events": [{"type": "code", "language": "python", "code": f"print({i})", "ts": i} for i in range(2000)]}]}
        self.assertEqual(len(replay_file.steps(conversation)), replay_file.MAX_STEPS)

    def test_a_picture_the_session_made_is_inside_the_file_as_a_small_jpeg(self):
        from PIL import Image

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            big = Path(tmp) / "fit.png"
            Image.new("RGB", (3000, 2000), (200, 80, 40)).save(big)
            conversation = json.loads(json.dumps(CONVERSATION))
            conversation["tasks"][0]["events"][6]["artifacts"] = [{"name": "fit.png", "path": str(big), "kind": "image"}, {"name": "gone.png", "path": str(Path(tmp) / "gone.png"), "kind": "image"},
                                                                  {"name": "data.csv", "path": str(Path(tmp) / "data.csv"), "kind": "table"}]
            out = next(s for s in replay_file.steps(conversation) if s["k"] == "run" and s["files"])
        picture = out["files"][0]
        self.assertTrue(picture["image"].startswith("data:image/jpeg;base64,"))
        self.assertLess(len(picture["image"]), 360_000)
        self.assertEqual([f["image"] for f in out["files"][1:]], [None, None])  # a file that is not there, or not a picture, is listed by name
        self.assertEqual([f["name"] for f in out["files"]], ["fit.png", "gone.png", "data.csv"])

    def test_only_a_few_pictures_are_embedded(self):
        from PIL import Image

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            Image.new("RGB", (50, 50), (1, 2, 3)).save(Path(tmp) / "p.png")
            events = [{"type": "observation", "text": "ok", "artifacts": [{"name": f"p{i}.png", "path": str(Path(tmp) / "p.png")}], "ts": i} for i in range(20)]
            steps = replay_file.steps({"id": "c", "title": "T", "tasks": [{"id": "t", "prompt": "go", "events": events}]})
        self.assertEqual(sum(1 for s in steps if s["k"] == "run" and s["files"][0]["image"]), replay_file.MAX_IMAGES)


class Page(unittest.TestCase):
    def test_the_page_carries_the_session_and_the_player(self):
        page = replay_file.build(CONVERSATION, "en")
        self.assertTrue(page.startswith("<!doctype html>"))
        self.assertIn("<title>Quantile versus median normalisation · Replay</title>", page)
        data = data_of(page)
        self.assertEqual((data["lang"], data["title"], len(data["steps"])), ("en", CONVERSATION["title"], 5))
        self.assertEqual(data["t"]["play"], "Play")
        for control in ('id="play"', 'id="seek"', 'id="speed"', 'id="prev"', 'id="next"'):
            self.assertIn(control, page)
        self.assertEqual(len(re.findall(r'<option value="[\d.]+"', page)), 8)  # eight speeds, up to 16x

    def test_the_language_follows_the_session_unless_chosen(self):
        chinese = json.loads(json.dumps(CONVERSATION))
        chinese["tasks"][0]["prompt"] = "比较分位数归一化和中位数归一化在三个队列上的表现。"
        chinese["tasks"][0]["events"][7]["text"] = "分位数归一化拟合更好。"
        page = replay_file.build(chinese)
        self.assertEqual(data_of(page)["lang"], "zh")
        self.assertIn('<html lang="zh-CN">', page)
        self.assertEqual(data_of(page)["t"]["play"], "播放")
        self.assertEqual(data_of(replay_file.build(chinese, "en"))["lang"], "en")  # chosen
        self.assertEqual(data_of(replay_file.build(CONVERSATION))["lang"], "en")

    def test_nothing_in_the_session_can_close_the_data_or_the_page(self):
        evil = json.loads(json.dumps(CONVERSATION))
        evil["title"] = "</title><script>alert(1)</script> __DATA__"
        evil["tasks"][0]["prompt"] = "</script><script>alert(2)</script> "
        evil["tasks"][0]["events"][3]["code"] = "# </script><img src=x onerror=alert(3)>"
        page = replay_file.build(evil, "en")
        self.assertEqual(page.count("<script"), 2)  # the data and the player, and no more
        self.assertEqual(page.count("</script>"), 2)
        self.assertNotIn("<script>alert", page)
        self.assertIn("&lt;/title&gt;&lt;script&gt;alert(1)", page)  # the title is escaped
        data = data_of(page)
        self.assertEqual(data["title"], evil["title"])  # and the data still says what the session said
        self.assertIn("</script>", data["steps"][0]["text"])
        self.assertIn("</script>", data["steps"][2]["title"])  # a step's title is text too
        # the title's words that look like a placeholder are not filled in a second time
        self.assertEqual(len(re.findall(r'"steps": \[', page)), 1)

    def test_the_page_runs_nothing_it_does_not_hold_and_reaches_nowhere(self):
        page = replay_file.build(CONVERSATION, "en")
        csp = re.search(r'Content-Security-Policy" content="([^"]+)"', page).group(1)
        self.assertIn("default-src 'none'", csp)
        self.assertNotIn("connect-src", csp.replace("default-src 'none'", ""))  # no network at all
        self.assertIn("img-src data:", csp)
        self.assertNotRegex(page, r"(src|href)=\"https?://")  # nothing is loaded from outside
        self.assertNotIn("innerHTML", page)  # the player builds text, not markup

    def test_it_is_small(self):
        self.assertLess(len(replay_file.build(CONVERSATION, "en")), 40_000)


class Endpoint(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(srv.app)
        p = mock.patch.object(srv.store, "get_conversation", lambda cid: json.loads(json.dumps(CONVERSATION)) if cid == "c1" else ({"id": "c2", "title": "T", "tasks": [{"id": "t", "prompt": "x", "events": []}]} if cid == "c2" else None))
        p.start()
        self.addCleanup(p.stop)

    def test_the_replay_is_sent_as_a_page_or_a_download(self):
        r = self.client.get("/api/conversations/c1/replay-file")
        self.assertEqual((r.status_code, r.headers["content-type"].split(";")[0]), (200, "text/html"))
        self.assertNotIn("content-disposition", r.headers)
        self.assertEqual(data_of(r.text)["lang"], "en")
        d = self.client.get("/api/conversations/c1/replay-file?download=true&lang=zh")
        self.assertIn("attachment", d.headers["content-disposition"])
        self.assertIn("UTF-8''", d.headers["content-disposition"])  # a title in any language is a safe file name
        self.assertEqual(data_of(d.text)["lang"], "zh")

    def test_a_missing_or_empty_session_says_so(self):
        self.assertEqual(self.client.get("/api/conversations/none/replay-file").status_code, 404)
        r = self.client.get("/api/conversations/c2/replay-file")
        self.assertEqual(r.status_code, 409)
        self.assertIn("nothing to replay", r.json()["detail"])


if __name__ == "__main__":
    unittest.main()
