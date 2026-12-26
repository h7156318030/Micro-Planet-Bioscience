"""Unit tests for Stanford Biomni-Eval1 runner, selection presets, scoring, and persistence."""

from __future__ import annotations

import time
from pathlib import Path

from biomni_ui.eval import biomni_eval1


def test_catalog_loads_cached_433():
    cat = biomni_eval1.catalog()
    assert cat["downloaded"] is True
    assert cat["total"] == 433
    assert len(cat["categories"]) == 10


def test_selection_presets():
    rows = biomni_eval1.ensure_dataset()
    q10 = biomni_eval1.select_tasks(rows, preset="quick10")
    assert len(q10) == 10
    assert len({r["task_name"] for r in q10}) == 10

    s30 = biomni_eval1.select_tasks(rows, preset="stratified30")
    assert len(s30) == 30

    full = biomni_eval1.select_tasks(rows, preset="full")
    assert len(full) == 433

    cat_sub = biomni_eval1.select_tasks(rows, preset="categories", categories=["crispr_delivery", "lab_bench_dbqa"], max_per_category=3)
    assert len(cat_sub) == 6
    assert {r["task_name"] for r in cat_sub} == {"crispr_delivery", "lab_bench_dbqa"}


def test_scoring_across_task_types():
    assert biomni_eval1.score_answer("lab_bench_dbqa", "A", "After checking the gene set.\n<answer>A</answer>")["correct"]
    assert not biomni_eval1.score_answer("lab_bench_dbqa", "A", "<answer>C</answer>")["correct"]
    assert biomni_eval1.score_answer("crispr_delivery", "a", "Best option is <answer>a</answer>")["correct"]
    assert biomni_eval1.score_answer("gwas_variant_prioritization", "rs4253311", "Top variant: <answer>rs4253311</answer>")["correct"]
    assert biomni_eval1.score_answer("patient_gene_detection", "ENSG00000161011", "<answer>ENSG00000161011</answer>")["correct"]
    assert biomni_eval1.score_answer("gwas_causal_gene_opentargets", "HNF1A", "<answer>HNF1A</answer>")["correct"]
    assert biomni_eval1.score_answer(
        "rare_disease_diagnosis",
        '{"disease_name": "Gordon syndrome", "OMIM_ID": "114300"}',
        '<answer>{"disease_name": "Gordon syndrome", "OMIM_ID": "114300"}</answer>',
    )["correct"]
    assert biomni_eval1.score_answer(
        "rare_disease_diagnosis",
        '{"disease_name": "Gordon syndrome", "OMIM_ID": "114300"}',
        "The patient most likely has OMIM:114300.",
    )["correct"]


def test_async_run_persists_jsonl(tmp_path: Path):
    def fake_eval(item: dict):
        return f"<answer>{item['answer']}</answer>", ["fake_tool"]

    started = biomni_eval1.start_run(
        preset="quick10",
        execution_mode="direct",
        concurrency=2,
        model_label="unit-test-model",
        eval_fn=fake_eval,
        runs_dir=tmp_path,
    )
    rid = started["run_id"]
    for _ in range(40):
        rec = biomni_eval1.get_run(rid, runs_dir=tmp_path)
        if rec["status"] != "running":
            break
        time.sleep(0.1)
    assert rec["status"] == "done"
    assert rec["completed"] == 10
    assert rec["correct"] == 10
    assert rec["accuracy_pct"] == 100.0
    assert len(biomni_eval1.list_runs(runs_dir=tmp_path)) == 1
