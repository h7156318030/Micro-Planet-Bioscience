"""Comprehensive unit & integration tests for the v0.2.1 high-speed biomedical research engine."""

from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path

from biomni_ui.agent import execution_port, reviewer_loop, tool_results
from biomni_ui.core import http_cache, perf_stats
from biomni_ui.papers import screening
from biomni_ui.skills import skill_router
from biomni_ui.store import provenance
from biomni_ui.tools import fast_connectors, pykernel_server


class TestHttpCache(unittest.TestCase):
    def test_sqlite_ttl_cache_roundtrip_and_zero_byte_speedup(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "http_cache.db"
            try:
                key = http_cache.cache_key_for("GET", "https://example.org/api/gene/TP53", None, None)
                payload = json.dumps({"gene": "TP53", "summary": "Tumor protein p53" * 200}).encode("utf-8")

                self.assertIsNone(http_cache.get_cached(key, db_path=db))
                http_cache.put_cached(
                    key,
                    "https://example.org/api/gene/TP53",
                    200,
                    "application/json",
                    payload,
                    ttl_seconds=60,
                    db_path=db,
                )

                t0 = time.perf_counter()
                hit = http_cache.get_cached(key, db_path=db)
                hit_ms = (time.perf_counter() - t0) * 1000.0

                self.assertIsNotNone(hit)
                assert hit is not None
                status, ctype, body = hit
                self.assertEqual(status, 200)
                self.assertEqual(ctype, "application/json")
                self.assertEqual(body, payload)
                self.assertLess(hit_ms, 50.0)

                stats = http_cache.cache_stats(db_path=db)
                self.assertEqual(stats["entries"], 1)
                self.assertGreater(stats["bytes"], 1000)
            finally:
                http_cache.close_cache(db)

    def test_parse_retry_after(self) -> None:
        self.assertEqual(http_cache.parse_retry_after_ms("3", 0), 3000)
        backoff = http_cache.parse_retry_after_ms(None, 0)
        self.assertGreaterEqual(backoff, 400)


class TestFastConnectorsAndRouter(unittest.TestCase):
    def test_38_connectors_registered_and_parallel(self) -> None:
        items = fast_connectors.list_connectors()
        self.assertGreaterEqual(len(items), 38)
        ids = {c["id"] for c in items}
        for must_have in (
            "exa_web_search",
            "pubmed_search",
            "europepmc_search",
            "openalex_search",
            "expand_citations",
            "verify_dois",
            "uniprot_search",
            "pdb_entry",
            "alphafold_prediction",
            "gnomad_gene",
            "clinvar_search",
            "chembl_target",
            "opentargets_target",
            "clinicaltrials_search",
            "reactome_pathways",
            "string_interactions",
        ):
            self.assertIn(must_have, ids)
        self.assertTrue(all(c["scheduling"] == "parallel" for c in items))

    def test_progressive_router_bounds_and_relevance(self) -> None:
        picked = skill_router.select_connectors("Find TP53 protein structure in PDB and AlphaFold and UniProt", max_items=4)
        self.assertGreaterEqual(len(picked), 1)
        self.assertLessEqual(len(picked), 4)
        self.assertTrue(any(c in picked for c in ("uniprot_search", "pdb_entry", "alphafold_prediction")))

        catalog = [
            {"id": "figure-style-composer", "name": "Figure Style Composer", "description": "Publication journal figure formatting"},
            {"id": "indication-dossier", "name": "Indication Dossier", "description": "Drug repurposing clinical target dossier"},
            {"id": "referee-review-prose", "name": "Referee Review", "description": "Peer review manuscript editing"},
            {"id": "unrelated-a", "name": "Unrelated A", "description": "Astronomy stars"},
            {"id": "unrelated-b", "name": "Unrelated B", "description": "Cooking recipes"},
        ]
        skills = skill_router.select_skills("Write a Nature publication figure and referee review", catalog, max_items=3)
        self.assertLessEqual(len(skills), 3)
        self.assertIn("figure-style-composer", skills)

    def test_unknown_connector_raises_value_error(self) -> None:
        with self.assertRaises(ValueError):
            fast_connectors.call_connector("does_not_exist_xyz", {})


class TestAdmissionFreezeAndPagination(unittest.TestCase):
    def test_80_20_freeze_handoff_and_read_page(self) -> None:
        big_payload = json.dumps({
            "_handoff": {"next_cursor": "CUR_999", "total": 5000},
            "rows": [f"row_{i}_" + ("X" * 80) for i in range(400)],
        })
        frozen, shortened = tool_results.freeze_tool_result(big_payload, "call_freeze_test", max_chars=2000, max_lines=50)
        self.assertTrue(shortened)
        self.assertIn("CUR_999", frozen)
        self.assertIn("Do not repeat the original tool", frozen)
        self.assertIn("read_tool_result", frozen)

        page1 = tool_results.read_tool_result_page("call_freeze_test", offset=0, limit=500)
        self.assertEqual(len(page1["text"]), 500)
        self.assertEqual(page1["nextOffset"], 500)
        self.assertEqual(page1["total_chars"], len(big_payload))


class TestScreeningWithJevAndCheckpoint(unittest.TestCase):
    def test_concurrent_screening_and_checkpoint_reuse(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "screen.db"
            papers = [
                {"id": "p1", "title": "KRAS G12C inhibitor in NSCLC clinical trial", "abstract": "Phase 2 sotorasib efficacy in KRAS G12C lung cancer."},
                {"id": "p2", "title": "Solar panel perovskite stability", "abstract": "Photovoltaic efficiency under humidity."},
                {"id": "p3", "title": "KRAS downstream MAPK pathway resistance", "abstract": "Resistance mechanisms in solid tumors."},
                {"id": "p4", "title": "Deep sea hydrothermal vents", "abstract": "Ocean floor geology."},
            ]
            calls = {"count": 0}

            def fake_classifier(item: dict, crit: str) -> dict:
                calls["count"] += 1
                txt = (item.get("title", "") + " " + item.get("abstract", "")).lower()
                verdict = "match" if "kras" in txt else "no-match"
                return {"verdict": verdict, "probabilities": {verdict: 0.92}, "model": "jev-test", "engine": "test"}

            r1 = screening.screen_papers(papers, "KRAS G12C cancer therapy", max_workers=4, classifier_fn=fake_classifier, db_path=db)
            self.assertEqual(r1["total"], 4)
            self.assertEqual(r1["counts"]["match"], 2)
            self.assertEqual(r1["counts"]["no-match"], 2)
            self.assertEqual(calls["count"], 4)

            # Second run MUST hit SQLite SHA-256 checkpoint and invoke classifier 0 times!
            r2 = screening.screen_papers(papers, "KRAS G12C cancer therapy", max_workers=4, classifier_fn=fake_classifier, db_path=db)
            self.assertEqual(calls["count"], 4)
            self.assertEqual(r2["cached_hits"], 4)


class TestReviewerLoopAndProvenance(unittest.TestCase):
    def test_stale_detection_and_bounded_fix_loop(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "report.md"
            target.write_text("# Draft\nMissing figure caption.\n", encoding="utf-8")

            attempts = {"n": 0}

            def review_fn(answer: str) -> str:
                if "Figure 1" not in answer:
                    return "VERDICT: REVISE\n- Missing Figure 1 caption\n"
                return "VERDICT: PASS\n"

            def fix_fn(answer: str, issues: list[str]) -> str:
                attempts["n"] += 1
                updated = answer + "\nFigure 1: Survival curve.\n"
                target.write_text(updated, encoding="utf-8")
                return updated

            out = reviewer_loop.run_review_fix_loop(
                initial_answer=target.read_text(encoding="utf-8"),
                review_fn=review_fn,
                fix_fn=fix_fn,
                artifact_paths=[target],
                max_fix_rounds=2,
            )
            self.assertEqual(out["verdict"], "pass")
            self.assertEqual(attempts["n"], 1)
            self.assertIn("Figure 1", out["final_answer"])

    def test_provenance_dag_store(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "prov.db"
            fig = Path(td) / "volcano.png"
            fig.write_bytes(b"\x89PNG\r\n\x1a\nFAKEPNG")
            rec = provenance.record_artifact(
                conversation_id="conv-123",
                task_id="call-456",
                artifact_path=fig,
                input_files=["counts.csv"],
                tool_calls=["python", "fast_connector"],
                code_snippet="plt.savefig('volcano.png')",
                model="test-model",
                db_path=db,
            )
            self.assertEqual(rec["conversation_id"], "conv-123")
            rows = provenance.list_for_conversation("conv-123", db_path=db)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["artifact_sha256"], rec["artifact_sha256"])


class TestKernelGuardsAndExecutionPorts(unittest.TestCase):
    def test_budget_text_io_caps_runaway_output(self) -> None:
        buf = pykernel_server._BudgetTextIO(limit=512)
        for i in range(100):
            buf.write(f"line_{i}_" + ("A" * 50) + "\n")
        out = buf.finalize()
        self.assertTrue(buf._truncated)
        self.assertIn("kernel output budget reached", out)
        self.assertLess(len(out), 900)

    def test_execution_ports_and_perf_snapshot(self) -> None:
        ports = execution_port.list_execution_ports()
        self.assertTrue(any(p["id"] == "native" and p["available"] for p in ports))
        snap = perf_stats.snapshot()
        self.assertEqual(snap["fast_connectors_count"], 38)
        self.assertTrue(snap["engines"]["http_ttl_cache"])
        self.assertTrue(snap["engines"]["fast_connectors"])
        self.assertTrue(snap["engines"]["kernel_guards"])
        self.assertTrue(snap["engines"]["admission_freeze"])

    def test_builtin_skills_present(self) -> None:
        skills_dir = Path(__file__).resolve().parent / "skills" / "builtin_skills"
        for fname in ("figure-style-composer.md", "indication-dossier.md", "referee-review-prose.md"):
            self.assertTrue((skills_dir / fname).is_file(), f"Missing builtin skill: {fname}")


class TestServerV021Endpoints(unittest.TestCase):
    def test_fastapi_v021_routes(self) -> None:
        from fastapi.testclient import TestClient
        from biomni_ui import server

        client = TestClient(server.app)

        r = client.get("/api/fast-connectors")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(data["count"], 38)

        r_bad = client.post("/api/fast-connectors/does_not_exist/call", json={"params": {}})
        self.assertEqual(r_bad.status_code, 404)

        r_route = client.post("/api/fast-connectors/route", json={"query": "clinical trials for KRAS G12C in NSCLC"})
        self.assertEqual(r_route.status_code, 200)
        self.assertIn("connectors", r_route.json())

        r_ports = client.get("/api/execution-ports")
        self.assertEqual(r_ports.status_code, 200)
        self.assertIn("ports", r_ports.json())
        self.assertIn("jev_provider", r_ports.json())

        r_perf = client.get("/api/perf")
        self.assertEqual(r_perf.status_code, 200)
        self.assertEqual(r_perf.json()["fast_connectors_count"], 38)


if __name__ == "__main__":
    unittest.main()
