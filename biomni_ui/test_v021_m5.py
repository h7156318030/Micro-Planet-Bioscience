"""Unit & integration tests for v0.2.1 M5: live session bridge, handoff safety, watchers, world model watch, and /api/assistant/* routes."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from biomni_ui import server
from biomni_ui.agent import assistant, idle, session_bridge
from biomni_ui.automation import proactive, watchers
from biomni_ui.core import paths
from biomni_ui.store import notes, world_model


class TestM5ProactiveFusion(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self._orig_store = notes.STORE
        notes.STORE = self.root / "test_m5.db"
        notes._ready.discard(str(notes.STORE))

    def tearDown(self) -> None:
        notes._ready.discard(str(notes.STORE))
        notes.STORE = self._orig_store
        self._tmp.cleanup()

    def test_session_bridge_snapshot_and_prompt(self) -> None:
        snap = session_bridge.build_bridge_snapshot(
            conversations=[{"id": "conv-12345678", "title": "TP53 drug screen", "project_id": "proj-1"}],
            active_notes=[{"id": "n1", "category": "preference", "text": "Always cite PMIDs"}],
            recent_files=["volcano.png", "deg_table.csv"],
        )
        self.assertEqual(snap["project_id"], "proj-1")
        self.assertEqual(snap["outbound_policy"], "draft_propose")
        prompt = session_bridge.render_bridge_prompt(snap)
        self.assertIn("TP53 drug screen", prompt)
        self.assertIn("volcano.png", prompt)
        self.assertIn("draft/confirm", prompt)

    def test_assistant_turn_context_injects_session_bridge(self) -> None:
        fake_snap = {
            "ts": 1.0,
            "project_id": "proj-alpha",
            "recent_conversations": [{"id": "conv-abcd1234", "title": "KRAS inhibitor panel", "project_id": "proj-alpha"}],
            "active_memory_notes": [{"id": "n1", "category": "Habit", "text": "Prefer GRCh38 coordinates"}],
            "recent_artifacts": ["kras_volcano.png"],
            "outbound_policy": "draft_propose",
        }
        with patch("biomni_ui.agent.session_bridge.build_bridge_snapshot", return_value=fake_snap) as m_snap, patch(
            "biomni_ui.store.plans.brief", return_value="Goal 1"
        ):
            ctx = assistant._turn_context("quick", time.time(), "status?")
        m_snap.assert_called_once()
        self.assertIn("Live Workspace Context (Session Bridge)", ctx)
        self.assertIn("KRAS inhibitor panel", ctx)
        self.assertIn("kras_volcano.png", ctx)
        self.assertIn("Prefer GRCh38 coordinates", ctx)

    def test_handoff_action_approval_gate_and_draft_save(self) -> None:
        self.assertIn("handoff", assistant.ALWAYS_ASK)
        with self.assertRaises(ValueError):
            assistant.save_settings(permissions={"handoff": "auto"})

        h = session_bridge.build_handoff_payload(prompt="Email collaborator summary", target="draft_propose")
        self.assertTrue(h["requires_approval"])
        with self.assertRaises(ValueError):
            session_bridge.build_handoff_payload(prompt="   ")

        thread = assistant.new_thread("quick")
        with patch.object(paths, "data_dir", return_value=self.root / "data"):
            msg = assistant.agent_tool(
                "handoff",
                {"target": "draft_propose", "prompt": "Prepare clinical summary"},
                "quick",
                thread_id=thread["id"],
            )
            self.assertIn("waits for confirmation", msg)
            msgs = assistant.messages(thread["id"])
            self.assertEqual(len(msgs), 1)
            self.assertEqual(msgs[0]["meta"]["status"], "pending")
            self.assertEqual(msgs[0]["meta"]["action"]["name"], "handoff")

            # Confirming saves a draft file instead of sending externally
            view = assistant.confirm(msgs[0]["id"], llm=None)
            done_msg = view["messages"][-1]
            self.assertEqual(done_msg["meta"]["status"], "done")
            self.assertIn("Saved the draft:", done_msg["meta"]["result"])

    def test_folder_watcher_detects_new_file_and_deduplicates(self) -> None:
        snap_file = self.root / "watcher_snapshots.json"
        watch_dir = self.root / "papers"
        watch_dir.mkdir(parents=True)
        (watch_dir / "old.pdf").write_text("pdf", encoding="utf-8")

        folders = [{"id": "lib-1", "name": "Papers", "path": str(watch_dir)}]

        # First scan baselines existing files without emitting noise
        r1 = watchers.scan_folders(folders, snapshot_file=snap_file, persist=True, baseline_on_first=True)
        self.assertEqual(r1["count"], 0)

        # Add a new scientific file and an ignored binary
        time.sleep(0.05)
        (watch_dir / "new_paper.pdf").write_text("pdf2", encoding="utf-8")
        (watch_dir / "ignore.bin").write_text("x", encoding="utf-8")

        r2 = watchers.scan_folders(folders, snapshot_file=snap_file, persist=True, baseline_on_first=True)
        self.assertEqual(r2["count"], 1)
        card = r2["suggestions"][0]
        self.assertEqual(card["files"], ["new_paper.pdf"])
        self.assertTrue(card["requires_approval"])

        # Subsequent unchanged scan emits 0 cards (snapshot + fingerprint dedup)
        r3 = watchers.scan_folders(folders, snapshot_file=snap_file, persist=True, baseline_on_first=True)
        self.assertEqual(r3["count"], 0)

        # Test proactive.watcher_changes inbox emission & _watcher_already dedup
        (watch_dir / "third_paper.csv").write_text("a,b\n1,2\n", encoding="utf-8")
        emitted = proactive.watcher_changes(folders, snapshot_file=snap_file, baseline_on_first=True)
        self.assertEqual(len(emitted), 1)
        fp = emitted[0]["fingerprint"]
        self.assertTrue(proactive._watcher_already(fp))
        # Direct second call with same folder snapshot does not re-emit
        emitted2 = proactive.watcher_changes(folders, snapshot_file=snap_file, baseline_on_first=True)
        self.assertEqual(len(emitted2), 0)

    def test_idle_world_model_watch_detects_and_deduplicates_changes(self) -> None:
        wm_dir = self.root / "world_models"
        wm_dir.mkdir(parents=True)
        pid = "proj-wm"
        world_model.save(
            pid,
            {"objective": "PARP sensitivity", "hypotheses": [{"statement": "BRCA1 loss sensitizes cells to PARP inhibition"}]},
            base_dir=wm_dir,
        )

        # First pass records baseline only
        c1 = idle.world_model_watch([pid], world_model_dir=wm_dir, now=time.time())
        self.assertEqual(c1, [])

        # Unchanged pass emits nothing
        c2 = idle.world_model_watch([pid], world_model_dir=wm_dir, now=time.time())
        self.assertEqual(c2, [])

        # Substantive update emits inbox watch item
        world_model.apply_delta(
            pid,
            {"findings": [{"claim": "IC50 dropped 8x under olaparib", "sources": ["PMID:12345678"]}]},
            base_dir=wm_dir,
        )
        c3 = idle.world_model_watch([pid], world_model_dir=wm_dir, now=time.time())
        self.assertEqual(len(c3), 1)
        self.assertEqual(c3[0]["project_id"], pid)
        inbox = proactive.items(limit=10)
        self.assertTrue(any(i["kind"] == "watch" and "World model changed" in i["title"] for i in inbox))

    def test_assistant_proactive_v2_routes(self) -> None:
        client = TestClient(server.app)

        r_bridge = client.get("/api/assistant/session-bridge")
        self.assertEqual(r_bridge.status_code, 200)
        jb = r_bridge.json()
        self.assertIn("snapshot", jb)
        self.assertIn("prompt_block", jb)
        self.assertEqual(jb["snapshot"]["outbound_policy"], "draft_propose")

        r_bad = client.post("/api/assistant/handoff", json={"prompt": "   ", "target": "workspace"})
        self.assertEqual(r_bad.status_code, 400)

        r_ask = client.post("/api/assistant/handoff", json={"prompt": "Draft summary note", "target": "draft_propose"})
        self.assertEqual(r_ask.status_code, 200)
        jh = r_ask.json()
        self.assertTrue(jh["ok"])
        self.assertTrue(jh["handoff"]["requires_approval"])

        with patch.object(paths, "data_dir", return_value=self.root / "data"):
            r_ok = client.post(
                "/api/assistant/handoff",
                json={"prompt": "Draft summary note", "target": "draft_propose", "confirmed": True, "title": "M5 Test"},
            )
        self.assertEqual(r_ok.status_code, 200)
        self.assertIn("draft", r_ok.json())
        self.assertIn("Saved the draft:", r_ok.json()["draft"]["text"])

        watch_dir = self.root / "scan_route_dir"
        watch_dir.mkdir(parents=True)
        (watch_dir / "dataset.tsv").write_text("col1\tcol2\n", encoding="utf-8")
        with patch.object(watchers, "SNAPSHOT_FILE", self.root / "route_snaps.json"):
            r_scan = client.post(
                "/api/assistant/watchers/scan",
                json={"folders": [{"id": "f1", "name": "Data", "path": str(watch_dir)}], "baseline_on_first": False},
            )
        self.assertEqual(r_scan.status_code, 200)
        js = r_scan.json()
        self.assertEqual(js["watched_folders"], 1)
        self.assertEqual(js["count"], 1)
        self.assertEqual(js["suggestions"][0]["files"], ["dataset.tsv"])


if __name__ == "__main__":
    unittest.main()
