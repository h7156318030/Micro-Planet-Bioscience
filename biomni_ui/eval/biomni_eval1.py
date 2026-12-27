"""Stanford Biomni-Eval1 (433 tasks, 10 biomedical categories) built-in runner.

Uses Micro-Planet Bioscience's own configured LLM / Agent runtime (0 external
harness quota). Streams every completed question immediately to JSONL under
`ui_data/eval1_runs/<run_id>.jsonl` so interrupted runs preserve all traces.

Dataset source (lazy-downloaded, never bundled into installers):
  https://huggingface.co/datasets/biomni/Eval1/resolve/main/biomni_eval1_dataset.parquet
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
CACHE_FILE = ROOT / "ui_data" / "eval1_cache" / "biomni_eval1_dataset.parquet"
RUNS_DIR = ROOT / "ui_data" / "eval1_runs"
DATASET_URL = "https://huggingface.co/datasets/biomni/Eval1/resolve/main/biomni_eval1_dataset.parquet"

# Published Stanford Biomni-A1 official reference baselines (Huang et al., bioRxiv 2025)
CATEGORY_META: dict[str, dict[str, Any]] = {
    "screen_gene_retrieval": {
        "label_zh": "CRISPR 筛选基因检索",
        "label_en": "Screen Gene Retrieval",
        "baseline_pct": None,
        "baseline_note": "Biomni-Eval1",
        "answer_type": "symbol",
    },
    "lab_bench_seqqa": {
        "label_zh": "分子序列与克隆 (SeqQA)",
        "label_en": "LAB-Bench SeqQA",
        "baseline_pct": 81.9,
        "baseline_note": "Biomni-A1 81.9% · Human 78.8%",
        "answer_type": "letter_upper",
    },
    "lab_bench_dbqa": {
        "label_zh": "生物数据库问答 (DbQA)",
        "label_en": "LAB-Bench DbQA",
        "baseline_pct": 74.4,
        "baseline_note": "Biomni-A1 74.4% · Human 74.7%",
        "answer_type": "letter_upper",
    },
    "gwas_causal_gene_gwas_catalog": {
        "label_zh": "GWAS 因果基因 (Catalog)",
        "label_en": "GWAS Causal Gene (Catalog)",
        "baseline_pct": None,
        "baseline_note": "Biomni-Eval1",
        "answer_type": "symbol",
    },
    "gwas_causal_gene_opentargets": {
        "label_zh": "GWAS 因果基因 (OpenTargets)",
        "label_en": "GWAS Causal Gene (OpenTargets)",
        "baseline_pct": None,
        "baseline_note": "Biomni-Eval1",
        "answer_type": "symbol",
    },
    "gwas_causal_gene_pharmaprojects": {
        "label_zh": "GWAS 因果基因 (PharmaProjects)",
        "label_en": "GWAS Causal Gene (PharmaProjects)",
        "baseline_pct": None,
        "baseline_note": "Biomni-Eval1",
        "answer_type": "symbol",
    },
    "gwas_variant_prioritization": {
        "label_zh": "GWAS 变异位点优先级",
        "label_en": "GWAS Variant Prioritization",
        "baseline_pct": None,
        "baseline_note": "Biomni-Eval1",
        "answer_type": "rsid",
    },
    "patient_gene_detection": {
        "label_zh": "患者表型致病基因检测",
        "label_en": "Patient Gene Detection",
        "baseline_pct": None,
        "baseline_note": "Biomni-Eval1",
        "answer_type": "ensembl",
    },
    "rare_disease_diagnosis": {
        "label_zh": "罕见病表型诊断 (OMIM)",
        "label_en": "Rare Disease Diagnosis",
        "baseline_pct": None,
        "baseline_note": "Biomni-Eval1",
        "answer_type": "omim_json",
    },
    "crispr_delivery": {
        "label_zh": "CRISPR 递送方案选择",
        "label_en": "CRISPR Delivery",
        "baseline_pct": None,
        "baseline_note": "Biomni-Eval1",
        "answer_type": "letter_lower",
    },
}

_DATASET_LOCK = threading.Lock()
_CACHED_ROWS: list[dict[str, Any]] | None = None
_RUN_LOCK = threading.Lock()
_META_FILE_LOCK = threading.Lock()
_ACTIVE_RUNS: dict[str, dict[str, Any]] = {}
_ACTIVE_TASKS: dict[str, dict[int, dict[str, Any]]] = {}
_STOP_EVENTS: dict[str, threading.Event] = {}


def register_active_task(run_id: str, instance_id: int, task_name: str, conversation_id: str, task_id: str) -> None:
    with _RUN_LOCK:
        _ACTIVE_TASKS.setdefault(run_id, {})[int(instance_id)] = {
            "instance_id": int(instance_id),
            "task_name": str(task_name),
            "conversation_id": str(conversation_id),
            "task_id": str(task_id),
        }


def unregister_active_task(run_id: str, instance_id: int) -> None:
    with _RUN_LOCK:
        bucket = _ACTIVE_TASKS.get(run_id)
        if bucket is not None:
            bucket.pop(int(instance_id), None)


def ensure_dataset(*, cache_path: Path | None = None) -> list[dict[str, Any]]:
    """Lazy-download and parse the official 433-question Biomni-Eval1 parquet file."""
    global _CACHED_ROWS
    target = cache_path if cache_path is not None else CACHE_FILE
    with _DATASET_LOCK:
        if cache_path is None and _CACHED_ROWS is not None:
            return _CACHED_ROWS
        if not target.is_file() or target.stat().st_size < 10_000:
            target.parent.mkdir(parents=True, exist_ok=True)
            req = urllib.request.Request(DATASET_URL, headers={"User-Agent": "Micro-Planet-Bioscience/0.2.2"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read()
            if len(data) < 10_000:
                raise RuntimeError("Downloaded Biomni-Eval1 parquet is unexpectedly small.")
            target.write_bytes(data)

        import pandas as pd

        df = pd.read_parquet(target)
        rows: list[dict[str, Any]] = []
        for _, r in df.iterrows():
            rows.append({
                "instance_id": int(r["instance_id"]),
                "task_instance_id": str(r.get("task_instance_id", "")),
                "task_name": str(r["task_name"]),
                "split": str(r.get("split", "val")),
                "prompt": str(r["prompt"]),
                "answer": str(r["answer"]),
            })
        if cache_path is None:
            _CACHED_ROWS = rows
        return rows


def catalog(*, cache_path: Path | None = None) -> dict[str, Any]:
    """Return metadata for all 10 categories and exact counts."""
    target = cache_path if cache_path is not None else CACHE_FILE
    downloaded = target.is_file() and target.stat().st_size >= 10_000
    counts: dict[str, int] = {}
    total = 0
    if downloaded:
        rows = ensure_dataset(cache_path=target)
        total = len(rows)
        for r in rows:
            t = r["task_name"]
            counts[t] = counts.get(t, 0) + 1
    else:
        # Static counts matching official biomni/Eval1 v1 dataset before download
        counts = {
            "screen_gene_retrieval": 50,
            "lab_bench_seqqa": 50,
            "lab_bench_dbqa": 50,
            "gwas_causal_gene_gwas_catalog": 50,
            "gwas_causal_gene_opentargets": 50,
            "gwas_causal_gene_pharmaprojects": 50,
            "gwas_variant_prioritization": 43,
            "patient_gene_detection": 50,
            "rare_disease_diagnosis": 30,
            "crispr_delivery": 10,
        }
        total = sum(counts.values())

    categories = []
    for key, meta in CATEGORY_META.items():
        categories.append({
            "task_name": key,
            "count": counts.get(key, 0),
            **meta,
        })
    return {
        "suite": "Biomni-Eval1",
        "source": "biomni/Eval1 (Stanford SNAP, 2025)",
        "downloaded": downloaded,
        "total": total,
        "categories": categories,
    }


def select_tasks(
    rows: list[dict[str, Any]],
    *,
    preset: str = "quick10",
    categories: list[str] | None = None,
    max_per_category: int | None = None,
    limit: int | None = None,
    instance_ids: list[int] | None = None,
) -> list[dict[str, Any]]:
    """Select a deterministic subset of Biomni-Eval1 tasks."""
    if instance_ids:
        wanted = {int(x) for x in instance_ids}
        return [r for r in rows if r["instance_id"] in wanted]

    p = str(preset or "quick10").strip().lower()
    if p == "full":
        return list(rows)

    if p in ("quick10", "stratified30"):
        per_cat = 1 if p == "quick10" else 3
        by_cat: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            by_cat.setdefault(r["task_name"], []).append(r)
        selected: list[dict[str, Any]] = []
        for key in CATEGORY_META:
            items = by_cat.get(key, [])
            selected.extend(items[:per_cat])
        for key, items in by_cat.items():
            if key not in CATEGORY_META:
                selected.extend(items[:per_cat])
        return selected

    if p == "categories":
        wanted_cats = set(categories or [])
        by_cat = {}
        for r in rows:
            if not wanted_cats or r["task_name"] in wanted_cats:
                by_cat.setdefault(r["task_name"], []).append(r)
        selected = []
        cap = int(max_per_category) if max_per_category and int(max_per_category) > 0 else None
        for key in CATEGORY_META:
            items = by_cat.get(key, [])
            selected.extend(items[:cap] if cap else items)
        for key, items in by_cat.items():
            if key not in CATEGORY_META:
                selected.extend(items[:cap] if cap else items)
        if limit and int(limit) > 0:
            selected = selected[: int(limit)]
        return selected

    # custom fallback
    if limit and int(limit) > 0:
        return list(rows[: int(limit)])
    return list(rows[:10])


# ---- Deterministic answer extraction & scoring ----

_RSID_RE = re.compile(r"\brs\d{3,12}\b", re.I)
_ENSG_RE = re.compile(r"\bENSG\d{11}\b", re.I)
_OMIM_RE = re.compile(r"\b(\d{6})\b")
_ANSWER_TAG_RE = re.compile(r"<answer>(.*?)</answer>", re.I | re.S)
_FINAL_LETTER_RE = re.compile(r"(?:final\s+answer|answer|choice|option|答案)\s*[:：\-]?\s*\**\(?([A-Fa-f])\)?\**\b", re.I)
_LEADING_LETTER_RE = re.compile(r"^\s*\**\(?([A-Fa-f])\)?\**[\.\):：\s]*$")
_JSON_OBJ_RE = re.compile(r"\{[^{}]*\"OMIM_ID\"[^{}]*\}", re.I | re.S)


def _strip_wrap(text: str) -> str:
    raw = str(text or "").strip()
    m = _ANSWER_TAG_RE.search(raw)
    if m:
        return m.group(1).strip()
    return raw


def _extract_letter(raw: str) -> str:
    txt = _strip_wrap(raw).strip()
    m = _LEADING_LETTER_RE.match(txt)
    if m:
        return m.group(1).lower()
    m = _FINAL_LETTER_RE.search(txt)
    if m:
        return m.group(1).lower()
    # Look at the last non-empty line for a bare letter
    for line in reversed(txt.splitlines()):
        s = line.strip().strip("*`()[].,。 ")
        if len(s) == 1 and s.lower() in "abcdef":
            return s.lower()
    # Fallback: standalone letter token near the end
    tokens = re.findall(r"\b([A-Fa-f])\b", txt[-80:])
    return tokens[-1].lower() if tokens else txt[:20].lower()


def _norm_token(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(s or "").lower())


def score_answer(task_name: str, gold_raw: str, pred_raw: str) -> dict[str, Any]:
    """Deterministically extract and score a Biomni-Eval1 prediction."""
    ans_type = CATEGORY_META.get(task_name, {}).get("answer_type", "symbol")
    gold = str(gold_raw or "").strip()
    pred_txt = _strip_wrap(pred_raw)

    if ans_type in ("letter_upper", "letter_lower"):
        g = gold.strip().lower()[:1]
        p = _extract_letter(pred_txt)
        ok = bool(g) and p == g
        extracted = p.upper() if ans_type == "letter_upper" else p
        return {"correct": ok, "extracted": extracted, "gold": gold}

    if ans_type == "rsid":
        g_low = gold.lower()
        found = [x.lower() for x in _RSID_RE.findall(pred_txt)]
        # Prefer explicit final answer rsID (last mention), else exact containment
        if found:
            m_ans = re.search(r"(?:final\s+answer|answer|top\s+variant|prioritized)\s*[:：\-]?\s*\**(rs\d{3,12})\**", pred_txt, re.I)
            extracted = m_ans.group(1).lower() if m_ans else found[-1]
            ok = extracted == g_low or (len(set(found)) == 1 and found[0] == g_low)
        else:
            extracted = pred_txt.strip()[:40]
            ok = g_low in pred_txt.lower()
        return {"correct": ok, "extracted": extracted, "gold": gold}

    if ans_type == "ensembl":
        g_up = gold.upper()
        found = [x.upper() for x in _ENSG_RE.findall(pred_txt)]
        if found:
            m_ans = re.search(r"(?:final\s+answer|answer|causal\s+gene)\s*[:：\-]?\s*\**(ENSG\d{11})\**", pred_txt, re.I)
            extracted = m_ans.group(1).upper() if m_ans else found[-1]
            ok = extracted == g_up
        else:
            extracted = pred_txt.strip()[:40]
            ok = g_up in pred_txt.upper()
        return {"correct": ok, "extracted": extracted, "gold": gold}

    if ans_type == "omim_json":
        try:
            g_obj = json.loads(gold)
            g_omim = str(g_obj.get("OMIM_ID") or "").strip()
            g_name = str(g_obj.get("disease_name") or "").strip()
        except ValueError:
            g_omim, g_name = "", gold
        p_omim = ""
        p_name = ""
        m_json = _JSON_OBJ_RE.search(pred_txt)
        if m_json:
            try:
                p_obj = json.loads(m_json.group(0))
                p_omim = str(p_obj.get("OMIM_ID") or "").strip()
                p_name = str(p_obj.get("disease_name") or "").strip()
            except ValueError:
                pass
        if not p_omim and g_omim:
            nums = _OMIM_RE.findall(pred_txt)
            p_omim = nums[-1] if nums else ""
        omim_hit = bool(g_omim) and (g_omim == p_omim or g_omim in pred_txt)
        name_hit = bool(g_name) and (_norm_token(g_name) in _norm_token(pred_txt))
        ok = omim_hit or name_hit
        extracted = f"{p_name} (OMIM:{p_omim})" if (p_name or p_omim) else pred_txt.strip()[:80]
        return {"correct": ok, "extracted": extracted, "gold": f"{g_name} (OMIM:{g_omim})" if g_omim else gold}

    # Default: gene symbol (GWAS causal gene, screen gene retrieval)
    g_clean = gold.strip().upper()
    m_ans = re.search(r"(?:final\s+answer|answer|causal\s+gene|top\s+gene|gene)\s*[:：\-]?\s*\**([A-Za-z0-9][A-Za-z0-9._-]{1,24})\**", pred_txt, re.I)
    if m_ans and len(pred_txt) > 30:
        extracted = m_ans.group(1).upper()
        ok = extracted == g_clean or bool(re.search(rf"(?<![A-Za-z0-9_-]){re.escape(g_clean)}(?![A-Za-z0-9_-])", pred_txt.upper()[-120:]))
    else:
        first_tok = re.split(r"[\s,;:\.\(\)\[\]\*`]+", pred_txt.strip())
        candidate = next((t for t in first_tok if t), "").upper()
        if len(pred_txt.strip()) <= 32:
            extracted = candidate
            ok = candidate == g_clean or bool(re.search(rf"(?<![A-Za-z0-9_-]){re.escape(g_clean)}(?![A-Za-z0-9_-])", pred_txt.upper()))
        else:
            extracted = candidate
            tail_hit = bool(re.search(rf"(?<![A-Za-z0-9_-]){re.escape(g_clean)}(?![A-Za-z0-9_-])", pred_txt.upper()[-180:]))
            ok = tail_hit
    return {"correct": ok, "extracted": extracted, "gold": gold}


def _summarize_results(meta: dict[str, Any], results: list[dict[str, Any]]) -> dict[str, Any]:
    by_cat: dict[str, dict[str, Any]] = {}
    for r in results:
        t = r["task_name"]
        entry = by_cat.setdefault(t, {
            "task_name": t,
            "label_zh": CATEGORY_META.get(t, {}).get("label_zh", t),
            "baseline_pct": CATEGORY_META.get(t, {}).get("baseline_pct"),
            "baseline_note": CATEGORY_META.get(t, {}).get("baseline_note", ""),
            "total": 0,
            "correct": 0,
            "accuracy_pct": 0.0,
            "avg_elapsed_s": 0.0,
            "_sum_s": 0.0,
        })
        entry["total"] += 1
        if r.get("correct"):
            entry["correct"] += 1
        entry["_sum_s"] += float(r.get("elapsed_s") or 0.0)

    cat_rows = []
    for entry in by_cat.values():
        n = max(1, entry["total"])
        entry["accuracy_pct"] = round(100.0 * entry["correct"] / n, 1)
        entry["avg_elapsed_s"] = round(entry["_sum_s"] / n, 1)
        entry.pop("_sum_s", None)
        cat_rows.append(entry)

    done = len(results)
    correct = sum(1 for r in results if r.get("correct"))
    total_s = sum(float(r.get("elapsed_s") or 0.0) for r in results)
    return {
        **meta,
        "completed": done,
        "correct": correct,
        "accuracy_pct": round(100.0 * correct / max(1, done), 1) if done else 0.0,
        "avg_elapsed_s": round(total_s / max(1, done), 1) if done else 0.0,
        "by_category": cat_rows,
        "results": results,
    }


def _run_dir(runs_dir: Path | None) -> Path:
    d = runs_dir if runs_dir is not None else RUNS_DIR
    d.mkdir(parents=True, exist_ok=True)
    return d


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    out: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def _prompt_for_mode(prompt: str, task_name: str, mode: str) -> str:
    ans_type = CATEGORY_META.get(task_name, {}).get("answer_type", "symbol")
    fmt_hint = {
        "letter_upper": "End with your final answer on the last line inside <answer>X</answer> (single uppercase letter).",
        "letter_lower": "End with your final answer on the last line inside <answer>x</answer> (single lowercase letter).",
        "rsid": "End with your final prioritized rsID inside <answer>rsXXXX</answer>.",
        "ensembl": "End with your final Ensembl gene ID inside <answer>ENSGXXXXXXXXXXX</answer>.",
        "omim_json": 'End with your final diagnosis JSON inside <answer>{"disease_name": "...", "OMIM_ID": "..."}</answer>.',
        "symbol": "End with only the final gene symbol inside <answer>SYMBOL</answer>.",
    }.get(ans_type, "End with <answer>...</answer>.")
    if mode == "direct":
        return f"{prompt}\n\n{fmt_hint}"
    nudge = ""
    if task_name == "lab_bench_seqqa":
        nudge = " For any sequence length, restriction digest, ORF, translation, complement, or primer question, always compute and verify in Python (`mpb.seq_digest` / `mpb.seq_orfs`, defaulting to linear unless circular/plasmid is stated) instead of guessing."
    elif task_name == "lab_bench_dbqa":
        nudge = " Check local datasets and database helpers in Python first (`mpb.data_lake_files()`, `mpb.msigdb_geneset`, `mpb.gtrd_targets`, `mpb.disgenet`, `mpb.virus_host_ppi`, `mpb.mirdb_targets`, `mpb.identify_protein_sequence` for protein-sequence ClinVar questions, `mpb.clinvar`) instead of guessing."
    elif task_name in ("gwas_variant_prioritization", "gwas_causal_gene_gwas_catalog", "gwas_causal_gene_opentargets", "gwas_causal_gene_pharmaprojects"):
        nudge = " For GWAS variant/causal-gene ranking, use `mpb.gwas_local(...)` / `mpb.rank_causal_genes(trait, candidate_genes)` (fast local GWAS Catalog + DisGeNET + OpenTargets) alongside `mpb.gwas_variant` / `mpb.open_targets` / `mpb.chembl`."
    elif task_name == "screen_gene_retrieval":
        nudge = " Cross-check real perturbation hits via `mpb.biogrid_orcs_screen(query, candidate_genes=[...])` and `mpb.depmap_scores(candidate_genes)` in addition to `mpb.crispr_screen_search`."
    elif task_name == "crispr_delivery":
        nudge = " Carefully verify delivery modality fit (primary cells vs organoids vs cell lines, in vivo liver vs eye/CNS, cargo size, transient vs permanent editing) before choosing."
    return f"{prompt}\n\nUse available biomedical databases/Python tools if helpful to verify your answer.{nudge} {fmt_hint}"


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    data = json.dumps(payload, ensure_ascii=False, indent=2)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with _META_FILE_LOCK:
        tmp.write_text(data, encoding="utf-8")
        for attempt in range(5):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt == 4:
                    path.write_text(data, encoding="utf-8")
                    try:
                        tmp.unlink(missing_ok=True)
                    except OSError:
                        pass
                    return
                time.sleep(0.02)


def start_run(
    *,
    preset: str = "quick10",
    categories: list[str] | None = None,
    max_per_category: int | None = None,
    limit: int | None = None,
    instance_ids: list[int] | None = None,
    execution_mode: str = "direct",
    concurrency: int = 2,
    model_label: str = "active-model",
    eval_fn: Callable[..., Any] | None = None,
    llm_factory: Callable[[], Any] | None = None,
    resume_run_id: str | None = None,
    cache_path: Path | None = None,
    runs_dir: Path | None = None,
) -> dict[str, Any]:
    """Start an asynchronous Biomni-Eval1 run persisting every question trace to JSONL."""
    rows = ensure_dataset(cache_path=cache_path)
    selected = select_tasks(
        rows,
        preset=preset,
        categories=categories,
        max_per_category=max_per_category,
        limit=limit,
        instance_ids=instance_ids,
    )
    if not selected:
        raise ValueError("No Biomni-Eval1 tasks matched the selection.")

    out_dir = _run_dir(runs_dir)
    if resume_run_id and (out_dir / f"{resume_run_id}.meta.json").is_file():
        run_id = resume_run_id
        done_ids = {int(r["instance_id"]) for r in _load_jsonl(out_dir / f"{run_id}.jsonl") if "instance_id" in r}
        pending = [it for it in selected if int(it["instance_id"]) not in done_ids]
        meta = json.loads((out_dir / f"{run_id}.meta.json").read_text(encoding="utf-8"))
        meta["status"] = "running"
        meta["finished_at"] = ""
        meta["error"] = ""
    else:
        run_id = f"e1_{uuid.uuid4().hex[:8]}"
        pending = selected
        meta = {
            "run_id": run_id,
            "suite": "Biomni-Eval1",
            "preset": preset,
            "execution_mode": "agent" if str(execution_mode).lower() == "agent" else "direct",
            "model": str(model_label or "active-model")[:120],
            "status": "running",
            "total": len(selected),
            "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "finished_at": "",
            "error": "",
        }

    mode = "agent" if str(meta.get("execution_mode") or execution_mode).lower() == "agent" else "direct"
    workers = max(1, min(int(concurrency or 2), 12))
    meta_path = out_dir / f"{run_id}.meta.json"
    jsonl_path = out_dir / f"{run_id}.jsonl"
    _write_json_atomic(meta_path, meta)
    stop_ev = threading.Event()
    with _RUN_LOCK:
        _ACTIVE_RUNS[run_id] = meta
        _ACTIVE_TASKS[run_id] = {}
        _STOP_EVENTS[run_id] = stop_ev

    def _default_eval(item: dict[str, Any]) -> tuple[str, list[str]]:
        if llm_factory is None:
            raise RuntimeError("No active model factory provided.")
        llm = llm_factory()
        prompt_txt = _prompt_for_mode(item["prompt"], item["task_name"], mode)
        resp = llm.invoke(prompt_txt)
        content = getattr(resp, "content", resp)
        if isinstance(content, list):
            content = "".join(str(x.get("text", x) if isinstance(x, dict) else x) for x in content)
        return str(content or ""), []

    runner_fn = eval_fn or _default_eval
    import inspect as _inspect
    _accepts_ctx = len(_inspect.signature(runner_fn).parameters) >= 2

    def _worker() -> None:
        write_lock = threading.Lock()
        try:
            def _one(item: dict[str, Any]) -> dict[str, Any] | None:
                if stop_ev.is_set():
                    return None
                t0 = time.perf_counter()
                raw_ans = ""
                tool_names: list[str] = []
                conv_id = ""
                task_id = ""
                step_count = 0
                err_list: list[str] = []
                err = ""
                try:
                    ctx = {"run_id": run_id, "stop_ev": stop_ev}
                    res = runner_fn(item, ctx) if _accepts_ctx else runner_fn(item)
                    if isinstance(res, dict):
                        raw_ans = str(res.get("answer") or "")
                        tool_names = [str(x) for x in (res.get("tool_calls") or [])]
                        conv_id = str(res.get("conversation_id") or "")
                        task_id = str(res.get("task_id") or "")
                        step_count = int(res.get("step_count") or len(tool_names))
                        err_list = [str(x)[:200] for x in (res.get("errors") or [])]
                        if res.get("error"):
                            err = str(res["error"])[:240]
                    else:
                        raw_ans, tool_names = res
                        step_count = len(tool_names)
                except Exception as e:
                    err = f"{type(e).__name__}: {str(e)[:240]}"
                finally:
                    unregister_active_task(run_id, int(item["instance_id"]))
                if stop_ev.is_set() and not raw_ans and err == "stopped":
                    return None
                elapsed = round(time.perf_counter() - t0, 2)
                scored = score_answer(item["task_name"], item["answer"], raw_ans)
                rec = {
                    "instance_id": item["instance_id"],
                    "task_name": item["task_name"],
                    "prompt_excerpt": item["prompt"][:260],
                    "gold": scored["gold"],
                    "extracted": scored["extracted"],
                    "raw_excerpt": str(raw_ans or "")[:400],
                    "correct": bool(scored["correct"]) and not err,
                    "elapsed_s": elapsed,
                    "tool_calls": tool_names,
                    "step_count": step_count,
                    "conversation_id": conv_id,
                    "task_id": task_id,
                    "errors": err_list,
                    "error": err,
                }
                with write_lock:
                    with jsonl_path.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                return rec

            with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="eval1") as ex:
                futs = [ex.submit(_one, item) for item in pending]
                for fut in as_completed(futs):
                    fut.result()
            meta["status"] = "stopped" if stop_ev.is_set() else "done"
        except Exception as e:
            meta["status"] = "failed"
            meta["error"] = f"{type(e).__name__}: {str(e)[:240]}"
        finally:
            meta["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            _write_json_atomic(meta_path, meta)
            with _RUN_LOCK:
                _STOP_EVENTS.pop(run_id, None)
                _ACTIVE_TASKS.pop(run_id, None)

    threading.Thread(target=_worker, daemon=True, name=f"eval1-{run_id}").start()
    return _summarize_results(meta, _load_jsonl(jsonl_path))


def stop_run(run_id: str) -> bool:
    with _RUN_LOCK:
        ev = _STOP_EVENTS.get(str(run_id or ""))
        if ev is None:
            return False
        ev.set()
        return True


def list_runs(*, runs_dir: Path | None = None) -> list[dict[str, Any]]:
    d = _run_dir(runs_dir)
    out: list[dict[str, Any]] = []
    for meta_file in sorted(d.glob("*.meta.json"), reverse=True):
        try:
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        rid = meta.get("run_id") or meta_file.name.replace(".meta.json", "")
        results = _load_jsonl(d / f"{rid}.jsonl")
        summary = _summarize_results(meta, [])
        # Populate compact category stats without dumping full raw results in list endpoint
        full = _summarize_results(meta, results)
        summary["completed"] = full["completed"]
        summary["correct"] = full["correct"]
        summary["accuracy_pct"] = full["accuracy_pct"]
        summary["avg_elapsed_s"] = full["avg_elapsed_s"]
        summary["by_category"] = full["by_category"]
        with _RUN_LOCK:
            summary["active_tasks"] = list((_ACTIVE_TASKS.get(rid) or {}).values())
        out.append(summary)
    out.sort(key=lambda r: r.get("started_at", ""), reverse=True)
    return out[:30]


def get_run(run_id: str, *, runs_dir: Path | None = None) -> dict[str, Any]:
    d = _run_dir(runs_dir)
    meta_file = d / f"{run_id}.meta.json"
    if not meta_file.is_file():
        raise KeyError(f"Unknown Eval1 run: {run_id}")
    meta: dict[str, Any] | None = None
    with _META_FILE_LOCK:
        try:
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = None
    if meta is None:
        with _RUN_LOCK:
            meta = dict(_ACTIVE_RUNS.get(run_id) or {})
        if not meta:
            raise KeyError(f"Could not read Eval1 run metadata: {run_id}")
    results = _load_jsonl(d / f"{run_id}.jsonl")
    out = _summarize_results(meta, results)
    with _RUN_LOCK:
        out["active_tasks"] = list((_ACTIVE_TASKS.get(run_id) or {}).values())
    return out
