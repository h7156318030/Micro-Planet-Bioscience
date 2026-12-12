"""Before/After Performance Architecture Benchmark Harness (v0.1.7 vs v0.1.8).

Runs deterministic, reproducible micro-benchmarks (Layer 1 — zero LLM cost) plus
optional live database concurrency checks and compares JSON snapshots side-by-side:

  python scripts/bench_harness.py --label v0.1.7-before --out bench_before.json
  python scripts/bench_harness.py --label v0.1.8-after  --out bench_after.json
  python scripts/bench_harness.py --compare bench_before.json bench_after.json
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _ms(sec: float) -> float:
    return round(sec * 1000.0, 2)


def bench_pykernel_first_exec(runs: int = 3) -> dict[str, Any]:
    """M-1: Time to run the first Python snippet in a brand-new conversation session."""
    from biomni_ui.tools import pykernel

    samples: list[float] = []
    with tempfile.TemporaryDirectory(prefix="mpb_bench_kern_", ignore_cleanup_errors=True) as td:
        cwd = Path(td)
        for i in range(runs):
            sid = f"bench_sess_{int(time.time() * 1000)}_{i}"
            # If warm pool exists, give background pre-warmer a brief moment to replenish between runs
            if hasattr(pykernel, "ensure_warm_ready"):
                pykernel.ensure_warm_ready(timeout=8.0)
            t0 = time.perf_counter()
            out = pykernel.run(sid, "print(40 + 2)", cwd, timeout=30)
            dt = _ms(time.perf_counter() - t0)
            assert "42" in out, f"Unexpected pykernel output: {out!r}"
            samples.append(dt)
            pykernel.POOL.close(sid)
    return {
        "name": "M-1 PyKernel First-Step Startup",
        "unit": "ms",
        "p50": round(statistics.median(samples), 2),
        "mean": round(statistics.mean(samples), 2),
        "samples": samples,
    }


def bench_workspace_search(runs: int = 5) -> dict[str, Any]:
    """M-2: Regex search across a synthetic 1,000-file biomedical workspace."""
    from biomni_ui.agent import file_tools

    samples: list[float] = []
    bash_samples: list[float] = []
    with tempfile.TemporaryDirectory(prefix="mpb_bench_search_") as td:
        root = Path(td)
        for d in range(10):
            sub = root / f"cohort_{d:02d}"
            sub.mkdir()
            for f in range(100):
                idx = d * 100 + f
                marker = "KRAS_G12D_RESISTANCE_SIGNATURE_YAP1" if idx % 137 == 0 else "TP53_WT_CONTROL_EXPRESSION"
                lines = [f"gene_{k}\t{0.01 * k:.4f}\t{marker if k == 25 else 'background_row'}\n" for k in range(60)]
                (sub / f"sample_{idx:04d}.tsv").write_text("".join(lines), encoding="utf-8")

        for _ in range(runs):
            t0 = time.perf_counter()
            res = file_tools.search_files(root, pattern="KRAS_G12D_RESISTANCE_SIGNATURE_YAP1", max_results=50)
            dt = _ms(time.perf_counter() - t0)
            assert "KRAS_G12D_RESISTANCE_SIGNATURE_YAP1" in res, res[:200]
            samples.append(dt)

        # Also measure legacy Git Bash grep once for reference
        try:
            from biomni_ui.agent import native_agent

            t0 = time.perf_counter()
            bres = native_agent.run_bash("grep -rn KRAS_G12D_RESISTANCE_SIGNATURE_YAP1 . | head -n 20", root, timeout=30)
            if "not found" not in bres.lower():
                bash_samples.append(_ms(time.perf_counter() - t0))
        except Exception:
            pass

    return {
        "name": "M-2 1,000-File Workspace Regex Search",
        "unit": "ms",
        "p50": round(statistics.median(samples), 2),
        "mean": round(statistics.mean(samples), 2),
        "samples": samples,
        "bash_grep_ref_ms": bash_samples[0] if bash_samples else None,
        "engine": "ripgrep" if getattr(file_tools, "rg_path", lambda: None)() else "python_walk",
    }


def bench_json_roundtrip(runs: int = 5) -> dict[str, Any]:
    """M-3: Serialize + parse a large (~6 MB) biomedical tool/event JSON payload."""
    try:
        from biomni_ui.core import fast_json as fj
        dumps, loads = fj.dumps, fj.loads
        engine = fj.BACKEND
    except Exception:
        dumps = lambda obj: json.dumps(obj, ensure_ascii=False)
        loads = json.loads
        engine = "stdlib_json"

    payload = {
        "events": [
            {
                "seq": i,
                "type": "observation",
                "gene": f"GENE_{i % 500}",
                "pmid": f"PMID:{35000000 + i}",
                "scores": [0.123456, 0.987654, -1.4321, 2.71828],
                "text": "Differential expression analysis confirmed significant YAP1-TEAD activation in PDAC organoids. " * 3,
            }
            for i in range(15000)
        ]
    }
    samples: list[float] = []
    for _ in range(runs):
        t0 = time.perf_counter()
        raw = dumps(payload)
        parsed = loads(raw)
        dt = _ms(time.perf_counter() - t0)
        assert len(parsed["events"]) == 15000
        samples.append(dt)

    return {
        "name": "M-3 Large JSON Payload Roundtrip (15k events)",
        "unit": "ms",
        "p50": round(statistics.median(samples), 2),
        "mean": round(statistics.mean(samples), 2),
        "samples": samples,
        "engine": engine,
    }


def bench_multi_query_orchestration(runs: int = 3) -> dict[str, Any]:
    """M-4: Simulated 6-database fan-out (250ms network latency each): sequential vs Code-Mode mpb.parallel."""
    def fake_db_call(name: str, delay_s: float = 0.25) -> str:
        time.sleep(delay_s)
        return f"{name}: 12 hits (PMID:38000001)"

    has_sdk = False
    try:
        from biomni_ui.tools import mpb_sdk
        has_sdk = hasattr(mpb_sdk, "parallel")
    except Exception:
        mpb_sdk = None  # type: ignore[assignment]

    samples: list[float] = []
    for _ in range(runs):
        t0 = time.perf_counter()
        if has_sdk and mpb_sdk is not None:
            res = mpb_sdk.parallel(
                {
                    "pubmed": lambda: fake_db_call("pubmed"),
                    "opentargets": lambda: fake_db_call("opentargets"),
                    "clinicaltrials": lambda: fake_db_call("clinicaltrials"),
                    "chembl": lambda: fake_db_call("chembl"),
                    "gnomad": lambda: fake_db_call("gnomad"),
                    "uniprot": lambda: fake_db_call("uniprot"),
                }
            )
            assert len(res) == 6
        else:
            res = {k: fake_db_call(k) for k in ("pubmed", "opentargets", "clinicaltrials", "chembl", "gnomad", "uniprot")}
            assert len(res) == 6
        samples.append(_ms(time.perf_counter() - t0))

    return {
        "name": "M-4 6-Database Query Fan-Out (250ms/endpoint)",
        "unit": "ms",
        "p50": round(statistics.median(samples), 2),
        "mean": round(statistics.mean(samples), 2),
        "samples": samples,
        "mode": "mpb_sdk.parallel" if has_sdk else "sequential",
    }


def bench_prompt_cache_readiness() -> dict[str, Any]:
    """M-5: Verify multi-provider prompt caching & HTTP client pooling configuration."""
    from biomni_ui.agent import messages_api, chat_api

    has_anthropic_cache = hasattr(messages_api, "apply_cache_breakpoints")
    has_pooled_clients = hasattr(messages_api, "_get_client") and hasattr(chat_api, "_get_client")
    return {
        "name": "M-5 Multi-Provider Prompt Cache & HTTP Pooling",
        "unit": "bool",
        "anthropic_cache_breakpoints": has_anthropic_cache,
        "persistent_http_pool": has_pooled_clients,
        "p50": 100.0 if (has_anthropic_cache and has_pooled_clients) else 0.0,
    }


def bench_snapshot_overhead(runs: int = 5) -> dict[str, Any]:
    """M-6: Workspace snapshot overhead on a 1,000-file project folder."""
    from biomni_ui.agent import native_agent

    samples: list[float] = []
    with tempfile.TemporaryDirectory(prefix="mpb_bench_snap_") as td:
        root = Path(td)
        for d in range(10):
            sub = root / f"dir_{d:02d}"
            sub.mkdir()
            for f in range(100):
                (sub / f"file_{f:03d}.txt").write_text("ok", encoding="utf-8")

        for _ in range(runs):
            t0 = time.perf_counter()
            snap = native_agent.snapshot(root)
            dt = _ms(time.perf_counter() - t0)
            assert len(snap) == 1000
            samples.append(dt)

    return {
        "name": "M-6 1,000-File Workspace Snapshot",
        "unit": "ms",
        "p50": round(statistics.median(samples), 2),
        "mean": round(statistics.mean(samples), 2),
        "samples": samples,
    }


def run_suite(label: str) -> dict[str, Any]:
    print(f"=== Running Micro-Planet Bioscience Harness Benchmark [{label}] ===", flush=True)
    results = {
        "label": label,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "python": sys.version.split()[0],
        "benchmarks": {
            "m1_pykernel_boot": bench_pykernel_first_exec(),
            "m2_workspace_search": bench_workspace_search(),
            "m3_json_roundtrip": bench_json_roundtrip(),
            "m4_multi_db_fanout": bench_multi_query_orchestration(),
            "m5_cache_and_pool": bench_prompt_cache_readiness(),
            "m6_workspace_snapshot": bench_snapshot_overhead(),
        },
    }
    for key, val in results["benchmarks"].items():
        print(f"  {val['name']:46s}: P50={val['p50']} {val['unit']}", flush=True)
    return results


def compare_files(before_path: Path, after_path: Path) -> str:
    b = json.loads(before_path.read_text(encoding="utf-8"))
    a = json.loads(after_path.read_text(encoding="utf-8"))
    lines = [
        f"# Performance Benchmark Comparison: `{b['label']}` vs `{a['label']}`",
        "",
        "| Benchmark | Before (P50) | After (P50) | Speedup / Change | Details |",
        "|---|---:|---:|---:|---|",
    ]
    for key, bv in b["benchmarks"].items():
        av = a["benchmarks"].get(key)
        if not av:
            continue
        unit = bv["unit"]
        if unit == "bool":
            b_txt = "OFF (0%)" if bv["p50"] == 0 else "ON (100%)"
            a_txt = "OFF (0%)" if av["p50"] == 0 else "ON (100%)"
            change = "Enabled" if av["p50"] > bv["p50"] else "Unchanged"
            detail = f"cache={av.get('anthropic_cache_breakpoints')}, pool={av.get('persistent_http_pool')}"
        else:
            b_val = float(bv["p50"])
            a_val = float(av["p50"])
            b_txt = f"{b_val:.1f} {unit}"
            a_txt = f"{a_val:.1f} {unit}"
            if a_val > 0 and b_val > 0:
                speedup = b_val / a_val
                pct = (1.0 - a_val / b_val) * 100.0
                change = f"**{speedup:.1f}×** ({pct:+.1f}%)"
            else:
                change = "—"
            detail = str(av.get("engine") or av.get("mode") or "")
        lines.append(f"| {bv['name']} | {b_txt} | {a_txt} | {change} | {detail} |")
    report = "\n".join(lines) + "\n"
    print(report)
    return report


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--label", default="snapshot")
    p.add_argument("--out", default="")
    p.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"))
    args = p.parse_args()
    if args.compare:
        compare_files(Path(args.compare[0]), Path(args.compare[1]))
        return
    res = run_suite(args.label)
    if args.out:
        Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Saved -> {args.out}")


if __name__ == "__main__":
    main()
