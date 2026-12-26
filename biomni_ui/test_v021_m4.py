"""Unit tests for v0.2.1 M4: KB autodiscover, hybrid vector memory, bitemporal resolution & non-destructive removal."""

from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from biomni_ui import server
from biomni_ui.store import hybrid_memory, kb, kb_autodiscover, libraries, notes


class TestM4KnowledgeAndMemory(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self._tmp.name)
        self._saved_store = notes.STORE
        notes.STORE = self.root / "db" / "app.db"

    def tearDown(self) -> None:
        notes.STORE = self._saved_store
        self._tmp.cleanup()

    def test_autodiscover_classifies_research_folders(self) -> None:
        reg = self.root / "FDA_Guidelines"
        reg.mkdir()
        (reg / "ich_e6_gcp.pdf").write_text("pdf", encoding="utf-8")
        (reg / "fda_oncology_2026.pdf").write_text("pdf", encoding="utf-8")
        data = self.root / "scRNA_Datasets"
        data.mkdir()
        (data / "counts.csv").write_text("a,b\n1,2\n", encoding="utf-8")
        (data / "metadata.tsv").write_text("id\tgroup\n1\tA\n", encoding="utf-8")

        found = kb_autodiscover.discover_folders([self.root], max_depth=2)
        by_name = {f["name"]: f for f in found}
        self.assertIn("FDA_Guidelines", by_name)
        self.assertEqual(by_name["FDA_Guidelines"]["suggested_category"], "regulations")
        self.assertIn("scRNA_Datasets", by_name)
        self.assertEqual(by_name["scRNA_Datasets"]["suggested_category"], "datasets")

    def test_bitemporal_memory_supersedes_older_duplicate(self) -> None:
        items = [
            {"id": "n1", "category": "preference", "status": "approved", "created_at": "2026-01-01", "text": "Use ggplot2 publication theme for RNA-seq volcano plots"},
            {"id": "n2", "category": "preference", "status": "approved", "created_at": "2026-06-01", "text": "Use ggplot2 publication theme for RNA-seq volcano plots always"},
            {"id": "n3", "category": "fact", "status": "approved", "created_at": "2026-03-01", "text": "TP53 is a tumor suppressor gene"},
        ]
        resolved = hybrid_memory.resolve_bitemporal_notes(items)
        by_id = {r["id"]: r for r in resolved}
        self.assertTrue(by_id["n2"]["is_active"])
        self.assertFalse(by_id["n1"]["is_active"])
        self.assertEqual(by_id["n1"]["superseded_by"], "n2")
        self.assertTrue(by_id["n3"]["is_active"])

    def test_bitemporal_notes_py_schema_project_isolation_and_user_protection(self) -> None:
        items = [
            # User-authored distinct notes in same category & project must BOTH remain active
            {"id": "u1", "project_id": "proj1", "category": "Preference", "status": "approved", "source": "you", "created": 100.0, "updated": 100.0, "text": "Prefer human GRCh38"},
            {"id": "u2", "project_id": "proj1", "category": "Preference", "status": "approved", "source": "you", "created": 200.0, "updated": 200.0, "text": "Prefer mouse GRCh38"},
            # Near-identical user-authored note IS superseded
            {"id": "u3_old", "project_id": "proj1", "category": "Convention", "status": "approved", "source": "you", "created": 100.0, "updated": 100.0, "text": "Report p-values with three decimal places"},
            {"id": "u3_new", "project_id": "proj1", "category": "Convention", "status": "approved", "source": "you", "created": 200.0, "updated": 200.0, "text": "Report p-values with three decimal places."},
            # Cross-project isolation: proj2 must NOT supersede proj1
            {"id": "p1", "project_id": "proj1", "category": "General", "status": "approved", "source": "agent", "created": 100.0, "updated": 100.0, "text": "Use DESeq2 FDR threshold 0.05 for differential expression"},
            {"id": "p2", "project_id": "proj2", "category": "General", "status": "approved", "source": "agent", "created": 300.0, "updated": 300.0, "text": "Use DESeq2 FDR threshold 0.05 for differential expression analysis"},
        ]
        resolved = hybrid_memory.resolve_bitemporal_notes(items)
        by_id = {r["id"]: r for r in resolved}
        self.assertTrue(by_id["u1"]["is_active"])
        self.assertTrue(by_id["u2"]["is_active"])
        self.assertFalse(by_id["u3_old"]["is_active"])
        self.assertEqual(by_id["u3_old"]["superseded_by"], "u3_new")
        self.assertTrue(by_id["p1"]["is_active"])
        self.assertTrue(by_id["p2"]["is_active"])

    def test_notes_pick_and_profile_never_recall_superseded_notes(self) -> None:
        with notes._db() as db:
            notes._save(db, {
                "id": "old_ag",
                "text": "Use DESeq2 volcano plot theme for RNA-seq",
                "created": 100.0,
                "updated": 100.0,
                "status": notes.APPROVED,
                "project_id": None,
                "category": "Convention",
                "source": "agent",
                "evidence": 1,
                "task_ids": ["t1"],
                "note": "",
            })
            notes._save(db, {
                "id": "new_ag",
                "text": "Use DESeq2 volcano plot theme for RNA-seq always",
                "created": 200.0,
                "updated": 200.0,
                "status": notes.APPROVED,
                "project_id": None,
                "category": "Convention",
                "source": "agent",
                "evidence": 1,
                "task_ids": ["t2"],
                "note": "",
            })
            notes._save(db, {
                "id": "old_pref",
                "text": "Always export publication figures as SVG",
                "created": 100.0,
                "updated": 100.0,
                "status": notes.APPROVED,
                "project_id": None,
                "category": "Preference",
                "source": "agent",
                "evidence": 1,
                "task_ids": ["t1"],
                "note": "",
            })
            notes._save(db, {
                "id": "new_pref",
                "text": "Always export publication figures as SVG and PNG",
                "created": 200.0,
                "updated": 200.0,
                "status": notes.APPROVED,
                "project_id": None,
                "category": "Preference",
                "source": "agent",
                "evidence": 1,
                "task_ids": ["t2"],
                "note": "",
            })
        picked = notes.pick("RNA-seq volcano plot", project_id=None, enabled=True)
        picked_ids = {p["id"] for p in picked}
        self.assertIn("new_ag", picked_ids)
        self.assertNotIn("old_ag", picked_ids)

        prof = notes.profile_items(project_id=None, enabled=True)
        prof_ids = {p["id"] for p in prof}
        self.assertIn("new_pref", prof_ids)
        self.assertNotIn("old_pref", prof_ids)

    def test_hybrid_search_fuses_kb_and_active_notes(self) -> None:
        hits = hybrid_memory.hybrid_search(
            "RNA-seq volcano plots",
            kb_results=[{"id": "k1", "title": "RNA-seq pipeline SOP", "subtitle": "volcano", "snippet": "DESeq2 volcano plot guide", "kind": "file"}],
            note_items=[
                {"id": "n1", "category": "pref", "status": "approved", "created_at": "2026-01-01", "text": "Prefer volcano plots for RNA-seq"},
                {"id": "n2", "category": "pref", "status": "approved", "created_at": "2026-06-01", "text": "Prefer volcano plots for RNA-seq with FDR 0.05"},
            ],
        )
        ids = [h["id"] for h in hits]
        self.assertIn("k1", ids)
        self.assertIn("n2", ids)
        self.assertNotIn("n1", ids)

    def test_persistent_kb_vectors_semantic_partial_overlap_and_agent_search(self) -> None:
        folder = self.root / "rna_sop"
        folder.mkdir()
        (folder / "volcano_guide.md").write_text(
            "DESeq2 differential gene expression transcriptome pipeline and volcano plot visualization at FDR 0.05.",
            encoding="utf-8",
        )
        lib = libraries.add(str(folder), "RNA SOP")
        expected_id = f"file:{lib['id']}:volcano_guide.md"

        # Exact AND-match search returns nothing when query mixes partial overlap + synonyms
        self.assertEqual(kb.search("volcanic transcriptomics chart"), [])

        # Warm the persistent vector index, then time offline query latency
        _ = hybrid_memory.hybrid_search("volcanic transcriptomics chart")
        t0 = time.perf_counter()
        hits = hybrid_memory.hybrid_search("volcanic transcriptomics chart")
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertTrue(any(h["id"] == expected_id and h["source"] == "kb" for h in hits))
        self.assertLess(elapsed_ms, 50.0)

        db = notes._connect()
        try:
            vec_count = db.execute("SELECT COUNT(*) FROM kb_vectors WHERE item_id = ?", (expected_id,)).fetchone()[0]
            self.assertEqual(vec_count, 1)
        finally:
            db.close()

        agent_out = kb.agent_search("volcanic transcriptomics chart")
        self.assertTrue(agent_out.startswith("Items in the knowledge base matching "))
        self.assertIn(expected_id, agent_out)

        empty_out = kb.agent_search("xyzzy_nonexistent_token_999")
        self.assertTrue(empty_out.startswith("Nothing in the knowledge base matches "))

    def test_nondestructive_removal_keeps_all_source_disk_files(self) -> None:
        folder = self.root / "lab_protocols"
        folder.mkdir()
        f1 = folder / "protocol_a.md"
        f2 = folder / "assay_counts.csv"
        f1.write_text("SOP step 1: buffer at pH 7.4", encoding="utf-8")
        f2.write_text("gene,count\nTP53,42\n", encoding="utf-8")

        cat = libraries.add_category("Assay SOPs")
        lib = libraries.add(str(folder), "Lab Protocols", cat["id"])
        self.assertEqual(lib["files"], 2)

        # Deleting category moves library to 'other' and touches 0 disk files
        self.assertTrue(libraries.delete_category(cat["id"]))
        self.assertTrue(f1.is_file())
        self.assertTrue(f2.is_file())

        # Removing library via API moves link to Trash and deletes 0 source disk files
        client = TestClient(server.app)
        resp = client.delete(f"/api/libraries/{lib['id']}")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(libraries.libraries(), [])
        self.assertTrue(f1.is_file())
        self.assertTrue(f2.is_file())
        self.assertEqual(f1.read_text(encoding="utf-8"), "SOP step 1: buffer at pH 7.4")
        self.assertEqual(f2.read_text(encoding="utf-8"), "gene,count\nTP53,42\n")

    def test_knowledge_v2_routes(self) -> None:
        notes.add("Always normalize RNA-seq counts with TPM", category="Preference")
        client = TestClient(server.app)

        r_auto = client.get("/api/kb/autodiscover?max_results=5")
        self.assertEqual(r_auto.status_code, 200)
        self.assertIn("folders", r_auto.json())

        r_search = client.post("/api/kb/hybrid-search", json={"query": "TPM normalize RNA-seq", "limit": 5})
        self.assertEqual(r_search.status_code, 200)
        body = r_search.json()
        self.assertGreaterEqual(body["count"], 1)
        self.assertEqual(body["results"][0]["source"], "memory")

        r_tl = client.get("/api/kb/memory-timeline")
        self.assertEqual(r_tl.status_code, 200)
        tl = r_tl.json()
        self.assertEqual(tl["active"], 1)
        self.assertEqual(tl["superseded"], 0)

    def test_runner_recall_for_supplements_with_bounded_kb_hits_and_memory_call_filters_superseded(self) -> None:
        from biomni_ui.agent import native_agent, runner

        folder = self.root / "kb_recall"
        folder.mkdir()
        (folder / "car_t_sop.md").write_text(
            "CAR-T potency assay SOP: IFN-gamma release and cytotoxicity thresholds for release testing.",
            encoding="utf-8",
        )
        lib = libraries.add(str(folder), "CAR-T SOP")

        with notes._db() as db:
            notes._save(db, {
                "id": "old_n",
                "text": "Use IFN-gamma ELISA for CAR-T potency assay",
                "created": 100.0,
                "updated": 100.0,
                "status": notes.APPROVED,
                "project_id": None,
                "category": "Convention",
                "source": "agent",
                "evidence": 1,
                "task_ids": ["t1"],
                "note": "",
            })
            notes._save(db, {
                "id": "new_n",
                "text": "Use IFN-gamma ELISA for CAR-T potency assay always",
                "created": 200.0,
                "updated": 200.0,
                "status": notes.APPROVED,
                "project_id": None,
                "category": "Convention",
                "source": "agent",
                "evidence": 1,
                "task_ids": ["t2"],
                "note": "",
            })

        mgr = object.__new__(runner.Manager)
        task = runner.Task(prompt="CAR-T potency assay IFN-gamma", conversation_id="c-recall")
        item_id = f"file:{lib['id']}:car_t_sop.md"

        # A quick task (no project) is never shown library items: the whole library is not injected into unrelated work.
        recalled = mgr._recall_for(task, project_id=None, memory_on=True, roles={})
        self.assertNotIn(item_id, recalled)
        self.assertNotIn("## Items linked to this project", recalled)
        self.assertIn("always", recalled)  # the user's memory notes still reach it

        # An item linked to ANOTHER project does not reach this project either.
        kb.link(item_id, "project", "other-project")
        self.assertNotIn(item_id, mgr._recall_for(task, project_id="p1", memory_on=True, roles={}))

        # Linked to this project, it is shown, within the size bound.
        kb.link(item_id, "project", "p1")
        recalled = mgr._recall_for(task, project_id="p1", memory_on=True, roles={})
        self.assertIn(item_id, recalled)
        self.assertIn("## Items linked to this project", recalled)
        kb_section = recalled.split("## Items linked to this project", 1)[1].split("\n\n")[0]
        self.assertLessEqual(len("## Items linked to this project" + kb_section), 1300)

        # Disabled memory returns no KB supplement either
        self.assertEqual(mgr._recall_for(task, project_id="p1", memory_on=False, roles={}), "")

        # _memory_call excludes superseded agent note
        mem_out = native_agent._memory_call({"query": "CAR-T potency"}, lambda _pid: True, earlier_tasks=False)
        self.assertIn("always", mem_out)
        self.assertNotIn("CAR-T potency assay\n", mem_out)


if __name__ == "__main__":
    unittest.main()
