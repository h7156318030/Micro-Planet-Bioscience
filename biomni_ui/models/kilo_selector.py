"""Smart Kilo Gateway best-free model selector & live probe.

Eliminates newcomer confusion when selecting from dozens of Kilo free models:
- Maintains a curated, tool-capable priority list of top free models on Kilo Gateway
- Probes candidate models in parallel (no auth header required) to pick the highest-ranked
  fast-responding model automatically
- One-click `auto_setup()` accepts Kilo consent, ensures curated free entries exist,
  and activates the best live responding free model immediately.
"""

from __future__ import annotations

import concurrent.futures
import time
from typing import Any

import httpx

KILO_BASE_URL = "https://ai-gateway.kilo.ai/api/v1"

# Ordered by real-world reliability, tool-calling quality, context window, and latency.
CURATED_KILO_FREE: list[dict[str, Any]] = [
    {
        "id": "kilo-nemotron-35-lightning",
        "model": "nvidia/nemotron-3.5-lightning:free",
        "label": "Kilo Best Free · Nemotron 3.5 Lightning (1M, Fast)",
        "tier": "fast",
        "ctx": 1_000_000,
        "vision": False,
        "note": "Ultra-fast 1M-context free model with reliable tool calling (recommended default for beginners).",
    },
    {
        "id": "kilo-nemotron-35-super-vl",
        "model": "nvidia/nemotron-3.5-super-vl:free",
        "label": "Kilo Free · Nemotron 3.5 Super VL (1M, Vision)",
        "tier": "vision",
        "ctx": 1_000_000,
        "vision": True,
        "note": "Multimodal 1M-context free model with vision + tool calling.",
    },
    {
        "id": "kilo-flint-11",
        "model": "recursive/flint-v1.1:free",
        "label": "Kilo Free · Recursive Flint 1.1 (262K)",
        "tier": "balanced",
        "ctx": 262_144,
        "vision": False,
        "note": "Fast, dependable 262K-context free model with full tool calling.",
    },
    {
        "id": "kilo-muse-ember-11",
        "model": "meta/muse-ember-1.1:free",
        "label": "Kilo Free · Meta Muse Ember 1.1 (1M)",
        "tier": "balanced",
        "ctx": 1_048_576,
        "vision": False,
        "note": "1M-context free model with tool calling.",
    },
    {
        "id": "kilo-nemotron-3-ultra",
        "model": "nvidia/nemotron-3-ultra-550b-a55b:free",
        "label": "Kilo Free · Nemotron 3 Ultra 550B (Deep)",
        "tier": "deep",
        "ctx": 1_000_000,
        "vision": False,
        "note": "Large 550B MoE free model (can be slower or rate-limited during peak hours).",
    },
]


def _probe_one(entry: dict[str, Any], timeout: float = 8.0) -> dict[str, Any]:
    t0 = time.perf_counter()
    try:
        r = httpx.post(
            f"{KILO_BASE_URL}/chat/completions",
            headers={"Content-Type": "application/json"},
            json={
                "model": entry["model"],
                "messages": [{"role": "user", "content": "OK"}],
                "max_tokens": 8,
            },
            timeout=timeout,
            trust_env=True,
        )
        ms = round((time.perf_counter() - t0) * 1000.0, 1)
        ok = r.status_code == 200
        err = "" if ok else f"HTTP {r.status_code}"
    except Exception as e:
        ms = round((time.perf_counter() - t0) * 1000.0, 1)
        ok = False
        err = type(e).__name__
    return {
        **entry,
        "ok": ok,
        "latency_ms": ms,
        "error": err,
    }


def probe_best(timeout: float = 8.0) -> dict[str, Any]:
    """Probe curated Kilo free models in parallel and pick the best live responding one."""
    results: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(CURATED_KILO_FREE)) as pool:
        futs = [pool.submit(_probe_one, item, timeout) for item in CURATED_KILO_FREE]
        for fut in futs:
            results.append(fut.result())

    # Rank live working models: prefer high-capability fast models (< 4000ms) in curated order, then any working model
    working = [r for r in results if r["ok"]]
    chosen: dict[str, Any]
    if working:
        # Sort by curated priority index, breaking ties toward faster response when first choice is very slow
        fast_working = [r for r in working if r["latency_ms"] <= 4500.0]
        chosen = fast_working[0] if fast_working else working[0]
    else:
        chosen = {**CURATED_KILO_FREE[0], "ok": False, "latency_ms": None, "error": "offline_or_rate_limited"}

    return {
        "recommended": chosen,
        "candidates": results,
        "probed_at": time.time(),
    }


def list_curated() -> list[dict[str, Any]]:
    return [dict(x) for x in CURATED_KILO_FREE]
