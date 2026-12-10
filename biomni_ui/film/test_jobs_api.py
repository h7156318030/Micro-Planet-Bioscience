"""The film jobs and the film endpoints, with the server's store, model and film folder replaced and the Node film maker replaced by a stand-in (no model, no voice, no network)."""

import json
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from biomni_ui import server as srv
from biomni_ui.film import aipoch, component, jobs, speech
from biomni_ui.film.testing import CONVERSATION

PLAYER = '<!doctype html><html lang="en"><meta charset="utf-8"><title>Operation replay</title><body>player</body>'


def fake_run(folder, infer, on_phase, cancelled, variant="adapted", language="en", voice="auto"):
    """Stands in for aipoch.run: reports two phases, asks the model once, and writes the player and the sources where the package would."""
    on_phase("writing", {})
    answer = infer("SYSTEM", "USER")
    on_phase("voice", {})
    if cancelled():
        raise InterruptedError("cancelled")
    out = Path(folder) / "output"
    out.mkdir(parents=True, exist_ok=True)
    (out / "player.html").write_text(PLAYER, encoding="utf-8")
    (out / "sources.zip").write_bytes(b"PK-sources")
    return {"playerPath": str(out / "player.html"), "sourcePath": str(out / "sources.zip"), "duration": 42.3, "title": f"{variant}/{language}/{voice}: {answer}"}


