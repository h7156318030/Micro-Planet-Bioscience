"""Where the runs of scheduled tasks are kept (a project for each task unless the user chooses otherwise), and the actions on a project: rename, archive, export."""

import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fastapi.testclient import TestClient

from biomni_ui import server as srv
from biomni_ui.automation import schedules
from biomni_ui.store.store import Store, SCHEDULED_PROJECT


class ScheduledProject(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self.store = Store(Path(self._tmp.name) / "t.db")
        self.addCleanup(self.store.close)

    def test_the_project_is_made_once_and_listed(self):
        self.assertNotIn(SCHEDULED_PROJECT, [p["id"] for p in self.store.list_projects()])
        self.assertEqual(self.store.ensure_scheduled_project(), SCHEDULED_PROJECT)
        self.assertEqual(self.store.ensure_scheduled_project(), SCHEDULED_PROJECT)
        self.assertEqual([p["id"] for p in self.store.list_projects()].count(SCHEDULED_PROJECT), 1)

    def test_a_deleted_project_is_made_again_for_the_next_run(self):
        self.store.ensure_scheduled_project()
        self.assertTrue(self.store.delete_project(SCHEDULED_PROJECT))
        self.assertEqual(self.store.ensure_scheduled_project(), SCHEDULED_PROJECT)

class Runs(unittest.TestCase):
    """One scheduled task, one project: a task never reads what another one kept, unless the user puts them together."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.store = Store(root / "t.db")
        self.addCleanup(self.store.close)
        self.jobs = schedules.ScheduleStore(root / "schedules.json")
        self.seen = []

        def start(prompt, conversation_id=None, extra="", **kw):
            self.seen.append((conversation_id, self.store.conversation_project(conversation_id)))  # where the run finds itself when it begins
            tid = f"t{len(self.seen)}"
            self.store.create_task(tid, conversation_id, prompt)
            return SimpleNamespace(id=tid, conversation_id=conversation_id)

        for target, name, value in ((srv, "store", self.store), (srv, "schedule_store", self.jobs), (srv.manager, "start", start)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.client = TestClient(srv.app)

    def run_job(self, job_id):
        srv._start_scheduled(self.jobs.get(job_id))
        return self.seen[-1][1]

    def body(self, **kw):
        return {"name": "文献", "prompt": "查文献", "kind": "daily", "time": "08:00", "enabled": False, **kw}

    def test_each_task_gets_a_project_of_its_own_and_keeps_it(self):
        a = self.client.post("/api/schedules", json=self.body()).json()
        b = self.client.post("/api/schedules", json=self.body()).json()  # the same name
        first, second = self.run_job(a["id"]), self.run_job(b["id"])
        self.assertNotEqual(first, second)
        self.assertNotIn(first, ("quick", SCHEDULED_PROJECT))
        self.assertEqual(self.run_job(a["id"]), first)
        names = {p["id"]: p["name"] for p in self.store.list_projects()}
        self.assertEqual((names[first], names[second]), ("文献", "文献 (2)"))
        rows = {r["id"]: r for r in self.client.get("/api/schedules").json()}
        self.assertEqual((rows[a["id"]]["project_mode"], rows[a["id"]]["project_name"]), ("own", "文献"))

    def test_the_run_is_in_its_project_before_it_starts(self):
        job = self.jobs.create("天气", "查天气", None, {"kind": "daily", "time": "08:00"})
        project = self.run_job(job["id"])
        conversation = self.seen[-1][0]
        self.assertEqual(self.store.conversation_project(conversation), project)
        self.assertEqual(self.jobs.get(job["id"])["own_project"], project)

    def test_a_chosen_project_and_the_shared_one_are_options(self):
        other = self.store.create_project("Immunology")
        chosen = self.client.post("/api/schedules", json=self.body(project_mode="existing", project_id=other["id"])).json()
        shared = self.client.post("/api/schedules", json=self.body(name="s", project_mode="shared")).json()
        self.assertEqual(self.run_job(chosen["id"]), other["id"])
        self.assertEqual(self.run_job(shared["id"]), SCHEDULED_PROJECT)
        self.assertEqual(self.client.post("/api/schedules", json=self.body(project_mode="existing", project_id="nope")).status_code, 400)
        self.store.delete_project(other["id"])  # the chosen project is gone: the task gets its own, never another task's
        self.assertNotIn(self.run_job(chosen["id"]), ("quick", SCHEDULED_PROJECT, other["id"]))

    def test_a_job_saved_before_gets_its_own_project_and_one_with_a_chosen_project_keeps_it(self):
        other = self.store.create_project("Immunology")
        self.assertEqual(schedules.project_mode({"project_id": "quick"}), "own")
        self.assertEqual(schedules.project_mode({"project_id": other["id"]}), "existing")

    def test_switching_a_job_on_or_off_leaves_where_its_runs_go(self):
        job = self.client.post("/api/schedules", json=self.body(project_mode="shared")).json()
        r = self.client.put(f"/api/schedules/{job['id']}", json={**self.body(enabled=True), "project_id": job["project_id"]})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.run_job(job["id"]), SCHEDULED_PROJECT)

    def test_earlier_runs_move_to_the_own_project_and_sessions_filed_elsewhere_stay(self):
        self.store.ensure_scheduled_project()
        elsewhere = self.store.create_project("Kept")
        job = self.jobs.create("文献", "查文献", None, {"kind": "daily", "time": "08:00"})
        for cid, project, prompt in (("old", SCHEDULED_PROJECT, "查文献"), ("listed", "quick", "x"), ("filed", elsewhere["id"], "查文献"), ("other", SCHEDULED_PROJECT, "别的任务")):
            self.store.create_task(f"t-{cid}", cid, prompt)
            self.store.set_project(cid, project)
        self.jobs.add_history(job["id"], {"time": 1, "status": "started", "conversation_id": "listed"})
        self.jobs.add_history(job["id"], {"time": 2, "status": "started", "conversation_id": "gone"})
        out = self.client.post(f"/api/schedules/{job['id']}/own-project").json()
        self.assertEqual(out["moved"], 2)
        self.assertEqual([self.store.conversation_project(c) for c in ("old", "listed", "filed", "other")],
                         [out["project_id"], out["project_id"], elsewhere["id"], SCHEDULED_PROJECT])

    def test_a_busy_agent_leaves_no_empty_session_behind(self):
        job = self.jobs.create("天气", "查天气", None, {"kind": "daily", "time": "08:00"})
        with mock.patch.object(srv.manager, "start", side_effect=srv.Busy("busy")), self.assertRaises(schedules.SkipRun):
            srv._start_scheduled(self.jobs.get(job["id"]))
        self.assertEqual(self.store.list_conversations(), [])


class ProjectsChange(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name) / "t.db")
        self.addCleanup(self.store.close)
        p = mock.patch.object(srv, "store", self.store)
        p.start()
        self.addCleanup(p.stop)
        self.client = TestClient(srv.app)
        self.project = self.store.create_project("肿瘤")

    def listed(self):
        return {p["id"]: p for p in self.client.get("/api/projects").json()}

    def test_a_project_is_archived_and_restored_and_saving_its_settings_keeps_that(self):
        pid = self.project["id"]
        self.assertEqual(self.client.patch(f"/api/projects/{pid}", json={"archived": True}).status_code, 200)
        self.assertTrue(self.listed()[pid]["archived"])
        self.store.set_project_settings(pid, {"context": "c", "instructions": [], "skills": []})
        self.assertTrue(self.listed()[pid]["archived"])
        self.assertEqual(self.store.get_project_settings(pid)["context"], "c")
        self.client.patch(f"/api/projects/{pid}", json={"archived": False})
        self.assertFalse(self.listed()[pid]["archived"])
        self.assertEqual(self.client.patch("/api/projects/quick", json={"archived": True}).status_code, 404)

    def test_renaming_refuses_a_name_in_use_and_an_empty_change(self):
        other = self.store.create_project("免疫")
        self.assertEqual(self.client.patch(f"/api/projects/{other['id']}", json={"name": "肿瘤"}).status_code, 400)
        self.assertEqual(self.client.patch(f"/api/projects/{other['id']}", json={}).status_code, 400)
        self.assertEqual(self.client.patch(f"/api/projects/{other['id']}", json={"name": "免疫学"}).status_code, 200)

    def test_the_export_holds_the_project_and_each_of_its_sessions_only(self):
        pid = self.project["id"]
        for cid, project, prompt in (("mine", pid, "我的问题"), ("theirs", "quick", "别人的问题")):
            self.store.create_task(f"t-{cid}", cid, prompt)
            self.store.set_project(cid, project)
            self.store.add_event(f"t-{cid}", {"seq": 0, "type": "answer", "text": f"回答 {cid}"})
        r = self.client.get(f"/api/projects/{pid}/export")
        self.assertEqual(r.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            about = json.loads(z.read("project.json"))
            self.assertEqual((about["project"]["name"], [s["id"] for s in about["sessions"]], about["problems"]), ("肿瘤", ["mine"], []))
            transcripts = [z.read(n).decode("utf-8") for n in z.namelist() if n.endswith("transcript.md")]
        self.assertEqual(len(transcripts), 1)
        self.assertIn("回答 mine", transcripts[0])
        self.assertEqual(self.client.get("/api/projects/nope/export").status_code, 404)


if __name__ == "__main__":
    unittest.main()