class Setup(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.seen = {}

        def ask(llm, system, user):
            self.seen["system"], self.seen["user"] = system, user
            return "the model's words"

        for p in (mock.patch.object(jobs, "ROOT", Path(self.tmp)), mock.patch.object(srv, "ROOT", Path(self.tmp)),
                  mock.patch.object(srv.store, "get_conversation", lambda cid: json.loads(json.dumps(CONVERSATION)) if cid == "c1" else None),
                  mock.patch.object(srv, "_llm", lambda: object()), mock.patch.object(srv.assist, "_ask", ask),
                  mock.patch.object(aipoch, "run", fake_run), mock.patch.object(aipoch, "available", lambda variant="adapted": (True, ""))):
            p.start()
            self.addCleanup(p.stop)
        self.client = TestClient(srv.app)

    def wait(self, job_id, seconds=30):
        end = time.time() + seconds
        job = self.client.get(f"/api/films/{job_id}").json()
        while job["state"] == "running" and time.time() < end:
            time.sleep(0.1)
            job = self.client.get(f"/api/films/{job_id}").json()
        return job


class Films(Setup):
    def test_start_poll_play_download_and_delete(self):
        r = self.client.post("/api/conversations/c1/film", json={"kind": "replay", "variant": "adapted", "language": "zh", "voice": "edge"})
        self.assertEqual(r.status_code, 200, r.text)
        job = r.json()
        self.assertEqual((job["state"], job["steps"], job["variant"], job["language"]), ("running", 5, "adapted", "zh"))
        job = self.wait(job["id"])
        self.assertEqual(job["state"], "done", job.get("error"))
        self.assertTrue(job["player"])
        self.assertEqual(job["seconds"], 42.3)
        self.assertEqual(job["title"], "adapted/zh/edge: the model's words")  # the maker's question went to the app's model, and the settings reached the maker
        self.assertEqual(self.seen, {"system": "SYSTEM", "user": "USER"})
        self.assertEqual([j["id"] for j in self.client.get("/api/conversations/c1/films").json()["films"]], [job["id"]])
        player = self.client.get(f"/api/films/{job['id']}/player")
        self.assertEqual((player.status_code, player.headers["content-type"].split(";")[0]), (200, "text/html"))
        self.assertIn("window.__name=", player.text)  # made ready to open anywhere
        self.assertIn('<html lang="zh-CN">', player.text)  # and marked as Chinese
        self.assertEqual(player.headers["content-security-policy"], "sandbox allow-scripts")  # the player's own script has no access to this app
        self.assertIn("attachment", self.client.get(f"/api/films/{job['id']}/player?download=true").headers["content-disposition"])
        self.assertEqual(self.client.get(f"/api/films/{job['id']}/sources").content, b"PK-sources")
        for gone in ("video", "captions", "script", "elsewhere"):  # the files of the removed quick maker are not served
            self.assertEqual(self.client.get(f"/api/films/{job['id']}/{gone}").status_code, 404, gone)
        self.assertEqual(self.client.delete(f"/api/films/{job['id']}").json()["state"], "deleted")
        self.assertEqual(self.client.get(f"/api/films/{job['id']}").status_code, 404)

    def test_the_standard_maker_is_always_english(self):
        job = self.client.post("/api/conversations/c1/film", json={"kind": "explain", "variant": "standard", "language": "zh"}).json()
        job = self.wait(job["id"])
        self.assertEqual((job["variant"], job["language"]), ("standard", "en"))
        self.assertTrue(job["title"].startswith("standard/en/"))

    def test_an_unknown_voice_becomes_automatic(self):
        job = self.client.post("/api/conversations/c1/film", json={"kind": "replay", "language": "zh", "voice": "robot"}).json()
        self.assertEqual(self.wait(job["id"])["voice"], "auto")

    def test_wrong_requests_say_so(self):
        self.assertEqual(self.client.post("/api/conversations/none/film", json={}).status_code, 404)
        self.assertEqual(self.client.post("/api/conversations/c1/film", json={"kind": "trailer"}).status_code, 400)
        self.assertEqual(self.client.post("/api/conversations/c1/film", json={"variant": "quick"}).status_code, 400)
        self.assertEqual(self.client.post("/api/conversations/c1/film", json={"language": "fr"}).status_code, 400)

    def test_a_film_of_this_session_cannot_be_started_twice_at_once(self):
        gate = {"open": False}

        def slow(folder, infer, on_phase, cancelled, **kw):
            while not gate["open"] and not cancelled():
                time.sleep(0.05)
            raise InterruptedError("cancelled") if cancelled() else RuntimeError("stopped")

        with mock.patch.object(aipoch, "run", slow):
            first = self.client.post("/api/conversations/c1/film", json={"kind": "replay"})
            self.assertEqual(first.status_code, 200)
            second = self.client.post("/api/conversations/c1/film", json={"kind": "replay"})
            self.assertEqual(second.status_code, 409)
            self.assertIn("already", second.json()["detail"])
            self.assertEqual(self.client.delete(f"/api/films/{first.json()['id']}").json()["state"], "cancelling")
            self.assertEqual(self.wait(first.json()["id"])["state"], "cancelled")
            gate["open"] = True

    def test_a_failure_is_reported_and_leaves_no_player(self):
        def broken(*a, **k):
            raise RuntimeError("The model could not write a script.")

        with mock.patch.object(aipoch, "run", broken):
            job = self.client.post("/api/conversations/c1/film", json={"kind": "replay"}).json()
            job = self.wait(job["id"])
        self.assertEqual((job["state"], job["error"], job["player"]), ("failed", "The model could not write a script.", False))
        self.assertEqual(self.client.get(f"/api/films/{job['id']}/player").status_code, 404)

    def test_a_session_with_nothing_in_it_is_refused(self):
        empty = {"id": "c2", "title": "Empty", "tasks": [{"id": "t", "prompt": "", "events": [{"type": "status", "state": "running", "ts": 1}]}]}
        with mock.patch.object(srv.store, "get_conversation", lambda cid: empty):
            r = self.client.post("/api/conversations/c2/film", json={"kind": "replay"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("no work or answer", r.json()["detail"])

    def test_a_job_that_was_running_when_the_server_stopped_is_marked_interrupted(self):
        job = {"id": "ghost", "conversation_id": "c1", "kind": "replay", "state": "running", "step": 2, "steps": 5, "label": "script", "started": time.time() - 5, "elapsed": 0, "title": "", "error": "",
               "seconds": 0, "player": False}
        jobs._write(job)
        got = self.client.get("/api/films/ghost").json()
        self.assertEqual(got["state"], "failed")
        self.assertIn("interrupted", got["error"])


class NotInstalled(Setup):
    def test_without_the_component_the_start_is_refused_with_the_reason_and_nothing_is_made(self):
        why = "The film component is not installed yet."
        with mock.patch.object(aipoch, "available", lambda variant="adapted": (False, why)):
            r = self.client.post("/api/conversations/c1/film", json={"kind": "replay"})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["detail"], why)
        self.assertEqual(self.client.get("/api/conversations/c1/films").json()["films"], [])


class ComponentEndpoints(Setup):
    def test_the_status_the_install_the_cancel_and_the_removal(self):
        st = self.client.get("/api/film-component").json()
        self.assertTrue({"installed", "parts", "supported", "download_bytes", "size", "job"} <= set(st))
        started = []
        with mock.patch.object(component, "start_install", lambda: started.append(1) or {"state": "running", "phase": "starting", "percent": 0.0, "message": "", "error": "", "started": 1.0}):
            r = self.client.post("/api/film-component/install")
        self.assertEqual((r.status_code, r.json()["state"], started), (200, "running", [1]))
        with mock.patch.object(component, "start_install", side_effect=ValueError("The film component is already being installed.")):
            self.assertEqual(self.client.post("/api/film-component/install").status_code, 409)
        with mock.patch.object(component, "cancel_install", lambda: True):
            self.assertEqual(self.client.delete("/api/film-component/install").json(), {"cancelled": True})
        with mock.patch.object(component, "uninstall", lambda: True), mock.patch.object(component, "status", lambda: {"installed": False}):
            self.assertEqual(self.client.delete("/api/film-component").json(), {"installed": False})
        with mock.patch.object(component, "uninstall", lambda: False):
            self.assertEqual(self.client.delete("/api/film-component").status_code, 409)


class Voices(Setup):
    def test_the_voices_and_a_sample(self):
        self.assertTrue(self.client.get("/api/films/voices").json()["voices"]["windows"])
        self.assertEqual(self.client.post("/api/films/voice-sample", json={"engine": "robot"}).status_code, 400)
        self.assertEqual(self.client.post("/api/films/voice-sample", json={"engine": "kokoro"}).status_code, 400)  # the removed quick maker's voice is not offered

        def sample(engine, lang, out):
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(b"RIFFfake")
            return {"engine": "windows", "seconds": 0.5}

        with mock.patch.object(speech, "sample", sample):
            r = self.client.post("/api/films/voice-sample", json={"engine": "auto", "language": "zh"})
        self.assertEqual((r.status_code, r.headers["x-voice"], r.headers["content-type"]), (200, "windows", "audio/wav"))


if __name__ == "__main__":
    unittest.main()
